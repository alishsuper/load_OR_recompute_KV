#!/usr/bin/env python3
"""Prove an arm's TREATMENT can actually happen, before it writes a byte (2026-09-09).

WHY. T58's measured-MTDS arm ran twice, on two nights, and never once executed its own decision rule: the
service-rate timing it divides by was gated on `_wait_mode`, false in mtds mode, so every decision took the
"no measurement yet -> fetch" escape. Both runs reported themselves as the measured variant. Between them they cost
roughly 14 TB of writes on a drive already at 37% wear, and produced zero measured decisions.

The effect gate catches this -- but at 300 requests, which is ten minutes of engine time and hundreds of GB of tier
writes after the point where it was already knowable. This runs BEFORE the engine, costs no writes at all, and asks
the only question that matters: with THIS arm's environment, does the treatment's own counter move?

WHAT IT PROVES. That the env produces the intended config, and that a decision made under that config reaches the
branch the treatment lives in and writes the counter that identifies it.

WHAT IT DOES NOT PROVE. That the engine will start, that the hooks will install, or that the rate will be sane on a
loaded tier. It is a reachability check, not a substitute for the effect gate -- the two catch different things and
the runners keep both.

Usage:
  tools/run/treatment_preflight.py --env "RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_MODE=measured ..." \
                               --expect mtds_bw_mbps [--expect ...] [--name mtdsm_x3]
Exit: 0 every expected counter moved; 1 one did not (it says which, and what that means).
"""
from __future__ import annotations

import argparse
import subprocess
import json
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "tests"))

# THE TIER IMPORTS ARE LAZY. They were at module scope, so probing the LMCACHE hook -- which needs nothing but
# stdlib -- still paid for importing the whole serving path and the test fixtures. That is ~1 s per invocation and
# the suite calls this tool a dozen times; more to the point, a tool that probes one subsystem should not be
# unable to run because a different one fails to import.
bounded_fs_tier = gate_config_from_env = make_tier = None


def _load_tier_bindings():
    global bounded_fs_tier, gate_config_from_env, make_tier
    if bounded_fs_tier is not None:
        return
    for _d in (os.path.join(_REPO, "outdated_code"), os.path.join(_REPO, "outdated_code", "tests")):   # 11-01: the old tier moved
        if _d not in sys.path:
            sys.path.append(_d)
    import bounded_fs_tier as _bft
    from bounded_fs_tier import gate_config_from_env as _g
    from test_bounded_fs_tier import make_tier as _m       # the shared fixture; kept honest by
    bounded_fs_tier, gate_config_from_env, make_tier = _bft, _g, _m   # test_treatment_preflight.py's drift check


MB = 1024 ** 2


def parse_env(text):
    env = {}
    for tok in (text or "").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            env[k] = v
    return env


