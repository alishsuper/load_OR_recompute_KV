#!/usr/bin/env python3
"""T177 -- the rule against never-load and LMCache as shipped on Llama-3, at the busy and the overloaded load.

    tools/analysis/analyze_rule_llama3_busy_overloaded.py lm_g9 lm_h9

REGISTERED 2026-10-18, before any arm ran (docs/notes/t177_t179_llama3_2026-10-18.md).

  Per session and load (busy s8b4, overloaded s32b4), three arms (scripts/t177_llama3_rule.sh): never-load (tn), the rule (tz),
  LMCache as shipped (ta); Llama-3-8B TP=2, B = 4, 1,000 requests, disk on, our copy in every arm. Per request joined by id, ms:
  d_n = TTFT(rule) - TTFT(never-load), d_a = TTFT(rule) - TTFT(as shipped). The BETTER fixed policy at a load in a session is the one
  with the lower mean TTFT.
  (1) "The rule matches the better fixed policy" at a load: CONFIRMS if (the rule - the better) <= +300 ms in both sessions;
      REFUTES if > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "The rule beats the worse fixed policy" at a load: CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if
      >= -300 in both; INCONCLUSIVE otherwise.
  Reported: which fixed policy is better at each load -- a FLIP if it differs between busy and overloaded in both sessions -- the
  P95s, and the rule's decisions. VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as shipped
  without the rule).
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_rule_on_fixed_copy as K   # noqa: E402  (paired, BAND; arm's checks reproduced with the state)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LOADS = (("s8b4", "busy"), ("s32b4", "overloaded"))
BAND = K.BAND


def arm(prefix, kind, state, root=None, letter="t"):
    """T167's arm(), with the state as a parameter (and the letter: Llama-3's t; a check on T167's Llama-2 arms uses l)."""
    import json
    name = f"{prefix}{letter}{kind}_{state}"
    p = os.path.join(root or REPO, "results", "prefetch_ceiling", f"{name}.json")
    if not os.path.exists(p):
        return dict(arm=name, summary=None, feed={}, bad=["not banked"])
    with open(p) as fh:
        s = json.load(fh)["summary"]
    feed = {}
    fp = os.path.join(root or REPO, "logs", f"ttft_feed_{name}.jsonl")
    if os.path.exists(fp):
        with open(fp) as fh:
            for line in fh:
                r = json.loads(line)
                feed[r["rid"]] = r["ttft"]
    t = K._text(name, root)
    bad = []
    if s.get("n_ok", 0) < 900:
        bad.append(f"{s.get('n_ok')} answers (need 900)")
    if "RLKV FUSED COPY FIX ACTIVE" not in t:
        bad.append("the fused-copy fix's banner is not in the serve log")
    if kind == "n":
        k = re.findall(r"'min_retrieve_tokens': (\d+)", t)
        if not k or max(int(x) for x in k) != 8192:
            bad.append("never-load did not read min_retrieve_tokens 8192")
    if kind == "a" and "SCHED RULE ACTIVE" in t:
        bad.append("LMCache as shipped ran the rule")
    return dict(arm=name, summary=s, feed=feed, bad=bad)


def load_session(prefix, state, root=None, letter="t"):
    """dict(better, d_better, d_worse, d_n, d_a, means) or None if an arm is not valid."""
    n, z, a = (arm(prefix, k, state, root, letter) for k in ("n", "z", "a"))
    if any(x["bad"] for x in (n, z, a)):
        return {"bad": [f"{x['arm']}: {'; '.join(x['bad'])}" for x in (n, z, a) if x["bad"]]}
    dn, da = K.paired(z, n), K.paired(z, a)
    if dn is None or da is None:
        return {"bad": ["fewer than 30 requests joined"]}
    mn, ma, mz = (x["summary"]["ttft_mean"] * 1e3 for x in (n, a, z))
    better = "never-load" if mn <= ma else "as shipped"
    d_better, d_worse = (dn, da) if better == "never-load" else (da, dn)
    p95 = {k: x["summary"]["ttft_p95"] * 1e3 for k, x in (("n", n), ("a", a), ("z", z))}
    return dict(bad=[], better=better, d_better=d_better, d_worse=d_worse, d_n=dn, d_a=da, means=(mn, mz, ma), p95=p95)


def verdict(ds, ok, no):
    if len(ds) < 2 or any(d is None for d in ds):
        return "PENDING"
    if all(ok(d) for d in ds):
        return "CONFIRMS"
    if all(no(d) for d in ds):
        return "REFUTES"
    return "INCONCLUSIVE"


def report(prefixes, root=None, out=print):
    out(f"T177 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    betters = {}
    for state, name in LOADS:
        d1, d2, bs = [], [], []
        out(f"\n######## {name} ({state})")
        for p in prefixes:
            s = load_session(p, state, root)
            if s["bad"]:
                out(f"  {p}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); d2.append(None); bs.append(None)
                continue
            mn, mz, ma = s["means"]
            out(f"  {p}: mean TTFT never-load {mn:,.0f} | the rule {mz:,.0f} | as shipped {ma:,.0f} ms; P95 {s['p95']['n']:,.0f} | "
                f"{s['p95']['z']:,.0f} | {s['p95']['a']:,.0f}")
            out(f"    the rule - never-load {s['d_n'][0]:+,.0f} [{s['d_n'][1]:+,.0f}, {s['d_n'][2]:+,.0f}]; the rule - as shipped "
                f"{s['d_a'][0]:+,.0f} [{s['d_a'][1]:+,.0f}, {s['d_a'][2]:+,.0f}] (per request, n {s['d_n'][3]}); the better fixed "
                f"policy: {s['better']}")
            d1.append(s["d_better"][0]); d2.append(s["d_worse"][0]); bs.append(s["better"])
        betters[state] = bs
        out(f"VERDICT (1, {name}) the rule matches the better fixed policy: {verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
        out(f"VERDICT (2, {name}) the rule beats the worse fixed policy: {verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    b, o = betters.get("s8b4", []), betters.get("s32b4", [])
    if len(b) == len(o) and b and all(x is not None for x in b + o):
        flip = all(x != y for x, y in zip(b, o))
        out(f"\nThe better fixed policy, busy -> overloaded: {list(zip(b, o))}: {'a FLIP in every session' if flip else 'no flip in every session'}")
    return betters


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
