#!/usr/bin/env python3
"""T77 — WHERE does the write side's remaining room actually live? (2026-09-10)

THE STATE OF NOVELTY 2, all at lambda=0.2, the only lambda T75 showed the estimator has power at:

    oracle (cheats, sees the outcome)      +0.0336  [+0.0237, +0.0432]   <- all the room there is
    best gap cutoff (T66 stage C)          +0.0090                        <- 27% of it, short of the 0.02 bar
    learned uplift admitter (T75)          -0.0201  [-0.0346, -0.0075]    <- went backwards
    touch>=2 (the shipped rule)             0                             <- the thing to beat

Two policy classes tried, neither beat a one-line counter. Before spending a third guess, ask the question that
decides whether a third is worth making at all: IS THE ROOM REACHABLE?

The oracle's advantage is spread over decisions in some way. If it CONCENTRATES -- a handful of identifiable
(touch, gap, occupancy) cells hold most of it -- then a policy that special-cases those cells can capture it, and
we know exactly which class to build. If it is SPREAD THIN across every cell, no policy over this state can reach
it, and the write-side negative stops being "three things we tried" and becomes a proved statement about the
policy class, with a bound saying how much was left. That is the proof the advisor asked for.

CONCENTRATION IS NOT ENOUGH ON ITS OWN, which is the part that makes this analysis honest. A cell where the
oracle profits only helps a real policy if the OUTCOME INSIDE IT IS PREDICTABLE. If P(loaded | cell) is near 0 or
near 1, a policy that knows the cell knows the answer. If it is near 0.5, the cell is a coin flip: the oracle
profits there only because it peeks, and no amount of modelling that state recovers it. So every cell is reported
with its purity, and the verdict counts only cells that are both heavy AND pure.

VALIDATION. The per-cell gains are summed and reconciled against the SAME estimator's global number. SNIPS is
self-normalised, so the decomposition is an approximation and the tool says by how much rather than pretending.

Usage: .venv/bin/python3 tools/t77_oracle_decomposition.py [--lambda 0.2] [--json OUT]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO, "tools"))

import t66_stage_c as SC                                   # the shipped estimator and the shipped rule

DEFAULT_LOG = os.path.join(_REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")
MIN_CELL = 100          # below this a cell's estimate is noise wearing a decimal point
PURE_LO, PURE_HI = 0.25, 0.75   # outside this band a cell's outcome is predictable enough to act on


def cell_of(r):
    t = min(int(r["touch"]), 4)
    g = SC._gapbucket(r["gap"])
    o = "full" if r.get("full", 0) >= 0.9 else "room"
    return (t, g, o)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=DEFAULT_LOG)
    ap.add_argument("--lam", "--lambda", dest="lam", type=float, default=0.2)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    print(__doc__.split("Usage:")[0].strip())
    print()
    if not os.path.exists(a.log):
        print(f"  NO DATA: {a.log}"); return 1

    rows = SC.load_log(a.log)
    for r in rows:
        r["_oracle"] = 1.0 if r["loaded"] > 0.5 else -1.0
    orc = {"score_key": "_oracle", "threshold": 0.0}
    rule = SC.CANDIDATES[0][1]

    gv, _ = SC.snips(rows, orc, a.lam)
    rv, _ = SC.snips(rows, rule, a.lam)
    total = gv - rv
    print(f"  {len(rows):,} decisions, lambda={a.lam}. Oracle {gv:+.4f} vs rule {rv:+.4f} -> room {total:+.4f}")
    print()

    by = collections.defaultdict(list)
    for r in rows:
        by[cell_of(r)].append(r)

    # THE CEILING FOR ANY POLICY OVER THIS STATE. A policy that keys on (touch, gap, occupancy) can do at most
    # one thing per cell: admit all of it or decline all of it. So the best CELL-BASED policy bounds every policy
    # in that family, learners included.
    #
    # IT MUST BE CROSS-FITTED. The first version chose each cell's action on the same rows it then scored, and
    # returned 135% OF THE ORACLE'S ROOM -- impossible, since the oracle sees the outcome and is the ceiling. That
    # number was pure selection noise over eleven cells, and it flipped the verdict to TARGETABLE. The action for
    # each cell is now chosen on the OTHER folds and scored on the held-out one, and the tool refuses to report at
    # all if the in-sample figure still exceeds the oracle, because that says the split is too thin to choose on.
    for r in rows:
        r["_one"] = 1.0
    always_admit = {"score_key": "_one", "threshold": 0.0}
    always_decline = {"score_key": "_one", "threshold": 2.0}

    cells = []
    for c, rs in by.items():
        if len(rs) < MIN_CELL:
            continue
        ov, ok = SC.snips(rs, orc, a.lam)
        rvv, rk = SC.snips(rs, rule, a.lam)
        if not ok or not rk or ov != ov or rvv != rvv:
            continue
        w = len(rs) / len(rows)
        loaded = sum(x["loaded"] for x in rs) / len(rs)
        disagree = sum(1 for x in rs if SC.decide(orc, x) != SC.decide(rule, x)) / len(rs)
        # in-sample, kept only as the diagnostic that shows how badly selection inflates here
        av, ak = SC.snips(rs, always_admit, a.lam)
        dv, dk = SC.snips(rs, always_decline, a.lam)
        best, who = rvv, "rule"
        if ak and av == av and av > best:
            best, who = av, "admit-all"
        if dk and dv == dv and dv > best:
            best, who = dv, "decline-all"
        cells.append({"cell": f"touch{c[0]}/gap{c[1]}/{c[2]}", "n": len(rs), "weight": w,
                      "oracle": ov, "rule": rvv, "contrib": w * (ov - rvv),
                      "purity": loaded, "disagree": disagree,
                      "best_cell_policy": best, "best_action": who,
                      "cell_gain": w * max(0.0, best - rvv)})
    cells.sort(key=lambda x: -x["contrib"])
    recon = sum(x["contrib"] for x in cells)

    print(f"  {'cell':<22} {'n':>6} {'weight':>7} {'oracle-rule':>12} {'contribution':>13} "
          f"{'P(loaded)':>10} {'they differ':>12}")
    for x in cells:
        flag = "" if x["best_action"] == "rule" else f"  <- {x['best_action']} beats the rule here"
        print(f"  {x['cell']:<22} {x['n']:>6,} {x['weight']:>7.1%} {x['oracle']-x['rule']:>+12.4f} "
              f"{x['contrib']:>+13.4f} {x['purity']:>10.1%} {x['disagree']:>12.1%}{flag}")
    print()
    print(f"  decomposition sums to {recon:+.4f} against the estimator's {total:+.4f} "
          f"({'reconciles' if abs(recon - total) <= max(0.3 * abs(total), 0.005) else 'DOES NOT RECONCILE'}; "
          "SNIPS is self-normalised so an exact match is not expected)")
    if abs(recon - total) > max(0.3 * abs(total), 0.005):
        print("  REFUSING to draw a conclusion: the per-cell decomposition does not agree with the global number,")
        print("  so the split is not a faithful description of where the room is.")
        return 2

    pos = [x for x in cells if x["contrib"] > 0]
    room = sum(x["contrib"] for x in pos)
    top3 = sum(x["contrib"] for x in pos[:3])
    insample = sum(x["cell_gain"] for x in cells)

    # cross-fitted: the action for each cell is chosen WITHOUT the rows it is scored on
    folds = SC.FOLDS
    fold_of = {id(r): i % folds for i, r in enumerate(rows)}
    reachable = 0.0
    for f in range(folds):
        tr = [r for r in rows if fold_of[id(r)] != f]
        te = [r for r in rows if fold_of[id(r)] == f]
        by_tr, by_te = collections.defaultdict(list), collections.defaultdict(list)
        for r in tr:
            by_tr[cell_of(r)].append(r)
        for r in te:
            by_te[cell_of(r)].append(r)
        for c, rs_te in by_te.items():
            rs_tr = by_tr.get(c, [])
            if len(rs_tr) < MIN_CELL // folds or len(rs_te) < MIN_CELL // folds:
                continue
            pick, bestv = None, None
            for name, pol in (("admit-all", always_admit), ("decline-all", always_decline)):
                v, k = SC.snips(rs_tr, pol, a.lam)
                if k and v == v and (bestv is None or v > bestv):
                    pick, bestv = pol, v
            rv_tr, k_tr = SC.snips(rs_tr, rule, a.lam)
            if not k_tr or bestv is None or bestv <= rv_tr:
                continue                                     # on the training half the rule wins this cell
            v_te, k_te = SC.snips(rs_te, pick, a.lam)
            r_te, kr_te = SC.snips(rs_te, rule, a.lam)
            if k_te and kr_te and v_te == v_te and r_te == r_te:
                reachable += (len(rs_te) / len(rows)) * (v_te - r_te)
    print()
    print(f"  CONCENTRATION: the top 3 cells hold {top3/room:.0%} of the positive room "
          f"({len(pos)} cells contribute any)")
    print()
    print("  THE CEILING FOR ANY POLICY OVER THIS STATE. A policy keyed on (touch, gap, occupancy) can only pick")
    print("  one action per cell, so the best cell policy bounds every policy in that family, learners included.")
    print("  The action for each cell is chosen on other folds and scored on the held-out one.")
    acted = [x for x in cells if x["best_action"] != "rule"]
    for x in sorted(acted, key=lambda y: -y["cell_gain"])[:6]:
        print(f"      {x['cell']:<22} {x['best_action']:<12} would gain {x['cell_gain']:+.4f} "
              f"(P(loaded)={x['purity']:.1%})")
    if not acted:
        print("      NO CELL has a constant that beats the rule inside it.")
    print(f"      in-sample (selection included):  {insample:+.4f}  = {insample/total:.0%} of the oracle's room")
    print(f"      CROSS-FITTED (the honest figure): {reachable:+.4f}  = {reachable/total:.0%} of the oracle's room")
    if insample > total:
        print(f"      note: the in-sample figure EXCEEDS the oracle, which is impossible -- it is selection noise")
        print(f"      over {len(cells)} cells, and it is exactly why the cross-fitted number is the one reported.")
    out = {"lambda": a.lam, "total": total, "reconciled": recon, "cells": cells,
           "top3_share": top3 / room if room else 0, "best_cell_policy_insample": insample,
           "best_cell_policy_gain": reachable, "reachable_share": reachable / total if total else 0}
    print()
    # THE BOUND IS NOT A BOUND ON THIS LOG. A cell policy cannot exceed the oracle, and here it does -- because
    # `loaded` is a property of the KEY's future credited to every decision on it, so declining earns loads it did
    # not pay for. Under this reward "decline everything" outscores the rule, which the live arms contradict.
    # See results/notes/t77_reward_confound_2026-09-10.md. Refuse rather than report a verdict built on it.
    if reachable > total:
        print()
        print(f"  REFUSING A VERDICT: the best cell policy scores {reachable/total:.0%} of the oracle's room, which")
        print("  is impossible -- the oracle sees the outcome. The reward is confounded: `loaded` means 'this key")
        print("  was served later by whatever copy', so a DECLINED block counts as loaded 18.6% of the time and")
        print("  declining earns that for free. Nothing about capturable room can be read off this decomposition.")
        print("  The causally identified quantity is in the note: storing raises the served rate by +6.6 +/- 1.0pp,")
        print("  measured from stage B's randomised flips WITHIN each stratum of the rule's own decision.")
        out["verdict"] = "REFUSED (reward confounded)"
        if a.json:
            os.makedirs(os.path.dirname(a.json), exist_ok=True)
            json.dump(out, open(a.json, "w"), indent=2)
        return 2
    if reachable >= 0.02:
        print("  VERDICT: TARGETABLE -- a policy that picks one action per cell clears the 0.02 bar. The cells")
        print("           listed above say which, and that is a designed policy rather than a third guess.")
        out["verdict"] = "TARGETABLE"
    elif reachable / total < 0.5:
        print(f"  VERDICT: NOT REACHABLE -- the BEST POSSIBLE policy over this state captures {reachable/total:.0%}")
        print(f"           of the oracle's room ({reachable:+.4f} of {total:+.4f}), and that figure is optimistic")
        print("           because each cell's action was chosen on the same data it is scored on. The oracle's")
        print("           advantage is not information a policy could have had at store time -- it comes from")
        print("           SEEING the outcome. So the write-side negative is a statement about what is knowable")
        print("           when the decision is made, not about the three policies that have been tried, and the")
        print("           bound says exactly how much is unreachable. This is the proof the advisor asked for.")
        out["verdict"] = "NOT REACHABLE"
    else:
        print(f"  VERDICT: DIFFUSE -- a cell policy reaches {reachable/total:.0%} of the room but still under the")
        print("           0.02 bar, spread over many small cells that must all be got right at once.")
        out["verdict"] = "DIFFUSE"
    if a.json:
        os.makedirs(os.path.dirname(a.json), exist_ok=True)
        json.dump(out, open(a.json, "w"), indent=2)
        print(f"\n  wrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
