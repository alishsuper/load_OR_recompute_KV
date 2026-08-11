"""
stage1_train.py -- does MULTI-REGIME training close the held-out gap?

THE QUESTION. Stage 0 fixed a real defect (the mis-specified hard-label loss,
see `rl_agent.soft_targets`) and moved held-out capture from 26.2% to 36.3% at
4681 blocks and 39.8% to 41.4% at 27000. Both still sit under the ~43% a
significant live TTFT win at n=1200 needs. One explanation remains untested and
costs no GPU time: the agent was only ever trained on ONE workload at ONE tier
ratio (short100 @4681), so what looks like a capacity ceiling may just be a
narrow training distribution.

If pooling regimes clears ~50%, we have a working policy and RL's marginal
value becomes measurable rather than assumed. If it plateaus near 40%, the
supervised approach is genuinely exhausted and the argument for policy gradient
is earned by measurement rather than borrowed from a paper.

DESIGN: LEAVE-ONE-WORKLOAD-OUT. Four workloads x two tier ratios = eight cells.
For each workload, train on the pooled decisions of the OTHER THREE (both
ratios) and evaluate on the held-out one. That is the only design under which
"held out" means anything -- pooling all eight and reporting a validation split
would leak, because splits of the same episode share cache state.

TIER RATIO, NOT ABSOLUTE CAPACITY. Headroom over LRU varies strongly with the
tier/working-set ratio (sim_tier_bound.py), so cells are defined by FRACTION of
each workload's own working set. Comparing workloads at one absolute block
count would confound locality with ratio -- the same trap `analyze_policy_signal
--cap-fraction` exists to avoid.

COST. A 1200-request episode is ~506k touches replayed in pure Python, so a
single episode is minutes. The LRU and Belady episodes of a cell do not depend
on the policy, so they are computed ONCE and cached to disk; only the agent
episode is re-run per arm. Cells are independent, so everything fans out over a
process pool -- `fork` lets workers inherit the derived traces instead of
pickling ~140MB of block keys to each one.

NO GPU. Block structure is re-derived from the workload prompts by tokenising
and prefix-chaining (`sim_bayesian_ties.block_keys`), which has matched the
engine's recorded trace EXACTLY on short100, short200 and loaded1200.

Usage:
    PYTHONPATH=. .venv/bin/python3 stage1_train.py
    PYTHONPATH=. .venv/bin/python3 stage1_train.py --decisions 2000 --epochs 3
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time

import numpy as np

from rl_agent import Scorer, agent_from_scorer, collect, train
from rl_env import (FEATURE_NAMES, CacheEnv, agent_belady, agent_lru,
                    run_episode)

# (name, workload path, request limit). loc100/loc300 are 1200-request runs
# whose corpus size differs -- that is the locality axis; short100 is the
# regime Stage 0 trained on, kept so the comparison is exact.
WORKLOADS = (
    ("short100", "data/workload/short100/requests.jsonl", 100),
    ("loc100", "data/workload/loc100/requests.jsonl", None),
    ("loc300", "data/workload/loc300/requests.jsonl", None),
    ("loaded1200", "data/workload/loaded1200/requests.jsonl", None),
    # Added 2026-08-11 after the live ceiling measurement. This is the regime
    # the project should have been training for all along: median reuse
    # distance 38 requests with 29.8% of reuses inside a 16-request horizon,
    # against loaded1200's 150 and 2.5%. Live, its LRU->Belady ceiling is
    # ~268ms versus loaded1200's 98.2ms, and the capture gate is 39-48%
    # rather than 48-81%. Capture here is the number that decides whether the
    # gap is closable at all.
    ("hiloc1200", "data/workload/hiloc1200/requests.jsonl", None),
)

# Stage 0 evaluated loaded1200 at 4681 and 27000 blocks against a ~308k-block
# working set, i.e. 1.5% and 8.8%. We keep a comparable tight ratio and add a
# looser one; at very loose ratios Belady's headroom shrinks and the cell
# teaches little.
CAP_FRACTIONS = (0.09, 0.18)

CACHE_DIR = "data/traces/derived"

# Populated in the parent before the pool forks; workers inherit it copy-on-
# write rather than receiving ~140MB of block keys through pickle.
_DATA: dict[str, tuple[list[list[str]], int]] = {}


def derive(name: str, path: str, limit: int | None) -> list[list[str]]:
    """Block-hash trace for a workload, cached to disk.

    Tokenising 1200 RAG prompts costs minutes and is deterministic, so it is
    done once. Keys are stored as hex because `CacheEnv` keys on str, matching
    the adapter's `_key_to_str`.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    cached = os.path.join(CACHE_DIR, f"{name}.jsonl")
    if os.path.exists(cached):
        with open(cached) as f:
            return [json.loads(line) for line in f]

    from sim_bayesian_ties import load_traces
    print(f"  deriving {name} (tokenising {path}) ...", flush=True)
    traces = [[k.hex() for k in blocks] for blocks in load_traces(path, limit)]
    with open(cached, "w") as f:
        for blocks in traces:
            f.write(json.dumps(blocks) + "\n")
    return traces


