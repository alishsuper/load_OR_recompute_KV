"""Pairing-validity gate: is a paired comparison between two arms trustworthy?

Born 2026-08-21 from the traversal-divergence discovery: two arms that walk the
same indices at different wall-clock speeds compare different engine states,
and heavy-tailed stalls (the 600s deferral family) drive exactly that. Every
paired analysis should pass this gate BEFORE its delta is quoted.

Checks:
  1. index/prefix alignment   (pairing is by index; keys must match)
  2. error rates per arm      (errors are excluded rows AND stall events)
  3. stall census             (inter-issue gaps >stall_s; total stall time)
  4. traversal divergence     (wall-time gap at matched quantile indices)
  5. COMPARABILITY            (added 2026-08-27) — when the arms ran, under what code,
     and whether more than one variable differs between them.

Check 5 exists because checks 1-4 all PASSED on `belady_rec_v4` vs `bypass_v4c` for four
days, while those arms were 14 h apart inside a post-outage window in which an identical
config later re-measured 3,710 ms faster. Two of the week's five claim reversals came from
comparing arms across time, and nothing here looked. Alignment is not comparability.

Usage: PYTHONPATH=. python tools/check_pairing.py A.json B.json [--max-div-min 30]
Exit: 0 PASS/WARN, 2 FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys


def _rows(path: str):
    return json.load(open(path))["results"]


def _prov(path):
    """Provenance if the arm carries it; otherwise fall back to file mtime, flagged as
    inferred. mtime is NOT reliable: a salvaged partial (trough_low2) had a post-outage
    mtime over pre-outage data, which put it in the wrong era."""
    try:
        s = json.load(open(path))["summary"]
    except Exception:
        return {}, "unreadable"
    p = s.get("provenance") or {}
    if p.get("epoch"):
        return p, "stamped"
    import os
    return {"epoch": os.path.getmtime(path), "config": {}}, "inferred-from-mtime"


def check_comparability(path_a, path_b, flag, max_gap_h=12.0):
    """Same session, same code, one variable — the three things checks 1-4 never looked at."""
    pa, sa = _prov(path_a)
    pb, sb = _prov(path_b)

    if "unreadable" in (sa, sb):
        flag("comparability", "WARN", "could not read summaries for provenance")
        return

    gap_h = abs(pa.get("epoch", 0) - pb.get("epoch", 0)) / 3600.0
    src = "stamped" if sa == sb == "stamped" else f"{sa}/{sb}"
    if gap_h > max_gap_h:
        flag("age_gap", "FAIL",
             f"arms banked {gap_h:.1f} h apart (limit {max_gap_h:.0f} h, {src}) — "
             f"an identical config drifted 3,710 ms over 4 days on 08-27; re-run the control "
             f"in the same session rather than comparing across time")
    else:
        flag("age_gap", "PASS", f"{gap_h:.1f} h apart ({src})")

    ga, gb = pa.get("git_sha"), pb.get("git_sha")
    if ga and gb:
        if ga != gb:
            flag("code_version", "FAIL", f"different commits: {ga} vs {gb}")
        elif pa.get("git_dirty") or pb.get("git_dirty"):
            flag("code_version", "WARN", f"{ga}, but the tree was dirty — not reproducible")
        else:
            flag("code_version", "PASS", ga)
    else:
        flag("code_version", "WARN", "no git SHA recorded (arm predates provenance stamping)")

    ca, cb = pa.get("config") or {}, pb.get("config") or {}
    if ca or cb:
        diff = sorted(k for k in set(ca) | set(cb) if ca.get(k) != cb.get(k))
        if len(diff) > 1:
            flag("one_variable", "FAIL",
                 f"{len(diff)} config differences, not 1: {', '.join(diff)}")
        elif diff:
            flag("one_variable", "PASS", f"exactly one variable differs: {diff[0]}")
        else:
            flag("one_variable", "WARN", "configs identical — is this an A/A pair?")
    else:
        flag("one_variable", "WARN", "no config recorded (arm predates provenance stamping)")


def check_pair(path_a: str, path_b: str, max_div_min: float = 30.0,
               stall_s: float = 60.0, max_err: float = 0.05) -> dict:
    A, B = _rows(path_a), _rows(path_b)
    out: dict = {"checks": {}, "verdict": "PASS"}

    def flag(name, level, msg):
        out["checks"][name] = {"level": level, "msg": msg}
        if level == "FAIL":
            out["verdict"] = "FAIL"
        elif level == "WARN" and out["verdict"] == "PASS":
            out["verdict"] = "WARN"

    ok_a = {r["index"]: r for r in A if r.get("error") is None
            and r.get("ttft") is not None}
    ok_b = {r["index"]: r for r in B if r.get("error") is None
            and r.get("ttft") is not None}
    common = sorted(set(ok_a) & set(ok_b))
    if not common:
        flag("alignment", "FAIL", "no common ok indices")
        return out

    mism = sum(1 for i in common
               if ok_a[i].get("prefix_key") != ok_b[i].get("prefix_key"))
    flag("alignment", "FAIL" if mism else "PASS",
         f"{len(common)} common indices, {mism} prefix mismatches")

    for tag, rows, ok in (("A", A, ok_a), ("B", B, ok_b)):
        er = 1 - len(ok) / max(1, len(rows))
        flag(f"errors_{tag}", "WARN" if er > max_err else "PASS",
             f"{er:.1%} errors")

    for tag, ok in (("A", ok_a), ("B", ok_b)):
        st = sorted(r["started_at"] for r in ok.values()
                    if r.get("started_at") is not None)
        gaps = [st[k + 1] - st[k] for k in range(len(st) - 1)]
        big = [g for g in gaps if g > stall_s]
        lvl = "WARN" if sum(big) > 600 else "PASS"
        flag(f"stalls_{tag}", lvl,
             f"{len(big)} stalls>{stall_s:.0f}s totalling {sum(big)/60:.1f}min")

    divs = []
    n = len(common)
    for q in (0.25, 0.5, 0.75, 1.0):
        i = common[min(n - 1, int(q * n) - 1)]
        ta = ok_a[i].get("started_at"); tb = ok_b[i].get("started_at")
        if ta is not None and tb is not None:
            divs.append(abs(ta - tb) / 60)
    worst = max(divs) if divs else 0.0
    flag("traversal", "FAIL" if worst > max_div_min else
         ("WARN" if worst > max_div_min / 3 else "PASS"),
         f"worst wall divergence at quantile indices: {worst:.1f}min "
         f"(limit {max_div_min:.0f})")
    check_comparability(path_a, path_b, flag)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--max-div-min", type=float, default=30.0)
    ap.add_argument("--stall-s", type=float, default=60.0)
    args = ap.parse_args()
    res = check_pair(args.a, args.b, args.max_div_min, args.stall_s)
    for k, v in res["checks"].items():
        print(f"  {v['level']:>4}  {k}: {v['msg']}")
    print(f"PAIRING {res['verdict']}")
    return 2 if res["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
