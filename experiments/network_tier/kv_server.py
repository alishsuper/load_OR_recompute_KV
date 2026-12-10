"""The remote KV cache for the network-tier experiment: LMCache 0.5.4's lm:// server protocol, plus what our runs need.

LMCache's own server (`python -m lmcache.v1.server`) keeps every chunk in an unbounded dict in RAM and answers PUT / GET / EXIST /
HEALTH only -- no eviction, no way to empty it between runs, no counters. This server speaks the same wire protocol
(lmcache.v1.protocol; the four commands handled exactly as lmcache/v1/server/__main__.py handles them), so LMCache's RemoteBackend
(remote_url = "lm://<host>:<port>") talks to it unchanged, and adds:
  * an LRU byte cap (--cap-gb): the least recently used chunks are evicted past it (a GET or a re-PUT refreshes a chunk);
  * a control port (--ctl-port, default port + 1; a line protocol, see kv_server_ctl.py): CLEAR empties the store, STATS returns
    the counters as one JSON line -- reachable from another process or namespace, so a runner can empty the store before each
    arm without root;
  * counters: PUTs, bytes in, GETs (hits / misses), bytes out, EXISTs (hits / misses), evictions, clears;
  * a batched existence query on the control port (12-10, T284): `EXISTS <a JSON list of key strings>` answers which of the keys
    are stored, in ONE exchange (LMCache's lm:// client asks one EXIST a chunk, each a round trip on its one data socket, behind
    whatever transfer is on it). It is on the control port and not a new command of the data protocol because LMCache's
    ClientMetaMessage is a fixed header carrying ONE key of at most 150 characters and a command enum LMCache's own deserializer
    rejects any new value of -- a list of keys does not fit it, and the data port stays word for word LMCache's. A connection
    that sends EXISTS may send more of them (one line each, one JSON line back); the query never touches the store's LRU order,
    and it waits behind no GET or PUT: its connection has its own thread and the store's lock is held for index updates only.
    CLEAR, STATS and PING are answered as before (one line, one reply, closed); STATS carries the batched query's three counters
    only once one was served;
  * optionally (--disk-dir, --disk-cap-gb) the chunks on a drive instead of in RAM, so the cache can hold hundreds of GB: one
    file per chunk, the index in memory, an LRU cap on the directory's bytes, every GET read from the device (O_DIRECT) and not
    from the page cache. The store, its options and its extra STATS fields are in kv_disk_store.py. Without --disk-dir nothing
    changes: the chunks are in RAM under --cap-gb, and STATS has the fields it always had.
One thread per connection. Run it with LMCache's Python (.venv_lmcache), which provides the protocol module and torch:

    .venv_lmcache/bin/python3 experiments/network_tier/kv_server.py --host 10.77.0.2 --port 65432 --cap-gb 45
    .venv_lmcache/bin/python3 experiments/network_tier/kv_server.py --host 10.77.0.2 --port 65432 --disk-dir <dir> --disk-cap-gb 400
"""
import argparse
import json
import os
import socket
import sys
import threading
import time
from collections import OrderedDict

import torch
from lmcache.utils import parse_cache_key
from lmcache.v1.memory_management import MemoryFormat
from lmcache.v1.protocol import ClientCommand, ClientMetaMessage, ServerMetaMessage, ServerReturnCode

EMPTY_SHAPE = torch.Size((0, 0, 0, 0))
MAX_BATCH_KEYS = 4096      # one EXISTS line: far above any prefix (a request of 8,192 tokens is 32 chunks)


class Entry:
    __slots__ = ("data", "length", "fmt", "dtype", "shape")

    def __init__(self, data, length, fmt, dtype, shape):
        self.data, self.length, self.fmt, self.dtype, self.shape = data, length, fmt, dtype, shape


