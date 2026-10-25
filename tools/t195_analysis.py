#!/usr/bin/env python3
"""T195 -- a disk read priced as a fixed cost plus its bytes, Llama-3 with another job writing to the SSD (T178's design).

    tools/t195_analysis.py lm_c3 lm_d3

REGISTERED 2026-10-25, before any arm ran (docs/notes/t195_read_affine_2026-10-25.md).

  Per session, T178's three arms (scripts/t195_read_affine.sh = T178's runner but the named lines): never-load (tn), LMCache as
  shipped (ta), the rule + its one-chunk probe + RLKV_SCHED_READ_AFFINE=1 (tz); Llama-3-8B TP=2, the busy load, 1,000 requests,
  hiloc4800T3L, the page cache evicted, the co-tenant writer at full speed on completions 250-499 and 750-999, RLKV_FUSED_COPY_FIX=1
  in every arm. Sessions c3 (cells forward) and d3 (reverse). Means of TTFT per phase, ms; "quiet" = completions 0-249 + 500-749,
  "writer on" = 250-499 + 750-999 (T155b's phases).
  (1) "The rule follows the drive back": CONFIRMS if (the rule - always-load) in the quiet half <= +300 ms in both sessions; REFUTES
      if > +300 ms in both; INCONCLUSIVE otherwise. (T178: +1,677 / +1,688.)
  (2) "No cost while the job writes": CONFIRMS if (the rule - never-load) with the writer on <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise. (T178: +83 / +123.)
  (3) T178's own bar, the whole run: d = the rule - the better fixed policy < -300 ms in every valid session (T178: -531 / -543).
  Reported beside, never judged: the quiet phase after the writer alone (completions 500-749) per arm; the fixed cost the worker
  fitted (sched_read_t0_us), its accepted and rejected fits; the rule's decisions by phase. VALID per session: T178's (T155b's
  conditions, the fix's banner) and the treatment's banner in the rule arm.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t155_analysis as T155  # noqa: E402
import t178_analysis as T178  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
T178_REF = {"quiet": (1677, 1688), "writer": (83, 123), "d": (-531, -543)}


def verdict(ds, ok, bad):
    ds = [d for d in ds if d is not None]
    if len(ds) < 2:
        return "PENDING"
    if all(ok(d) for d in ds):
        return "CONFIRMS"
    if all(bad(d) for d in ds):
        return "REFUTES"
    return "INCONCLUSIVE"


def after_writer(arm, root=None):
    """Mean TTFT over completions 500-749, the quiet phase after the first writer phase, ms (None when not banked)."""
    p = os.path.join(root or os.getcwd(), "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return None
    r = json.load(open(p))["results"]
    done = sorted((x for x in r if x.get("ttft") is not None and not x.get("error")), key=lambda x: x["started_at"] + x["e2el"])
    blk = done[500:750]
    return st.mean(x["ttft"] for x in blk) * 1000 if blk else None


def fit_stats(arm, root=None):
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    text = open(p, errors="replace").read()
    def last(k):
        v = re.findall(rf"{k}=(\d+)", text)
        return max(int(x) for x in v) if v else 0
    t0s = [int(x) for x in re.findall(r" t0S_ms=(\d+)", text)]
    return {"banner": text.count("SCHED READ PRICED AS A FIXED COST PLUS BYTES"), "fits": last("sched_read_fits"),
            "rejects": last("sched_read_fit_rejects"), "t0_ms_last": last("sched_read_t0_us") / 1000.0,
            "t0_ms_median_on_decisions": st.median(t0s) if t0s else None}


def session(prefix, root=None, out=print):
    rs = {k: T155.read_arm(f"{prefix}{k}_s8b4", root) for k, _ in T178.ARMS}
    d = T178.session(prefix, root, out)                                 # T178's validity, table and its bar (3)
    if d is None or not all(rs[k]["banked"] for k, _ in T178.ARMS):
        return None, None, None                                          # not banked or INVALID by T178's conditions: no bar reads it
    fs = fit_stats(f"{prefix}tz_s8b4", root)
    if not fs or fs["banner"] < 1:
        out(f"  {prefix}tz_s8b4: the fix's banner is not in the serve log -- INVALID for T195"); return None, None, None
    (zon, zoff, _, _), (non, _, _, _), (_, aoff, _, _) = (T155.phase_means(rs["tz"]), T155.phase_means(rs["tn"]), T155.phase_means(rs["ta"]))
    q = zoff - aoff; w = zon - non
    aw = {k: after_writer(f"{prefix}{k}_s8b4", root) for k, _ in T178.ARMS}
    out(f"  (1) quiet half, the rule - always-load: {q:+,.0f} ms (bar +{BAND:.0f}); (2) writer on, the rule - never-load: {w:+,.0f} ms (bar +{BAND:.0f})")
    out("  the quiet phase after the writer alone (completions 500-749): " + ", ".join(f"{name} {aw[k]:,.0f}" for k, name in T178.ARMS if aw[k] is not None) + " ms")
    out(f"  the fixed cost: {fs['fits']} accepted fit(s), {fs['rejects']} rejected; held t0 {fs['t0_ms_last']:.0f} ms (median on the decision lines "
        f"{fs['t0_ms_median_on_decisions']} ms)")
    return q, w, d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T195 REGISTERED " + REGISTRATION.splitlines()[0])
    res = [session(p, a.root) for p in a.prefixes]
    qs, ws, ds = [r[0] for r in res], [r[1] for r in res], [r[2] for r in res]
    print(f"\nVERDICT (1) the rule follows the drive back (quiet half within +{BAND:.0f} ms of always-load): {verdict(qs, lambda d: d <= BAND, lambda d: d > BAND)}")
    print(f"VERDICT (2) no cost while the job writes (writer half within +{BAND:.0f} ms of never-load): {verdict(ws, lambda d: d <= BAND, lambda d: d > BAND)}")
    print(f"VERDICT (3) T178's bar, the rule beats both fixed policies over the whole run: {verdict(ds, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    print(f"beside it, T178 (no fix): quiet {T178_REF['quiet']}, writer on {T178_REF['writer']}, d {T178_REF['d']} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
