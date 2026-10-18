"""T170 -- THE MEASURED DEFER: when to admit a request whose preload has not finished (2026-10-17; the user: "1. yes" -- build it
and smoke-test it before the 10-26 meeting). Registration: docs/notes/t170_measured_defer_2026-10-17.md.

T150 preloads a waiting request's SSD hit into the CPU tier during its wait (Prof. Du, 10-09: "waiting queue -> do preload"). T172
read the result off-GPU on Llama-2: a preload that finishes before admission hides 91 % of the load; a request admitted while its
preload is unfinished pays 1.4x a load with no preload, because its own load and the preload read the same hit at once. This module
adds a third choice at admission beside load and recompute: DEFER the request -- vLLM tries the next waiting request in its slot --
while its preload finishes. Deferring is OUR extension, not Prof. Du's suggestion.

WHERE (verified at source on vLLM 0.27.1 / LMCache 0.5.4; tests/test_rlkv_defer.py pins the contracts):
  * SCHEDULER: the outermost wrap of LMCacheConnectorV1Impl.get_num_new_matched_tokens. vLLM's scheduler asks it when it reaches a
    waiting request with a free slot; None means "query again later": the request goes to step_skipped_waiting and the loop tries
    the next waiting request (scheduler.py, "the KVConnector couldn't determine the number of matched tokens"). LMCache's adapter
    returns None the same way while an async lookup is pending, and vLLM's LMCacheConnectorV1 passes it on as (None, False). A
    deferred attempt returns BEFORE the rule's lookup, so neither LMCache's nor the rule's state sees it.
  * WORKER: each rank publishes, in the rule's side-channel record (rlkv_sched_rule._publish_extra), its unfinished preloads in the
    single promote thread's FIFO order: {request id: [eta_s, bytes left, bytes]}. eta_s is the bytes still to read for it and for
    every preload ahead of it, over the preloads' own realized read rate (rlkv_prefetch's EMA, T154); None before
    RLKV_PREFETCH_REAL_MIN preloads have completed. The record is rewritten when a preload is queued and when one ends.

THE DECISION, at each admission attempt of a prefetched request whose preload is unfinished on some rank:
  * measured: eta = the slowest rank's; t_cpu = the whole hit over the host-to-GPU link once resident; t_now = what the rule can do
    now, min(recompute the hit at the measured prefill price, load what is not yet promoted at W_S + bytes / R_S). Defer if
    eta + t_cpu < t_now, and never longer in all than t_now at the first deferral (the cap). No estimate = no defer.
  * timeout (SGLang HiCache's default policy, reproduced): defer while less than min(MAX, BASE + PER_KI x hit tokens / 1024) seconds
    have passed since the request's arrival (defaults 30, 2.0, 0.1 -- sglang's hicache_storage.py).
A deferral that ends (ready, bar, cap, timeout) is final for that request. Its decision line carries
" defer_ms=<total> defers=<attempts deferred> defer_end=<why>"; RLKV-DEFER-STATS counts the rest.

THIS MODULE DELAYS REQUESTS AND LETS OTHERS TAKE THEIR SLOT: that is the treatment. Default off: RLKV_PREFETCH_DEFER unset installs
nothing; the install refuses (INERT) without the rule and T150's preload -- a defer with no preload to wait for is not the treatment.
"""
from __future__ import annotations

import atexit
import json
import os
import threading
import time

MODE = os.environ.get("RLKV_PREFETCH_DEFER", "")                                # "measured" | "timeout"; unset = off
ON = MODE in ("measured", "timeout")
BASE_S = float(os.environ.get("RLKV_DEFER_TIMEOUT_BASE_S", "2.0"))           # SGLang's defaults (hicache_storage.py)
PER_KI_S = float(os.environ.get("RLKV_DEFER_TIMEOUT_PER_KI_S", "0.1"))
MAX_S = float(os.environ.get("RLKV_DEFER_TIMEOUT_MAX_S", "30.0"))
READ_CACHE_S = float(os.environ.get("RLKV_DEFER_READ_CACHE_MS", "5")) / 1000.0  # one read of the ranks' records serves this long
STATS_PERIOD_S = float(os.environ.get("RLKV_SCHED_STATS_PERIOD_S", "30"))
KEEP = 4096

_lock = threading.Lock()
# df_end_<why>: how each looked-at request left the defer -- none (its preload had finished or never queued: not deferred), ready
# (deferred, then its preload finished), bar (the rule's path now became the cheaper), cap, timeout, no_estimate (no realized rate
# yet), no_record (no fresh worker record). Every request ends once: the first attempt that passes through is final.
ENDS = ("none", "ready", "bar", "cap", "timeout", "no_estimate", "no_record")
stats = dict({"df_on": int(ON), "df_checked": 0, "df_deferred_reqs": 0, "df_defer_steps": 0},
             **{"df_end_" + w: 0 for w in ENDS},
             **{"df_defer_ms_sum": 0, "df_defer_ms_max": 0, "df_errors": 0, "df_published": 0})