def build(env):
    _load_tier_bindings()
    """A tier configured from the REAL gate_config_from_env, the way __init__ configures one."""
    g = gate_config_from_env(env)
    tier, _ = make_tier(1000, block_size=512 * 1024)
    tier._fetch_gate_bytes = g["cap_bytes"]
    tier._fetch_gate_adaptive = g["adaptive"]
    tier._wait_mode = g["mode"] == "wait" and g["cap_bytes"] > 0
    tier._wait_floor = bool(g.get("wait_floor"))
    tier._mtds_mode = g["mode"] == "mtds" and g["cap_bytes"] > 0
    tier._mtds_bw_bps = g["mtds_bw_bps"]
    tier._mtds_bw_mode = g["mtds_bw_mode"] if g["mtds_bw_mode"] in ("nominal", "measured") else "nominal"
    tier._wait_tokens_per_block = g["tokens_per_block"]
    tier._wait_prefill_s_per_token = None
    tier._wait_load_t0 = {}
    tier._wait_svc_bps = None
    tier._req_decision = {}
    tier._ttft_sticky_s = 120.0
    tier._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True)
    tier._cost = None
    tier._bandit = None
    tier._synthetic_finished = []
    tier._wait_backlog_alpha = g.get("wait_backlog_alpha", 1.0)
    tier._wait_flip_frac = g.get("wait_flip_frac", 0.0)
    import random
    tier._wait_flip_rng = random.Random(int(g.get("wait_flip_seed") or 43))
    tier._wait_log_path = g.get("wait_log") or ""
    # T68/T55 (09-10): the treatments added since this was written. A preflight that cannot SEE a treatment
    # reports a false FAIL, which is as costly as a false pass -- it told me T68 was broken an hour before it
    # was due to run. This fixture is the fourth to drift behind __init__ (_times_loads, stage B's counters,
    # the learned admitter, now these), which is why test_treatment_preflight_sees_every_treatment.py now
    # fails when a new treatment key appears in gate_config_from_env and is not handled here.
    tier._wait_policy = None
    _wp = g.get("wait_policy") or ""
    if _wp:
        import json as _json
        with open(_wp) as _fh:
            _pol = _json.load(_fh)
        _pol["invert_buckets"] = {tuple(b) for b in _pol["invert_buckets"]}
        tier._wait_policy = _pol
    # T79 (09-10): the self-calibrating policy. Wired the same evening it was written, because this fixture's
    # first run on the T79 runner reported "wait_policy_decisions never moved" -- a false FAIL for the fifth
    # treatment in a row to drift behind __init__, and the exact thing the every-treatment test exists for.
    tier._wait_policy_live = None
    _lk = int(g.get("wait_policy_live") or 0)
    if _lk:
        from collections import deque as _deque
        tier._wait_policy_live = {"k": _lk, "window": _deque(maxlen=int(g.get("wait_policy_window") or 500)),
                                  "warmup": int(g.get("wait_policy_warmup") or 100)}
    # T80 (09-11): the online policy, built by the SAME factory __init__ uses and refused for the same reasons, so
    # an arm whose env lacks the client's feed is refused HERE, before an engine exists, not discovered at 300.
    tier._wait_policy_online = None
    tier._ttft_feed = g.get("ttft_feed"); tier._ttft_feed_pos = 0; tier._ttft_feed_err = 0; tier._ttft_ema = None
    if int(g.get("wait_policy_online") or 0):
        if tier._wait_policy is not None or tier._wait_policy_live is not None:
            raise RuntimeError("RLKV: the online policy cannot run beside a fitted or a live-k policy")
        if not g.get("ttft_feed"):
            raise RuntimeError("RLKV: RLKV_WAIT_POLICY_ONLINE needs RLKV_TTFT_FEED -- no reward, no learner")
        tier._wait_policy_online = bounded_fs_tier.online_policy_state(
            float(g.get("wait_policy_eps") or 0.2), int(g.get("wait_policy_nmin") or 10),
            int(g.get("wait_policy_window") or 500), int(g.get("wait_policy_warmup") or 100),
            int(g.get("wait_policy_seed") or 80), int(g.get("wait_policy_forget") or 0))
    # T89/T90 (09-11): the forced-deferral dose and the online learner's congestion price. Wired here the same day
    # they were written, because this fixture has drifted behind __init__ six times and each time reported a false FAIL.
    tier._wait_force_defer_frac = float(g.get("wait_force_defer_frac") or 0.0)
    tier._wait_force_defer_rng = random.Random(int(g.get("wait_force_defer_seed") or 89))
    if tier._wait_policy_online is not None:
        tier._wait_policy_online["price_s"] = float(g.get("wait_policy_price_ms") or 0.0) / 1000.0
        _el = float(g.get("wait_policy_eps_locked") if g.get("wait_policy_eps_locked") is not None else -1)
        tier._wait_policy_online["eps_locked"] = _el if _el >= 0 else None
        _bud = float(g.get("wait_policy_excess_budget") if g.get("wait_policy_excess_budget") is not None else -1)
        tier._wait_policy_online["budget"] = _bud if _bud >= 0 else None
        tier._wait_policy_online["eta"] = float(g.get("wait_policy_excess_eta") or 0.5)
        tier._wait_policy_online["bar_s"] = 0.0; tier._wait_policy_online["n_dec"] = 0
        tier._wait_policy_online["n_defer_learner"] = 0; tier._wait_policy_online["n_defer_rule"] = 0
    tier._admit_price = str(g.get("admit_price") or "").strip() not in ("", "0", "false", "False")
    tier._reuse_num, tier._reuse_den = {}, {}
    tier._admit_price_min_n = int(os.environ.get("RLKV_STORE_ADMIT_PRICE_MIN_N", "200"))
    return tier, g


