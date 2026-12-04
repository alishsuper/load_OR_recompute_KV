"""
stage5_sem_train.py -- stage C of the semantic funnel: 12-feature imitation.

THE GATE THAT ADMITTED THIS (mk_semantic.py, stage B): within v2 eviction
windows each semantic column carries |rho| ~0.50 vs next-use -- on par with
block_pos (0.516), the strongest behavioral -- and MORE on thin-history
candidates (0.54-0.56), which is the hypothesised mechanism (doc identity
predicts reuse before a block's own history exists). Incremental linear ridge
R^2 is +0.013; the four columns are largely redundant with EACH OTHER (all
encode doc identity), so the honest expectation is moderate gains via the
net's nonlinear use of doc_prior x thin-history, not a transformation.

WHAT THIS SCRIPT IS: stage3_train.py's exact pipeline (v2 bursts, clairvoyant
soft-target labels over the window, DAgger, priced acceptance) with 4 semantic
columns appended to the 8 behaviorals. DELIBERATELY SELF-CONTAINED: rl_env's
FEATURE_NAMES, the tracker mirror, fast_score and the live engine are all
untouched -- per the funnel rule, live wiring is earned only by a v2-predicted
win > +100ms, and until then a 12-feature world exists only in here. Weights
are saved in Scorer's json shape with the 12-name feature list, so any attempt
to load them through the live Scorer.load fails loudly instead of silently.

Priced verdict uses the #42 fit unchanged. LIVE_RANK_TAX stays 36ms: the sem
columns are a dict lookup per candidate live (the mirror makes them ~free),
and the 12-wide matmul adds ~2us -- inside the tax's own uncertainty.
"""
from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from rl_agent import soft_targets
from rl_env import extract_features_np
from rl_env2 import BatchedCacheEnv, lru_ranker, make_belady_ranker

A_MS_PER_MISS = 0.013723
B_MS_PER_OP = 0.0809
LIVE_RANK_TAX_MS = 36.0

SEM_PATH = "data/traces/derived/hiloc1200_sem.json"
SEM_NAMES = ("sem_pca1", "sem_pca2", "sem_pca3", "doc_prior")
BEH_NAMES = ("lru_rank", "reuses", "reuses_rel", "interval_rel",
             "block_pos", "req_len_rel", "queued", "queue_pos")


class SemScorer:
    """12-input twin of rl_agent.Scorer; same math, its own feature list."""

    def __init__(self, W1, b1, W2, b2):
        self.W1, self.b1, self.W2, self.b2 = W1, b1, W2, b2

    def __call__(self, X):
        return np.maximum(X @ self.W1 + self.b1, 0.0) @ self.W2 + self.b2

    def save(self, path):
        with open(path, "w") as f:
            json.dump({"features": list(BEH_NAMES) + list(SEM_NAMES),
                       "W1": self.W1.tolist(), "b1": self.b1.tolist(),
                       "W2": self.W2.tolist(), "b2": float(self.b2)}, f)

    @classmethod
    def load(cls, path):
        d = json.load(open(path))
        assert d["features"] == list(BEH_NAMES) + list(SEM_NAMES)
        return cls(np.asarray(d["W1"], np.float32),
                   np.asarray(d["b1"], np.float32),
                   np.asarray(d["W2"], np.float32), float(d["b2"]))


def make_aug(sem: dict):
    zero = [0.0, 0.0, 0.0, 0.0]

    def aug(cands, tracker, needed, qd):
        X = extract_features_np(cands, tracker, needed, 0, qd)
        S = np.asarray([sem.get(k, zero) for k in cands], np.float32)
        return np.hstack([np.asarray(X, np.float32), S])
    return aug


def make_sem_ranker(scorer: SemScorer, aug):
    def rank(cands, tracker, needed, qd):
        order = np.argsort(-scorer(aug(cands, tracker, needed, qd)),
                           kind="stable")
        return [cands[i] for i in order]
    return rank