_arr = {}          # scheduler: request id -> {"t": monotonic arrival, "hits": tokens, "first": t, "n": 0, "cap": s, "end": why}
_bytes = {}        # worker: request id -> the preload's bytes, recorded BEFORE it is queued (the promote thread may start at once)
_cache = {"t": -1.0, "recs": []}
_installed = False
_reporter_started = False


def _emit(msg):
    try:
        print(msg, flush=True)
    except (ValueError, OSError):  # T170 (10-18): stdout already closed -- a helper process at start-up, or interpreter exit
        pass


# ---------------------------------------------------------------------------------------------------------- the worker
def pf_eta(pending, rate_bps, nbytes=None, now=None):
    """{rid: [eta_s or None, bytes left, bytes]} for the unfinished preloads in `pending` (rlkv_prefetch._pending, insertion =
    FIFO order; `nbytes` each one's bytes). A loading entry has read its read_bytes (batched reads) or, without them,
    elapsed x rate; a queued one nothing. eta_s accumulates the bytes left of every unfinished preload up to and including this
    one, over rate_bps."""
    now = time.monotonic() if now is None else now
    nbytes = _bytes if nbytes is None else nbytes
    out, ahead = {}, 0.0
    for rid, ent in list(pending.items()):
        state = ent.get("state")
        if state not in ("queued", "loading"):
            continue
        total = float(nbytes.get(str(rid), 0) or 0)
        if state == "loading":
            done = ent.get("read_bytes")
            if done is None:
                done = (now - ent["t_load"]) * rate_bps if (rate_bps and ent.get("t_load") is not None) else 0.0
            left = max(0.0, total - float(done))
        else:
            left = total
        ahead += left
        out[str(rid)] = [(ahead / rate_bps) if rate_bps else None, int(left), int(total)]
    return out


def _worker_extra():
    import rlkv_prefetch as P
    with P._lock:
        n, bps = P.stats["pf_real_samples"], P._real["bps"]
        pending = {k: dict(v) for k, v in P._pending.items()}
    rate = bps if (n >= P.REAL_MIN and bps) else None
    with _lock:
        stats["df_published"] += 1
        for rid in [r for r in _bytes if r not in pending]:
            _bytes.pop(rid, None)                                  # admitted or swept: no longer anybody's preload
        nb = dict(_bytes)
    return {"pf_eta": pf_eta(pending, rate, nb), "pf_rate_bps": rate}


def _publish():
    try:
        import rlkv_sched_rule as S
        S.publish(S._rank())
    except Exception:  # noqa: BLE001 -- publishing must never break a preload
        pass


def _wrap_worker(P):
    """Record each preload's bytes when it is queued and when it starts loading; republish when either changes."""
    real_after, real_promote = P.after_prefetch_lookup, P.promote

    def after_prefetch_lookup(engine, lid, hits):
        try:
            rid, _pred = P.parse_lid(lid)
            mapping = (getattr(engine, "lookup_pins", {}) or {}).get(lid) or {}
            keys = list(mapping.get(P.DISK_NAME, []) or [])
            if keys:
                nb = sum(P._sizes(engine, keys))
                with _lock:
                    _bytes[str(rid)] = nb
                    while len(_bytes) > KEEP:
                        _bytes.pop(next(iter(_bytes)))
        except Exception:  # noqa: BLE001
            with _lock:
                stats["df_errors"] += 1
        n = real_after(engine, lid, hits)
        _publish()
        return n

    def promote(engine, lid, rid, keys, *a, **kw):
        with P._lock:
            ent = P._pending.get(rid)
            if ent is not None:
                ent["t_load"] = time.monotonic()
        try:
            return real_promote(engine, lid, rid, keys, *a, **kw)
        finally:
            _publish()

    P.after_prefetch_lookup = after_prefetch_lookup        # both are called by bare name inside rlkv_prefetch: the module global
    P.promote = promote                                    # is what the lookup wrap and the promote loop resolve at call time


# ------------------------------------------------------------------------------------------------------- the scheduler
def note_arrival(rid, hits, now=None):
    """The preload was looked up at arrival with `hits` tokens: this request may be deferred later."""
    if not hits:
        return
    with _lock:
        _arr[str(rid)] = {"t": time.monotonic() if now is None else now, "hits": int(hits), "first": None, "n": 0, "cap": None,
                          "end": None}
        while len(_arr) > KEEP:
            _arr.pop(next(iter(_arr)))