def exercise(tier, decisions=6):
    """Give the rule everything a healthy run would give it in its first seconds, then let it decide.

    A treatment that still cannot move its counter here will not move it on the engine either -- that is the whole
    point. The load timing is driven through the REAL submit_load/_wait_note_service path so a gate on the wrong mode
    shows up as a missing service rate rather than as a passing test.
    """
    bounded_fs_tier.REQ_INFO.clear()
    bounded_fs_tier.PREFILL_DONE.clear()

    class _Job:
        def __init__(self, jid, keys):
            self.job_id, self.keys, self.block_hashes = jid, keys, keys
            self.block_ids = list(range(len(keys)))

    tier._pool = type("P", (), {"enqueue_load": lambda *a, **k: None,
                                "enqueue_store": lambda *a, **k: None})()
    # a load is submitted and completes: this is where a mode gated on the wrong flag silently records nothing
    tier.submit_load(_Job("preflight-1", ["k0", "k1", "k2", "k3"]))
    if tier._wait_load_t0:
        # 09-11: the rate was 104 MB/s, which prices EVERY decision as a defer -- bytes/token over that rate (315 us)
        # exceeds the prefill cost (300 us), and tokens cancel, so no token count could ever produce a fetch. That made
        # the fixture blind to any treatment that only acts on the rule's FETCH decisions (T89's dose was the first).
        # A fast tier plus a queue injected halfway gives BOTH answers, which is what T53's LMCache probe already
        # demands of the hook: running is not deciding.
        tier._wait_note_service(4 * 512 * 1024, 0.002)

    bounded_fs_tier.record_prefill("warm", 0.6, 2000)
    for i in range(decisions):
        rid = f"preflight-r{i}"
        bounded_fs_tier.record_request(rid, 4096)
        # first half: an empty queue on a fast tier -> the rule FETCHES. second half: a queue far past any plausible
        # recompute -> the rule DEFERS. Both branches run in every probe.
        tier._inflight_load_bytes = 0 if i < decisions // 2 else 8 * 1024 ** 3
        try:
            tier._gate_defers(f"key{i}", rid)
        except Exception as e:                                   # a treatment that raises is also a treatment that
            return {"__error__": f"{type(e).__name__}: {e}"}     # never runs; report it rather than crash
    return dict(tier.stats)



