"""
rl_train2.py -- Stage 4: RLOO over v2's burst interface, priced reward.

WHY THIS EXISTS, in one measured sentence: Stage-3 imitation reached +29.5%
capture and priced out to +3.6ms, because Belady's labels are OPS-BLIND -- the
student grabbed every miss-win and paid ~56ms in shattered loads plus 36ms of
rank tax the teacher never priced. The reward here IS the price
(win = -(a*d_misses + b*d_ops + tax)), so the policy can learn the one thing
imitation cannot: to FORGO a miss-win whose fragmentation cost exceeds it.

THE ACTION IS A RANKED PREFIX, matching the engine exactly. Live, one ranking
is produced and the top-`need` die together. So a rollout samples a FULL
permutation via Gumbel-sort (one draw from the Plackett-Luce distribution over
orderings -- add Gumbel noise once, argsort), the environment evicts its top-k,
and the policy gradient uses the PL log-probability of exactly that evicted
prefix:

    log p(prefix) = sum_{i<k} [ s[perm[i]] - logsumexp(s[perm[i:]]) ]

This is the KVP recipe (Gumbel-sort sampling, RLOO baseline, normalised
advantages, entropy 0, noiseless argsort at eval), applied to the setting KVP
named as future work.

DRAM decisions are served greedily and EXCLUDED from the gradient: v2's reward
has no DRAM term (inclusive hierarchy -- hit/miss is decided by SSD
membership), so gradient credit routed there would be noise by construction.

Warm start from a Stage-3 checkpoint: the imitation policy already carries
+29.5% capture worth of ranking skill; RLOO's job is to re-price its
trade-offs, not rediscover Belady from scratch.
"""
from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from rl_agent import Scorer
from rl_env import extract_features_np
from rl_env2 import (BatchedCacheEnv, env_geometry_from_env, lru_ranker,
                     make_scorer_ranker)
from rl_train import rloo_advantages, to_scorer
from stage3_train import A_MS_PER_MISS, B_MS_PER_OP, LIVE_RANK_TAX_MS


def pl_prefix_log_prob(scores, perm, k):
    """log-probability that a Plackett-Luce draw begins with perm[:k].

    `scores` (n,) torch tensor, `perm` (n,) LongTensor, k int. The reversed
    logcumsumexp gives logsumexp over the remaining pool at every step without
    a Python loop -- KVP's cumsum-masking, one tensor op.
    """
    import torch
    sp = scores[perm]
    rlse = torch.flip(torch.logcumsumexp(torch.flip(sp, [0]), 0), [0])
    return (sp[:k] - rlse[:k]).sum()


def stochastic_rollout(env: BatchedCacheEnv, scorer_np, seed: int,
                       temperature: float = 0.03):
    """One v2 episode under Gumbel-perturbed ranking at `temperature`.

    WHY A TEMPERATURE. The first run sampled at T=1 and flatlined: greedy
    +18ms while every rollout sat at -250ms with +/-4ms spread. Measured
    cause: adjacent-candidate score gaps around the eviction boundary average
    0.011 against Gumbel noise of std 1.283 -- ~114x the local signal -- so
    sampling was uniform-random precisely where the evicted set is decided,
    every rollout was equally catastrophic, and RLOO advantages were pure
    noise. Sampling uses scores/T (and the log-prob must use the SAME scaled
    scores), so at T=0.03 the noise flips near-ties only.

    Returns (bursts=[(X_f16, perm_i32), ...], needs, stats); burst records
    align 1:1 with stats['needs'] because the env invokes the ranker exactly
    when it evicts."""
    rng = np.random.default_rng(seed)
    sink: list[tuple[np.ndarray, np.ndarray]] = []

    def rank(cands, tracker, needed, qd):
        X = extract_features_np(cands, tracker, needed, 0, qd)
        s = scorer_np(X) / temperature
        perm = np.argsort(-(s + rng.gumbel(size=s.shape)), kind="stable")
        sink.append((X.astype(np.float16), perm.astype(np.int32)))
        return [cands[i] for i in perm]

    # DRAM stays greedy: v2's reward has no DRAM term, so stochasticity
    # there would add variance with no learnable signal behind it.
    stats = env.run(rank, dram_ranker=make_scorer_ranker(scorer_np))
    assert len(sink) == len(stats["needs"]), \
        f"burst records {len(sink)} != needs {len(stats['needs'])}"
    return sink, stats["needs"], stats


