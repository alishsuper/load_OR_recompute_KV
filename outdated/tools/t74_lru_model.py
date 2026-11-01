#!/usr/bin/env python3
"""T74 — WHY the write-side simulator and the live engine disagreed (2026-09-10).

THE REVERSAL. T66 stage A cleared its registered bar on held-out TRACE data: a gap-capped policy captured 30.3% of
the oracle-minus-rule gap. Stage C then ran the same class of policy against the LIVE decision log and found that
NOTHING beats touch>=2 -- every gap cap was significantly worse. The estimator is not the culprit: it passed a
placebo test, 0 of 12 false positives at matched interval width.

THE HYPOTHESIS. In the simulator the tier is an LRU OrderedDict of a fixed number of BLOCKS, so a block whose next
reference comes after a long gap has, by construction, been pushed out by the intervening admissions. Monotone decay
of P(loaded | gap) would then be a property of the MODEL, not of the workload -- and a gap cap, which is optimal
against a monotone curve, would be exactly wrong against the real one.

WHAT THIS MEASURES. The same quantity, P(loaded | gap), two ways on ONE reference stream:

  LIVE   the stream and the outcomes the engine actually recorded (logs/admit_decisions_*.jsonl). A store counts as
         loaded if its key appears in a load row LATER than the decision -- tools/t66_stage_c.load_log's own rule,
         imported rather than restated.
  MODEL  the SAME stream replayed through tools/sim_write_policy.policy_pass -- the shipped loop, not a copy of it,
         via the on_event hook -- with the same admission rule (touch>=2) and the same loaded-if-hit-later rule.

Only the eviction model differs. Anything the two curves do differently is that model.

PRE-REGISTERED (data/task_queue.json T74):
  PASSES if the two curves differ as predicted: MONOTONE-DECREASING in the simulator and NON-MONOTONE live. That
          names the mechanism -- an eviction model, not a policy error -- and turns stage A's reversal into C3's
          best-evidenced instance.
  FAILS   if the simulator's curve is ALSO non-monotone. Then the eviction model is not what separated them, the
          reversal has some other cause, and C3 gets no new instance until that cause is found.

  NON-MONOTONE means an interior bucket sits below BOTH end buckets by more than 2 standard errors each -- a dip
  that sampling noise does not explain. MONOTONE-DECREASING means no such dip AND Spearman rho <= -0.9 across the
  buckets. Both are decided by the same function for both curves, so neither can be graded on a friendlier bar.

  THE MODEL CURVE IS SWEPT OVER TIER CAPACITY. A single capacity would leave "you chose a small tier" as the
  answer; if the shape is a property of the construction it must hold at every capacity, and the sweep is what
  makes the word "by construction" checkable rather than rhetorical.

Usage: .venv/bin/python3 tools/t74_lru_model.py [--log PATH] [--buckets 5] [--caps 12800,51200,204800,0] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO, "tools"))

from sim_write_policy import policy_pass, touch          # noqa: E402  the shipped loop and the shipped rule
from t66_stage_c import load_log                          # noqa: E402  the shipped loaded-if-later rule

DEFAULT_LOG = os.path.join(_REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")
MIN_PER_BUCKET = 20      # below this a bucket is noise, and an EMPTY one is not a zero


# ----------------------------------------------------------------------------- the shared machinery
def curve(rows, nb):
    """P(loaded | gap) over nb equal-count gap buckets, on the rows that HAVE a gap (a first sighting has none).

    Equal-count buckets, not fixed cut points: the live gap distribution is bimodal (p25 = 4 references, p75 = 638,
    max 1.19M), so the fixed 2k/8k/32k/128k buckets t66_stage_c uses for its outcome model leave the middle almost
    empty -- one of them held TWO rows. A shape argument read off two rows is not a shape argument.
    """
    pos = [r for r in rows if r["gap"] is not None and r["gap"] >= 0]
    if len(pos) < nb * 20:
        return None
    gs = sorted(r["gap"] for r in pos)
    cuts = [gs[int(len(gs) * i / nb)] for i in range(1, nb)]
    agg = [[0.0, 0] for _ in range(nb)]
    for r in pos:
        b = sum(1 for c in cuts if r["gap"] >= c)
        agg[b][0] += r["loaded"]
        agg[b][1] += 1
    out = []
    for hit, n in agg:
        p = hit / n if n else 0.0
        out.append(dict(p=p, n=n, se=math.sqrt(max(p * (1 - p), 0.0) / n) if n else 0.0))
    # AN EMPTY BUCKET IS NOT A ZERO. Gap values tie heavily in the model (thousands of decisions share one gap),
    # so equal-count cuts can collapse and leave a bucket with no rows -- which scored p=0.0 with se=0.0 and read
    # to shape() as a bottomless dip below both ends. That is a false NON-MONOTONE, and it points at the FAIL
    # verdict, i.e. the tool would have manufactured its own registered failure. Refuse the curve instead.
    thin = [i for i, b in enumerate(out) if b["n"] < MIN_PER_BUCKET]
    if thin:
        return dict(buckets=out, cuts=cuts, n=len(pos), degenerate=thin)
    return dict(buckets=out, cuts=cuts, n=len(pos))


def _spearman(xs, ys):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for pos_, i in enumerate(order):
            r[i] = pos_ + 1.0
        return r
    rx, ry = rank(xs), rank(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else 0.0


def shape(c):
    """The SAME verdict function for both curves: 'non-monotone' needs a dip below both ends by 2 SE each."""
    if c.get("degenerate"):
        return "UNGRADED (thin buckets)", float("nan"), None
    b = c["buckets"]
    ps = [x["p"] for x in b]
    rho = _spearman(list(range(len(ps))), ps)
    interior = list(range(1, len(ps) - 1))
    dip, best = None, 0.0
    for i in interior:
        lo = min(ps[0] - ps[i] - 2 * (b[0]["se"] + b[i]["se"]),
                 ps[-1] - ps[i] - 2 * (b[-1]["se"] + b[i]["se"]))
        if lo > best:
            best, dip = lo, i
    if dip is not None:
        return "NON-MONOTONE", rho, dip
    if rho <= -0.9:
        return "MONOTONE-DECREASING", rho, None
    return "NEITHER", rho, None


def fmt(c, label):
    b = c["buckets"]
    cells = "  ".join(f"{x['p']*100:5.1f}%+/-{x['se']*100:.1f}(n={x['n']:,})" for x in b)
    return f"  {label:<34} {cells}"


# ----------------------------------------------------------------------------- the two curves
def live_rows(path):
    """The engine's own decisions and outcomes, via the shipped loader."""
    return [dict(gap=r.get("gap", -1), loaded=r["loaded"]) for r in load_log(path)]


