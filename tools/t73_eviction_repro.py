#!/usr/bin/env python3
"""T73 -- LMCache 0.5.4's eviction crash, reproduced OFF the GPU with LMCache's own code and none of ours.

THE CRASH (T49 c9 and c10, 2026-09-07 06:39, both TP ranks within the same second, request ~892 of 1,000; the 08-25 lm_disk
arms died the same way three times under 0.5.3): the worker raised FileNotFoundError in
    cache_engine.store -> storage_manager.batched_put -> LocalDiskBackend.batched_submit_put_task -> submit_put_task
    -> batched_remove(evict_keys, force=False) -> remove -> os.remove(path)
-- the disk LRU evicting a chunk whose FILE was already gone while its KEY was still in the backend's dict. vLLM cannot
survive a worker exception, so the engine died and took the arm with it. Since 09-08 every arm carries our guard
(rlkv_lmcache_gate.install_crash_guard: remove() swallows the missing file and counts it in evict_missing_file).

THE QUESTION (the user, T73): THEIR defect or ours? This file answers it with LMCache's classes alone -- no rlkv module is
imported, the GPU is hidden (CUDA_VISIBLE_DEVICES=""), the files live on a tmpfs, the data is bytes.

HOW A FILE GOES MISSING UNDER ITS OWN KEY (read from local_disk_backend.py, 0.5.4):
  * a store of a key that is ALREADY on disk is not refused: submit_put_task checks only exists_in_put_tasks (a store in
    flight), not `key in self.dict`; storage_manager.batched_put's docstring delegates "has been stored" to the backend,
    which never checks. So the same chunk is written again to the same path (the storage manager offers every chunk of
    every request; T107 measured these re-offers and T54 added RLKV_LMCACHE_SKIP_EXISTING_PUT for our own arms).
  * the re-store's write runs on a disk-worker thread WITHOUT the lock: write_file(path) ... then insert_key(key) takes
    disk_lock and, finding the key present, only refreshes recency. Between the two, the scheduler thread may run another
    store that needs room; its eviction (under disk_lock) pops the key's OLD entry and os.remove()s the path -- the file
    the worker just rewrote. insert_key then finds the key ABSENT and inserts it again: a key in the dict with no file.
    The next time the LRU reaches that key, remove() -> os.remove(path) raises. (The READ path tolerates exactly this:
    read_file catches FileNotFoundError, warns and pops the key; the eviction path does not.)

TWO MODES
  window   the interleaving above, forced once: every operation is LMCache's (submit_put_task, write_file, insert_key,
           batched_remove, remove, the LRU policy); only the ORDER is fixed by running the competing store from inside
           the write (the instance's write_file is wrapped to call the real write and then issue the competing store).
           Prints the state after the window (the key in the dict, its file gone) and whether the next eviction raises.
  storm    the natural race: T threads store keys drawn from a working set larger than the cap for S seconds, re-storing
           present keys as the storage manager does (--skip-present turns that off: the control, our T54 behaviour);
           counts stores, evictions and FileNotFoundError raised by LMCache's own remove(). A rate, not a proof.

Run:  CUDA_VISIBLE_DEVICES= .venv_lmcache/bin/python3 tools/t73_eviction_repro.py window
      CUDA_VISIBLE_DEVICES= .venv_lmcache/bin/python3 tools/t73_eviction_repro.py storm --seconds 20 --threads 4
Output: one JSON object on stdout. Exit 0 whatever the finding; the finding is the JSON.
"""
import argparse
import asyncio
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")                     # the harness never touches a GPU
import torch                                                                       # noqa: E402  (the engine venv's torch)
from lmcache.observability import LMCStatsMonitor                                  # noqa: E402
from lmcache.utils import CacheEngineKey                                           # noqa: E402
from lmcache.v1.memory_management import MemoryFormat, MemoryObjMetadata           # noqa: E402
from lmcache.v1.storage_backend.cache_policy import get_cache_policy               # noqa: E402
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend, LocalDiskWorker  # noqa: E402

assert not any(m.startswith("rlkv") for m in sys.modules), "no rlkv module may be loaded: the question is whose defect this is"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def with_guard():
    """--with-guard: install OUR crash guard (lmcache_hook/rlkv_lmcache_gate.install_crash_guard) and nothing else of ours, so
    the same forced interleaving shows what every arm since 09-08 does with it: a counted no-op instead of a dead worker."""
    sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
    import rlkv_lmcache_gate as g                  # noqa: WPS433
    assert g.install_crash_guard(), "the guard did not install on the real class"
    return g