def priced_win(stats, lru_stats) -> float:
    dm = stats["misses"] - lru_stats["misses"]
    do = stats["load_ops"] - lru_stats["load_ops"]
    return -(A_MS_PER_MISS * dm + B_MS_PER_OP * do + LIVE_RANK_TAX_MS)


def train_rloo_v2(reqs, *, init: Scorer, rounds: int = 12, rollouts: int = 4,
                  lr: float = 1e-4, seed: int = 0, out_dir: str = "models/stage4",
                  burst_batch: int = 256, temperature: float = 0.03,
                  env_kw: dict | None = None):
    import torch

    torch.manual_seed(seed)
    env_kw = env_kw or env_geometry_from_env()
    print(f"env geometry {env_kw}", flush=True)
    env = BatchedCacheEnv(reqs, seed=seed, **env_kw)
    lru_stats = env.run(lru_ranker)

    net = torch.nn.Sequential(torch.nn.Linear(8, 32), torch.nn.ReLU(),
                              torch.nn.Linear(32, 1))
    with torch.no_grad():
        net[0].weight.copy_(torch.from_numpy(init.W1.T))
        net[0].bias.copy_(torch.from_numpy(init.b1))
        net[2].weight.copy_(torch.from_numpy(init.W2[None, :]))
        net[2].bias.fill_(init.b2)
    optim = torch.optim.Adam(net.parameters(), lr=lr)

    os.makedirs(out_dir, exist_ok=True)
    best = (priced_win(env.run(make_scorer_ranker(init),
                               dram_ranker=make_scorer_ranker(init)),
                       lru_stats), -1)
    print(f"warm start priced win: {best[0]:+.1f}ms", flush=True)
    history = [{"round": -1, "greedy_win": best[0]}]

    for rnd in range(rounds):
        t0 = time.time()
        w = to_scorer(net)
        rolls = [stochastic_rollout(env, w, seed * 1000 + rnd * 10 + i,
                                    temperature=temperature)
                 for i in range(rollouts)]
        rewards = np.array([priced_win(s, lru_stats) for _, _, s in rolls],
                           dtype=np.float32)
        adv = rloo_advantages(rewards)
        if adv.std() > 1e-8:
            adv = adv / adv.std()

        # Gradient over every burst of every rollout, accumulated in chunks so
        # the graph never holds millions of rows at once.
        total_bursts = sum(len(b) for b, _, _ in rolls)
        optim.zero_grad()
        for (bursts, needs, _), a in zip(rolls, adv):
            for i in range(0, len(bursts), burst_batch):
                loss = None
                for (X, perm), k in zip(bursts[i:i + burst_batch],
                                        needs[i:i + burst_batch]):
                    s = net(torch.from_numpy(X.astype(np.float32))
                            ).squeeze(-1) / temperature
                    lp = pl_prefix_log_prob(
                        s, torch.from_numpy(perm.astype(np.int64)), int(k))
                    term = -(float(a) * lp) / total_bursts
                    loss = term if loss is None else loss + term
                if loss is not None:
                    loss.backward()
        optim.step()

        g = to_scorer(net)
        gw = priced_win(env.run(make_scorer_ranker(g),
                                dram_ranker=make_scorer_ranker(g)), lru_stats)
        history.append({"round": rnd, "rewards": rewards.tolist(),
                        "greedy_win": gw, "secs": round(time.time() - t0, 1)})
        marker = ""
        if gw > best[0]:
            best = (gw, rnd)
            g.save(os.path.join(out_dir, f"best_s{seed}.json"))
            marker = "  <- new best, saved"
        print(f"round {rnd:>3}: rollout wins {[f'{r:+.0f}' for r in rewards]}"
              f"  greedy {gw:+.1f}ms{marker}  [{history[-1]['secs']:.0f}s]",
              flush=True)

    with open(os.path.join(out_dir, f"history_s{seed}.json"), "w") as f:
        json.dump(history, f, indent=1)
    print(f"\nbest greedy priced win: {best[0]:+.1f}ms at round {best[1]}"
          f"   (bar for a live arm: +100ms)")
    return best


