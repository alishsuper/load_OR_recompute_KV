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

Usage: PYTHONPATH=. python tools/check_pairing.py A.json B.json [--max-div-min 30]
Exit: 0 PASS/WARN, 2 FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys


def _rows(path: str):
    return json.load(open(path))["results"]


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
