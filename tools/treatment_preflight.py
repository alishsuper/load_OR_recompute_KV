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
  tools/treatment_preflight.py --env "RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_MODE=measured ..." \
                               --expect mtds_bw_mbps [--expect ...] [--name mtdsm_x3]
Exit: 0 every expected counter moved; 1 one did not (it says which, and what that means).
"""
from __future__ import annotations

import argparse
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _REPO)
sys.path.insert(0, os.path.join(_REPO, "tests"))

import bounded_fs_tier                                   # noqa: E402
from bounded_fs_tier import gate_config_from_env         # noqa: E402
from test_bounded_fs_tier import make_tier               # noqa: E402  (the shared fixture; kept honest by
                                                         # tests/test_treatment_preflight.py's drift check)
MB = 1024 ** 2


def parse_env(text):
    env = {}
    for tok in (text or "").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            env[k] = v
    return env


def build(env):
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
        tier._wait_note_service(4 * 512 * 1024, 0.02)

    bounded_fs_tier.record_prefill("warm", 0.6, 2000)
    for i in range(decisions):
        rid = f"preflight-r{i}"
        bounded_fs_tier.record_request(rid, 4096)
        try:
            tier._gate_defers(f"key{i}", rid)
        except Exception as e:                                   # a treatment that raises is also a treatment that
            return {"__error__": f"{type(e).__name__}: {e}"}     # never runs; report it rather than crash
    return dict(tier.stats)


def check(env_text, expected, name=""):
    env = parse_env(env_text)
    tier, g = build(env)
    stats = exercise(tier)
    label = f"{name}: " if name else ""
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
    a = ap.parse_args()
    code, text = check(a.env, a.expect, a.name)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
