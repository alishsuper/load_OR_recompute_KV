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


def env_geometry_from_env(defaults: dict | None = None) -> dict:
    """Tier geometry for the offline env, overridable per model family.

    Qwen era (default): gpu 1755 / dram 5336 / tier 10672 blocks.
    Llama-2-7B live config: gpu 4096 / dram 8320 / tier 51200 (MHA, 16-token
    blocks). Set RLKV_ENV_GPU_BLOCKS / RLKV_ENV_DRAM_BLOCKS / RLKV_ENV_TIER_BLOCKS.
    """
    import os
    kw = dict(defaults or dict(gpu_blocks=1755, dram_blocks=5336, tier_blocks=10672))
    for name, key in (("RLKV_ENV_GPU_BLOCKS", "gpu_blocks"),
                      ("RLKV_ENV_DRAM_BLOCKS", "dram_blocks"),
                      ("RLKV_ENV_TIER_BLOCKS", "tier_blocks")):
        v = os.environ.get(name)
        if v:
            kw[key] = int(v)
    return kw


class BatchedCacheEnv:
    def __init__(self, requests, *, gpu_blocks: int = 1755,
                 tier_blocks: int, dram_blocks: int, window: int = 256,
                 chunk_blocks: int = 128, interleave: int = 4,
                 queue_depths=(0, 1, 2, 2, 3, 3, 4, 5, 7), seed: int = 0):
        self.requests = requests
        self.gpu_blocks = gpu_blocks
        self.tier_blocks = tier_blocks
        self.dram_blocks = dram_blocks
        self.window = window
        self.chunk_blocks = chunk_blocks
        self.interleave = interleave
        # Queue depth is SAMPLED from the measured live occupancy distribution
        # (v1's calibration), not held at a constant 4. The constant version
        # overstated the queued feature 3x against the live decision log
        # (0.102 vs 0.032) -- and `queued` is m_single's #2 feature by weight,
        # so v2 was feeding the one high-signal policy three times the
        # look-ahead protection signal the live wiring delivers. That is the
        # measured, sharpened form of the timing hypothesis.
        self.queue_depths = tuple(queue_depths)
        self.seed = seed
        # EMPIRICAL CALIBRATION KNOB, labelled as such. Even with sampled
        # depths, v2's cold windows intersect the queued-needed set 3x more
        # often than live windows do (queued feature 0.101 vs 0.032) -- the
        # idealized schedule makes soon-needed blocks predictably cold, where
        # live concurrency leaves doc-mates of waiting requests recently
        # touched and out of the window. Until that correlation is modelled
        # mechanistically, each needed block is kept with this probability,
        # calibrated to the measured ratio. Set to 1.0 to disable.
        self.needed_keep = 0.32
        # Prompt-relative provenance, first writer wins -- same rule as
        # TierTracker.on_store and the live BlockProvenance.
        # (first_writer_req, idx_in_prompt, prompt_len) -- first writer wins,
        # the same rule as TierTracker.on_store and the live BlockProvenance.
        # The request index is what lets rankers group candidates into RUNS.
        self._prov: dict[str, tuple[int, int, int]] = {}
        for r, blocks in enumerate(requests):
            n = len(blocks)
            for i, k in enumerate(blocks):
                if k not in self._prov:
                    self._prov[k] = (r, i, n)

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
        # Load-operation model for the pricing layer: within one chunk, each
        # maximal contiguous RUN of resident (hit) blocks is one transfer op --
        # the walk a load actually performs. Live, m_single issued +23.7% load
        # ops for +2.3% bytes versus LRU; the pricing layer needs this count or
        # it cannot see fragmentation at all (the original v1 blindness).
        load_ops = 0
        prov = self._prov

        # Queue view for `needed`/queue_depth: depth sampled per burst from
        # the measured occupancy distribution; contents are the next `qdepth`
        # unstarted requests. Cached by (start, depth) since depths repeat.
        import random as _random
        qrng = _random.Random(self.seed)
        started = 0
        _ncache: dict[tuple[int, int], dict] = {}

        def build_needed(first_unstarted: int, depth: int):
            key = (first_unstarted, depth)
            got = _ncache.get(key)
            if got is None:
                got = {}
                wait = self.requests[first_unstarted:first_unstarted + depth]
                for qpos, req in enumerate(wait):
                    for bidx, bh in enumerate(req):
                        if bh not in got and qrng.random() < self.needed_keep:
                            got[bh] = (qpos, bidx)
                _ncache.clear()          # depths repeat but starts advance
                _ncache[key] = got
            return got

        qdepth = qrng.choice(self.queue_depths)
        needed = build_needed(0, qdepth)

        for burst_i, (r, lo, hi) in enumerate(sched):
            if r >= started:
                started = r + 1
            qdepth = qrng.choice(self.queue_depths)
            needed = build_needed(started, qdepth)

            chunk = self.requests[r][lo:hi]
            batch: list[tuple[str, bool]] = []      # (key, is_store)
            pending: set[str] = set()
            prev_hit = False
            for k in chunk:
                if k in gpu:
                    gpu.move_to_end(k)
                    prev_hit = False    # GPU hits never reach the tier's loads
                    continue
                gpu[k] = None
                if len(gpu) > self.gpu_blocks:
                    gpu.popitem(last=False)
                if k in ssd or k in pending:
                    hits += 1
                    if not prev_hit:
                        load_ops += 1   # a new contiguous run of resident blocks
                    prev_hit = True
                    tracker.lookup(k, record=True, req_id=r)
                    batch.append((k, False))
                else:
                    prev_hit = False
                    misses += 1
                    _r, i, n = prov[k]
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
                    ps = [prov[c][1] / max(prov[c][2] - 1, 1) for c in cands]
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
                "load_ops": load_ops,
                "hit_rate": hits / max(total, 1),
                "bursts": len(needs),
                "needs": needs,     # per-burst evicted-prefix length, in ranker
                                    # call order -- the k for PL prefix log-probs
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


