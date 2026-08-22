"""
stage3_train.py -- retrain imitation against the VALIDATED v2 environment.

WHY A THIRD TRAINING STAGE. Every previous checkpoint learned from v1's false
windows: v1 aged prefixes first, so its eviction windows were prefix-heavy
(block_pos 0.209) where live windows mirror the population (0.766). The
policies learned real ranking skill in that false world -- P@130 of 0.642
against LRU's 0.509 -- and then regressed 90-109ms live, because the world
they served in was not the one they trained in. v2 closed that gap and passed
its exit test (b_chunk held out: predicted -249.5 vs live -244.7ms), so for
the first time the training windows are the serving windows.

WHAT IS DIFFERENT FROM STAGE 1:
  * DECISIONS come from v2 bursts (interleaved schedule, batch recency,
    calibrated queue), not v1's per-block steps.
  * LABELS are the full next-use vector over the burst window from v2's own
    clairvoyant future, feeding rl_agent's soft targets -- which credit every
    optimal action, matching the top-`need` SET eviction that live bursts
    actually perform.
  * FEATURES use the cadence-immune `reuses` (n_requests) in place of raw
    hits, so the serving-side 6.1x touch inflation cannot skew the model.
  * ACCEPTANCE is priced, not raw capture: a candidate must show a
    v2-predicted TTFT win > 100ms over LRU (a=13.7ms/1000 misses,
    b=0.081ms/op, minus its own ~36ms live rank tax) before it earns a live
    arm. The 100ms bar absorbs the documented ~60ms optimism bias v2 retains
    for queue-protective strategies.

Training is IN-SAMPLE on hiloc1200 by design: the deployment story for a
production RAG system is profiling its own corpus. Seeds >= 3 per the noise
floor rule (single-seed capture carries ~2-2.5pp sd).
"""
from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from rl_agent import Scorer, train
from rl_env import extract_features_np
from rl_env2 import (BatchedCacheEnv, env_geometry_from_env, lru_ranker,
                     make_belady_ranker, make_scorer_ranker)

# Pricing from the #42 fit (belady_tax=10 midpoint), v2-op units.
A_MS_PER_MISS = 0.013723
B_MS_PER_OP = 0.0809
LIVE_RANK_TAX_MS = 36.0


def collect(env: BatchedCacheEnv, rollout_ranker, slice_n: int = 256):
    """One episode under `rollout_ranker`, recording (features, next_use) for
    the coldest `slice_n` of every burst window.

    The label source is v2's own clairvoyant future (ticked by env.run through
    the ranker chain), so labels see exactly the schedule the features saw.
    """
    bel = make_belady_ranker(env)
    Xs, Us = [], []

    def collecting(cands, tracker, needed, qd):
        sl = cands[:slice_n]
        if len(sl) == slice_n:
            X = extract_features_np(sl, tracker, needed, 0, qd)
            Xs.append(X.astype(np.float16))
            Us.append(np.array([bel.next_use(k) for k in sl], dtype=np.float64))
        return rollout_ranker(cands, tracker, needed, qd)

    collecting.tick = bel.tick          # env drives the future clock through us
    stats = env.run(collecting)
    cap = float(sum(len(r) for r in env.requests) * 2)
    U = np.stack(Us)
    U[~np.isfinite(U)] = cap            # never-again -> far-but-finite
    return np.stack(Xs), U.astype(np.float32), stats


def priced_win(env: BatchedCacheEnv, scorer: Scorer, lru_stats) -> tuple[float, dict]:
    r = make_scorer_ranker(scorer)
    s = env.run(r, dram_ranker=r)
    dm = s["misses"] - lru_stats["misses"]
    do = s["load_ops"] - lru_stats["load_ops"]
    dttft = A_MS_PER_MISS * dm + B_MS_PER_OP * do + LIVE_RANK_TAX_MS
    return -dttft, s


def run_seed(reqs, seed: int, out_dir: str, epochs: int, dagger: int):
    geo = env_geometry_from_env()
    print(f"[s{seed}] env geometry {geo}", flush=True)
    env = BatchedCacheEnv(reqs, seed=seed, **geo)
    lru_stats = env.run(lru_ranker)

    t0 = time.time()
    X, U, _ = collect(env, lru_ranker)
    y = U.argmax(1).astype(np.int64)
    print(f"[s{seed}] collected {len(y):,} burst decisions from LRU rollout "
          f"[{time.time()-t0:.0f}s]", flush=True)

    scorer = train(X.astype(np.float32), y, U, epochs=epochs, seed=seed,
                   verbose=False)
    for rnd in range(dagger):
        Xd, Ud, _ = collect(env, make_scorer_ranker(scorer))
        X = np.concatenate([X, Xd])
        U = np.concatenate([U, Ud])
        y = U.argmax(1).astype(np.int64)
        scorer = train(X.astype(np.float32), y, U, epochs=epochs, seed=seed,
                       verbose=False)
        print(f"[s{seed}] DAgger round {rnd+1}: dataset {len(y):,} "
              f"[{time.time()-t0:.0f}s]", flush=True)

    win, s = priced_win(env, scorer, lru_stats)
    span = lru_stats["misses"] - env.run(make_belady_ranker(env))["misses"]
    capture = (lru_stats["misses"] - s["misses"]) / max(span, 1)
    path = os.path.join(out_dir, f"s{seed}.json")
    scorer.save(path)
    rec = {"seed": seed, "capture": capture, "priced_win_ms": win,
           "misses": s["misses"], "load_ops": s["load_ops"],
           "lru_misses": lru_stats["misses"], "elapsed_s": round(time.time()-t0)}
    with open(os.path.join(out_dir, f"s{seed}_result.json"), "w") as f:
        json.dump(rec, f, indent=1)
    print(f"[s{seed}] capture={capture:+.1%}  PRICED WIN={win:+.1f}ms  "
          f"(bar: +100ms)  -> {path}", flush=True)
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc1200.jsonl")
    ap.add_argument("--out", default="models/stage3")
    ap.add_argument("--seeds", type=int, nargs="*", default=[0, 1, 2])
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--dagger", type=int, default=1)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    with open(a.trace) as f:
        reqs = [json.loads(line) for line in f]
    results = [run_seed(reqs, s, a.out, a.epochs, a.dagger) for s in a.seeds]

    caps = [r["capture"] for r in results]
    wins = [r["priced_win_ms"] for r in results]
    print(f"\n=== STAGE 3 ({len(results)} seeds) ===")
    print(f"capture     mean={np.mean(caps):+.1%}  sd={np.std(caps, ddof=1):.1%}"
          f"  {[f'{c:+.1%}' for c in caps]}")
    print(f"priced win  mean={np.mean(wins):+.1f}ms  "
          f"{[f'{w:+.0f}' for w in wins]}")
    ok = np.mean(wins) > 100
    print(f"ACCEPTANCE (mean win > +100ms): {'PASS -- earns a live arm' if ok else 'FAIL -- no live arm'}")


if __name__ == "__main__":
    main()
