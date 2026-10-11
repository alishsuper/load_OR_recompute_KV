# T73 -- LMCache 0.5.4's eviction crash: THEIR defect, reproduced off the GPU (2026-10-11, built while T150 session h2 ran)

The queue row (P2, the user 10-09: "t73 can be queued too"): is the eviction crash LMCache's defect or ours, how often did it
happen across every banked arm, and can C5 report it. Answered here without engine time: the harness runs in the engine's
venv on a tmpfs with LMCache's own classes and NO rlkv module loaded.

## The history

| when | what | version |
|---|---|---|
| 08-25 | lm_disk died three times (requests 1,053 / 1,158 / 1,220): FileNotFoundError on a disk-tier file | 0.5.3 |
| 09-07 06:39 | T49 c9 and c10 (plain-disk baselines, TP=2) died at request ~892, both ranks within the same second: `cache_engine.store -> storage_manager.batched_put -> LocalDiskBackend.batched_submit_put_task -> submit_put_task -> batched_remove(evict_keys, force=False) -> remove -> os.remove(path)` | 0.5.4 |
| 09-08 | the guard (`rlkv_lmcache_gate.install_crash_guard`): `remove()` swallows the missing file and counts it in `evict_missing_file`; installed in EVERY arm, gated or not | |

## The mechanism, read in `lmcache/v1/storage_backend/local_disk_backend.py` (0.5.4)

1. **A store of a key already on disk is not refused.** `submit_put_task` (l. 317) checks `exists_in_put_tasks` (a store in
   flight) and nothing else; `storage_manager.batched_put`'s docstring delegates "has been stored" to the backend, which
   never checks `key in self.dict`. The storage manager offers every chunk of every request (T107 measured the re-offers;
   T54 added `RLKV_LMCACHE_SKIP_EXISTING_PUT` for our arms), so the same chunk is rewritten to the same path.
2. **The write and the bookkeeping are not atomic with the eviction.** `async_save_bytes_to_disk` (l. 620) runs on a
   disk-worker thread: `write_file(path)` WITHOUT the lock, then `insert_key` (l. 288) takes `disk_lock` and, finding the key
   present, only refreshes recency. Between the two, the scheduler thread's next store may need room; its eviction (under
   `disk_lock`) pops the key's OLD entry and `os.remove()`s the path -- the file the worker just rewrote. `insert_key` then
   finds the key ABSENT and inserts it again: a key in the dict with no file.
3. **The next time the LRU reaches that key, `remove` (l. 252) calls `os.remove(path)` and raises.** The READ path tolerates
   exactly this case (`read_file`, l. 761: catches FileNotFoundError, warns, pops the key); the eviction path does not. vLLM
   cannot survive a worker exception: the engine dies.

## The reproduction (`tools/t73_eviction_repro.py`, run with `.venv_lmcache/bin/python3`, `CUDA_VISIBLE_DEVICES=""`)

**The forced window** (`window`): cap two chunks; K stored; K re-stored while a competing store L is issued from inside K's
write (the instance's `write_file` wrapped to call the real write and then `submit_put_task(L)`); then a third store M.
Every operation is LMCache's; only the order is fixed.

| run | after the window | the third store |
|---|---|---|
| plain LMCache 0.5.4 (`rlkv_loaded: false`) | K in the dict, K's file gone, L in the dict, usage and current_cache_size both 2 MiB, 1 file on disk | `FileNotFoundError: [Errno 2] No such file or directory: '<root>/llama-2-7b@2@0@1@half.pt'`, raised from `LocalDiskBackend.remove` |
| the same under our guard (`--with-guard`) | the same | no error; `evict_missing_file = 1` |

**The storm** (`storm --seconds 20 --threads 4`, cap 64 chunks of 1 MiB, a working set of 256 keys, /dev/shm): the natural
race. Threads offer keys as the storage manager does (re-storing present keys); the control refuses a present key (T54).

| run | offers | files written | evictions | FileNotFoundError from `remove` | per 1,000 evictions |
|---|---|---|---|---|---|
| re-stores allowed, seed 0 | 942,506 | -- | 4,184 | 24 | 5.74 |
| re-stores allowed, seed 1 | 976,027 | 4,527 | 4,463 | 23 | 5.15 |
| re-stores refused (control), seed 0 | 980,659 skipped | -- | 3,871 | 0 | 0.00 |
| re-stores refused (control), seed 1 | 699,138 skipped | 8,413 | 8,349 | 0 | 0.00 |

Both counts, 0 `other_errors`, `rlkv_loaded: false`. Also seen: after the exception the key stays in the worker's
`put_tasks` for ever (`insert_put_task` ran, `remove_put_task` never does; 255 stuck keys in the seed-1 run) -- moot in the
engine, where the worker is already dead. The rate is this harness's (tmpfs, 1 MiB chunks, four threads), not the engine's:
it shows the window opens by itself, the forced run shows where it is.

## Every banked arm (`tools/t73_tabulate.py logs`, 481 serve logs, 10-11 13:20)

| class | arms | what it says |
|---|---|---|
| serve logs read | 481 | every LMCache arm with a serve log in logs/ |
| crashed (the traceback) | 2 | lm_c10_disk, lm_c9_disk: plain LMCache before the guard |
| guarded, count printed | 251 | a gated arm: the stats line carries the guard's count |
| ... of which the count is non-zero | 0 | none; events in all: 0 |
| ... on upstream's re-store path | 223 | put_skip_existing_on=0: the same store path that crashed c9/c10 |
| ... with our store wrapper on the path | 251 | admission takes disk_lock before each store: the interleaving differs from plain LMCache |
| guarded, count NEVER printed | 197 | plain LMCache + the guard alone (no gate, no stats thread): the count is UNKNOWN; 132 at TP=2 |
| unguarded | 33 | before 09-08 or a vLLM-tier arm |

Reading. The count reached a serve log only on the gate's stats line, which a plain-LMCache arm never prints -- and the plain
arm is the one that crashes. In the 251 gated arms the guard never fired, but every one of them had our store-admission
wrapper on `submit_put_task` (it takes `disk_lock` and looks the key up before each store), so they do not run plain LMCache's
interleaving. The 197 never-load, min_retrieve, plain and cpu-only arms since 09-08 banked with the count unknown. A first
pass over the logs counted 452 crashes because the guard's banner names FileNotFoundError in a sentence; the tool matches the
traceback (`FileNotFoundError: [Errno 2]`) and nothing else (tests/test_t73_eviction_repro.py).

## What changes

* **The guard prints its count at exit in every guarded process** (`RLKV: crash guard final evict_missing_file=N`, one line,
  `install_crash_guard`; `tools/t73_tabulate.py` sums it over the ranks). A serving-path change: it lands at the first gap
  after T99 (Monday), never mid-pair; from then on every arm's count is known.
* Nothing else. The fix proper (check the dict before a re-store; make the write and the insert one critical section with the
  eviction, or tolerate the missing file in `remove` as `read_file` does) is upstream's; our guard is the third option and has
  been in every arm since 09-08.

## For C5, in one sentence each

* The crash is LMCache 0.5.4's: its disk backend re-stores a chunk it already holds and does not serialise that write with its
  own eviction; reproduced with its classes alone, nothing of ours loaded, at about five missing files per thousand
  evictions under a four-thread store storm and none when re-stores are refused.
* Every arm since 09-08 runs with a guard that turns the dead worker into a counted no-op; the count is 0 in the 251 arms
  where it was printed and unknown in 197 plain arms until the exit line lands; two baseline arms died of it before the guard.
* No GPU arm is needed: T73 closes off the engine. The Monday 03:30 slot is free for the queue.