def train12(X, y, U, *, epochs=12, batch=256, lr=3e-3, seed=0,
            temperature=0.1) -> SemScorer:
    """rl_agent.train's listwise loop at input width 12 (that function
    hardcodes N_FEATURES=8, hence the local twin)."""
    import torch

    torch.manual_seed(seed)
    net = torch.nn.Sequential(torch.nn.Linear(X.shape[-1], 32),
                              torch.nn.ReLU(), torch.nn.Linear(32, 1))
    opt = torch.optim.Adam(net.parameters(), lr=lr)
    tX = torch.from_numpy(X)
    tT = torch.from_numpy(soft_targets(U, temperature))
    split = int(len(y) * 0.85)
    for _ep in range(epochs):
        perm = torch.randperm(split)
        for i in range(0, split, batch):
            idx = perm[i:i + batch]
            logits = net(tX[idx]).squeeze(-1)
            loss = -(tT[idx] * torch.log_softmax(logits, -1)).sum(-1).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
    lin1, _, lin2 = net
    return SemScorer(lin1.weight.detach().numpy().T.copy(),
                     lin1.bias.detach().numpy().copy(),
                     lin2.weight.detach().numpy()[0].copy(),
                     float(lin2.bias.detach().numpy()[0]))


def collect(env, ranker, aug, slice_n=256):
    bel = make_belady_ranker(env)
    Xs, Us = [], []

    def collecting(cands, tracker, needed, qd):
        sl = cands[:slice_n]
        if len(sl) == slice_n:
            Xs.append(aug(sl, tracker, needed, qd).astype(np.float16))
            Us.append(np.array([bel.next_use(k) for k in sl], np.float64))
        return ranker(cands, tracker, needed, qd)

    collecting.tick = bel.tick
    env.run(collecting)
    cap = float(sum(len(r) for r in env.requests) * 2)
    U = np.stack(Us)
    U[~np.isfinite(U)] = cap
    return np.stack(Xs), U.astype(np.float32)


def run_seed(reqs, sem, seed, out_dir, epochs, dagger):
    aug = make_aug(sem)
    env = BatchedCacheEnv(reqs, tier_blocks=10672, dram_blocks=5336, seed=seed)
    lru_stats = env.run(lru_ranker)
    span = lru_stats["misses"] - env.run(make_belady_ranker(env))["misses"]

    t0 = time.time()
    X, U = collect(env, lru_ranker, aug)
    y = U.argmax(1).astype(np.int64)
    scorer = train12(X.astype(np.float32), y, U, epochs=epochs, seed=seed)
    for rnd in range(dagger):
        Xd, Ud = collect(env, make_sem_ranker(scorer, aug), aug)
        X, U = np.concatenate([X, Xd]), np.concatenate([U, Ud])
        y = U.argmax(1).astype(np.int64)
        scorer = train12(X.astype(np.float32), y, U, epochs=epochs, seed=seed)
        print(f"[s{seed}] DAgger {rnd+1}: {len(y):,} decisions "
              f"[{time.time()-t0:.0f}s]", flush=True)

    r = make_sem_ranker(scorer, aug)
    s = env.run(r, dram_ranker=r)
    dm = s["misses"] - lru_stats["misses"]
    do = s["load_ops"] - lru_stats["load_ops"]
    win = -(A_MS_PER_MISS * dm + B_MS_PER_OP * do + LIVE_RANK_TAX_MS)
    capture = -dm / max(span, 1)
    path = os.path.join(out_dir, f"s{seed}.json")
    scorer.save(path)
    rec = {"seed": seed, "capture": capture, "priced_win_ms": win,
           "misses": s["misses"], "load_ops": s["load_ops"],
           "elapsed_s": round(time.time() - t0)}
    with open(os.path.join(out_dir, f"s{seed}_result.json"), "w") as f:
        json.dump(rec, f, indent=1)
    print(f"[s{seed}] capture={capture:+.1%}  PRICED WIN={win:+.1f}ms "
          f"(stage3 8-feat: +3.6ms mean; bar +100ms)", flush=True)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc1200.jsonl")
    ap.add_argument("--out", default="models/stage5_sem")
    ap.add_argument("--seeds", type=int, nargs="*", default=[0, 1, 2])
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--dagger", type=int, default=1)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    sem = json.load(open(SEM_PATH))
    reqs = [json.loads(l) for l in open(a.trace)]
    results = [run_seed(reqs, sem, s, a.out, a.epochs, a.dagger)
               for s in a.seeds]

    caps = [r["capture"] for r in results]
    wins = [r["priced_win_ms"] for r in results]
    print(f"\n=== STAGE 5 SEM ({len(results)} seeds) ===")
    print(f"capture     mean={np.mean(caps):+.1%}  "
          f"sd={np.std(caps, ddof=1):.1%}  {[f'{c:+.1%}' for c in caps]}")
    print(f"priced win  mean={np.mean(wins):+.1f}ms  "
          f"{[f'{w:+.0f}' for w in wins]}")
    print(f"reference: stage3 8-feature mean +3.6ms; RLOO best +19.5ms; "
          f"bar +100ms")


if __name__ == "__main__":
    main()
