"""T285 (2026-12-10, step 29): DECISION 2 FETCHES WHAT FITS -- the third mode of the remote preload's gate, "fit"
(RLKV_PREFETCH_NET_TWIN_GATE=fit with the twin, RLKV_PREFETCH_NET_SELF_GATE=fit without). The pieces that need nothing of the
preload module live here; rlkv_prefetch.py calls them (its "T285" lines). Unset: nothing here runs.

THE CASE (stage 4, session lm_ty1, docs/notes/network_decision2_fetches_what_fits_2026-12-10.md). The deadline gate is all or
nothing and each GPU worker takes it alone: a hit that does not fit whole is refused, and a refused request has nothing in CPU
memory at its admission. In arm v, 275 requests were refused; 214 of them by ONE worker only -- the other fetched its half, which
no decision could use (7,593 chunks held by one worker and not the other at admission). The always-preload arm u refused nothing,
left 608 preloads unfinished, and 556 of those still had a usable prefix on both workers.

THE RULE. Taken ONCE, by the scheduler, when the request arrives, for every worker:
    K = min over the workers r of  max { n <= MAX_CHUNKS :  (B_r + n * c_r) / R_r  <=  FIT_FRAC * W }
  W    the request's predicted wait (Little's law over the admission rate: the deadline gate's own estimate);
  c_r  one remote chunk's bytes on worker r (the last one its promoter fetched, else the rule's own measure);
  B_r  worker r's backlog: the bytes of its preloads queued or in flight, each charged at the chunks it KEPT (a cut preload
       charges its prefix, a refused one nothing), as the worker itself counts them;
  R_r  the rate worker r can expect now -- the deadline gate's own function on r's own numbers (net_gate_rate with the twin,
       net_self_gate_rate without).
c_r, B_r and r's rate samples reach the scheduler in a small file a worker rewrites whenever its backlog changes (a "book":
<RLKV_SCHED_DIR>/rlkv_netfit.<RLKV_SCHED_KEY>.rank<r>.json). K rides LAST in the lookup id ("|k=<K>", behind the gate's flag),
so both workers read the same number: each fetches the first min(K, its remote chunks) chunks of the hit, in order from the first
remote chunk. K >= the hit: fetched whole, exactly as the deadline gate would. K == 0: nothing is fetched. No K (no worker has
measured a chunk yet): whole -- the preload that measures one, as in deadline mode.

A prefix is what LMCache can use: its lookup at admission counts the keys present before the first miss, CPU memory first
(storage_manager.batched_contains), so K chunks in CPU memory are a K-chunk CPU hit and decision 1 prices only the rest.
"""
import json
import os
import threading
import time

FIT = "fit"
KSEP = "|k="                               # the number of chunks to fetch, LAST in the lookup id (behind the gate's flag "|n=")
MAX_CHUNKS = 1024                          # K is never larger: any hit of at most this many chunks is "whole"
BOOK = "rlkv_netfit.%s.rank%s.json"
NAMES_S = 5.0                              # the scheduler lists the books' directory at most this often
T0 = time.time()                           # this process's start: a book written before it is another run's
_lock = threading.Lock()
_names = {"t": None, "names": ()}


def fit_chunks(chunk_bytes, rate_bps, wait_s, backlog_bytes=0, frac=0.8, cap=MAX_CHUNKS):
    """The largest n <= cap with (backlog_bytes + n * chunk_bytes) / rate_bps <= frac * wait_s -- the deadline gate's test
    (rlkv_prefetch.fit_prefix over equal chunks, the same comparison) solved for n. An unknown size, rate or wait fits nothing."""
    if not chunk_bytes or chunk_bytes <= 0 or not rate_bps or rate_bps <= 0 or not wait_s or wait_s <= 0:
        return 0
    budget_s = wait_s * frac - (backlog_bytes or 0) / rate_bps
    n = int(budget_s * rate_bps / chunk_bytes) if budget_s > 0 else 0
    n = max(0, min(n, cap))
    while n < cap and (n + 1) * chunk_bytes / rate_bps <= budget_s:    # the float division above may be one off either way
        n += 1
    while n > 0 and n * chunk_bytes / rate_bps > budget_s:
        n -= 1
    return n


def with_k(lid, k):
    """The lookup id with the number of chunks to fetch behind everything else; None adds nothing (no number: fetch whole)."""
    return lid if k is None else "%s%s%d" % (lid, KSEP, max(0, int(k)))


def strip_k(body):
    """A lookup id without the number (the ids of every arm before carry none and pass unchanged)."""
    body = str(body)
    return body.rsplit(KSEP, 1)[0] if KSEP in body else body


