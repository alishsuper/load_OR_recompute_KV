"""
analyze_feature_collapse.py -- WHY does capture fall from 76% to 15% as the
working set grows?

Stage 1 refuted the "narrow training distribution" explanation: pooling three
workloads made held-out capture WORSE (29.4% -> 25.8% mean), and the damage
scaled with working-set size. That is the signature of a representation that
cannot express the decision, not of a data shortage. This measures the
representation directly.

A feature can only inform a choice if it VARIES ACROSS THE CANDIDATES OF ONE
DECISION. A feature that is constant within the window carries exactly zero
information about which candidate to evict, however well-designed it looks in
isolation. So the diagnostic is per-decision, not global:

  const%      decisions where the feature is identical for all 256 candidates
  sat%        values pinned at the 1.0 ceiling (the clipping suspects: `age`
              normalises by a FIXED log1p(100,000) while loaded1200 runs
              506,554 touches, so every tail candidate may saturate)
  spread      mean within-decision std -- resolution actually available
  |rho|       mean |Spearman| against true next-use, within a decision. This
              is the honest ceiling on what the feature could contribute.

The window is the other suspect and needs no model to see: it is a fixed 256
candidates while the tier ranges 2,356 -> 55,396 blocks across our cells. At
short100 @9% the window is 10.9% of the tier; at loaded1200 @18% it is 0.46%
-- a sliver of the very coldest tail, where every candidate is ancient and
untouched and there may be nothing left to discriminate on.

Usage: PYTHONPATH=. .venv/bin/python3 analyze_feature_collapse.py
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from rl_env import FEATURE_NAMES, CacheEnv, agent_lru
from stage1_train import CAP_FRACTIONS, WORKLOADS, env_kw_for


def rank(a: np.ndarray) -> np.ndarray:
    """Ranks with ties broken by position; enough for a Spearman estimate."""
    order = np.argsort(a, kind="stable")
    r = np.empty_like(order, dtype=np.float64)
    r[order] = np.arange(len(a), dtype=np.float64)
    return r


def probe(traces, kw, max_decisions: int, stride: int):
    env = CacheEnv(traces, **kw)
    obs = env.reset()
    F, NU = [], []
    seen = 0
    while obs is not None and seen < max_decisions:
        if len(obs.candidates) == kw["window"]:
            if seen % stride == 0:
                F.append(np.asarray(obs.features, dtype=np.float64))
                NU.append(np.asarray(obs.next_use, dtype=np.float64))
            seen += 1
        obs = env.step(agent_lru(obs))
    return np.array(F), np.array(NU)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--decisions", type=int, default=30_000)
    ap.add_argument("--stride", type=int, default=15)
    ap.add_argument("--out", default="models/stage1_full/feature_collapse.json")
    args = ap.parse_args()

    from stage1_train import derive
    rows = []
    for name, path, limit in WORKLOADS:
        traces = derive(name, path, limit)
        uniq = len({k for b in traces for k in b})
        for frac in CAP_FRACTIONS:
            kw = env_kw_for(uniq, frac)
            F, NU = probe(traces, kw, args.decisions, args.stride)
            if not len(F):
                continue
            horizon = sum(len(b) for b in traces)
            U = np.minimum(NU, horizon)
            print(f"\n=== {name} @{frac:.0%}  tier={kw['tier_blocks']:,} "
                  f"(window 256 = {256 / kw['tier_blocks']:.2%} of tier)  "
                  f"{len(F):,} decisions sampled ===")
            # How much is there to win here at all?
            live = (U < horizon).mean(axis=1)
            print(f"  candidates ever reused again: {live.mean():.1%}   "
                  f"decisions with any next-use variation: "
                  f"{(U.std(axis=1) > 0).mean():.1%}")
            print(f"  {'feature':<12}{'const%':>8}{'sat%':>8}{'spread':>9}"
                  f"{'|rho|':>8}")
            for j, fname in enumerate(FEATURE_NAMES):
                x = F[:, :, j]
                sd = x.std(axis=1)
                const = (sd < 1e-9).mean()
                sat = (x >= 0.999999).mean()
                rhos = []
                for i in range(len(x)):
                    if sd[i] < 1e-9 or U[i].std() == 0:
                        rhos.append(0.0)
                        continue
                    a, b = rank(x[i]), rank(U[i])
                    rhos.append(abs(np.corrcoef(a, b)[0, 1]))
                rho = float(np.mean(rhos))
                rows.append({"workload": name, "ratio": frac,
                             "tier": kw["tier_blocks"], "feature": fname,
                             "const": float(const), "sat": float(sat),
                             "spread": float(sd.mean()), "rho": rho})
                print(f"  {fname:<12}{const:>7.1%}{sat:>8.1%}"
                      f"{sd.mean():>9.4f}{rho:>8.3f}")
    with open(args.out, "w") as f:
        json.dump(rows, f, indent=2)
    print(f"\n-> {args.out}")


if __name__ == "__main__":
    main()