# ---------------------------------------------------------------------------- the LMCACHE HOOK path (T53, 09-10)
# WHY A SUBPROCESS. lmcache_hook/rlkv_lmcache_gate.py reads its whole configuration into MODULE-LEVEL constants at
# import time (MODE, CAP_BYTES, CHUNK_TOKENS, PREFILL_US_PER_TOKEN). There is no way to re-read them in-process, so
# the only honest way to ask "what would this arm's env actually do" is to import the module in a child that has
# that env. The child imports the hook alone -- it needs no LMCache and no engine -- and drives the real decision
# function with a stand-in backend.
#
# REACHABILITY IS DECIDED THE WAY THE SERVING PATH DECIDES IT. rlkv_lmcache_gate calls _wait_declines only under
# `if n and MODE == "wait"` (lines 383 and 432), and install() returns early unless CAP_BYTES > 0. The probe asks
# exactly that pair of questions, so a control arm -- which sets no RLKV_LMCACHE_* variable at all -- comes back
# with every counter at zero, which is what the runner inverts to prove the control does NOT carry the treatment.
_LM_PROBE = r"""
import json, os, sys
sys.path.insert(0, os.environ["RLKV_PREFLIGHT_HOOK_DIR"])
try:
    import rlkv_lmcache_gate as G
except Exception as e:
    print(json.dumps({"__error__": "%s: %s" % (type(e).__name__, e)})); raise SystemExit(0)

hdr = {"mode": G.MODE, "cap_bytes": G.CAP_BYTES,
       "chunk_tokens": G.CHUNK_TOKENS, "prefill_us_per_token": G.PREFILL_US_PER_TOKEN,
       "mtds_bw_mode": getattr(G, "MTDS_BW_MODE", None)}
# the serving path's own conditions: the cap sites serve ("wait", "mtds", "measure"), the decide sites ("wait", "mtds"), the
# finished-load sampler ("wait", "measure"). T82 added mtds; T117 (09-24, found by the live smoke's preflight) added measure --
# a MEASURE arm samples finished loads and never decides, so it is driven through the sampler only.
reachable = G.CAP_BYTES > 0 and G.MODE in ("wait", "mtds", "measure")
if reachable:
    class _Meta:
        def __init__(self, n): self.size = n
    class _Backend:
        def __init__(self): self.dict = {}
    b = _Backend()
    b.dict["small"] = _Meta(1024 * 1024)               # 1 MB
    big = ["k%d" % i for i in range(8)]
    for k in big:
        b.dict[k] = _Meta(64 * 1024 * 1024)            # 8 x 64 MB
    try:
        if G.MODE == "mtds":
            # T82: Eq. 9 has no queue term, so it is driven by SIZE. A 1 MB read at any plausible bandwidth is worth
            # its 256 tokens (FETCH); a 200 GB read is not (DECLINE) -- in both bandwidth modes, so the probe proves
            # the branch decides both ways whichever variant the arm carries. The measured mode needs a rate first.
            b.dict["huge"] = _Meta(200 * 1024 ** 3)
            G._note_service(64 * 1024 * 1024, 0.001)   # 64 GB/s: measured mode sees a fast read; nominal ignores it
            G._mtds_declines(b, ["small"])
            G._mtds_declines(b, ["huge"])
        elif G.MODE == "measure":
            # T117: every measurement wrap of the wait rule, no decision. Drive the sampler the way a finished load does
            # and touch nothing that decides: wait_fin_samples must move, wait_decisions must not.
            G._note_service(64 * 1024 * 1024, 0.064)
            if getattr(G, "WAIT_FINISHED", False):
                G._inflight_bytes = 0
                G._fin_begin(); G._note_service(64 * 1024 * 1024, 0.064); G._fin_end(5.0)
                hdr["fin_sampled_only"] = True
        else:
            # a MEASURED service rate, recorded the way the hook records one (bytes / wall per wrapped read).
            # Without it every decision takes the cold-fetch escape and the rule is never actually exercised --
            # which is the T55 failure in a different file, so the probe must not reproduce it.
            G._note_service(64 * 1024 * 1024, 0.064)       # ~1 GB/s
            G._inflight_bytes = 0
            G._wait_declines(b, ["small"])                 # tiny read, empty queue -> must FETCH
            G._inflight_bytes = 8 * 1024 ** 3              # a queue far past any plausible recompute -> must DECLINE
            G._wait_declines(b, big)
            # T109: a PROBE arm must prove the probe fires and is bounded. The rate above is fresh, so age it past the
            # window the way thirty blind minutes would; the next losing hit must be FETCHED (wait_probe = 1) and the one
            # after it, in the same wall-clock slot, declined again. Needs no sleep: the clock is the hook's own variable.
            if getattr(G, "WAIT_PROBE_S", 0) > 0:
                import time as _t
                _slot_start = (_t.time() // G.WAIT_PROBE_S) * G.WAIT_PROBE_S
                if _t.time() - _slot_start > G.WAIT_PROBE_S - 2.0:
                    _t.sleep(2.5)                          # never straddle a slot boundary between the two calls below
                G._svc_last_sample = _t.monotonic() - 10 * G.WAIT_PROBE_S
                hdr["probe_fetched"] = (G._wait_declines(b, big) is False)
                hdr["probe_then_declined"] = (G._wait_declines(b, big) is True)
            # T110: a FINISHED-WAIT arm must prove that a slow WHOLE load makes an otherwise-winning hit lose. One timed load of
            # 64 MB that took 5 s is a wait of ~4.9 s; the 1 MB hit on an empty queue (77 ms to recompute) must now be DECLINED.
            # The read inside the load refreshes the rate, so a probe arm does not probe this hit.
            if getattr(G, "WAIT_FINISHED", False):
                G._inflight_bytes = 0
                G._fin_begin(); G._note_service(64 * 1024 * 1024, 0.064); G._fin_end(5.0)
                hdr["fin_declined_small"] = (G._wait_declines(b, ["small"]) is True)
    except Exception as e:
        print(json.dumps({"__error__": "%s: %s" % (type(e).__name__, e), "header": hdr})); raise SystemExit(0)

# T76: the STORE ADMISSION path is a separate mechanism with its own env, so it gets its own probe. _admits counts
# offers per key and admits at the ADMIT_MIN_TOUCH-th, so offering ONE key twice must decline once and admit once
# -- proving it decides both ways rather than merely running.
hdr["admit_min_touch"] = G.ADMIT_MIN_TOUCH
hdr["admit_gated"] = bool(getattr(G, "ADMIT_GATED", False))
if G.ADMIT_MIN_TOUCH > 0:
    try:
        for _ in range(G.ADMIT_MIN_TOUCH + 1):
            G._admits("preflight-key")
        # T102: a GATED arm must prove the whole sequence, not one branch of it: while the gate is open the offers
        # above were STORED (passthrough > 0, nothing declined); enough LOSING priced hits close the latch; and only
        # then does the counter decline a first offer. A gate that can never latch is store-all under another name,
        # and one that starts latched is T54's counter -- either way the arm would not be the treatment it is named for.
        if hdr["admit_gated"] and reachable and G.MODE == "wait":
            G._inflight_bytes = 8 * 1024 ** 3
            for _ in range(2 * G.ADMIT_GATE_MIN):
                G._wait_declines(b, big)               # every one loses: the queue is far past any recompute
            G._inflight_bytes = 0
            for _ in range(G.ADMIT_MIN_TOUCH):
                G._admits("preflight-key-after-latch") # first offer(s) declined, the MIN_TOUCH-th stored
    except Exception as e:
        print(json.dumps({"__error__": "%s: %s" % (type(e).__name__, e), "header": hdr})); raise SystemExit(0)
print(json.dumps({"header": hdr, "stats": dict(G.stats), "reachable": reachable}))
"""


