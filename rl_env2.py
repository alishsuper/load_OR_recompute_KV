"""
rl_env2.py -- BatchedCacheEnv: a recency-faithful replay of the tiered cache.

WHY V2 EXISTS. CacheEnv (v1) predicted the wrong SIGN for both learned arms
(-105/-60ms predicted, +109/+90ms measured), and the decision-log diff found
the mechanism: v1 touches blocks ONE AT A TIME in prompt order, so a request's
prefix ages first and the cold end fills with prefix blocks (window block_pos
mean 0.209). The engine touches request/chunk BATCHES and interleaves
concurrent requests, so whole spans age together and the cold end mirrors the
population (live window mean 0.766 vs population 0.709). A policy trained
against v1's prefix-heavy windows degenerates toward LRU on live windows --
which is exactly what both live arms did (hit rates LRU +/- 0.5pp).

WHAT V2 MODELS DIFFERENTLY, all from measurement:

  * INTERLEAVING: round-robin over up to `interleave` in-flight requests
    (default 4 = the engine's --max-num-seqs), one chunk per turn.
  * CHUNK BATCHING: `chunk_blocks`=128 by default -- vLLM's 2,048-token
    chunked-prefill unit, and the live burst size says so: eviction `need`
    p50=127 per ranking call.
  * BATCH RECENCY: a chunk's touches and stores move to MRU together, in
    prompt order, at chunk end -- not block-by-block as the walk proceeds.
  * BURST EVICTION: after each chunk the tier evicts `over` blocks from ONE
    ranking of the coldest max(over*4, window) candidates, mirroring
    bounded_fs_tier._enforce_capacity. The policy interface is therefore a
    RANKER (candidates -> best-evict-first order), not a pick-one agent: live
    the top-~130 of one ranking die together, and v1's pick-one-with-fresh-
    features interface was itself part of the fidelity gap.

DELIBERATE SIMPLIFICATIONS, documented so nobody mistakes them for findings:
  * The GPU front-end stays a per-block LRU (it filters 0.4-6% of touches and
    is not the tier under study).
  * The round-robin schedule is independent of cache state (real chunk timing
    depends on prefill compute; second-order here).
  * Touches and stores share one batch-application point (chunk end). The
    engine touches at lookup and stores at job completion; at chunk
    granularity the distinction is sub-chunk.
  * Pinning is not modelled: measured 0 pinned blocks in the eviction window
    across 2,417 live calls.

VALIDATION TARGETS (from the live decision log, hiloc1200 @ 8.9GB tier):
  window block_pos mean ~0.766   need p50 ~127   LRU hit rate ~28.8%
and the #42 exit test: m_single/m_loo must come out no better than LRU here,
reproducing the live sign.
"""
from __future__ import annotations

import argparse
import json
from collections import OrderedDict, deque

import numpy as np

from rl_agent import Scorer
from rl_env import extract_features_np
from tier_tracker import Tier, TierTracker

_BLOCK_BYTES = 1