def parse_k(lid):
    """The number of chunks a prefetch lookup id carries, or None when it carries none (or one that does not read)."""
    body = str(lid)
    if KSEP not in body:
        return None
    try:
        return max(0, int(body.rsplit(KSEP, 1)[1]))
    except ValueError:
        return None


def cut(n_remote, k):
    """Worker: (chunks to fetch, what happened) for a hit of n_remote remote chunks and the scheduler's number k.
    'blind' -- no number: whole; 'none' -- k == 0: nothing; 'whole' -- k covers the hit; 'cut' -- the first k chunks."""
    n_remote = int(n_remote)
    if k is None:
        return n_remote, "blind"
    if k <= 0:
        return 0, "none"
    if k >= n_remote:
        return n_remote, "whole"
    return int(k), "cut"


def book_path(directory, key, rank):
    return os.path.join(directory, BOOK % (key, rank))


def write_book(directory, key, rank, backlog_bytes, chunk_bytes, r_s_bps, s_ts, r_s_last_bps, now=None, own_fast=None):
    """Worker: this rank's book, atomically (whichever thread changed the backlog: the lookup's or the promoter's). Never raises.
    own_fast (T289): the worker's own fresh rate beside the others, in the book only when there is one."""
    rec = {"t": time.time() if now is None else now, "rank": str(rank), "backlog": int(backlog_bytes or 0),
           "chunk": int(chunk_bytes) if chunk_bytes else None, "r_s_bps": r_s_bps, "s_ts": s_ts, "r_s_last_bps": r_s_last_bps}
    if own_fast is not None:
        rec["own_fast"] = own_fast
    p = book_path(directory, key, rank); tmp = "%s.%d.%d.tmp" % (p, os.getpid(), threading.get_ident())
    try:
        with _lock:
            with open(tmp, "w") as fh:
                json.dump(rec, fh)
            os.replace(tmp, p)
        return True
    except (OSError, ValueError, TypeError):
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def read_books(directory, key, now=None, since=None):
    """Scheduler: every rank's book of this run -- written at or after `since` (default: this process's start; an older one is a
    file an earlier engine left under the same key). A book does not go stale by age: it is rewritten whenever its worker's backlog
    changes, so an old one says nothing has changed. The directory is listed at most every NAMES_S seconds."""
    now = time.time() if now is None else now
    since = T0 if since is None else since
    head, tail = (BOOK % (key, "\0")).split("\0")
    if _names["t"] is None or not (0 <= now - _names["t"] < NAMES_S) or _names.get("key") != (directory, key):
        try:
            names = tuple(sorted(n for n in os.listdir(directory) if n.startswith(head) and n.endswith(tail)))
        except OSError:
            names = ()
        _names.update(t=now, names=names, key=(directory, key))
    out = []
    for n in _names["names"]:
        try:
            with open(os.path.join(directory, n)) as fh:
                rec = json.load(fh)
            if isinstance(rec, dict) and float(rec.get("t", 0)) >= since:
                out.append(rec)
        except (OSError, ValueError, TypeError):
            continue
    return out


def forget_names():
    """The scheduler's cached listing, dropped (the tests; a new rank is otherwise seen within NAMES_S)."""
    _names.update(t=None, names=(), key=None)


def decide(books, wait_s, frac, rate_of, cap=MAX_CHUNKS):
    """Scheduler: (K or None, the binding worker's detail or None). books: the ranks' records; rate_of(book) -> (bytes / s or None,
    its source). K = the smallest fit_chunks over the workers that have measured a chunk; a worker without a rate fits nothing.
    None when no worker has measured a chunk (the hit is then fetched whole: the preload that measures one)."""
    best = None
    for b in books:
        chunk = b.get("chunk")
        if not chunk or chunk <= 0:
            continue
        rate, src = rate_of(b)
        k = fit_chunks(chunk, rate, wait_s, b.get("backlog") or 0, frac, cap) if rate else 0
        if best is None or k < best["k"]:
            best = {"k": k, "rate": rate, "src": src, "chunk": int(chunk), "backlog": int(b.get("backlog") or 0), "rank": b.get("rank")}
    if best is None:
        return None, None
    return best["k"], best


BANNER = ("decision 2 fetches what fits: at arrival the scheduler computes, once for every worker, the number of chunks K whose "
          "transfer fits %.2f of the request's predicted wait after the preloads queued ahead (each charged at the chunks it kept), "
          "at the rate one worker can expect (%s), on the slowest worker's own numbers; K rides in the lookup id and each worker "
          "fetches the first K remote chunks of the hit in order -- a hit that fits is fetched whole, K = 0 fetches nothing, a queued "
          "preload is cut again (not dropped) at its start when the path turned busy meanwhile")
