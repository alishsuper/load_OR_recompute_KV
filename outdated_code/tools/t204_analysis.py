#!/usr/bin/env python3
"""T204 -- every fix but the probe, Llama-2 under the Mooncake conversation trace: T201's trace cell without RLKV_SCHED_PROBE_*.

    tools/t204_analysis.py lm_t6 lm_u6

REGISTERED 2026-10-28, before any arm ran (docs/notes/t204_no_probe_2026-10-28.md).

  Per session, T194's three arms (scripts/t204_no_probe.sh = T201's trace runner but the named lines): never-load (ln), the rule with
  RLKV_SCHED_CPU_BEYOND_GPU=1 and RLKV_SCHED_READ_AFFINE=1 and no probe (lz), LMCache as shipped (la); Llama-2-7B TP=2, the trace
  re-tokenized for it (mcconv1500l, 1,500 requests at the trace's arrivals). Sessions t6 (forward) and u6 (reverse). T190's bars, as T194
  and T201 read them, per request joined by id:
  (1) "The rule matches the better fixed policy": CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if > +300 in
      both; INCONCLUSIVE otherwise. (T194, the CPU-part fix alone: +127 / +227; T201, every fix on: +375 / +388.)
  (2) "The rule beats the worse fixed policy": CONFIRMS if (the rule - the worse) < -300 ms in both; REFUTES if >= -300 in both.
      (T194: -695 / -612; T201: -238 / -288.)
  Reported beside, never judged: the rule's decisions by class and the median drive rate on its decision lines (T194 ~1,255 MB/s with
  56-60 whole loads; T201 1,449 / 2,437 MB/s with 98 / 103) -- the reading that names the probe as the cause, or clears it.
"""
import argparse
import os
import re
import statistics as st
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t190_analysis as T190  # noqa: E402  (report: T190's two bars on a trace session)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
T194_REF = {"better": (127, 227), "worse": (-695, -612)}
T201_REF = {"better": (375, 388), "worse": (-238, -288)}


def mechanism(arm, root=None):
    """The rule arm's decisions by class and the median drive rate (rS_mbps) on its decision lines; None when the log is absent."""
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    dec = re.findall(r"RLKV-DEC .*", open(p, errors="replace").read())
    cls = Counter((re.search(r"class=(\w+)", l) or [None, "?"])[1] for l in dec)
    rs = [float(x) for x in re.findall(r"rS_mbps=(\d+)", "\n".join(dec))]
    return {"classes": dict(cls), "median_rS": st.median(rs) if rs else None, "n": len(dec)}


def report(prefixes, root=None, out=print):
    out("T204 REGISTERED " + REGISTRATION.splitlines()[0])
    d1, d2 = T190.report(prefixes, "llama", root, out)
    for p in prefixes:
        m = mechanism(f"{p}lz_mc", root)
        if m:
            out(f"  beside, {p}lz_mc: decisions {m['classes']}; median drive rate on the decision lines {m['median_rS']} MB/s")
    out("  T194 (the CPU-part fix alone): the rule - the better " + " / ".join(f"{x:+,}" for x in T194_REF["better"]) + " ms; T201 (every fix on): "
        + " / ".join(f"{x:+,}" for x in T201_REF["better"]) + " ms")
    return d1, d2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
