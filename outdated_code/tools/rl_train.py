"""
rl_train.py -- Stage 2: REINFORCE with a leave-one-out baseline (RLOO).

This is the project's first actual RL code. Everything before it -- Stage 0,
Stage 1, both live sweeps -- was behaviour cloning of windowed Belady, and the
live result showed why that caps out: the clone inherited Belady's blindness to
everything except miss count (m_single improved hit rate 29.4% vs 28.8% and
LOST 109ms). A reward-driven method is the only way to optimise what we
actually care about.

RECIPE, ported from KVP (arXiv:2602.10238, Apple's reference implementation --
see the kvp-reference-implementation notes; reimplemented, not copied):

  * SAMPLING: Gumbel-argmax over the scorer's logits. Adding Gumbel(0,1) noise
    and taking the argmax IS one draw from softmax(logits) -- the first step of
    a Plackett-Luce permutation draw. Our action is "which candidate to evict",
    one victim per decision, so the first step is the whole action.
  * BASELINE: RLOO. advantage_i = r_i - mean(r_others), computed over N
    rollouts of the SAME episode and broadcast to every decision in rollout i.
    No value network, per KVP.
  * UPDATE: stored-trajectory REINFORCE. Features are recorded at each
    decision during the rollout (float16, or episodes would not fit in RAM),
    log-probs recomputed in minibatches at update time.
  * EVAL: noiseless argmax, exported as a plain `Scorer` so every existing
    evaluation path (evaluate(), the live engine) takes the trained net
    unchanged.

REWARD -- READ BEFORE BELIEVING ANY NUMBER FROM THIS FILE. The per-episode
reward is CAPTURE: the fraction of the LRU->Belady miss gap the policy closes.
It is miss-based because CacheEnv cannot yet price load contiguity or the
policy's own compute cost -- the two terms that made both imitation arms
regress live while capture said they should win (#42, exit test: predict
+109ms/+90ms). Until #42 lands, a high capture from this trainer is a
machinery shakedown, not a TTFT claim. The reward is a single callable
(`episode_reward`) precisely so #42's cost model can replace it without
touching the trainer.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass

import numpy as np

from rl_agent import Scorer
from rl_env import (N_FEATURES, CacheEnv, agent_belady, agent_lru,
                    run_episode)

HIDDEN = 32


# ---------------------------------------------------------------------------
# Primitives. Pure numpy so they are testable without torch.

def gumbel_argmax(scores: np.ndarray, rng: np.random.Generator) -> int:
    """One draw from Categorical(softmax(scores)), via the Gumbel-max trick.

    Equivalent to torch.distributions.Categorical(logits=scores).sample(), but
    a single noisy argmax -- no normalisation, no cumulative sums, and the same
    trick extends to full Plackett-Luce permutations by argsorting instead.
    """
    g = rng.gumbel(size=scores.shape)
    return int(np.argmax(scores + g))


def rloo_advantages(rewards: np.ndarray) -> np.ndarray:
    """advantage_i = r_i - mean(r_{j != i}).

    The leave-one-out baseline is unbiased (baseline_i is independent of
    rollout i's actions) and free (no value net). With identical rewards the
    advantages are exactly zero, so a batch where every rollout ties produces
    no gradient -- which is correct: there is nothing to prefer.
    """
    r = np.asarray(rewards, dtype=np.float64)
    n = len(r)
    if n < 2:
        raise ValueError("RLOO needs >= 2 rollouts")
    return (r - (r.sum() - r) / (n - 1)).astype(np.float32)


# ---------------------------------------------------------------------------
# Rollout collection.

@dataclass
class Trajectory:
    feats: np.ndarray      # (steps, window, N_FEATURES) float16
    actions: np.ndarray    # (steps,) int32
    misses: int


def collect_rollout(requests, weights: Scorer, *, seed: int,
                    max_decisions: int, **env_kw) -> Trajectory:
    """One stochastic episode; features stored per decision for the update.

    float16 on purpose: a hiloc1200 episode is ~70k decisions x 256 x 8
    floats, 573MB at f32 per rollout. Half precision plus a decisions cap is
    the difference between N=8 rollouts fitting in RAM and not.
    """
    rng = np.random.default_rng(seed)
    env = CacheEnv(requests, **env_kw)
    obs = env.reset()
    feats, actions = [], []
    while obs is not None:
        X = np.asarray(obs.features, dtype=np.float32)
        if len(feats) < max_decisions:
            a = gumbel_argmax(weights(X), rng)
            feats.append(X.astype(np.float16))
            actions.append(a)
        else:
            # Past the cap: act greedily and stop recording. The episode must
            # still run to completion or `misses` is not comparable across
            # rollouts.
            a = int(np.argmax(weights(X)))
        obs = env.step(a)
    return Trajectory(np.asarray(feats), np.asarray(actions, np.int32),
                      env.stats.misses)


# ---------------------------------------------------------------------------
# Trainer.

def to_scorer(net) -> Scorer:
    """Torch net -> the plain-numpy Scorer every eval/serving path consumes."""
    lin1, _, lin2 = net
    return Scorer(lin1.weight.detach().numpy().T.copy(),
                  lin1.bias.detach().numpy().copy(),
                  lin2.weight.detach().numpy()[0].copy(),
                  float(lin2.bias.detach().numpy()[0]))


def train_rloo(requests, *, rounds: int = 20, rollouts: int = 6,
               max_decisions: int = 8000, lr: float = 5e-4, batch: int = 512,
               seed: int = 0, init: Scorer | None = None,
               episode_reward=None, verbose: bool = True, **env_kw):
    """N stochastic rollouts per round, RLOO advantages, one REINFORCE update.

    `episode_reward(misses, lru_misses, belady_misses) -> float` is injectable
    so #42's cost model can replace plain capture without touching this loop.
    `init` warm-starts from an imitation checkpoint -- KVP trains from scratch,
    but our imitation policies already capture 38-55% offline and there is no
    reason to spend rollouts rediscovering that.
    """
    import torch

    torch.manual_seed(seed)
    lru = run_episode(CacheEnv(requests, **env_kw), agent_lru).misses
    opt_m = run_episode(CacheEnv(requests, **env_kw), agent_belady).misses
    span = max(lru - opt_m, 1)
    if episode_reward is None:
        def episode_reward(m, lru_m=lru, bel_m=opt_m):
            return (lru_m - m) / max(lru_m - bel_m, 1)
    if verbose:
        print(f"endpoints: lru={lru:,} belady={opt_m:,} gap={span:,}",
              flush=True)

    net = torch.nn.Sequential(torch.nn.Linear(N_FEATURES, HIDDEN),
                              torch.nn.ReLU(), torch.nn.Linear(HIDDEN, 1))
    if init is not None:
        with torch.no_grad():
            net[0].weight.copy_(torch.from_numpy(init.W1.T))
            net[0].bias.copy_(torch.from_numpy(init.b1))
            net[2].weight.copy_(torch.from_numpy(init.W2[None, :]))
            net[2].bias.fill_(init.b2)
    optim = torch.optim.Adam(net.parameters(), lr=lr)

    history = []
    for rnd in range(rounds):
        t0 = time.time()
        w = to_scorer(net)
        trajs = [collect_rollout(requests, w, seed=seed * 10_000 + rnd * 100 + i,
                                 max_decisions=max_decisions, **env_kw)
                 for i in range(rollouts)]
        rewards = np.array([episode_reward(t.misses) for t in trajs],
                           dtype=np.float32)
        adv = rloo_advantages(rewards)
        if adv.std() > 1e-8:                       # KVP: normalise_advantages
            adv = adv / adv.std()

        X = np.concatenate([t.feats for t in trajs]).astype(np.float32)
        A = np.concatenate([np.full(len(t.actions), a, np.float32)
                            for t, a in zip(trajs, adv)])
        act = np.concatenate([t.actions for t in trajs])

        perm = np.random.default_rng(seed + rnd).permutation(len(act))
        total = 0.0
        for i in range(0, len(perm), batch):
            idx = perm[i:i + batch]
            logits = net(torch.from_numpy(X[idx])).squeeze(-1)
            logp = torch.log_softmax(logits, dim=-1)
            chosen = logp[torch.arange(len(idx)),
                          torch.from_numpy(act[idx].astype(np.int64))]
            loss = -(torch.from_numpy(A[idx]) * chosen).mean()
            optim.zero_grad()
            loss.backward()
            optim.step()
            total += float(loss.detach()) * len(idx)

        history.append({"round": rnd, "rewards": rewards.tolist(),
                        "mean_reward": float(rewards.mean()),
                        "loss": total / len(act),
                        "secs": round(time.time() - t0, 1)})
        if verbose:
            print(f"round {rnd:>3}: reward mean={rewards.mean():+.3f} "
                  f"spread={rewards.max() - rewards.min():.3f} "
                  f"loss={total / len(act):+.4f} [{history[-1]['secs']:>6.1f}s]",
                  flush=True)
    return to_scorer(net), history


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/short100.jsonl")
    ap.add_argument("--tier-blocks", type=int, default=4681)
    ap.add_argument("--dram-blocks", type=int, default=2340)
    ap.add_argument("--rounds", type=int, default=20)
    ap.add_argument("--rollouts", type=int, default=6)
    ap.add_argument("--max-decisions", type=int, default=8000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--init", help="imitation checkpoint to warm-start from")
    ap.add_argument("--out", default="models/rloo/scorer.json")
    a = ap.parse_args()

    with open(a.trace) as f:
        reqs = [json.loads(line) for line in f]
    init = Scorer.load(a.init) if a.init else None
    scorer, hist = train_rloo(
        reqs, rounds=a.rounds, rollouts=a.rollouts,
        max_decisions=a.max_decisions, seed=a.seed, init=init,
        tier_blocks=a.tier_blocks, dram_blocks=a.dram_blocks, window=256)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    scorer.save(a.out)
    with open(a.out.replace(".json", "_history.json"), "w") as f:
        json.dump(hist, f, indent=1)
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