def env_kw_for(uniq: int, frac: float) -> dict:
    tier = max(int(uniq * frac), 1)
    return dict(tier_blocks=tier, dram_blocks=tier // 2, window=256)


def _kw(cell) -> dict:
    name, frac = cell
    return env_kw_for(_DATA[name][1], frac)


def _reference(cell):
    """LRU and Belady miss counts -- the endpoints of the capture ratio.

    Independent of any policy, so this runs once per cell for the whole
    experiment rather than once per arm.
    """
    traces = _DATA[cell[0]][0]
    kw = _kw(cell)
    lru = run_episode(CacheEnv(traces, **kw), agent_lru)
    opt = run_episode(CacheEnv(traces, **kw), agent_belady)
    return cell, lru.misses, opt.misses


def _collect_cell(job):
    """One cell's expert data. `weights` None means roll out Belady itself;
    otherwise roll out the learner and label with Belady (a DAgger round)."""
    cell, max_decisions, weights = job
    rollout = agent_belady if weights is None else \
        agent_from_scorer(Scorer(**{k: np.asarray(v, np.float32)
                                    if k != "b2" else float(v)
                                    for k, v in weights.items()}))
    X, y, U = collect(_DATA[cell[0]][0], rollout,
                      max_decisions=max_decisions, **_kw(cell))
    return cell, X, y, U


def _eval_cell(job):
    cell, weights = job
    scorer = Scorer(**{k: np.asarray(v, np.float32) if k != "b2" else float(v)
                       for k, v in weights.items()})
    got = run_episode(CacheEnv(_DATA[cell[0]][0], **_kw(cell)),
                      agent_from_scorer(scorer))
    return cell, got.misses


def _weights(s: Scorer) -> dict:
    return {"W1": s.W1.tolist(), "b1": s.b1.tolist(),
            "W2": s.W2.tolist(), "b2": float(s.b2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--decisions", type=int, default=12_000,
                    help="cap on decisions collected per cell; the pooled "
                         "tensor is (B, 256, 8) float32, ~8KB per decision")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--dagger", type=int, default=1,
                    help="rounds rolled out by the learner and relabelled by "
                         "Belady. 1 matches Stage 0, so the delta here is "
                         "attributable to pooling and nothing else")
    ap.add_argument("--temperature", type=float, default=0.1)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="models/stage1")
    ap.add_argument("--seed", type=int, default=0,
                    help="TRAINING seed: weight init and minibatch order. The "
                         "environment seed stays fixed, so re-running with "
                         "different values here measures the variance of the "
                         "pipeline itself. Every capture number this project "
                         "has quoted came from a single seed and none of them "
                         "carry an error bar, so comparisons between them are "
                         "uncalibrated until that spread is known -- the same "
                         "reason the TTFT work runs a policy against itself "
                         "before sweeping.")
    ap.add_argument("--arms", default="all",
                    help="comma-separated subset to run: 'baseline', "
                         "'all-cells', or 'loo-<workload>'. Restricting to one "
                         "arm is what makes a repeated-seed run affordable.")
    args = ap.parse_args()
    wanted = ([a.strip() for a in args.arms.split(",")]
              if args.arms != "all" else None)

    def enabled(arm: str) -> bool:
        return wanted is None or arm in wanted

    t0 = time.time()
    os.makedirs(args.out, exist_ok=True)
    print("=== deriving block traces ===", flush=True)
    for name, path, limit in WORKLOADS:
        traces = derive(name, path, limit)
        uniq = len({k for b in traces for k in b})
        touches = sum(len(b) for b in traces)
        _DATA[name] = (traces, uniq)
        print(f"  {name:<12} {len(traces):>5} requests  {touches:>8,} touches  "
              f"{uniq:>7,} unique  (reuse {1 - uniq / touches:>5.1%})",
              flush=True)

    cells = [(n, f) for n, _, _ in WORKLOADS for f in CAP_FRACTIONS]
    pool = mp.get_context("fork").Pool(args.workers)

    # --- reference endpoints, computed once and persisted -------------------
    ref_path = os.path.join(args.out, "reference.json")
    ref = {}
    if os.path.exists(ref_path):
        with open(ref_path) as f:
            ref = {tuple(json.loads(k)): v for k, v in json.load(f).items()}
    todo = [c for c in cells if c not in ref]
    if todo:
        print(f"\n=== LRU/Belady reference for {len(todo)} cells "
              f"({args.workers} workers) ===", flush=True)
        for cell, lru_m, opt_m in pool.imap_unordered(_reference, todo):
            ref[cell] = {"lru": lru_m, "belady": opt_m}
            print(f"  {cell[0]:<12} @{cell[1]:.0%}  lru={lru_m:>8,}  "
                  f"belady={opt_m:>8,}  gap={lru_m - opt_m:>7,} "
                  f"[{time.time() - t0:>5.0f}s]", flush=True)
        with open(ref_path, "w") as f:
            json.dump({json.dumps(list(k)): v for k, v in ref.items()}, f,
                      indent=2)

    def capture(cell, misses) -> float:
        span = ref[cell]["lru"] - ref[cell]["belady"]
        return (ref[cell]["lru"] - misses) / span if span else 0.0

    # --- expert data --------------------------------------------------------
    print(f"\n=== collecting expert data: {len(cells)} cells, "
          f"<={args.decisions:,} decisions each ===", flush=True)
    poolset = {}
    jobs = [(c, args.decisions, None) for c in cells]
    for cell, X, y, U in pool.imap_unordered(_collect_cell, jobs):
        poolset[cell] = (X, y, U)
        print(f"  {cell[0]:<12} @{cell[1]:.0%} (tier={_kw(cell)['tier_blocks']:>7,}) "
              f"{len(y):>7,} decisions [{time.time() - t0:>5.0f}s]", flush=True)

    def fit(train_cells, label):
        Xs = [poolset[c] for c in train_cells if len(poolset[c][1])]
        X = np.concatenate([a for a, _, _ in Xs])
        y = np.concatenate([b for _, b, _ in Xs])
        U = np.concatenate([c for _, _, c in Xs])
        print(f"\n--- {label}: {len(y):,} pooled decisions ---", flush=True)
        scorer = train(X, y, U, epochs=args.epochs, seed=args.seed,
                       temperature=args.temperature, verbose=False)
        for rnd in range(args.dagger):
            jobs = [(c, args.decisions, _weights(scorer)) for c in train_cells]
            # `imap`, NOT `imap_unordered`. Unordered returns results in
            # COMPLETION order, so which worker finished first decided the row
            # order of the DAgger dataset, which changed minibatch composition,
            # which changed the trained model. The pipeline was therefore
            # nondeterministic at a FIXED seed: the same seed 0 gave
            # loaded1200 @18% capture of 5.8% at --workers 8 and 15.0% at
            # --workers 2. Every single-seed number this project has quoted
            # carried that noise on top of seed noise.
            collected = sorted(pool.imap(_collect_cell, jobs),
                               key=lambda r: (r[0][0], r[0][1]))
            for _, Xd, yd, Ud in collected:
                if len(yd):
                    X, y, U = (np.concatenate([X, Xd]),
                               np.concatenate([y, yd]),
                               np.concatenate([U, Ud]))
            print(f"  DAgger round {rnd + 1}: dataset now {len(y):,} "
                  f"[{time.time() - t0:>5.0f}s]", flush=True)
            # `seed` was missing here, so the post-DAgger model -- the one
            # actually evaluated -- was always initialised from seed 0
            # regardless of --seed. The seed still propagated indirectly, via
            # the first model's rollout choosing the DAgger data, but not
            # through the weights it was supposed to control.
            scorer = train(X, y, U, epochs=args.epochs, seed=args.seed,
                           temperature=args.temperature, verbose=False)
        return scorer

    def score_arm(arm, scorer, eval_cells):
        jobs = [(c, _weights(scorer)) for c in eval_cells]
        out = []
        for cell, misses in pool.imap_unordered(_eval_cell, jobs):
            cap = capture(cell, misses)
            out.append((arm, cell[0], cell[1], cap, misses))
            print(f"    {cell[0]:<12} @{cell[1]:.0%}  capture={cap:>6.1%}  "
                  f"(agent={misses:,} vs lru={ref[cell]['lru']:,} "
                  f"belady={ref[cell]['belady']:,})", flush=True)
        return out

    results = []

    # BASELINE: Stage 0's recipe, so the comparison is like-for-like. Stage 0
    # trained short100 at 4681 blocks, which is 17.9% of its 26,183-block
    # working set -- the 18% cell, not the 9% one.
    if enabled("baseline"):
        single = fit([("short100", 0.18)], "STAGE 0 BASELINE (short100 only)")
        single.save(os.path.join(args.out, "single_short100.json"))
        results += score_arm("stage0-single", single, cells)

    # STAGE 1: leave one workload out, both of its ratios held out with it.
    for held in [n for n, _, _ in WORKLOADS]:
        if not enabled(f"loo-{held}"):
            continue
        tr = [c for c in cells if c[0] != held]
        scorer = fit(tr, f"STAGE 1 held-out={held}")
        scorer.save(os.path.join(args.out, f"loo_{held}.json"))
        results += score_arm(f"loo-{held}", scorer,
                             [c for c in cells if c[0] == held])

    # ALL-IN: the policy we would actually ship, and its in-sample ceiling.
    if enabled("all-cells"):
        allin = fit(cells, "ALL CELLS (in-sample, the shippable policy)")
        allin.save(os.path.join(args.out, "all_cells.json"))
        results += score_arm("all-cells", allin, cells)

    pool.close()
    pool.join()

    print(f"\n{'=' * 66}\nSUMMARY -- capture of the LRU->Belady gap "
          f"(~43% needed for a live win)\n{'=' * 66}")
    print(f"{'arm':<16} {'workload':<12} {'ratio':>6} {'capture':>9}")
    print("-" * 46)
    for arm, name, frac, cap, _ in results:
        print(f"{arm:<16} {name:<12} {frac:>5.0%} {cap:>9.1%}")

    loo = [c for a, _, _, c, _ in results if a.startswith("loo-")]
    s0 = [c for a, n, _, c, _ in results
          if a == "stage0-single" and n != "short100"]
    if s0:
        print(f"\nheld-out mean: stage0-single {np.mean(s0):>6.1%} "
              f"(its own short100 cells excluded -- those are in-sample)")
    if loo:
        print(f"               stage1-LOO   {np.mean(loo):>6.1%}")
    with open(os.path.join(args.out, "results.json"), "w") as f:
        json.dump([{"arm": a, "workload": n, "ratio": fr, "capture": c,
                    "agent_misses": m, "lru_misses": ref[(n, fr)]["lru"],
                    "belady_misses": ref[(n, fr)]["belady"]}
                   for a, n, fr, c, m in results], f, indent=2)
    print(f"\nfeatures={len(FEATURE_NAMES)}  elapsed {time.time() - t0:.0f}s  "
          f"-> {args.out}/results.json")


if __name__ == "__main__":
    main()