class Store:
    """An LRU of chunks bounded by total bytes; thread-safe."""

    def __init__(self, cap_bytes):
        self.cap = int(cap_bytes)
        self.d = OrderedDict()
        self.bytes = 0
        self.lock = threading.Lock()
        self.c = {k: 0 for k in ("puts", "bytes_in", "gets", "get_hits", "get_misses", "bytes_out", "exists", "exist_hits",
                                 "exist_misses", "health", "evictions", "evicted_bytes", "clears", "too_big")}
        self.cb = {"batch_exists": 0, "batch_keys": 0, "batch_hits": 0}     # T284: the control port's batched existence query

    def put(self, meta, data):
        with self.lock:
            self.c["puts"] += 1; self.c["bytes_in"] += len(data)
            if len(data) > self.cap:
                self.c["too_big"] += 1
                return
            old = self.d.pop(meta.key, None)
            if old is not None:
                self.bytes -= len(old.data)
            self.d[meta.key] = Entry(data, meta.length, meta.fmt, meta.dtype, meta.shape)
            self.bytes += len(data)
            while self.bytes > self.cap and self.d:
                _, ev = self.d.popitem(last=False)
                self.bytes -= len(ev.data)
                self.c["evictions"] += 1; self.c["evicted_bytes"] += len(ev.data)

    def get(self, key):
        with self.lock:
            self.c["gets"] += 1
            e = self.d.get(key)
            if e is None:
                self.c["get_misses"] += 1
                return None
            self.d.move_to_end(key)
            self.c["get_hits"] += 1; self.c["bytes_out"] += e.length
            return e

    def contains(self, key):
        with self.lock:
            self.c["exists"] += 1
            hit = key in self.d
            self.c["exist_hits" if hit else "exist_misses"] += 1
            return hit

    def contains_many(self, keys):
        """T284: which of the keys are stored -- one lock, no LRU refresh (as contains); counted apart from the EXISTs."""
        with self.lock:
            out = [k in self.d for k in keys]
            self.cb["batch_exists"] += 1; self.cb["batch_keys"] += len(out); self.cb["batch_hits"] += sum(out)
            return out

    def clear(self):
        with self.lock:
            n = len(self.d)
            self.d.clear(); self.bytes = 0; self.c["clears"] += 1
            return n

    def stats(self):
        with self.lock:
            out = dict(self.c, keys=len(self.d), bytes=self.bytes, cap_bytes=self.cap)
            if self.cb["batch_exists"]:         # only once a batched query was served: STATS is unchanged for every run without one
                out.update(self.cb)
            return out


def recv_all(sock, n):
    """Exactly n bytes, or None if the peer closed (as LMCacheServer.receive_all)."""
    data = bytearray(n)
    view = memoryview(data)
    got = 0
    while got < n:
        k = sock.recv_into(view[got:], n - got)
        if not k:
            return None
        got += k
    return data


def fail_reply():
    return ServerMetaMessage(ServerReturnCode.FAIL, 0, MemoryFormat(1), torch.float16, EMPTY_SHAPE).serialize()


def handle_client(store, sock):
    """lmcache/v1/server/__main__.py's handle_client, command for command, on our store."""
    read = getattr(store, "read", None)         # the disk store only: an entry's bytes come from its file, into this buffer
    buf = None
    try:
        while True:
            header = recv_all(sock, ClientMetaMessage.packlength())
            if not header:
                break
            meta = ClientMetaMessage.deserialize(bytes(header))
            if meta.command == ClientCommand.PUT:
                data = recv_all(sock, meta.length)
                if data is None:
                    break
                store.put(meta, data)
            elif meta.command == ClientCommand.GET:
                e = store.get(meta.key)
                if e is not None and read is not None:
                    if buf is None:
                        buf = _disk_store().ReadBuffer()
                    data = read(meta.key, e, buf)    # None: the file went (evicted meanwhile) or could not be read -- a miss
                    if data is not None:
                        sock.sendall(ServerMetaMessage(ServerReturnCode.SUCCESS, e.length, e.fmt, e.dtype, e.shape).serialize())
                        sock.sendall(data)
                    else:
                        sock.sendall(fail_reply())
                elif e is not None:
                    sock.sendall(ServerMetaMessage(ServerReturnCode.SUCCESS, e.length, e.fmt, e.dtype, e.shape).serialize())
                    sock.sendall(e.data)
                else:
                    sock.sendall(fail_reply())
            elif meta.command == ClientCommand.EXIST:
                code = ServerReturnCode.SUCCESS if store.contains(meta.key) else ServerReturnCode.FAIL
                sock.sendall(ServerMetaMessage(code, 0, MemoryFormat(1), torch.float16, EMPTY_SHAPE).serialize())
            elif meta.command == ClientCommand.HEALTH:
                with store.lock:
                    store.c["health"] += 1
                sock.sendall(ServerMetaMessage(ServerReturnCode.SUCCESS, 0, MemoryFormat(1), torch.float16, EMPTY_SHAPE).serialize())
            # LIST: not implemented in LMCache 0.5.4's server either (commented out there); ignored the same way
    except (ConnectionError, OSError):
        pass
    finally:
        sock.close()
        if buf is not None:
            buf.close()


def _disk_store():
    """kv_disk_store.py, which sits beside this file (imported only when a disk store is asked for)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import kv_disk_store
    return kv_disk_store


def exists_reply(store, arg):
    """T284: the reply to `EXISTS <a JSON list of key strings>` -- {"ok": true, "n": N, "found": "1101..."} (one character a key, in
    the order asked), or {"ok": false, "error": ...} for a line that is not such a list. The keys are parsed exactly as the data
    port parses the one key of a PUT / GET / EXIST (lmcache.utils.parse_cache_key), so they find what LMCache's client stored."""
    try:
        names = json.loads(arg)
        if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
            raise ValueError("not a list of strings")
        if len(names) > MAX_BATCH_KEYS:
            raise ValueError(f"{len(names)} keys in one query (at most {MAX_BATCH_KEYS})")
        keys = [parse_cache_key(x) for x in names]
    except Exception as e:  # noqa: BLE001 -- whatever the line was, the answer is a refusal, never a dead handler
        return {"ok": False, "error": f"EXISTS takes a JSON list of key strings: {e}"}
    found = store.contains_many(keys)
    return {"ok": True, "n": len(found), "found": "".join("1" if x else "0" for x in found)}


