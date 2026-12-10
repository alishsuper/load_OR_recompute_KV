"""T284 (2026-12-10, step 29 stage 3b): THE LOOKUP ON THE REMOTE TIER IN ONE ROUND TRIP, ON A CONNECTION OF ITS OWN.

WHAT IT REPLACES. With the remote preload on (RLKV_PREFETCH_NET=1), every waiting arrival is looked up on the scheduler's path:
the scheduler's lookup client sends one RPC to every GPU worker and waits for all of them; each worker's lookup-server thread runs
LMCacheEngine.lookup -> StorageManager.batched_contains -> RemoteBackend.batched_contains. LMCache 0.5.4's lm:// connector has no
batched contains, so that falls to the base class: one RemoteBackend.contains a key until the first miss, each a coroutine
(LMCServerConnector.exists) submitted to the storage manager's ONE event loop and awaited -- a blocking send and a blocking
receive on the worker's ONE data socket, under its one lock. That loop is the same one every GET (a preload chunk, an
admission-time load: a blocking receive of the whole chunk) and every PUT (a store) of the worker runs on, so each EXIST waits
for whatever transfer is on it. Measured in the finished runs (stage 3 lm_tx1vu, stage 4 lm_ty1vu): a lookup that asks ONE key
(no hit) takes 96-102 ms on average (median 5-7 ms, a tenth of them over 230 ms), one that asks 13 keys 112-138 ms, 26 keys
144-194 ms -- most of the time is the wait for the worker's socket, and the round trips a key add to it. The admission-time
lookup (LMCache's own, before decision 1) takes the same path whenever the hit is not whole in CPU memory.

WHAT THIS DOES, in the worker, under RLKV_PREFETCH_NET_BATCH_LOOKUP=1 (needs the remote preload active): the ARRIVAL lookup's
RemoteBackend.batched_contains asks OUR cache server (experiments/network_tier/kv_server.py) which of the keys it holds in ONE
exchange -- `EXISTS <a JSON list of key strings>` on the server's control port, one JSON line back -- on a connection of its own
(one a worker, kept open, TCP_NODELAY), never the data socket: it queues behind no preload chunk, load or store. The answer
returned to LMCache is what its own loop returns: the number of keys present BEFORE THE FIRST MISS. Any error -- no connection,
a timeout (RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS, default 300), a server without the query, a reply that does not fit the question
-- closes the connection, is counted, and the lookup is answered by LMCache's own per-key path as before; the batched path is
then left alone for RETRY_S seconds (each lookup in that time counted as a fallback too), so a dead control port costs one
timeout every RETRY_S, not one a lookup. RLKV_SCHED_NET_BATCH_LOOKUP=1 does the same for the ADMISSION-time lookup (the same
method, the same answer; safe for the same reason: the hit count and the pinned keys are LMCache's own bookkeeping of what the
backend said, and a key evicted between the lookup and the load is a failed GET either way). The control port's address is the
remote URL's host and its port + 1 (kv_server.py's default), or RLKV_PREFETCH_NET_BATCH_ADDR=host:port.

AND, in the scheduler, under RLKV_PREFETCH_NET_LOOKUP_SKIP=1: no arrival lookup at all when the path reads busy AND the
predicted wait is too short for even ONE chunk to arrive at the busy path's rate (skip_lookup below; rlkv_prefetch computes the
four inputs). A request skipped this way has no preload; decision 1 at its admission is unchanged.

All three unset (default): nothing here runs -- rlkv_prefetch reads the three switches and touches nothing else of this module.
Standard library only; nothing here sleeps, spins or starts a thread."""
from __future__ import annotations

import json
import os
import socket
import threading
import time