def lmcache_probe(env):
    """Import the hook in a child carrying THIS arm's env, drive one decision each way, return its counters."""
    child = dict(os.environ)
    for k in list(child):
        if k.startswith("RLKV_LMCACHE"):
            del child[k]                                 # our own shell must not leak into the arm's config
    child.update(env)
    child["RLKV_PREFLIGHT_HOOK_DIR"] = os.path.join(_REPO, "lmcache_hook")
    # T102b: a gated probe latches, and a latch is PUBLISHED for peer ranks. The probe's must never reach a real engine's
    # directory, nor the next probe of this same process (same parent pid = same marker name).
    import shutil
    import tempfile
    latch_dir = tempfile.mkdtemp(prefix="rlkv_preflight_latch_")
    child["RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR"] = latch_dir
    child.pop("RLKV_LMCACHE_ADMIT_GATE_LATCH_FILE", None)
    try:
        r = subprocess.run([sys.executable, "-c", _LM_PROBE], capture_output=True, text=True, timeout=120, env=child)
    finally:
        shutil.rmtree(latch_dir, ignore_errors=True)
    try:
        out = json.loads(r.stdout.strip().split("\n")[-1])
    except Exception:
        return ({"mode": "?", "cap_bytes": "?"},
                {"__error__": f"the probe produced no result (rc={r.returncode}): {(r.stderr or r.stdout)[-300:]}"})
    return out.get("header", {"mode": "?", "cap_bytes": "?"}), out.get("stats", {"__error__": out.get("__error__")}
                                                                       if "__error__" in out else {})

def check(env_text, expected, name="", lmcache=False):
    env = parse_env(env_text)
    label = f"{name}: " if name else ""
    if lmcache:
        g, stats = lmcache_probe(env)
        lines = [f"TREATMENT PREFLIGHT {label}[LMCache hook] mode={g.get('mode')} "
                 f"cap_bytes={g.get('cap_bytes')} chunk_tokens={g.get('chunk_tokens')} "
                 f"prefill={g.get('prefill_us_per_token')} us/token "
                 f"admit_min_touch={g.get('admit_min_touch')} mtds_bw_mode={g.get('mtds_bw_mode')}"]
    else:
        tier, g = build(env)
        stats = exercise(tier)
        lines = [f"TREATMENT PREFLIGHT {label}mode={g['mode']} "
                 f"cap_bytes={g['cap_bytes']} mtds_bw_mode={g.get('mtds_bw_mode')}"]
    if "__error__" in stats:
        lines.append(f"  FAIL  the rule raised while deciding: {stats['__error__']}")
        return 1, "\n".join(lines)
    bad = []
    for counter in expected:
        if stats.get(counter):
            lines.append(f"  ok    {counter}={stats[counter]} -- the treatment's own branch ran")
        else:
            bad.append(counter)
            lines.append(f"  FAIL  {counter} never moved. This counter is written only inside the branch this arm "
                         f"exists to exercise, so the arm would run as something else and report itself as this.")
    if bad:
        lines.append("  Do NOT start the engine: on 09-08 and 09-09 exactly this produced two full sessions of "
                     "cold-start fetches labelled as the measured variant.")
    return (1 if bad else 0), "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True)
    ap.add_argument("--expect", action="append", default=[])
    ap.add_argument("--name", default="")
    ap.add_argument("--lmcache", action="store_true",
                    help="probe lmcache_hook/rlkv_lmcache_gate.py instead of our own tier (T53/T46-class arms)")
    a = ap.parse_args()
    code, text = check(a.env, a.expect, a.name, lmcache=a.lmcache)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