def handle_ctl(store, sock, t0):
    """One line in (CLEAR | STATS | PING), one JSON line out, closed. T284: `EXISTS <a JSON list of keys>` is answered the same
    way and its connection stays open for more EXISTS lines (a lookup a request, no handshake each); the first line that is not
    an EXISTS is handled as before and ends the connection."""
    try:
        f = sock.makefile("rwb")
        served = False
        while True:
            raw = f.readline().decode(errors="replace").strip()
            word, _, arg = raw.partition(" ")
            if word.upper() != "EXISTS" or not arg:
                break
            if not served:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                served = True
            f.write((json.dumps(exists_reply(store, arg)) + "\n").encode()); f.flush()
        if served and not raw:                  # the peer closed after its EXISTS lines: nothing more to answer
            return
        line = raw.upper()
        if line == "CLEAR":
            try:
                out = {"ok": True, "cleared_keys": store.clear()}
            except OSError as e:                # the disk store: its directory could not be emptied -- say so, do not go silent
                out = {"ok": False, "error": f"clear failed: {e}"}
        elif line == "STATS":
            out = dict(store.stats(), ok=True, uptime_s=round(time.time() - t0, 1))
        elif line == "PING":
            out = {"ok": True}
        else:
            out = {"ok": False, "error": f"unknown command {line!r} (CLEAR, STATS, PING)"}
        f.write((json.dumps(out) + "\n").encode()); f.flush()
    except (ConnectionError, OSError):
        pass
    finally:
        sock.close()


def serve(host, port, ctl_port, cap_bytes, ready=None, store=None):
    """store: a kv_disk_store.DiskStore to keep the chunks on a drive; None (the default) keeps them in RAM under cap_bytes."""
    disk = store is not None
    store = store if disk else Store(cap_bytes)
    t0 = time.time()
    data_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    data_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    data_sock.bind((host, port)); data_sock.listen(64)
    ctl_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ctl_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ctl_sock.bind((host, ctl_port)); ctl_sock.listen(8)

    def accept(lsock, target, *extra):
        while True:
            c, _ = lsock.accept()
            if target is handle_client:
                c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=target, args=(store, c) + extra, daemon=True).start()

    threading.Thread(target=accept, args=(ctl_sock, handle_ctl, t0), daemon=True).start()
    up = {"event": "kv_server up", "host": host, "port": port, "ctl_port": ctl_port, "cap_bytes": cap_bytes, "t": t0}
    if disk:
        up.update(cap_bytes=store.cap, store="disk", disk_dir=store.dir, bypass=store.bypass, bypass_note=store.bypass_note,
                  io_threads=store.io_threads)
    print(json.dumps(up), flush=True)
    if ready is not None:
        ready.set()
    accept(data_sock, handle_client)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=65432)
    ap.add_argument("--ctl-port", type=int, default=0, help="default: port + 1")
    ap.add_argument("--cap-gb", type=float, default=45.0, help="LRU byte cap in GB (1e9 bytes)")
    ap.add_argument("--disk-dir", default="", help="keep the chunks in files under this directory instead of in RAM (the "
                    "directory is EMPTIED at start and on CLEAR; it must be new, empty, or carry this server's marker file); "
                    "--cap-gb is then not used")
    ap.add_argument("--disk-cap-gb", type=float, default=0.0, help="with --disk-dir (required): LRU cap on the directory, GB (1e9)")
    ap.add_argument("--page-cache", action="store_true", help="with --disk-dir: let the page cache serve reads (default: every "
                    "read comes from the device -- O_DIRECT, or dropped pages where O_DIRECT does not work)")
    ap.add_argument("--no-o-direct", action="store_true", help="with --disk-dir: bypass the page cache by dropping pages "
                    "(posix_fadvise) instead of O_DIRECT reads")
    ap.add_argument("--io-threads", type=int, default=8, help="with --disk-dir: connections reading files at once, and writing")
    a = ap.parse_args(argv)
    store = None
    if a.disk_dir:
        if a.disk_cap_gb <= 0:
            ap.error("--disk-dir needs --disk-cap-gb (no default: the cap decides how much of the drive this server may fill)")
        ds = _disk_store()
        try:
            store = ds.DiskStore(a.disk_dir, int(a.disk_cap_gb * 1e9), page_cache=a.page_cache, o_direct=not a.no_o_direct,
                                 io_threads=a.io_threads)
        except ds.StoreDirRefused as e:
            print(json.dumps({"event": "kv_server refused", "error": str(e)}), flush=True)
            print(f"kv_server: REFUSED -- {e}", file=sys.stderr)
            return 2
    elif a.disk_cap_gb or a.page_cache or a.no_o_direct:
        ap.error("--disk-cap-gb, --page-cache and --no-o-direct need --disk-dir")
    serve(a.host, a.port, a.ctl_port or a.port + 1, int(a.cap_gb * 1e9), store=store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
