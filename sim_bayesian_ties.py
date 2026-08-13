"""
Offline replay: does the Bayesian predictor's score actually distinguish the
blocks it is asked to rank?

WHY OFFLINE. The 2GB sweep showed bayesian_reuse differing from LRU by 90
evictions out of 34,625 (0.26%). The hypothesis was that within the coldest
256-block window nearly every candidate has the same hit count, so the Beta
posteriors tie and the stable sort falls back to LRU order. Testing that needs
no GPU: it is a property of the score function and the workload's reuse
structure, both of which reproduce on CPU.

FIDELITY. This drives the REAL `PolicyBackedCachePolicy` from rlkv_engine_ext
with the real `BayesianReusePredictor`, at the real capacity (2,340 blocks),
over the real workload's block structure. Only vLLM is replaced. Block hashes
are prefix-chained exactly as vLLM chains them (a block's identity depends on
every token before it), so the reuse/repetition structure — the only thing that
matters here — is preserved. Keys carry the 4-byte group suffix that real
OffloadKeys carry, so the adapter's key-space handling is exercised too.

Usage: PYTHONPATH=. .venv/bin/python3 sim_bayesian_ties.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter

os.environ.setdefault("RLKV_POLICY", "bayesian_reuse")

BLOCK_TOKENS = 16
# Overridable so Llama-phase traces hash with the Llama tokenizer --
# a Qwen-tokenized trace of a Llama workload has wrong block
# boundaries everywhere and fails silently.
MODEL = os.environ.get("RLKV_TRACE_TOKENIZER", "Qwen/Qwen2.5-7B-Instruct")


def block_keys(token_ids: list[int]) -> list[bytes]:
    """Prefix-chained block hashes, mirroring vLLM's block identity."""
    keys, parent = [], b""
    for i in range(0, len(token_ids) - BLOCK_TOKENS + 1, BLOCK_TOKENS):
        chunk = token_ids[i:i + BLOCK_TOKENS]
        parent = hashlib.blake2b(
            parent + b",".join(str(t).encode() for t in chunk),
            digest_size=8).digest()
        # 4-byte group suffix: real OffloadKeys carry one, and the adapter
        # strips it. Include it so the simulation exercises that path.
        keys.append(parent + (0).to_bytes(4, "big"))
    return keys


def load_traces(path: str, limit: int | None) -> list[list[bytes]]:
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL)
    traces = []
    with open(path) as f:
        for line in f:
            if limit is not None and len(traces) >= limit:
                break
            prompt = json.loads(line)["prompt"]
            traces.append(block_keys(tok(prompt)["input_ids"]))
    return traces


class RankProbe:
    """Wraps rank_eviction to record how much resolution the score has."""

    def __init__(self, policy):
        self.policy = policy
        self._inner = policy.rank_eviction
        self.calls = 0
        self.distinct_scores = Counter()   # distinct score values per call
        self.window_sizes = []
        self.hit_buckets = Counter()       # bucket() of candidates' hit counts
        self.raw_hits = Counter()          # raw hit counts of candidates
        self.reordered = 0                 # calls where order != LRU order
        policy.rank_eviction = self  # type: ignore[method-assign]

    def __call__(self, tier, candidates=None):
        cands = list(candidates) if candidates is not None else None
        out = self._inner(tier, candidates=cands)
        if cands:
            self.calls += 1
            self.window_sizes.append(len(cands))
            if out != cands:
                self.reordered += 1
            # Score-resolution stats only apply to a policy that has a score;
            # LRU is included as the control arm and has none.
            score = getattr(self.policy, "reuse_probability", None)
            if score is not None:
                self.distinct_scores[len({score(c) for c in cands})] += 1
                for c in cands:
                    info = self.policy.tracker.get(c)
                    h = info.hits if info is not None else 0
                    self.raw_hits[min(h, 5)] += 1
                    self.hit_buckets[self.policy._bucket(h)] += 1
        return out


def run(traces: list[list[bytes]], capacity: int, evict_batch: int):
    import rlkv_engine_ext

    class FakeBlock:
        def __init__(self, i):
            self.block_id = i
            self.ref_cnt = 0

    pol = rlkv_engine_ext.PolicyBackedCachePolicy(capacity)
    # policy=none is the pure-LRU control: the adapter skips ranking entirely.
    probe = RankProbe(pol.policy) if pol.policy is not None else None

    bid = 0
    for trace in traces:
        for key in trace:
            if key in pol.blocks:
                pol.touch([key], None)
                continue
            while len(pol.blocks) >= capacity:
                n = min(evict_batch, len(pol.evictable_blocks))
                if n == 0 or pol.evict(n, set()) is None:
                    break
            pol.insert(key, FakeBlock(bid))
            bid += 1
    return pol, probe


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests",
                    default="data/workload/short100/requests.jsonl")
    ap.add_argument("--capacity", type=int, default=2340,
                    help="2GB DRAM tier = 2,340 blocks (the sweep config)")
    ap.add_argument("--evict-batch", type=int, default=8,
                    help="sweep averaged 34,625/4,480 = 7.7 blocks per call")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    traces = load_traces(args.requests, args.limit)
    total = sum(len(t) for t in traces)
    uniq = len({k for t in traces for k in t})
    print(f"requests={len(traces)} block-touches={total} unique={uniq} "
          f"reuse={1 - uniq / total:.1%}")
    print(f"capacity={args.capacity} blocks ({args.capacity / uniq:.1%} of "
          f"unique set)\n")

    pol, probe = run(traces, args.capacity, args.evict_batch)
    s = pol.stats
    print(f"evict_calls={s['evict_calls']} evicted={s['evicted']} "
          f"regret={s['regret']} "
          f"regret_rate={s['regret'] / max(s['evicted'], 1):.3f} "
          f"inserts={s['inserts']} touches={s['touches']}\n")

    if probe is None:
        print("policy=none -- no ranking to probe (pure LRU control)")
        return
    print(f"rank_eviction calls: {probe.calls}")
    if not probe.calls:
        print("no ranking happened -- nothing to conclude")
        return
    print(f"  calls whose output differs from LRU order: {probe.reordered} "
          f"({probe.reordered / probe.calls:.1%})")
    avg_w = sum(probe.window_sizes) / len(probe.window_sizes)
    print(f"  mean window size: {avg_w:.0f} candidates")
    print("  DISTINCT SCORE VALUES per call "
          "(1 = every candidate tied = pure LRU fallback):")
    for k in sorted(probe.distinct_scores):
        n = probe.distinct_scores[k]
        print(f"    {k:>3} distinct: {n:>7} calls ({n / probe.calls:>6.1%})")
    tot = sum(probe.raw_hits.values())
    print("  candidate hit counts (capped at 5):")
    for k in sorted(probe.raw_hits):
        n = probe.raw_hits[k]
        print(f"    hits={k}{'+' if k == 5 else ' '}: {n:>9} ({n / tot:>6.1%})")
    print("  candidate class buckets:")
    for k in sorted(probe.hit_buckets):
        n = probe.hit_buckets[k]
        print(f"    bucket {k}: {n:>9} ({n / tot:>6.1%})")


if __name__ == "__main__":
    main()
