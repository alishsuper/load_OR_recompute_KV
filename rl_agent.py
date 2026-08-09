"""
rl_agent.py -- the learned tiering policy: train in torch, serve in numpy.

TARGET. Belady is the measured ceiling (143ms over LRU at n=1200, t=4.22) and
the settle sweep established that minimising misses IS minimising TTFT here,
so imitating Belady's choices is a legitimate objective rather than a proxy of
unknown value. Every decision in `CacheEnv` carries the exact expert action
(`belady_index`), which makes the first agent a supervised ranking problem --
far better posed than reward-driven RL from scratch, and it gives a working
policy to fine-tune from.

WHY LISTWISE. The action is "pick one victim from K candidates", so the loss
is a softmax cross-entropy over the candidates of a single decision with the
expert's index as the target. Pointwise regression on next-use distance would
optimise a quantity nobody consumes -- only the ARGMAX matters.

TRAIN IN TORCH, SERVE IN NUMPY. Training is offline and wants autograd.
Inference runs on vLLM's scheduler thread, where `bench_policy_latency.py`
measured the whole pipeline at 137us/call against a ~36.5k-call budget: fine
in numpy, and not worth importing torch into the engine process (nor risking
it grabbing threads from the model). Weights are exported as plain arrays.

DISTRIBUTION SHIFT IS REAL HERE. Data collected by running Belady covers
Belady's states; the learned policy visits its own. That is the standard
imitation-learning failure, and `collect` therefore takes the ROLLOUT policy
as an argument so a DAgger round -- roll out the learner, label with the
expert -- is a one-line change rather than a rewrite.

Usage:
    PYTHONPATH=. .venv/bin/python3 rl_agent.py --train
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass

import numpy as np

from rl_env import (FEATURE_NAMES, N_FEATURES, CacheEnv, agent_belady,
                    agent_lru, extract_features_np, run_episode)

HIDDEN = 32
WEIGHTS_PATH = "models/rl_scorer.json"


@dataclass
class Scorer:
    """Numpy MLP: features -> one score per candidate. Higher = evict sooner.

    Deliberately tiny. The hot-path budget allows ~137us end-to-end and an
    8-32-1 forward is 17us of that; the remaining headroom is better spent on
    feature quality than on depth, and a bigger net would push the policy back
    toward the stall that produced bug #1.
    """
    W1: np.ndarray
    b1: np.ndarray
    W2: np.ndarray
    b2: float

    def __call__(self, X: np.ndarray) -> np.ndarray:
        return np.maximum(X @ self.W1 + self.b1, 0.0) @ self.W2 + self.b2

    @classmethod
    def zeros(cls, hidden: int = HIDDEN) -> "Scorer":
        return cls(np.zeros((N_FEATURES, hidden), np.float32),
                   np.zeros(hidden, np.float32),
                   np.zeros(hidden, np.float32), 0.0)

    def save(self, path: str) -> None:
        import os
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            json.dump({"features": list(FEATURE_NAMES),
                       "W1": self.W1.tolist(), "b1": self.b1.tolist(),
                       "W2": self.W2.tolist(), "b2": float(self.b2)}, f)

    @classmethod
    def load(cls, path: str) -> "Scorer":
        with open(path) as f:
            d = json.load(f)
        if list(d.get("features", ())) != list(FEATURE_NAMES):
            # Silent feature drift is the exact class of bug that killed
            # `in_dram`; refuse rather than score garbage.
            raise ValueError(
                f"weights were trained on features {d.get('features')} but "
                f"this build uses {list(FEATURE_NAMES)}")
        return cls(np.asarray(d["W1"], np.float32),
                   np.asarray(d["b1"], np.float32),
                   np.asarray(d["W2"], np.float32), float(d["b2"]))


def soft_targets(next_use: np.ndarray, temperature: float = 0.1):
    """Target distribution over candidates, crediting EVERY optimal action.

    THE BUG THIS FIXES. Training against `belady_index` alone is a
    mis-specified objective: `max()` over next-use breaks ties by position, so
    on decisions where many candidates are equally optimal the label is an
    arbitrary pick and cross-entropy punishes every other correct answer.
    Measured on short100: 29.4% of decisions have >=10 tied optima, averaging
    ~193 of 256 candidates -- so on nearly a third of the data the model was
    penalised for ~192 choices that cost exactly nothing.

    The fix grades candidates by the quantity that actually matters, the true
    next-use distance, normalised WITHIN each decision so it is scale-free:

        u_i = (min(next_use_i, horizon) - lo) / (hi - lo)      in [0, 1]
        target = softmax(u / temperature)

    Never-again candidates all reach u=1 and share the mass equally, which is
    the tie fix; near-optimal candidates get partial credit, which the hard
    label also threw away (evicting a block needed in 30,000 steps is nearly
    as good as evicting one needed never, and the old loss called it as wrong
    as evicting the hottest block in the cache).

    `temperature` -> 0 recovers the old hard-argmax behaviour, which is a
    useful ablation rather than a default.
    """
    u = np.asarray(next_use, dtype=np.float64)
    lo = u.min(axis=-1, keepdims=True)
    hi = u.max(axis=-1, keepdims=True)
    u = (u - lo) / np.maximum(hi - lo, 1e-9)
    z = u / max(temperature, 1e-6)
    z -= z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return (e / e.sum(axis=-1, keepdims=True)).astype(np.float32)


def collect(requests, rollout, *, max_decisions: int = 200_000,
            window: int = 256, **env_kw):
    """Gather (features, expert_index) over an episode.

    `rollout` decides which states are VISITED; the label is always Belady's
    choice in that state. Passing `agent_belady` gives expert-trajectory data;
    passing a trained scorer gives a DAgger round on the learner's own state
    distribution.

    Only full-width decisions are kept so the batch is a clean (B, K, F)
    tensor. Short windows appear when the tier has fewer than `window`
    unpinned candidates, which is rare once warm.
    """
    env = CacheEnv(requests, window=window, **env_kw)
    horizon = float(len(env._seq))
    Xs, ys, us = [], [], []
    obs = env.reset()
    while obs is not None and len(ys) < max_decisions:
        if len(obs.candidates) == window:
            Xs.append(np.asarray(obs.features, dtype=np.float32))
            ys.append(obs.belady_index)
            # Capped, not raw: never-again is INF and would poison the
            # normalisation. Every never-again candidate must land on the same
            # value so they tie exactly.
            us.append(np.minimum(np.asarray(obs.next_use, dtype=np.float64),
                                 horizon))
        obs = env.step(rollout(obs))
    if not Xs:
        return (np.zeros((0, window, N_FEATURES), np.float32),
                np.zeros(0, np.int64), np.zeros((0, window), np.float64))
    return np.stack(Xs), np.asarray(ys, dtype=np.int64), np.stack(us)


def train(X: np.ndarray, y: np.ndarray, U: np.ndarray | None = None, *,
          epochs: int = 12, batch: int = 256, lr: float = 3e-3,
          hidden: int = HIDDEN, temperature: float = 0.1, seed: int = 0,
          verbose: bool = True) -> Scorer:
    """Listwise training. With `U` (capped next-use) the target credits every
    optimal action; without it, the old hard-label behaviour, kept as an
    ablation."""
    import torch

    torch.manual_seed(seed)
    net = torch.nn.Sequential(torch.nn.Linear(N_FEATURES, hidden),
                              torch.nn.ReLU(), torch.nn.Linear(hidden, 1))
    opt = torch.optim.Adam(net.parameters(), lr=lr)
    tX = torch.from_numpy(X)
    ty = torch.from_numpy(y)
    tT = (torch.from_numpy(soft_targets(U, temperature))
          if U is not None else None)
    n = len(ty)
    split = int(n * 0.85)
    for ep in range(epochs):
        perm = torch.randperm(split)
        tot = 0.0
        for i in range(0, split, batch):
            idx = perm[i:i + batch]
            # (B, K, F) -> (B, K) scores. Softmax over CANDIDATES, not over a
            # class vocabulary.
            logits = net(tX[idx]).squeeze(-1)
            if tT is None:
                loss = torch.nn.functional.cross_entropy(logits, ty[idx])
            else:
                loss = -(tT[idx] * torch.log_softmax(logits, dim=-1)).sum(-1).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += float(loss.detach()) * len(idx)
        if verbose:
            with torch.no_grad():
                val = net(tX[split:]).squeeze(-1)
                pick = val.argmax(-1)
                acc = (pick == ty[split:]).float().mean()
                # The honest metric: how good was the chosen action, not
                # whether it matched one arbitrary tie-break. 1.0 = optimal.
                Uv = torch.from_numpy(U[split:]) if U is not None else None
                if Uv is not None:
                    lo = Uv.min(-1, keepdim=True).values
                    hi = Uv.max(-1, keepdim=True).values
                    norm = (Uv - lo) / (hi - lo).clamp_min(1e-9)
                    util = norm.gather(1, pick[:, None]).mean()
                else:
                    util = torch.tensor(float("nan"))
            print(f"  epoch {ep + 1:>2}  loss={tot / split:.4f}  "
                  f"val_top1={float(acc):.3f}  val_utility={float(util):.3f}")
    lin1, lin2 = net[0], net[2]
    return Scorer(lin1.weight.detach().numpy().T.copy(),
                  lin1.bias.detach().numpy().copy(),
                  lin2.weight.detach().numpy()[0].copy(),
                  float(lin2.bias.detach().numpy()[0]))


def agent_from_scorer(scorer: Scorer):
    def act(obs) -> int:
        X = np.asarray(obs.features, dtype=np.float32)
        return int(np.argmax(scorer(X)))
    return act


def evaluate(requests, scorer: Scorer, **env_kw) -> dict:
    """Miss counts for LRU / learned / Belady on identical episodes.

    `capture` is the headline: the fraction of the LRU-to-Belady gap the agent
    closes. At n=1200 a significant TTFT win over LRU needs ~43% of Belady's
    edge, so this is the number that predicts whether a live run is worth
    spending 30 minutes on.
    """
    lru = run_episode(CacheEnv(requests, **env_kw), agent_lru)
    opt = run_episode(CacheEnv(requests, **env_kw), agent_belady)
    got = run_episode(CacheEnv(requests, **env_kw), agent_from_scorer(scorer))
    span = lru.misses - opt.misses
    return {"lru_misses": lru.misses, "agent_misses": got.misses,
            "belady_misses": opt.misses,
            "lru_never_again": lru.never_again_rate,
            "agent_never_again": got.never_again_rate,
            "belady_never_again": opt.never_again_rate,
            "capture": (lru.misses - got.misses) / span if span else 0.0}


def main() -> None:
    from sim_tier_bound import load_engine_trace

    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/oracle.jsonl")
    ap.add_argument("--requests", type=int, default=100)
    ap.add_argument("--tier-blocks", type=int, default=4681)
    ap.add_argument("--window", type=int, default=256)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--dagger", type=int, default=1,
                    help="extra rounds rolled out by the learner and relabelled "
                         "by the expert; 0 disables")
    ap.add_argument("--temperature", type=float, default=0.1,
                    help="soft-target sharpness; ->0 recovers hard labels")
    ap.add_argument("--hard-labels", action="store_true",
                    help="ABLATION: train against belady_index alone, the "
                         "mis-specified objective this replaced")
    ap.add_argument("--out", default=WEIGHTS_PATH)
    args = ap.parse_args()

    reqs = load_engine_trace(args.trace)[:args.requests]
    env_kw = dict(tier_blocks=args.tier_blocks,
                  dram_blocks=args.tier_blocks // 2, window=args.window)

    print(f"collecting expert trajectories from {args.trace} "
          f"({args.requests} requests)")
    X, y, U = collect(reqs, agent_belady, **env_kw)
    print(f"  {len(y)} decisions x {X.shape[1]} candidates")
    Ut = None if args.hard_labels else U
    scorer = train(X, y, Ut, epochs=args.epochs,
                   temperature=args.temperature)

    for rnd in range(args.dagger):
        print(f"DAgger round {rnd + 1}: rolling out the learner, "
              f"relabelling with Belady")
        Xd, yd, Ud = collect(reqs, agent_from_scorer(scorer), **env_kw)
        X = np.concatenate([X, Xd])
        y = np.concatenate([y, yd])
        U = np.concatenate([U, Ud])
        print(f"  dataset now {len(y)} decisions")
        Ut = None if args.hard_labels else U
        scorer = train(X, y, Ut, epochs=args.epochs,
                       temperature=args.temperature)

    scorer.save(args.out)
    print(f"\nsaved -> {args.out}")

    res = evaluate(reqs, scorer, **env_kw)
    print(f"\n{'policy':<10} {'misses':>9} {'never-again':>12}")
    print("-" * 34)
    print(f"{'lru':<10} {res['lru_misses']:>9} "
          f"{res['lru_never_again']:>11.1%}")
    print(f"{'learned':<10} {res['agent_misses']:>9} "
          f"{res['agent_never_again']:>11.1%}")
    print(f"{'belady':<10} {res['belady_misses']:>9} "
          f"{res['belady_never_again']:>11.1%}")
    print(f"\ncapture of the LRU->Belady gap: {res['capture']:.1%}")
    print("(a live TTFT win over LRU at n=1200 needs roughly 43%)")


if __name__ == "__main__":
    main()