class BatchedCacheEnv:
    def __init__(self, requests, *, gpu_blocks: int = 1755,
                 tier_blocks: int, dram_blocks: int, window: int = 256,
                 chunk_blocks: int = 128, interleave: int = 4,
                 lookahead: int = 4):
        self.requests = requests
        self.gpu_blocks = gpu_blocks
        self.tier_blocks = tier_blocks
        self.dram_blocks = dram_blocks
        self.window = window
        self.chunk_blocks = chunk_blocks
        self.interleave = interleave
        self.lookahead = lookahead
        # Prompt-relative provenance, first writer wins -- same rule as
        # TierTracker.on_store and the live BlockProvenance.
        self._prov: dict[str, tuple[int, int]] = {}
        for blocks in requests:
            n = len(blocks)
            for i, k in enumerate(blocks):
                if k not in self._prov:
                    self._prov[k] = (i, n)

    # -- schedule -----------------------------------------------------
    def schedule(self) -> list[tuple[int, int, int]]:
        """Deterministic interleaved chunk order: (req, lo, hi) slices."""
        out: list[tuple[int, int, int]] = []
        active: deque[int] = deque()
        ptr: dict[int, int] = {}
        nxt = 0
        while active or nxt < len(self.requests):
            while len(active) < self.interleave and nxt < len(self.requests):
                active.append(nxt)
                ptr[nxt] = 0
                nxt += 1
            r = active.popleft()
            lo = ptr[r]
            hi = min(lo + self.chunk_blocks, len(self.requests[r]))
            out.append((r, lo, hi))
            ptr[r] = hi
            if hi < len(self.requests[r]):
                active.append(r)
        return out

    # -- replay -------------------------------------------------------
    def run(self, ranker, dram_ranker=None, window_sample_every: int = 1):
        """One episode. `ranker(cands, tracker, needed, qdepth)` returns the
        candidate list best-evict-first; the top `over` are evicted.

        Returns a stats dict; `window_pos` is the per-burst mean prompt
        position of the candidate window -- the number that must land near
        the live 0.766 for v2 to have closed the recency gap.
        """
        sched = self.schedule()
        tracker = TierTracker({Tier.DRAM: max(self.dram_blocks, 1),
                               Tier.SSD: max(self.tier_blocks, 1)})
        gpu: OrderedDict[str, None] = OrderedDict()
        ssd: OrderedDict[str, None] = OrderedDict()
        dram: OrderedDict[str, None] = OrderedDict()
        hits = misses = 0
        needs: list[int] = []
        window_pos: list[float] = []
        prov = self._prov

        # Queue view for the scorer's `needed`/queue_depth features: the next
        # `lookahead` requests that have not started yet, PCR-style.
        started = 0

        def build_needed(first_unstarted: int):
            needed: dict[str, tuple[int, int]] = {}
            wait = self.requests[first_unstarted:first_unstarted + self.lookahead]
            for qpos, req in enumerate(wait):
                for bidx, bh in enumerate(req):
                    if bh not in needed:
                        needed[bh] = (qpos, bidx)
            return needed, len(wait)

        needed, qdepth = build_needed(0)
        needed_at = 0

        for burst_i, (r, lo, hi) in enumerate(sched):
            if r >= started:
                started = r + 1
            if started != needed_at:
                needed, qdepth = build_needed(started)
                needed_at = started

            chunk = self.requests[r][lo:hi]
            batch: list[tuple[str, bool]] = []      # (key, is_store)
            pending: set[str] = set()
            for k in chunk:
                if k in gpu:
                    gpu.move_to_end(k)
                    continue
                gpu[k] = None
                if len(gpu) > self.gpu_blocks:
                    gpu.popitem(last=False)
                if k in ssd or k in pending:
                    hits += 1
                    tracker.lookup(k, record=True, req_id=r)
                    batch.append((k, False))
                else:
                    misses += 1
                    i, n = prov[k]
                    tracker.on_store(k, Tier.SSD, _BLOCK_BYTES, block_idx=i,
                                     req_blocks=n, req_id=r)
                    pending.add(k)
                    batch.append((k, True))

            # BATCH RECENCY: the whole chunk lands at MRU together, prompt
            # order preserved within the batch -- the engine's touch(keys) and
            # store-job semantics, and the crux of the v1/live divergence.
            for k, is_store in batch:
                if is_store or k not in ssd:
                    ssd[k] = None
                ssd.move_to_end(k)
                if k in dram:
                    dram.move_to_end(k)
                else:
                    dram[k] = None
                    tracker.on_store(k, Tier.DRAM, _BLOCK_BYTES)

            # Clairvoyant rankers track replay progress via an optional tick;
            # everything else ignores it. Advanced per chunk, counting every
            # scheduled access, matching how the future positions were built.
            if hasattr(ranker, "tick"):
                ranker.tick(hi - lo)

            # BURST EVICTION, SSD: one ranking, top-`over` die.
            over = len(ssd) - self.tier_blocks
            if over > 0:
                cands = list(ssd)[:max(over * 4, self.window)]
                ordered = ranker(cands, tracker, needed, qdepth)
                needs.append(over)
                if burst_i % window_sample_every == 0:
                    ps = [prov[c][0] / max(prov[c][1] - 1, 1) for c in cands]
                    window_pos.append(float(np.mean(ps)))
                for v in ordered[:over]:
                    ssd.pop(v, None)
                    tracker.on_evict(v, Tier.SSD)
                    if dram.pop(v, None) is not None:   # inclusive hierarchy
                        tracker.on_evict(v, Tier.DRAM)

            # BURST EVICTION, DRAM: LRU unless a ranker is given.
            over_d = len(dram) - self.dram_blocks
            if over_d > 0:
                if dram_ranker is None:
                    for _ in range(over_d):
                        v, _x = dram.popitem(last=False)
                        tracker.on_evict(v, Tier.DRAM)
                else:
                    dcands = list(dram)[:max(over_d * 4, self.window)]
                    for v in dram_ranker(dcands, tracker, needed, qdepth)[:over_d]:
                        if dram.pop(v, None) is not None:
                            tracker.on_evict(v, Tier.DRAM)

        total = hits + misses
        return {"accesses": total, "hits": hits, "misses": misses,
                "hit_rate": hits / max(total, 1),
                "bursts": len(needs),
                "need_p50": int(np.median(needs)) if needs else 0,
                "window_pos": float(np.mean(window_pos)) if window_pos else 0.0}


