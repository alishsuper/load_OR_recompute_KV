#!/usr/bin/env python3
"""T66 stage A (2026-09-08): how much of the write lane's oracle prize is reachable WITHOUT seeing the future?

WHY. The advisor report claims RL for two decisions and only the fetch one has ever been tested -- negative twice on
Llama (T57 stage 1, and T64 with congestion and history in the state). That negative does not carry over, for a reason
that is arithmetic: a Llama tier read costs 524 us/token against 250 to recompute, so the fetch answer degenerates and
T37b's oracle defers in all ten buckets. The WRITE decision cannot degenerate -- something must be stored -- and the
banked simulator says its oracle is far from the shipped rule: writes -92.2% and hits +51.7% for the oracle against
-85.4% and +28.8% for a touch counter. That gap is the context-dependence the fetch side never had.

But an oracle that knows which stores are never read is not a policy. This stage asks the only question that decides
whether an arm is worth spending: of the gap between the touch rule and the oracle, how much can a policy capture using
ONLY what is observable at store time?

THE FEATURES, all strictly past-facing, checked by construction below:
  n         how many times this block has been seen and missed before (what a touch rule already uses)
  gap       references since this block was last seen -- a block that recurs quickly survives to be read; one that
            recurs slowly is evicted first. This is the signal a touch counter throws away.
  occ       current tier occupancy, so a policy can be choosier when the tier is full
  hit_rate  hits over the trailing 200 references, the workload's current temperature
  pos       position in the trace (phase)

PASSES if a feasible policy captures > 25% of the oracle-minus-rule gap in LOADS; FAILS under 10%, and then the write
side is a constant too and novelty 3 is reported as negative on both decisions, measured rather than assumed.

Usage: .venv/bin/python3 tools/sim_write_policy.py [--trace PATH] [--limit N] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import OrderedDict, deque

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))
from sim_write_bound import load_derived, tier_pass, wasted_positions   # noqa: E402
from sim_tier_bound import gpu_stage                                    # noqa: E402


def policy_pass(residue, cap, decide, ghost_cap=200000, window=200, on_event=None):
    """Replay the tier, asking `decide(feats)` at every miss. Every feature is built from the PAST only.

    The loop mirrors heuristic_pass in sim_write_bound.py: same bounded ghost list, same LRU tier, same accounting.
    The only difference is that the admission test is a callable instead of a fixed count.

    on_event, if given, is called as on_event(kind, pos, key, extra) with kind in {"load", "store"} -- "load" for a
    hit and "store" for every admission DECISION, whose extra is {"feats": ..., "admitted": bool}. It exists so
    T74 can measure this model's own P(loaded | gap) using THIS loop rather than a copy of it; it never changes
    what the loop does, which tests/test_t74_lru_model.py checks by running both ways and comparing the counters.
    """
    tier: "OrderedDict[str, bool]" = OrderedDict()
    ghost: "OrderedDict[str, list]" = OrderedDict()
    recent = deque(maxlen=window)
    stores = loads = decisions = admits = 0
    for pos, k in enumerate(residue):
        if k in tier:
            loads += 1
            tier.move_to_end(k)
            recent.append(1)
            if on_event is not None:
                on_event("load", pos, k, None)
            continue
        recent.append(0)
        rec = ghost.get(k)
        n = (rec[0] if rec else 0) + 1
        gap = (pos - rec[1]) if rec else None
        ghost[k] = [n, pos]
        ghost.move_to_end(k)
        if len(ghost) > ghost_cap:
            ghost.popitem(last=False)
        decisions += 1
        feats = {"n": n, "gap": gap, "occ": len(tier) / max(cap, 1),
                 "hit_rate": (sum(recent) / len(recent)) if recent else 0.0, "pos": pos}
        ok = decide(feats)
        if on_event is not None:
            on_event("store", pos, k, {"feats": feats, "admitted": bool(ok)})
        if not ok:
            continue
        admits += 1
        stores += 1
        if cap <= 0:
            continue                       # a zero-capacity tier accepts the write and holds nothing (T55 uses one)
        if len(tier) >= cap:
            tier.popitem(last=False)
        tier[k] = False
    return stores, loads, decisions, admits


def touch(need):
    return lambda f: f["n"] >= need


def touch_and_gap(need, gmax):
    """The one extra signal a touch counter throws away: how long ago this block was last seen."""
    def d(f):
        if f["n"] < need:
            return False
        return f["gap"] is None or f["gap"] <= gmax
    return d


def touch_gap_occ(need, gmax, occ_tight, gmax_tight):
    """Be choosier once the tier is full: a marginal block evicts a good one."""
    def d(f):
        if f["n"] < need:
            return False
        g = gmax_tight if f["occ"] >= occ_tight else gmax
        return f["gap"] is None or f["gap"] <= g
    return d


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc4800L.jsonl")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--gpu-cap", type=int, default=8320)
    ap.add_argument("--tier-cap", type=int, default=51200)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()

    print(__doc__.split("WHY.")[0].strip())
    seq = load_derived(a.trace, a.limit)
    residue, _ = gpu_stage(seq, a.gpu_cap)
    print(f"trace {a.trace}: {len(seq):,} references, {len(residue):,} reach the tier (GPU cap {a.gpu_cap})\n")

    store_all, loads_all = tier_pass(residue, a.tier_cap)[:2]
    skip = wasted_positions(residue, a.tier_cap)
    o_s, o_l = tier_pass(residue, a.tier_cap, skip=skip)[:2]
    r_s, r_l, dec, _ = policy_pass(residue, a.tier_cap, touch(2))
    print(f"{'policy':<34}{'stores':>12}{'loads':>12}{'writes vs all':>15}{'loads vs all':>14}")
    print(f"  {'store everything':<32}{store_all:>12,}{loads_all:>12,}{'--':>15}{'--':>14}")
    print(f"  {'ORACLE (knows the future)':<32}{o_s:>12,}{o_l:>12,}{(o_s/store_all-1):>14.1%}{(o_l/loads_all-1):>13.1%}")
    print(f"  {'touch >= 2 (the shipped rule)':<32}{r_s:>12,}{r_l:>12,}{(r_s/store_all-1):>14.1%}{(r_l/loads_all-1):>13.1%}")

    # HELD-OUT EVALUATION. The thresholds below were chosen by looking at results, which is selection, not evidence.
    # Fit them on the FIRST half of the residue and report on the SECOND, exactly as T57's stage 1 cross-fits its
    # policies. A capture rate that survives the split is a property of the workload; one that does not is a property
    # of my search.
    half = len(residue) // 2
    train, test = residue[:half], residue[half:]

    gap_loads = o_l - r_l
    print(f"\nthe prize: the oracle serves {gap_loads:,} more loads than the rule ({gap_loads/max(r_l,1):+.1%})")
    if gap_loads <= 0:
        print("  the oracle does NOT beat the rule on loads here: there is no gap to capture, and no arm is justified.")
        best = None
    else:
        print("\n=== what a STORE-TIME-FEASIBLE policy captures (no future, past-facing features only) ===")
        cands = [(f"touch>=2 & gap<={g:,}", touch_and_gap(2, g)) for g in (2000, 8000, 32000, 128000)]
        cands += [(f"touch>=2 & gap<={g:,} (tight {gt:,} when occ>=0.9)", touch_gap_occ(2, g, 0.9, gt))
                  for g, gt in ((32000, 8000), (128000, 32000))]
        cands += [("touch>=3", touch(3))]
        rows = []
        for name, fn in cands:
            s, l, _, _ = policy_pass(residue, a.tier_cap, fn)
            cap_pct = (l - r_l) / gap_loads
            rows.append((name, s, l, cap_pct))
            print(f"  {name:<48}{s:>11,}{l:>11,}   captures {cap_pct:>7.1%} of the prize")
        best = max(rows, key=lambda r: r[3])
        print(f"\n  best on the FULL residue: {best[0]} -> {best[3]:.1%} (in-sample; selection, not evidence)")

        print("\n=== HELD OUT: thresholds chosen on the first half, capture reported on the SECOND ===")
        tr_o = tier_pass(train, a.tier_cap, skip=wasted_positions(train, a.tier_cap))[1]
        tr_r = policy_pass(train, a.tier_cap, touch(2))[1]
        picks = []
        for name, fn in cands:
            l = policy_pass(train, a.tier_cap, fn)[1]
            picks.append(((l - tr_r) / max(tr_o - tr_r, 1), name, fn))
        picks.sort(reverse=True, key=lambda x: x[0])
        chosen_cap, chosen_name, chosen_fn = picks[0]
        print(f"  chosen on the first half: {chosen_name}  ({chosen_cap:.1%} there)")
        te_o = tier_pass(test, a.tier_cap, skip=wasted_positions(test, a.tier_cap))[1]
        te_r_s, te_r, _, _ = policy_pass(test, a.tier_cap, touch(2))
        te_s, te_l, _, _ = policy_pass(test, a.tier_cap, chosen_fn)
        held = (te_l - te_r) / max(te_o - te_r, 1)
        print(f"  on the held-out half: rule {te_r:,} loads / {te_r_s:,} stores; policy {te_l:,} loads / {te_s:,} stores; "
              f"oracle {te_o:,} loads")
        print(f"  CAPTURED (held out): {held:.1%}   and it writes {te_s/max(te_r_s,1)-1:+.1%} against the rule")
        best = (chosen_name, te_s, te_l, held)
        print("\n  registered: PASS above 25%, FAIL below 10% -- judged on the HELD-OUT half")
        verdict = ("PASS -- context-dependence the touch counter throws away is reachable at store time; the randomised "
                   "admission arm (stage B) is justified" if best[3] > 0.25 else
                   ("FAIL -- the write side is a constant too; novelty 3 is negative on BOTH decisions, measured"
                    if best[3] < 0.10 else "INCONCLUSIVE (10-25%): reported, and the arm is not spent on it"))
        print(f"  VERDICT: {verdict}")
    if a.json:
        json.dump({"store_all": store_all, "loads_all": loads_all, "oracle_stores": o_s, "oracle_loads": o_l,
                   "rule_stores": r_s, "rule_loads": r_l, "gap_loads": gap_loads,
                   "best": None if not best else {"policy": best[0], "stores": best[1], "loads": best[2],
                                                  "captured": best[3]}},
                  open(a.json, "w"), indent=1)
        print(f"\nwrote {a.json}")


if __name__ == "__main__":
    main()