CHUNK = 1 << 20                                                                    # 1 MiB per chunk on the tmpfs


class Bytes:
    """The surface of a MemoryObj that LocalDiskBackend touches on a store: tensor (not None), byte_array, the physical size,
    the metadata and the reference count. Data, not behaviour."""

    def __init__(self, nbytes=CHUNK):
        self._t = torch.zeros(nbytes // 2, dtype=torch.float16)
        self._bytes = self._t.numpy().tobytes()
        self.metadata = MemoryObjMetadata(shape=self._t.shape, dtype=torch.float16, address=0, phy_size=nbytes, ref_count=1,
                                          fmt=MemoryFormat.KV_2LTD)
        self.refs = 1

    @property
    def tensor(self):
        return self._t

    @property
    def byte_array(self):
        return self._bytes

    def get_physical_size(self):
        return len(self._bytes)

    def ref_count_up(self):
        self.refs += 1

    def ref_count_down(self):
        self.refs -= 1


def key(i, worker=0):
    return CacheEngineKey("llama-2-7b", 2, worker, i, torch.float16)


def make_backend(root, cap_bytes, threads=1):
    """LocalDiskBackend as its constructor leaves it, minus the pieces that need a config object or a CPU allocator (the
    stats monitor, the LRU policy, the worker, the lock, the sizes are the real ones)."""
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, name="t73-loop", daemon=True).start()
    b = object.__new__(LocalDiskBackend)
    b.cache_policy = get_cache_policy("LRU")
    b.dict = b.cache_policy.init_mutable_mapping()
    b.dst_device = "cpu"
    b.local_cpu_backend = None
    b.disk_lock = threading.Lock()
    b.path = root
    b.loop = loop
    b.use_local_cpu = False
    b.os_disk_bs = os.statvfs(root).f_bsize
    b.use_odirect = False
    b.disk_worker = LocalDiskWorker(loop, max_workers=threads)
    b._read_thread_pool = None
    b.max_cache_size = int(cap_bytes)
    b.current_cache_size = 0.0
    b.keys_in_request = []
    b.lmcache_worker = None
    b.instance_id = "t73"
    b.stats_monitor = LMCStatsMonitor.GetOrCreate()
    b.usage = 0
    b.batched_msg_sender = None
    return b


def drain(b, timeout=10.0):
    """Wait until the disk worker has no store in flight."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        with b.disk_worker.put_lock:
            if not b.disk_worker.put_tasks:
                return True
        time.sleep(0.002)
    return False


def window(root):
    """The forced interleaving. Cap = two chunks; K stored; K re-stored while a competing store L lands between K's write and
    K's insert_key; then a third store M must evict the LRU head, K, whose file is gone."""
    b = make_backend(root, cap_bytes=2 * CHUNK, threads=1)
    K, L, M = key(1), key(2), key(3)
    b.submit_put_task(K, Bytes())
    assert drain(b) and K in b.dict and os.path.exists(b._key_to_path(K)), "the first store did not land"
    real_write = b.write_file
    fired = []

    def write_then_competing_store(buffer, path):
        real_write(buffer, path)                    # LMCache's write of K's re-store: the file is on disk again
        if not fired:
            fired.append(path)
            b.submit_put_task(L, Bytes())            # the scheduler thread's next store: needs room -> evicts K (the LRU head)
            #                                           -> remove(K, force=False): dict.pop(K), os.remove(K's path) -- the file just written
    b.write_file = write_then_competing_store
    b.submit_put_task(K, Bytes())                    # the re-store of a present key, as storage_manager.batched_put issues it
    assert drain(b), "the re-store did not finish"
    b.write_file = real_write
    state = {"after_window": {"K_in_dict": K in b.dict, "K_file_exists": os.path.exists(b._key_to_path(K)),
                              "L_in_dict": L in b.dict, "dict_order": [k.chunk_hash for k in b.dict],
                              "usage_bytes": b.usage, "current_cache_size": b.current_cache_size, "files_on_disk": len(os.listdir(root))}}
    try:
        b.submit_put_task(M, Bytes())                # needs room -> evicts the LRU head K -> LMCache's own remove -> os.remove(gone)
        state["third_store"] = "no error"
    except FileNotFoundError as exc:
        state["third_store"] = "FileNotFoundError"
        state["error"] = str(exc).replace(root, "<root>")
    drain(b, 2)
    state["raised_from"] = "lmcache.v1.storage_backend.local_disk_backend.LocalDiskBackend.remove"
    state["rlkv_loaded"] = any(m.startswith("rlkv") and m != "rlkv_lmcache_gate" for m in sys.modules) or (
        "rlkv_lmcache_gate" in sys.modules and not sys.argv.count("--with-guard"))
    return state