# -- rankers ----------------------------------------------------------------

def lru_ranker(cands, tracker, needed, qdepth):
    return cands                                    # already coldest-first


def make_scorer_ranker(scorer: Scorer):
    def rank(cands, tracker, needed, qdepth):
        X = extract_features_np(cands, tracker, needed, 0, qdepth)
        order = np.argsort(-scorer(X), kind="stable")
        return [cands[i] for i in order]
    return rank


def make_belady_ranker(env: BatchedCacheEnv):
    """Clairvoyant ranker over v2's OWN interleaved access order.

    next-use must be computed on the schedule v2 actually replays -- reusing
    v1's arrival-sequential future would hand the oracle a subtly wrong
    future. Consumption is positional, mirroring belady_oracle.FutureTrace.
    """
    future: dict[str, deque[int]] = {}
    pos = 0
    for r, lo, hi in env.schedule():
        for k in env.requests[r][lo:hi]:
            future.setdefault(k, deque()).append(pos)
            pos += 1
    clock = {"t": 0}
    INF = float("inf")

    def rank(cands, tracker, needed, qdepth):
        t = clock["t"]

        def nxt(k):
            d = future.get(k)
            while d and d[0] < t:
                d.popleft()
            return d[0] if d else INF
        return sorted(cands, key=lambda k: -nxt(k))

    def tick(n: int):
        clock["t"] += n
    rank.tick = tick
    return rank


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc1200.jsonl")
    ap.add_argument("--tier-blocks", type=int, default=10672)
    ap.add_argument("--dram-blocks", type=int, default=5336)
    ap.add_argument("--models", nargs="*", default=[
        "models/hiloc_capture/s2/single_short100.json",
        "models/hiloc_capture/s2/loo_hiloc1200.json"])
    a = ap.parse_args()

    with open(a.trace) as f:
        reqs = [json.loads(line) for line in f]
    env = BatchedCacheEnv(reqs, tier_blocks=a.tier_blocks,
                          dram_blocks=a.dram_blocks)

    rows = [("lru", env.run(lru_ranker))]
    for m in a.models:
        sc = Scorer.load(m)
        name = m.split("/")[-1].replace(".json", "")
        r = make_scorer_ranker(sc)
        rows.append((name, env.run(r, dram_ranker=r)))
    # Belady's clock is advanced by env.run via the ranker's `tick`, one
    # chunk at a time -- coarser than per-access by at most chunk_blocks,
    # which cannot flip an eviction ordering at 500k-position scale.
    rows.append(("belady", env.run(make_belady_ranker(env))))

    lru_m = rows[0][1]["misses"]
    bel_m = rows[-1][1]["misses"]
    print(f"\nLIVE TARGETS: window_pos~0.766  need_p50~127  lru hit~28.8%\n")
    print(f"{'arm':<18}{'hit%':>7}{'misses':>10}{'capture':>9}"
          f"{'need_p50':>10}{'window_pos':>12}")
    for name, s in rows:
        cap = ((lru_m - s["misses"]) / max(lru_m - bel_m, 1)
               if name != "lru" else 0.0)
        print(f"{name:<18}{s['hit_rate']*100:>6.1f}{s['misses']:>10,}"
              f"{cap:>9.1%}{s['need_p50']:>10}{s['window_pos']:>12.3f}")
    print("\nv1 said m_single +56% / m_loo +39% capture; live said ~0/-9%.")
    print("v2 passes its precursor if the learned arms land near live.")


if __name__ == "__main__":
    main()