# ---------------------------------------------------------------------------
# Segment episodes: the variance fix.
#
# Full-trace episodes flatlined because thousands of independent near-tie
# perturbations AVERAGE OUT over 2,400 bursts -- inter-rollout reward spread
# was +/-2ms, and that spread is the entire RLOO learning signal. Segments of
# ~150 requests sharpen credit assignment by the episode-length ratio and make
# rounds cheap enough to run many.

def _segment_envs(reqs, seg_len: int, seed: int, base_kw: dict | None = None):
    """Cold-start env per slice, tier scaled to the SEGMENT's working set.

    A 150-request slice against the full 10,672-block tier would never fill
    it -- no evictions, no decisions, no gradient. Holding the tier at ~9% of
    the segment's unique blocks preserves the headroom-peak ratio the policy
    serves at; the features are scale-free (minmax / positional) so weights
    transfer across the size change.
    """
    out = []
    for a in range(0, len(reqs), seg_len):
        seg = reqs[a:a + seg_len]
        if len(seg) < seg_len // 2:
            break                        # drop a tiny tail segment
        uniq = len({k for r in seg for k in r})
        tier = max(int(0.09 * uniq), 512)
        kw = dict(tier_blocks=tier, dram_blocks=tier // 2)
        if base_kw:
            kw.update(base_kw)
        out.append(BatchedCacheEnv(seg, seed=seed + a, **kw))
    return out


def train_rloo_segments(reqs, *, init: Scorer, rounds: int = 30,
                        rollouts: int = 4, segs_per_round: int = 3,
                        seg_len: int = 150, lr: float = 1e-4, seed: int = 0,
                        temperature: float = 0.03, eval_every: int = 3,
                        out_dir: str = "models/stage4_seg"):
    import torch

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    segenvs = _segment_envs(reqs, seg_len, seed)
    # Per-segment LRU baselines, computed once. The rank tax is deliberately
    # ABSENT from segment rewards: it is constant across rollouts of one
    # segment and RLOO advantages subtract constants away.
    lru_seg = [e.run(lru_ranker) for e in segenvs]

    full_env = BatchedCacheEnv(reqs, seed=seed, **env_geometry_from_env())
    full_lru = full_env.run(lru_ranker)

    net = torch.nn.Sequential(torch.nn.Linear(8, 32), torch.nn.ReLU(),
                              torch.nn.Linear(32, 1))
    with torch.no_grad():
        net[0].weight.copy_(torch.from_numpy(init.W1.T))
        net[0].bias.copy_(torch.from_numpy(init.b1))
        net[2].weight.copy_(torch.from_numpy(init.W2[None, :]))
        net[2].bias.fill_(init.b2)
    optim = torch.optim.Adam(net.parameters(), lr=lr)

    def full_eval(sc):
        return priced_win(full_env.run(make_scorer_ranker(sc),
                                       dram_ranker=make_scorer_ranker(sc)),
                          full_lru)

    os.makedirs(out_dir, exist_ok=True)
    best = (full_eval(init), -1)
    print(f"warm start full-trace priced win: {best[0]:+.1f}ms", flush=True)
    history = [{"round": -1, "greedy_win": best[0]}]

    for rnd in range(rounds):
        t0 = time.time()
        w = to_scorer(net)
        optim.zero_grad()
        seg_ids = rng.choice(len(segenvs),
                             size=min(segs_per_round, len(segenvs)),
                             replace=False)
        spreads = []
        total_bursts = 0
        groups = []
        for sid in seg_ids:
            env, base = segenvs[sid], lru_seg[sid]
            rolls = [stochastic_rollout(env, w,
                                        seed * 10000 + rnd * 100 + sid * 10 + i,
                                        temperature=temperature)
                     for i in range(rollouts)]
            # segment reward: dm/do terms only (tax cancels in advantages)
            rewards = np.array(
                [-(A_MS_PER_MISS * (s["misses"] - base["misses"])
                   + B_MS_PER_OP * (s["load_ops"] - base["load_ops"]))
                 for _, _, s in rolls], dtype=np.float32)
            adv = rloo_advantages(rewards)
            if adv.std() > 1e-8:
                adv = adv / adv.std()
            spreads.append(float(rewards.max() - rewards.min()))
            total_bursts += sum(len(b) for b, _, _ in rolls)
            groups.append((rolls, adv))

        for rolls, adv in groups:
            for (bursts, needs, _), a in zip(rolls, adv):
                for i in range(0, len(bursts), 256):
                    loss = None
                    for (X, perm), k in zip(bursts[i:i + 256],
                                            needs[i:i + 256]):
                        s = net(torch.from_numpy(X.astype(np.float32))
                                ).squeeze(-1) / temperature
                        lp = pl_prefix_log_prob(
                            s, torch.from_numpy(perm.astype(np.int64)), int(k))
                        term = -(float(a) * lp) / max(total_bursts, 1)
                        loss = term if loss is None else loss + term
                    if loss is not None:
                        loss.backward()
        optim.step()

        rec = {"round": rnd, "reward_spread": spreads,
               "secs": round(time.time() - t0, 1)}
        line = (f"round {rnd:>3}: segment reward spreads "
                f"{[f'{s:.1f}' for s in spreads]}ms")
        if (rnd + 1) % eval_every == 0 or rnd == rounds - 1:
            g = to_scorer(net)
            gw = full_eval(g)
            rec["greedy_win"] = gw
            marker = ""
            if gw > best[0]:
                best = (gw, rnd)
                g.save(os.path.join(out_dir, f"best_s{seed}.json"))
                marker = "  <- new best, saved"
            line += f"  FULL greedy {gw:+.1f}ms{marker}"
        history.append(rec)
        print(line + f"  [{rec['secs']:.0f}s]", flush=True)

    with open(os.path.join(out_dir, f"history_s{seed}.json"), "w") as f:
        json.dump(history, f, indent=1)
    print(f"\nbest full-trace priced win: {best[0]:+.1f}ms at round {best[1]}"
          f"   (bar: +100ms; stop condition: plateau below +40ms)")
    return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc1200.jsonl")
    ap.add_argument("--init", default="models/stage3/s1.json")
    ap.add_argument("--rounds", type=int, default=12)
    ap.add_argument("--rollouts", type=int, default=4)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--temperature", type=float, default=0.03)
    ap.add_argument("--segments", action="store_true",
                    help="segment-episode training (the variance fix)")
    ap.add_argument("--seg-len", type=int, default=150)
    ap.add_argument("--segs-per-round", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="models/stage4")
    a = ap.parse_args()

    with open(a.trace) as f:
        reqs = [json.loads(line) for line in f]
    if a.segments:
        train_rloo_segments(reqs, init=Scorer.load(a.init), rounds=a.rounds,
                            rollouts=a.rollouts, seg_len=a.seg_len,
                            segs_per_round=a.segs_per_round, lr=a.lr,
                            seed=a.seed, out_dir=a.out,
                            temperature=a.temperature)
    else:
        train_rloo_v2(reqs, init=Scorer.load(a.init), rounds=a.rounds,
                      rollouts=a.rollouts, lr=a.lr, seed=a.seed, out_dir=a.out,
                      temperature=a.temperature)


if __name__ == "__main__":
    main()


