#!/usr/bin/env python3
"""T178 -- the shared drive on Llama-3: T168 / T155b's design, verdict and bar on Llama-3-8B (two GPUs).

    tools/t178_analysis.py lm_i9 lm_j9

REGISTERED 2026-10-18, before any arm ran (docs/notes/t177_t179_llama3_2026-10-18.md).

  Per session, three arms (scripts/t178_llama3_cotenant.sh): never-load (tn), LMCache as shipped (ta), the rule + its one-chunk
  probe (tz); the busy load, 1,000 requests, the page cache evicted, the co-tenant writer at full speed on completions 250-499 and
  750-999, RLKV_FUSED_COPY_FIX=1 in every arm.
  d = mean TTFT(the rule) - min(mean TTFT(never-load), mean TTFT(always-load)), ms, per session.
  CONFIRMS "the rule beats both fixed policies when the drive's state changes" if d < -300 ms in EVERY valid session (two at least);
  REFUTES if d >= -300 ms in every valid session; INCONCLUSIVE otherwise.
  VALID per session: T155b's conditions (tools/t155_analysis.problems, the letter t read as T155b's q) and the fix's banner.
  Reported beside it: T168's d on Qwen2.5 (o5 -1,364, o6 -1,276 ms), not judged.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t155_analysis as T  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
ARMS = (("tn", "never-load"), ("ta", "always-load (as shipped)"), ("tz", "the rule + probe"))
T168_D = {"lm_o5": -1364, "lm_o6": -1276}


def session(prefix, root=None, out=print):
    rs = {k: T.read_arm(f"{prefix}{k}_s8b4", root) for k, _ in ARMS}
    bad = {k: T.problems("q" + k[1:], rs[k], require_fix=True) for k, _ in ARMS}
    valid = not any(bad.values())
    out(f"\n== {prefix}: {'VALID' if valid else 'INVALID'}")
    for k, name in ARMS:
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_s8b4  {name}: not banked"); continue
        on, off, n_on, n_off = T.phase_means(r)
        out(f"  {prefix}{k}_s8b4  {name:26s} mean {r['mean']:>9,.0f} ms | writer on {on or 0:>9,.0f} (n {n_on}) | quiet {off or 0:>9,.0f} "
            f"(n {n_off}) | device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB"
            + (f" | probes {r['probes']}" if k == "tz" else "") + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
    if not all(rs[k]["banked"] for k, _ in ARMS):
        return None
    z, n, a = rs["tz"], rs["tn"], rs["ta"]
    best = min(n["mean"], a["mean"]); d = z["mean"] - best
    out(f"  d = the rule - the better fixed policy ({'never-load' if n['mean'] <= a['mean'] else 'always-load'}): {d:+,.0f} ms (bar {T.BAR_MS:+,.0f})")
    for other, name in ((n, "never-load"), (a, "always-load")):
        p = T.paired(z, other)
        if p:
            out(f"  the rule - {name}, per request joined by id: {p[0]:+,.0f} [{p[1]:+,.0f}, {p[2]:+,.0f}] over {p[3]}")
    dp = T.decisions_by_phase(z)
    out(f"  the rule's decisions, writer on: {dp['on']} | quiet: {dp['off']}")
    return d if valid else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T178 REGISTERED " + REGISTRATION.splitlines()[0])
    ds = [session(p, a.root) for p in a.prefixes]
    print(f"\nVERDICT (Llama-3), the rule beats both fixed policies when the drive's state changes: {T.verdict(ds)}")
    print(f"beside it, T168 on Qwen2.5 (one GPU): d {T168_D['lm_o5']:+,} and {T168_D['lm_o6']:+,} ms (CONFIRMS)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
