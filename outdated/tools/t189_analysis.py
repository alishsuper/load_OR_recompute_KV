#!/usr/bin/env python3
"""T189 -- the tie on Llama-2 at the OVERLOADED load, re-run with a bar that fits the load (the user, 10-21 21:50: "register t189").

    tools/t189_analysis.py lm_n0 lm_o0

REGISTERED 2026-10-21, before any arm ran (docs/notes/t189_overloaded_tie_2026-10-21.md).

  Two sessions, two arms each (scripts/t189_overloaded_tie.sh): never-load (n) and the rule (z), the overloaded load (stoch_a_w32),
  B = 4, 1,000 requests, disk on, our copy. Per request joined by id, ms: d = TTFT(rule) - TTFT(never-load).
  THE BAR, a share of the mean: CONFIRMS if d <= 1 % of never-load's mean TTFT in both sessions; REFUTES if > 1 % in both;
  INCONCLUSIVE otherwise. The null: the mean of d under 2,000 random sign flips of the per-request differences; the bar is sound
  only if it exceeds the null's 95th percentile of |mean| -- printed beside the bar, never used to move it.
  Reported, not judged: the P95s; T183's first pair (+437 / +24 ms against a +300 ms bar, INCONCLUSIVE) beside it.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192).
"""
import argparse
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm with the state and the letter; verdict)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE, LETTER, SHARE, NULL_FLIPS = "s32b4", "l", 0.01, 2000
T183_FIRST_PAIR = (437, 24)


def null95(d, seed=189, flips=NULL_FLIPS):
    """The 95th percentile of |mean| under random sign flips of the per-request differences: the noise a tie bar must exceed."""
    rng = random.Random(seed)
    means = sorted(abs(sum(x if rng.random() < 0.5 else -x for x in d) / len(d)) for _ in range(flips))
    return means[int(0.95 * len(means)) - 1]


def session(prefix, root=None):
    n, z = T7.arm(prefix, "n", STATE, root, LETTER), T7.arm(prefix, "z", STATE, root, LETTER)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in (n, z) if x["bad"]]
    if bad:
        return {"bad": bad}
    ids = sorted(set(n["feed"]) & set(z["feed"]))
    if len(ids) < 30:
        return {"bad": ["fewer than 30 requests joined"]}
    d = [(z["feed"][i] - n["feed"][i]) * 1e3 for i in ids]
    m = st.mean(d); hw = 1.96 * st.stdev(d) / len(d) ** 0.5
    mn, mz = n["summary"]["ttft_mean"] * 1e3, z["summary"]["ttft_mean"] * 1e3
    p95 = (z["summary"]["ttft_p95"] - n["summary"]["ttft_p95"]) * 1e3
    return dict(bad=[], d=m, lo=m - hw, hi=m + hw, n=len(d), mean_n=mn, mean_z=mz, bar=SHARE * mn, null95=null95(d), p95=p95)


def report(prefixes, root=None, out=print):
    out(f"T189 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    ds = []
    for p in prefixes:
        s = session(p, root)
        if s["bad"]:
            out(f"  {p}: INVALID or not banked -- {'; '.join(s['bad'])}"); ds.append(None); continue
        sound = "the bar is above the noise" if s["bar"] > s["null95"] else "the bar is INSIDE the noise: a pass would not be evidence"
        out(f"  {p}: mean TTFT never-load {s['mean_n']:,.0f} | the rule {s['mean_z']:,.0f} ms; the rule - never-load {s['d']:+,.0f} "
            f"[{s['lo']:+,.0f}, {s['hi']:+,.0f}] (n {s['n']}); the bar, 1 % of never-load: {s['bar']:,.0f} ms; the null's 95th percentile "
            f"{s['null95']:,.0f} ms ({sound}); P95 {s['p95']:+,.0f}")
        ds.append((s["d"], s["bar"]))
    v = T7.verdict(ds, lambda x: x[0] <= x[1], lambda x: x[0] > x[1])
    out(f"VERDICT (Llama-2 overloaded: the rule ties never-load within 1 % of its mean, both sessions): {v}")
    out(f"T183's first pair against the +300 ms bar: {T183_FIRST_PAIR[0]:+} / {T183_FIRST_PAIR[1]:+} ms (INCONCLUSIVE), reported beside, never replaced")
    return ds, v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