def make_block_pcr_ranker():
    """PCR's look-ahead protection at BLOCK granularity -- our historical arm,
    kept so chunk-vs-block fidelity is measurable in one table."""
    def rank(cands, tracker, needed, qdepth):
        unprot = [k for k in cands if k not in needed]
        prot = sorted((k for k in cands if k in needed),
                      key=lambda k: needed[k], reverse=True)
        return unprot + prot
    return rank


def make_chunk_pcr_ranker(env: BatchedCacheEnv):
    """PCR as the paper actually describes technique 1: chunk-granular,
    leaf-only-order eviction with look-ahead protection.

    Quote basis: chunks of 256 tokens (16 blocks; here runs bounded by the
    grouping itself), "eviction is restricted to the leaf nodes of the tree",
    look-ahead over a 4-request window (the env's `lookahead` default). Runs
    are the behavioural equivalent of tree leaves: a contiguous cached prefix
    span can only be trimmed whole from its tail, never punctured -- which is
    the property that makes PCR immune to the fragmentation that cost our
    per-block learned arm 109ms live.

    A run is PROTECTED if ANY member is queue-needed; protected runs are
    evicted last, soonest-needed last of all. Unprotected runs keep coldest
    order. Runs stay intact in the output, so a burst eviction of the top
    `over` trims whole spans -- per-block PCR shatters them.
    """
    prov = env._prov

    def rank(cands, tracker, needed, qdepth):
        runs: list[list[str]] = []
        prev_r, prev_i = object(), None
        for k in cands:
            r, i, _n = prov.get(k, (None, None, 0))
            if r is not None and r == prev_r and prev_i is not None \
                    and i == prev_i + 1:
                runs[-1].append(k)
            else:
                runs.append([k])
            prev_r, prev_i = r, i
        unprot = [run for run in runs
                  if not any(k in needed for k in run)]
        prot = sorted((run for run in runs if any(k in needed for k in run)),
                      key=lambda run: min(needed[k] for k in run if k in needed),
                      reverse=True)
        return [k for run in unprot + prot for k in run]
    return rank


def make_chunk_belady_ranker(env: BatchedCacheEnv):
    """Clairvoyant, run-granular: runs scored by their SOONEST-needed block,
    evicted whole. The v2 twin of the live chunk_belady_oracle arm (-244.7ms,
    load_ops 658 vs 557-565 anchors), which serves as a second HELD-OUT point
    for the pricing exit test."""
    inner = make_belady_ranker(env)
    prov = env._prov

    def rank(cands, tracker, needed, qdepth):
        ordered = inner(cands, tracker, needed, qdepth)   # furthest-first
        rank_of = {k: i for i, k in enumerate(ordered)}
        runs, prev_r, prev_i = [], object(), None
        for k in cands:
            r, i, _n = prov.get(k, (None, None, 0))
            if r is not None and r == prev_r and prev_i is not None                     and i == prev_i + 1:
                runs[-1].append(k)
            else:
                runs.append([k])
            prev_r, prev_i = r, i
        # soonest-needed member decides; furthest such run evicted first
        runs.sort(key=lambda run: max(rank_of[k] for k in run))
        return [k for run in runs for k in run]
    rank.tick = inner.tick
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

    def nxt(k):
        t = clock["t"]
        d = future.get(k)
        while d and d[0] < t:
            d.popleft()
        return d[0] if d else INF

    def rank(cands, tracker, needed, qdepth):
        return sorted(cands, key=lambda k: -nxt(k))

    def tick(n: int):
        clock["t"] += n
    rank.tick = tick
    rank.next_use = nxt     # stage-3 collector reads raw distances for soft targets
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

    rows = [("lru", env.run(lru_ranker)),
            ("pcr_block", env.run(make_block_pcr_ranker())),
            ("pcr_chunk", env.run(make_chunk_pcr_ranker(env)))]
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
    lru_ops = rows[0][1]["load_ops"]
    print(f"{'arm':<18}{'hit%':>7}{'misses':>10}{'capture':>9}"
          f"{'need_p50':>10}{'window_pos':>12}{'ops vs lru':>12}")
    for name, s in rows:
        cap = ((lru_m - s["misses"]) / max(lru_m - bel_m, 1)
               if name != "lru" else 0.0)
        print(f"{name:<18}{s['hit_rate']*100:>6.1f}{s['misses']:>10,}"
              f"{cap:>9.1%}{s['need_p50']:>10}{s['window_pos']:>12.3f}"
              f"{(s['load_ops']/max(lru_ops,1)-1)*100:>+11.1f}%")
    print("\nlive op ratios vs LRU: m_single +23.7%, m_loo -1.6%, belady +23.7%")
    print("v1 said m_single +56% / m_loo +39% capture; live said ~0/-9%.")


if __name__ == "__main__":
    main()