def storm(root, seconds, threads, cap_chunks, workset, skip_present, seed=0):
    """The natural race. Each thread stores keys from a working set larger than the cap; with skip_present the thread does
    what our T54 patch does (no store of a key already on disk or in flight)."""
    b = make_backend(root, cap_bytes=cap_chunks * CHUNK, threads=4)
    counts = {"offers": 0, "writes": 0, "removes": 0, "missing_file_errors": 0, "skipped_present": 0, "other_errors": 0}
    lock = threading.Lock()
    real_remove, real_write = b.remove, b.write_file

    def counting_remove(k, force=True):           # counts LMCache's evictions; changes nothing in them
        with lock:
            counts["removes"] += 1
        return real_remove(k, force)

    def counting_write(buffer, path):             # counts the files LMCache actually writes (an offer of a key in flight writes nothing)
        with lock:
            counts["writes"] += 1
        return real_write(buffer, path)
    b.remove, b.write_file = counting_remove, counting_write
    deadline = time.time() + seconds
    payload = Bytes()

    def worker(tid):
        rng = random.Random(seed * 1000 + tid)
        while time.time() < deadline:
            k = key(rng.randrange(workset))
            if skip_present:
                with b.disk_lock:
                    present = k in b.dict
                if present or b.exists_in_put_tasks(k):
                    with lock:
                        counts["skipped_present"] += 1
                    continue
            try:
                b.submit_put_task(k, payload)
                with lock:
                    counts["offers"] += 1
            except FileNotFoundError:
                with lock:
                    counts["missing_file_errors"] += 1
            except Exception:                        # noqa: BLE001  anything else is reported, not hidden
                with lock:
                    counts["other_errors"] += 1
    ts = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(threads)]
    t0 = time.time()
    for t in ts:
        t.start()
    for t in ts:
        t.join(seconds + 30)
    drained = drain(b, 2)
    out = dict(counts)
    with b.disk_worker.put_lock:
        stuck = len(b.disk_worker.put_tasks)
    # after the exception the key stays in put_tasks for ever (insert_put_task ran, remove_put_task never does): every later offer
    # of it returns early. Moot in the engine, where the worker is already dead; recorded here because it is the same path.
    out.update({"drained": drained, "put_tasks_stuck": stuck, "seconds": round(time.time() - t0, 1), "threads": threads, "cap_chunks": cap_chunks, "workset": workset,
                "skip_present": skip_present, "keys_in_dict": len(b.dict), "files_on_disk": len(os.listdir(root)),
                "keys_without_a_file": sum(1 for k, m in list(b.dict.items()) if not os.path.exists(m.path)),
                "errors_per_1000_removes": round(1000.0 * counts["missing_file_errors"] / max(1, counts["removes"]), 2),
                "rlkv_loaded": any(m.startswith("rlkv") for m in sys.modules)})
    return out


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=("window", "storm"))
    ap.add_argument("--root", default=None, help="directory for the chunk files (default: a fresh one under /dev/shm)")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--cap-chunks", type=int, default=64)
    ap.add_argument("--workset", type=int, default=256)
    ap.add_argument("--skip-present", action="store_true", help="storm: never re-store a present key (the control, T54's behaviour)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--with-guard", action="store_true", help="install our crash guard first (the arms' configuration since 09-08)")
    a = ap.parse_args(argv[1:])
    g = with_guard() if a.with_guard else None
    base = a.root or tempfile.mkdtemp(prefix="t73_", dir="/dev/shm" if os.path.isdir("/dev/shm") else None)
    os.makedirs(base, exist_ok=True)
    try:
        out = window(base) if a.mode == "window" else storm(base, a.seconds, a.threads, a.cap_chunks, a.workset, a.skip_present, a.seed)
    finally:
        if a.root is None:
            shutil.rmtree(base, ignore_errors=True)
    out["mode"] = a.mode
    out["lmcache"] = __import__("lmcache").__version__
    out["guard"] = g is not None
    if g is not None:
        out["evict_missing_file"] = g.stats.get("evict_missing_file", 0)
    print(json.dumps(out, sort_keys=True), flush=True)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)                                    # the worker coroutines on the daemon loop would otherwise print asyncio's "Task was destroyed" at teardown


if __name__ == "__main__":
    sys.exit(main(sys.argv))