BATCH = os.environ.get("RLKV_PREFETCH_NET_BATCH_LOOKUP", "0") == "1"       # the arrival lookup (decision 2's)
SCHED_BATCH = os.environ.get("RLKV_SCHED_NET_BATCH_LOOKUP", "0") == "1"    # the admission-time lookup (LMCache's own, before decision 1)
SKIP = os.environ.get("RLKV_PREFETCH_NET_LOOKUP_SKIP", "0") == "1"         # no arrival lookup when it cannot help
TIMEOUT_S = float(os.environ.get("RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS", "300") or 300) / 1000.0
ADDR = (os.environ.get("RLKV_PREFETCH_NET_BATCH_ADDR", "") or "").strip()  # host:port of the server's control port; unset: the remote URL's host, port + 1
RETRY_S = 5.0                                                              # after a failed exchange the batched path rests this long
MAX_REPLY = 1 << 20

# the counters each switch adds to rlkv_prefetch's stats line (and only that switch): the arrival lookup's, the admission lookup's
BATCH_KEYS = ("on", "lookups", "keys", "found", "hits", "us", "us_max", "fallbacks", "errors")
PFX = {"arrival": "pf_net_bl_", "admission": "pf_net_abl_"}
SKIP_KEYS = ("pf_net_lskip_on", "pf_net_lskip_checks", "pf_net_lskip_quiet", "pf_net_lskip_fits", "pf_net_lskip_no_est", "pf_net_lskips",
             "pf_net_lskip_rate_mbps")

_tl = threading.local()
_clients = {}
_clients_lock = threading.Lock()
_state = {"down_until": 0.0, "said": 0}


class Resting(Exception):
    """The batched path failed less than RETRY_S ago: this lookup goes LMCache's own way without another try."""


def ctl_addr(remote_url, explicit=None):
    """(host, port) of the cache server's control port: `explicit` ("host:port") when given, else the lm:// URL's host and its port + 1
    (kv_server.py's default). None when neither says."""
    for text, add in ((explicit, 0), (remote_url, 1)):
        text = (text or "").strip()
        if not text:
            continue
        if "://" in text:
            if not text.startswith("lm://"):
                continue
            text = text[len("lm://"):]
        text = text.split("/")[0]
        host, sep, port = text.rpartition(":")
        if not sep or not host or not port.isdigit():
            continue
        return host, int(port) + add
    return None


def prefix(found):
    """The number of keys present before the first miss: what LMCache's own loop over contains() returns."""
    n = 0
    for x in found:
        if not x:
            break
        n += 1
    return n


class Client:
    """One kept-open connection to the control port. exists(names) -> [bool a name] or raises (the connection is then closed and the
    next call opens a new one). The whole exchange -- connect, send, receive -- has `timeout_s`."""

    def __init__(self, addr, timeout_s=None):
        self.addr, self.timeout_s = addr, (TIMEOUT_S if timeout_s is None else timeout_s)
        self.sock, self.buf, self.lock = None, b"", threading.Lock()

    def close(self):
        s, self.sock, self.buf = self.sock, None, b""
        if s is not None:
            try:
                s.close()
            except OSError:
                pass

    def exists(self, names):
        with self.lock:
            end = time.monotonic() + self.timeout_s
            try:
                if self.sock is None:
                    self.sock = socket.create_connection(self.addr, timeout=self.timeout_s)
                    self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    self.buf = b""
                self.sock.settimeout(max(0.001, end - time.monotonic()))
                self.sock.sendall(("EXISTS " + json.dumps(list(names), separators=(",", ":")) + "\n").encode())
                while b"\n" not in self.buf:
                    left = end - time.monotonic()
                    if left <= 0:
                        raise socket.timeout("no reply in %d ms" % int(self.timeout_s * 1e3))
                    self.sock.settimeout(left)
                    part = self.sock.recv(65536)
                    if not part:
                        raise ConnectionError("the control port closed the connection")
                    self.buf += part
                    if len(self.buf) > MAX_REPLY:
                        raise ValueError("a reply over %d bytes" % MAX_REPLY)
                line, _, self.buf = self.buf.partition(b"\n")
                rep = json.loads(line.decode())
                found = rep.get("found") if isinstance(rep, dict) else None
                if not (isinstance(rep, dict) and rep.get("ok") is True and isinstance(found, str) and rep.get("n") == len(names)
                        and len(found) == len(names) and set(found) <= {"0", "1"}):
                    raise ValueError("not an answer to this query: %r" % (line[:160],))
                return [c == "1" for c in found]
            except Exception:
                self.close()
                raise