def _records(now=None):
    """The fresh ranks' side-channel records, read at most once per READ_CACHE_S."""
    import rlkv_sched_rule as S
    now_m = time.monotonic()
    if now_m - _cache["t"] < READ_CACHE_S:
        return _cache["recs"]
    now = time.time() if now is None else now
    recs = []
    try:
        names = [n for n in os.listdir(S.DIR) if n.startswith("rlkv_sched.%s.rank" % S.KEY) and n.endswith(".json")]
    except OSError:
        names = []
    for n in names:
        p = os.path.join(S.DIR, n)
        try:
            if now - os.path.getmtime(p) > S.STALE_S:
                continue
            with open(p) as fh:
                recs.append(json.load(fh))
        except (OSError, ValueError):
            continue
    _cache["t"], _cache["recs"] = now_m, recs
    return recs


def pending_view(rid, recs, now=None):
    """(unfinished on any rank, eta_s of the slowest rank or None if any unfinished rank has no estimate, bytes left on the
    slowest rank, the hit's bytes on the largest rank, the drive's R_S, W_S) from the ranks' records."""
    now = time.time() if now is None else now
    unfinished, eta, est_ok, left, total, r_s, w_s = False, 0.0, True, 0, 0, None, 0.0
    for rec in recs:
        r = rec.get("r_s_bps")
        if r:
            r_s = r if r_s is None else min(r_s, r)
        w_s = max(w_s, float(rec.get("wait_s_s") or 0.0))
        ent = (rec.get("pf_eta") or {}).get(str(rid))
        if not ent:
            continue
        unfinished = True
        e, lb, tb = ent
        if e is None:
            est_ok = False
        else:
            eta = max(eta, max(0.0, float(e) - max(0.0, now - float(rec.get("ts") or now))))
        left, total = max(left, int(lb)), max(total, int(tb))
    return unfinished, (eta if est_ok else None), left, total, r_s, w_s


def timeout_budget_s(hits, base=None, per_ki=None, mx=None):
    """SGLang HiCache's linear timeout: min(max, base + per_ki x tokens / 1024)."""
    base = BASE_S if base is None else base
    per_ki = PER_KI_S if per_ki is None else per_ki
    mx = MAX_S if mx is None else mx
    return min(mx, base + per_ki * hits / 1024.0)


def decide_measured(eta, left, total, hits, p_us, r_s, w_s, h2d_bps):
    """(defer?, t_now): defer if the preload's eta plus the CPU hop of the whole hit beats what the rule can do now."""
    t_rec = p_us * hits / 1e6
    t_load = (w_s + left / r_s) if r_s else float("inf")
    t_now = min(t_rec, t_load)
    if eta is None:
        return False, t_now
    t_cpu = total / h2d_bps if h2d_bps else 0.0
    return eta + t_cpu < t_now, t_now


def _end(st, why):
    """Final: the attempt passes through to the rule. (Once the real lookup has run, LMCache holds state for the request.)"""
    st["end"] = why
    with _lock:
        stats["df_end_" + why] += 1


def should_defer(rid, now=None, recs=None, mode=None):
    """True to defer this admission attempt. Never raises (the caller wraps it)."""
    mode = MODE if mode is None else mode
    rid = str(rid)
    with _lock:
        st = _arr.get(rid)
    if st is None or st["end"] is not None:
        return False
    now = time.monotonic() if now is None else now
    recs = _records() if recs is None else recs
    with _lock:
        stats["df_checked"] += 1
    if not recs:
        _end(st, "no_record")
        return False
    unfinished, eta, left, total, r_s, w_s = pending_view(rid, recs)
    if not unfinished:
        _end(st, "ready" if st["n"] else "none")
        return False
    if mode == "timeout":
        if (now - st["t"]) >= timeout_budget_s(st["hits"]):
            _end(st, "timeout")
            return False
    else:
        if eta is None:
            _end(st, "no_estimate")
            return False
        import rlkv_sched_rule as S
        p_us = S._p["ema_us"] or S.P_FALLBACK_US
        go, t_now = decide_measured(eta, left, total, st["hits"], p_us, r_s, w_s, S.H2D_BPS)
        if not go:
            _end(st, "bar")
            return False
        if st["first"] is None:
            st["cap"] = t_now
        if ((now - st["first"]) if st["first"] is not None else 0.0) + eta > st["cap"]:
            _end(st, "cap")
            return False
    with _lock:
        if st["first"] is None:
            st["first"] = now
            stats["df_deferred_reqs"] += 1
        st["n"] += 1
        stats["df_defer_steps"] += 1
    return True


