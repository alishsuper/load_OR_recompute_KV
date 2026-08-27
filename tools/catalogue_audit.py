#!/usr/bin/env python3
"""BACK-CATALOGUE AUDIT — re-run the full pairing gate over every pair a claim rests on.

WHY. On 08-27 the pair carrying claim 1's headline (belady_rec_v4 vs bypass_v4c) turned out to
be 14 h apart across a power outage; all four gate checks of the day had PASSED it, and the
same-day re-derivation moved the number from -4,238 ms to -375 ms. Nothing in the record said
which OTHER banked pairs had the same shape. This runs checks 1-8 (tools/check_pairing.py) over
data/claim_pairs.json and prints one table per claim, worst first.

Series (dose curves, sweeps) get one extra check: every member must sit on the same boot.

Usage:  catalogue_audit.py [--manifest data/claim_pairs.json] [--results results/prefetch_ceiling]
Exit 2 if any pair FAILs.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_pairing import check_pair, load_events, run_window  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RANK = {"FAIL": 0, "WARN": 1, "PASS": 2, "NOTE": 3}


def audit_pair(results_dir, a, b):
    pa, pb = (os.path.join(results_dir, f"{x}.json") for x in (a, b))
    missing = [x for x, p in ((a, pa), (b, pb)) if not os.path.exists(p)]
    if missing:
        return {"verdict": "MISSING", "checks": {}, "why": f"no file for {', '.join(missing)}"}
    res = check_pair(pa, pb)
    bad = [f"{k}: {v['msg']}" for k, v in res["checks"].items() if v["level"] == "FAIL"]
    warn = [f"{k}: {v['msg']}" for k, v in res["checks"].items() if v["level"] == "WARN"]
    res["why"] = "; ".join(bad or warn) or "clean"
    return res


def audit_series(results_dir, arms):
    """Every arm in a curve must share a boot; otherwise the curve's x-axis is confounded."""
    events, _ = load_events()
    windows = {}
    for a in arms:
        w = run_window(os.path.join(results_dir, f"{a}.json"))
        if w is None:
            return "MISSING", f"no file for {a}"
        windows[a] = w
    lo = min(w[0] for w in windows.values()); hi = max(w[1] for w in windows.values())
    inside = [(t, k) for t, k, _, _ in events if lo < t < hi]
    if inside:
        t, k = inside[0]
        before = [a for a, w in windows.items() if w[1] <= t]
        after = [a for a, w in windows.items() if w[0] >= t]
        return "FAIL", (f"{k} at {t:%m-%d %H:%M} splits the curve: "
                        f"{', '.join(before)} | {', '.join(after)}")
    span_h = (hi - lo).total_seconds() / 3600
    return ("WARN" if span_h > 12 else "PASS"), f"one boot, {span_h:.1f} h span"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=os.path.join(REPO, "data", "claim_pairs.json"))
    ap.add_argument("--results", default=os.path.join(REPO, "results", "prefetch_ceiling"))
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)
    man = json.load(open(args.manifest))
    out, any_fail = {}, False
    for claim, body in man["claims"].items():
        rows = []
        for a, b, note in body.get("pairs", []):
            r = audit_pair(args.results, a, b)
            rows.append({"control": a, "treatment": b, "note": note,
                         "verdict": r["verdict"], "why": r["why"]})
            any_fail |= r["verdict"] in ("FAIL", "MISSING")
        for *arms, note in body.get("series", []):
            v, why = audit_series(args.results, arms)
            rows.append({"control": " -> ".join(arms), "treatment": "(series)", "note": note,
                         "verdict": v, "why": why})
            any_fail |= v in ("FAIL", "MISSING")
        rows.sort(key=lambda r: RANK.get(r["verdict"], 0))
        out[claim] = rows
    if args.json:
        print(json.dumps(out, indent=1)); return 2 if any_fail else 0
    for claim, rows in out.items():
        n_fail = sum(r["verdict"] in ("FAIL", "MISSING") for r in rows)
        print(f"\n## {claim}  — {len(rows)} pairs, {n_fail} FAIL\n")
        print("| verdict | control | treatment | note | why |\n|---|---|---|---|---|")
        for r in rows:
            print(f"| {r['verdict']} | {r['control']} | {r['treatment']} | {r['note']} | {r['why']} |")
    return 2 if any_fail else 0


if __name__ == "__main__":
    sys.exit(main())