def client_for(backend):
    """The worker's client for this backend's server (made once an address)."""
    addr = ctl_addr(getattr(getattr(backend, "config", None), "remote_url", None) or os.environ.get("LMCACHE_REMOTE_URL", ""), ADDR)
    if addr is None:
        raise ValueError("no control-port address (no lm:// remote URL and no RLKV_PREFETCH_NET_BATCH_ADDR)")
    with _clients_lock:
        c = _clients.get(addr)
        if c is None:
            c = _clients[addr] = Client(addr)
        return c


def set_kind(kind):
    """The worker's lookup wrap says which lookup this thread is in: 'arrival' | 'admission' | None."""
    _tl.kind = kind


def kind():
    return getattr(_tl, "kind", None)


def contains_prefix(backend, keys, pin, real, which, stats, lock, emit=None, client=None, now=None):
    """RemoteBackend.batched_contains for one lookup: the hit count from ONE exchange, or LMCache's own (`real`) on any error.
    Counts under `which`'s prefix in `stats` (held under `lock`). No connection object on the backend, or no keys: LMCache's own."""
    if not keys or getattr(backend, "connection", None) is None:
        return real(backend, keys, pin)
    p = PFX[which]
    t0 = time.monotonic() if now is None else now
    try:
        if t0 < _state["down_until"]:
            raise Resting()
        ask = [k.with_new_worker_id(0) for k in keys] if getattr(backend, "_mla_worker_id_as0_mode", False) else keys
        found = (client or client_for(backend)).exists([k.to_string() for k in ask])
        n = prefix(found)
    except Exception as exc:  # noqa: BLE001 -- whatever failed, the lookup is answered as it was before this switch
        rest = isinstance(exc, Resting)
        if not rest:
            _state["down_until"] = time.monotonic() + RETRY_S
        with lock:
            stats[p + "fallbacks"] += 1
            if not rest:
                stats[p + "errors"] += 1
        if not rest and emit is not None and _state["said"] < 5:
            _state["said"] += 1
            emit("RLKV-PF-NET-BL the batched lookup failed (%r) -- this lookup and the next %g s of them go LMCache's per-key way" % (exc, RETRY_S))
        return real(backend, keys, pin)
    us = int((time.monotonic() - t0) * 1e6)
    with lock:
        stats[p + "lookups"] += 1; stats[p + "keys"] += len(found); stats[p + "found"] += sum(found); stats[p + "hits"] += n
        stats[p + "us"] += us; stats[p + "us_max"] = max(stats[p + "us_max"], us)
    return n


def skip_lookup(quiet, pred_s, chunk_bytes, rate_bps, fits):
    """The scheduler's test, one waiting arrival -> (skip?, 'quiet' | 'no_est' | 'fits' | 'skip').
    quiet: the path's flag (True quiet, False busy, None unreadable). A quiet or unreadable flag skips nothing. Busy: the lookup is
    skipped only when everything needed to say so is known -- the predicted wait pred_s, ONE chunk's bytes on a worker, and the rate
    one worker can expect on the busy path -- and `fits()` (rlkv_prefetch.net_fits for one chunk: chunk_bytes / rate_bps within
    FIT_FRAC of pred_s, no backlog charged) is False. Anything unknown: the lookup goes out as before ('no_est')."""
    if quiet is True:
        return False, "quiet"
    if quiet is not False or not pred_s or not chunk_bytes or not rate_bps:
        return False, "no_est"
    if fits():
        return False, "fits"
    return True, "skip"