def note_suffix(lookup_id):
    """For the rule's decision line: ' defer_ms=.. defers=.. defer_end=..' for a request this module looked at, '' otherwise."""
    with _lock:
        st = _arr.pop(str(lookup_id), None)
    if st is None:
        return ""
    ms = int((time.monotonic() - st["first"]) * 1000) if st["first"] is not None else 0
    if st["n"]:
        with _lock:
            stats["df_defer_ms_sum"] += ms; stats["df_defer_ms_max"] = max(stats["df_defer_ms_max"], ms)
    return " defer_ms=%d defers=%d defer_end=%s" % (ms, st["n"], st["end"] or "none")


# ------------------------------------------------------------------------------------------------------- the reporter
def stats_line():
    return "RLKV-DEFER-STATS " + " ".join("%s=%s" % (k, v) for k, v in stats.items())


def _start_reporter():
    global _reporter_started
    if _reporter_started or STATS_PERIOD_S <= 0:
        return
    _reporter_started = True

    def loop():
        while True:
            time.sleep(STATS_PERIOD_S)
            with _lock:
                line = stats_line()
            _emit(line)
    threading.Thread(target=loop, name="rlkv-defer-stats", daemon=True).start()
    atexit.register(lambda: _emit(stats_line() + " final=1"))


# -------------------------------------------------------------------------------------------------------- the install
def install_defer() -> bool:
    """Wrap what this process has. Returns True if anything was wrapped. Never raises into the host."""
    if not ON:
        return False
    global _installed
    if _installed:
        return True
    try:
        import rlkv_prefetch as P
        import rlkv_sched_rule as S
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: PREFETCH DEFER INERT -- the rule or the preload cannot be imported (%r)" % (exc,))
        return False
    if not (S.ON and P.ON and P._installed):
        _emit("RLKV: PREFETCH DEFER INERT -- it needs the rule (RLKV_SCHED_RULE=1) and T150's preload installed "
              "(RLKV_PREFETCH_AT_ARRIVAL=1): a defer with no preload to wait for is not the treatment")
        return False
    if P.LEVERS:
        _emit("RLKV: PREFETCH DEFER INERT -- written for T150's single FIFO promote thread; RLKV_PREFETCH_LEVERS is set")
        return False
    wrapped = []
    # ---- worker: the unfinished preloads, published beside the rates
    try:
        _wrap_worker(P)
        S._publish_extra = _worker_extra
        wrapped.append("rlkv_prefetch.after_prefetch_lookup + promote (the preload's bytes, republished)")
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: PREFETCH DEFER could not attach to the preload (%r)" % (exc,))
    # ---- scheduler: the arrival's hit, the defer at admission, the decision line's suffix
    try:
        real_at = P.at_arrival

        def at_arrival(sched, request):
            hits = real_at(sched, request)
            try:
                note_arrival(getattr(request, "request_id", ""), hits)
            except Exception:  # noqa: BLE001
                pass
            return hits
        P.at_arrival = at_arrival
        real_note = S._pf_note

        def pf_note(lookup_id, h_c, h_s):
            out = real_note(lookup_id, h_c, h_s) if real_note is not None else ""
            try:
                out += note_suffix(lookup_id)
            except Exception:  # noqa: BLE001
                pass
            return out
        S._pf_note = pf_note
        from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as Impl
        if not Impl.__dict__.get("_rlkv_defer", False):
            real = Impl.get_num_new_matched_tokens

            def get_num_new_matched_tokens(self, request, num_computed_tokens):
                try:
                    if should_defer(getattr(request, "request_id", "")):
                        return None                # vLLM: "query again later" -- the next waiting request is tried in this slot
                except Exception as exc:  # noqa: BLE001 -- a failed defer must never break an admission
                    with _lock:
                        stats["df_errors"] += 1
                    if stats["df_errors"] <= 3:
                        _emit("RLKV-DEFER failed: %r" % (exc,))
                return real(self, request, num_computed_tokens)
            Impl.get_num_new_matched_tokens = get_num_new_matched_tokens
            Impl._rlkv_defer = True
        wrapped.append("rlkv_prefetch.at_arrival + LMCacheConnectorV1Impl.get_num_new_matched_tokens (outermost) + the decision note")
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: PREFETCH DEFER could not wrap the admission (%r)" % (exc,))
    if wrapped:
        how = ("eta + the CPU hop < min(recompute, load the rest) now, capped at that at the first deferral" if MODE == "measured"
               else "while min(%.0f, %.1f + %.2f x hit tokens / 1024) s since arrival (SGLang's timeout)" % (MAX_S, BASE_S, PER_KI_S))
        _emit("RLKV: PREFETCH DEFER ACTIVE mode=%s -- %s (a prefetched request whose preload is unfinished is deferred %s; the next "
              "waiting request takes its slot)" % (MODE, ", ".join(wrapped), how))
        _start_reporter()
        _installed = True
    else:
        _emit("RLKV: PREFETCH DEFER INERT -- nothing was wrapped")
    return bool(wrapped)
