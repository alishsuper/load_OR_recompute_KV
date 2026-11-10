#!/usr/bin/env python3
"""T203 -- the one-chunk probe every 5 s: T195's design and bars, Llama-3 with another job writing to the SSD.

    tools/t203_analysis.py lm_r6 lm_s6

REGISTERED 2026-10-27, before any arm ran (docs/notes/t203_probe_5s_2026-10-27.md).

  Per session, T195's three arms (scripts/t203_probe_5s.sh = T195's runner but the named lines): never-load (tn), LMCache as shipped
  (ta), the rule + its one-chunk probe EVERY 5 S (RLKV_SCHED_PROBE_S=5; T195: 15) + the read as a fixed cost plus bytes (tz); T178's
  design. Sessions r6 (forward) and s6 (reverse). T195's bars, unchanged:
  (1) "The rule follows the drive back": CONFIRMS if (the rule - always-load) in the quiet half <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise. (T195: +432 / +473; T200 with the fixed cost capped: +554 / +606.)
  (2) "No cost while the job writes": CONFIRMS if (the rule - never-load) with the writer on <= +300 ms in both sessions. (T195: +81 / +112.)
  (3) T178's bar: d = the rule - the better fixed policy over the whole run < -300 ms in every valid session. (T195: -1,148 / -1,120.)
  Reported beside, never judged: the quiet phase after the writer alone, the probes sent, the fit's counts and its held t0.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t195_analysis as T95  # noqa: E402  (session: T178's validity, the three differences, the fit's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = T95.BAND
T195_REF = {"quiet": (432, 473), "writer": (81, 112), "d": (-1148, -1120)}
T200_REF = {"quiet": (554, 606), "writer": (65, 154), "d": (-1126, -1031)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T203 REGISTERED " + REGISTRATION.splitlines()[0])
    res = [T95.session(p, a.root) for p in a.prefixes]
    qs, ws, ds = [r[0] for r in res], [r[1] for r in res], [r[2] for r in res]
    print(f"\nVERDICT (1) the rule follows the drive back (quiet half within +{BAND:.0f} ms of always-load): {T95.verdict(qs, lambda d: d <= BAND, lambda d: d > BAND)}")
    print(f"VERDICT (2) no cost while the job writes (writer half within +{BAND:.0f} ms of never-load): {T95.verdict(ws, lambda d: d <= BAND, lambda d: d > BAND)}")
    print(f"VERDICT (3) T178's bar, the rule beats both fixed policies over the whole run: {T95.verdict(ds, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    print(f"beside it, T195 (the probe every 15 s): quiet {T195_REF['quiet']}, writer on {T195_REF['writer']}, d {T195_REF['d']} ms; "
          f"T200 (the fixed cost capped): quiet {T200_REF['quiet']}, writer on {T200_REF['writer']}, d {T200_REF['d']} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