def stream(path):
    """The reference stream in FILE order.

    NOT sorted by `refs`: that field is a coarse counter -- 691,200 rows carry only 7,038 distinct values -- so a
    sort would reorder the many references that share one value. The file is already written in non-decreasing
    refs order (asserted here), which is the true order.
    """
    seq, last = [], -1
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            kind = r.get("t") or ("store" if "touch" in r else None)
            if kind not in ("store", "load"):
                continue
            ref = r.get("refs", 0)
            if ref < last:
                raise SystemExit(f"{path} is not in non-decreasing refs order at ref={ref} (previous {last}); "
                                 "the reference stream cannot be reconstructed from it")
            last = ref
            seq.append(r.get("key", ""))
    return seq


def model_rows(seq, cap, need=2):
    """Replay the SAME stream through the shipped LRU loop and score it by the SAME rule."""
    decisions, hits = [], {}

    def ev(kind, pos, key, extra):
        if kind == "load":
            hits.setdefault(key, []).append(pos)
        else:
            decisions.append(dict(pos=pos, key=key, gap=extra["feats"]["gap"]))

    stores, loads, ndec, admits = policy_pass(seq, cap, touch(need), on_event=ev)
    for d in decisions:
        after = [x for x in hits.get(d["key"], []) if x > d["pos"]]
        d["loaded"] = 1.0 if after else 0.0
    return decisions, dict(stores=stores, loads=loads, decisions=ndec, admits=admits)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=DEFAULT_LOG)
    ap.add_argument("--buckets", type=int, default=5)
    ap.add_argument("--caps", default="3200,6400,12800,25600,51200")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    print(__doc__.split("Usage:")[0].strip())
    print()
    if not os.path.exists(a.log):
        print(f"  NO DATA: {a.log} does not exist")
        return 1

    lr = live_rows(a.log)
    live = curve(lr, a.buckets)
    if live is None:
        print(f"  NO DATA: only {len(lr)} decisions in {os.path.basename(a.log)}")
        return 1
    seq = stream(a.log)
    print(f"  stream: {len(seq):,} references, {len(set(seq)):,} distinct keys, from {os.path.basename(a.log)}")
    print(f"  gap buckets: {a.buckets} equal-count. LIVE cuts at {live['cuts']} (the engine's own coarse refs")
    print("               counter); the model's gaps are residue positions. The two gap UNITS differ, which is")
    print("               why both curves are bucketed by their OWN quantiles: what is compared is the shape of")
    print("               P(loaded) across the gap distribution, not gap values against each other.")
    print()
    if live.get("degenerate"):
        print(f"  LIVE: UNGRADED -- buckets {[i + 1 for i in live['degenerate']]} hold fewer than {MIN_PER_BUCKET} "
              f"decisions ({[b['n'] for b in live['buckets']]}). No shape can be read off this log at {a.buckets} "
              "buckets; try fewer.")
        return 1
    lshape, lrho, ldip = shape(live)
    print(fmt(live, "LIVE (the engine)"))
    print(f"  {'':<34} -> {lshape}, Spearman rho = {lrho:+.2f}"
          + (f", dip at bucket {ldip + 1}" if ldip is not None else ""))
    print()

    out = {"log": os.path.basename(a.log), "buckets": a.buckets, "live": {"curve": live, "shape": lshape, "rho": lrho}}
    model_shapes = []
    for cap in [int(x) for x in a.caps.split(",") if x.strip()]:
        rows, counts = model_rows(seq, cap)
        c = curve(rows, a.buckets)
        if c is None:
            print(f"  MODEL cap={cap:,}: too few decisions ({len(rows)}) to bucket")
            continue
        s, rho, dip = shape(c)
        if c.get("degenerate"):
            print(f"  MODEL LRU, tier cap {cap:,} blocks: UNGRADED -- buckets {[i + 1 for i in c['degenerate']]} hold "
                  f"fewer than {MIN_PER_BUCKET} decisions ({[b['n'] for b in c['buckets']]}); gap ties collapsed the "
                  "equal-count cuts, and an empty bucket is not a zero")
            continue
        # BINDING is measured, not assumed: a capacity that never fills evicts nothing, and a curve from a tier
        # that never evicts says nothing about an eviction model. The first run of this tool swept 51,200 and
        # 204,800 and got byte-identical curves for exactly that reason.
        binds = counts["admits"] > cap > 0
        counts["binds"] = binds
        model_shapes.append((s, binds))
        print(fmt(c, f"MODEL LRU, tier cap {cap:,} blocks"))
        print(f"  {'':<34} -> {s}, Spearman rho = {rho:+.2f}"
              + (f", dip at bucket {dip + 1}" if dip is not None else "")
              + f"   [{counts['loads']:,} hits, {counts['admits']:,} admits into {cap:,} slots"
              + f" -- {'EVICTS' if binds else 'never fills, so it never evicts'}]")
        out.setdefault("model", []).append({"cap": cap, "curve": c, "shape": s, "rho": rho, "counts": counts})

    print()
    if not model_shapes:
        print("  VERDICT: NO DATA -- the model produced no bucketable decisions at any capacity.")
        return 1
    binding = [(s, b) for s, b in model_shapes if b]
    all_mono = bool(binding) and all(s == "MONOTONE-DECREASING" for s, _ in binding)
    if not binding:
        print("  VERDICT: NO TEST -- no swept capacity ever filled, so no curve here reflects an eviction model at")
        print("           all. Re-run with capacities small enough to evict.")
        if a.json:
            json.dump(out, open(a.json, "w"), indent=2)
        return 1
    if all_mono and lshape == "NON-MONOTONE":
        print("  VERDICT: PASS -- the curves differ exactly as predicted. The simulator's P(loaded | gap) decays")
        print("           monotonically at EVERY capacity tested, while the live tier's does not: it dips in the")
        print("           middle and comes back up. A gap cap is the optimal policy against the first curve and")
        print("           the wrong one against the second, which is why stage A's held-out winner lost live.")
        print("           C3 gains its sharpest instance: the predicate that inverted can be pointed at.")
        rc = 0
    elif not all_mono:
        print("  VERDICT: FAIL CONDITION MET -- the simulator's curve is NOT monotone at every capacity")
        print(f"           ({', '.join(s for s, _ in binding)}, at the capacities that actually evict).")
        print("           The eviction model is NOT what separated the two: an LRU tier produces monotone decay only")
        print("           where it binds hard, and at a looser capacity it produces a dip of its own. The reversal")
        print("           has some other cause, and C3 gets no new instance until that cause is found.")
        rc = 2
    else:
        print(f"  VERDICT: INCONCLUSIVE -- the model is monotone but the LIVE curve reads {lshape}, not")
        print("           NON-MONOTONE. The predicted contrast is not established on this log.")
        rc = 3
    if a.json:
        json.dump(out, open(a.json, "w"), indent=2)
        print(f"\n  wrote {a.json}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
