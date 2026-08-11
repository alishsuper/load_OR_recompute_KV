"""Tests for the live Belady oracle arm.

The load-bearing test is `test_matches_validated_simulator`: it drives the REAL
`BeladyOracle.rank_eviction` through a cache simulation and demands the same
miss count as `sim_tier_bound.belady_misses`, which was itself checked against
exhaustive brute-force optimal on 400 random traces. That chains the live
policy to a known-correct reference instead of to my own reasoning about it.

The second concern is the silent failure: if the recorded trace lands in a
different key space than the replay run, nothing raises -- the oracle just
misses every lookup and behaves as LRU. `TestBlindness` pins the detector.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from collections import OrderedDict
from unittest import mock

import belady_oracle
from belady_oracle import (INF, ArrivalObserver, BeladyOracle, FutureTrace,
                           check_trace_alignment, load_trace)
from sim_tier_bound import belady_misses, lru_misses
from tier_tracker import Tier, TierTracker


class FakeRequest:
    def __init__(self, req_id, hashes):
        self.request_id = req_id
        self.block_hashes = hashes


def make_oracle(trace):
    belady_oracle.TRACE = trace
    return BeladyOracle(TierTracker({Tier.DRAM: 16}))


def oracle_misses(seq, cap):
    """Replay `seq` through a cache whose victims come from the real policy."""
    trace = FutureTrace([[k] for k in seq])
    policy = make_oracle(trace)
    cache: OrderedDict[str, None] = OrderedDict()
    misses = 0
    for k in seq:
        # The access happens now, so its own position leaves the future first.
        trace.consume([k])
        if k in cache:
            cache.move_to_end(k)
            continue
        misses += 1
        if len(cache) >= cap:
            victim = policy.rank_eviction(Tier.DRAM, candidates=list(cache))[0]
            del cache[victim]
        cache[k] = None
    return misses


class TestFutureTrace(unittest.TestCase):
    def tearDown(self):
        belady_oracle.TRACE = None

    def test_next_use_is_the_first_remaining_position(self):
        t = FutureTrace([["a", "b"], ["a"]])
        self.assertEqual(t.next_use("a"), 0)
        t.consume(["a", "b"])
        self.assertEqual(t.next_use("a"), 2)
        self.assertEqual(t.next_use("b"), INF)

    def test_unknown_key_is_never_used_again(self):
        t = FutureTrace([["a"]])
        self.assertEqual(t.next_use("zz"), INF)
        self.assertEqual(t.unknown, 1)

    def test_underrun_counted_when_accessed_more_than_recorded(self):
        t = FutureTrace([["a"]])
        t.consume(["a"])
        t.consume(["a"])
        self.assertEqual(t.underrun, 1)

    def test_recognition_separates_absent_from_exhausted(self):
        """The distinction a false alarm on the first probe was built on: a
        key with no future left is RECOGNISED, just uninformative."""
        t = FutureTrace([["a"]])
        t.consume(["a"])
        t.next_use("a")                 # in the trace, future spent
        t.next_use("never-recorded")    # genuinely absent
        self.assertEqual((t.known, t.exhausted, t.unknown), (0, 1, 1))
        self.assertAlmostEqual(t.recognition(), 0.5)
        self.assertAlmostEqual(t.informed(), 0.0)

    def test_lookup_does_not_create_trace_entries(self):
        """_future is a defaultdict; using [] instead of .get() would make
        every unknown key register itself and `unknown` unreachable."""
        t = FutureTrace([["a"]])
        t.next_use("ghost")
        t.next_use("ghost")
        self.assertEqual(t.unknown, 2)
        self.assertEqual(t.exhausted, 0)


class TestRanking(unittest.TestCase):
    def tearDown(self):
        belady_oracle.TRACE = None

    def test_evicts_furthest_next_use_first(self):
        # "soon" is used at position 3, "later" at 4, "never" not again.
        t = FutureTrace([["soon", "later", "never"], ["soon"], ["later"]])
        t.consume(["soon", "later", "never"])
        policy = make_oracle(t)
        order = policy.rank_eviction(Tier.DRAM,
                                     candidates=["soon", "later", "never"])
        self.assertEqual(order, ["never", "later", "soon"])

    def test_ties_keep_caller_lru_order(self):
        """Where the oracle knows nothing it must degrade to LRU, not to an
        arbitrary permutation -- otherwise a blind run looks like a policy."""
        t = FutureTrace([["x"]])
        policy = make_oracle(t)
        cands = ["c1", "c2", "c3"]          # none in the trace: all INF
        self.assertEqual(policy.rank_eviction(Tier.DRAM, candidates=cands),
                         cands)

    def test_no_trace_falls_back_to_caller_order(self):
        belady_oracle.TRACE = None
        policy = BeladyOracle(TierTracker({Tier.DRAM: 4}))
        cands = ["a", "b", "c"]
        self.assertEqual(policy.rank_eviction(Tier.DRAM, candidates=cands),
                         cands)

    def test_prefetch_prefers_soonest_and_skips_unknown(self):
        t = FutureTrace([["a", "b"], ["b"], ["a"]])
        t.consume(["a", "b"])
        policy = make_oracle(t)
        out = policy.rank_prefetch(["a", "b", "unknown"], max_blocks=3)
        self.assertEqual(out, ["b", "a"])   # b at 2, a at 3, unknown dropped


class TestMatchesSimulator(unittest.TestCase):
    """The live policy must reproduce the validated offline optimum."""

    def tearDown(self):
        belady_oracle.TRACE = None

    def test_matches_validated_simulator(self):
        import random
        rng = random.Random(1234)
        for trial in range(60):
            n_keys = rng.randint(3, 12)
            seq = [f"k{rng.randrange(n_keys)}" for _ in range(rng.randint(10, 60))]
            cap = rng.randint(1, max(1, n_keys - 1))
            with self.subTest(trial=trial, cap=cap, n=len(seq)):
                self.assertEqual(oracle_misses(seq, cap),
                                 belady_misses(seq, cap))

    def test_beats_lru_where_there_is_headroom(self):
        """Guards against a 'correct' oracle that is accidentally just LRU."""
        # Classic LRU-hostile pattern: a loop one block larger than the cache.
        seq = [f"k{i % 5}" for i in range(60)]
        self.assertLess(oracle_misses(seq, 4), lru_misses(seq, 4))


class TestBlindness(unittest.TestCase):
    """A key-space mismatch must be loud, because it is indistinguishable from
    a policy null in the TTFT numbers."""

    def tearDown(self):
        belady_oracle.TRACE = None

    def test_alignment_check_flags_a_blind_oracle(self):
        t = FutureTrace([["a", "b"]])
        belady_oracle.TRACE = t
        for _ in range(100):
            t.next_use("key-from-another-run")
        ok, msg = check_trace_alignment()
        self.assertFalse(ok)
        self.assertIn("ORACLE BLIND", msg)

    def test_alignment_check_passes_when_aligned(self):
        t = FutureTrace([["a", "b"]])
        belady_oracle.TRACE = t
        t.next_use("a")
        t.next_use("b")
        ok, _ = check_trace_alignment()
        self.assertTrue(ok)

    def test_low_reuse_is_not_mistaken_for_blindness(self):
        """REGRESSION. The first version of this check tested how many ranked
        blocks had a future and fired ORACLE BLIND on a healthy probe: at
        15-38% reuse most blocks are touched once, so a working oracle reports
        mostly-exhausted lookups. Only ABSENT keys indicate a mismatch."""
        t = FutureTrace([[f"k{i}"] for i in range(100)])
        belady_oracle.TRACE = t
        for i in range(100):
            t.consume([f"k{i}"])
        for i in range(100):
            t.next_use(f"k{i}")          # all exhausted, none absent
        self.assertAlmostEqual(t.informed(), 0.0)
        ok, msg = check_trace_alignment()
        self.assertTrue(ok, msg)

    def test_underrun_alone_trips_the_alarm(self):
        """A mismatch shows up on the consume path first, and that path is the
        sharper test because a healthy pair must score exactly zero there."""
        t = FutureTrace([["a"]])
        belady_oracle.TRACE = t
        for _ in range(50):
            t.consume(["key-from-another-run"])
        t.next_use("a")
        ok, msg = check_trace_alignment()
        self.assertFalse(ok)
        self.assertIn("underrun_rate", msg)

    def test_no_ranking_yet_is_not_a_failure(self):
        belady_oracle.TRACE = FutureTrace([["a"]])
        ok, _ = check_trace_alignment()
        self.assertTrue(ok)


class TestArrivalObserver(unittest.TestCase):
    def tearDown(self):
        belady_oracle.TRACE = None

    def test_records_and_reloads_round_trip(self):
        obs = ArrivalObserver()
        path = os.path.join(tempfile.mkdtemp(), "trace.jsonl")
        obs._out = open(path, "w")
        obs._observe(FakeRequest("r1", [b"\xaa\xbb", b"\xcc\xdd"]))
        obs._observe(FakeRequest("r2", [b"\xaa\xbb"]))
        obs._out.close()

        trace = load_trace(path)
        self.assertEqual(trace.total_requests, 2)
        self.assertEqual(trace.total_positions, 3)
        self.assertEqual(trace.next_use("aabb"), 0)
        self.assertEqual(trace.next_use("ccdd"), 1)

    def test_repeat_request_id_is_not_double_counted(self):
        """vLLM calls add_request again for streaming continuations
        (scheduler.py:2121); consuming those blocks twice would corrupt the
        future for every later decision."""
        trace = FutureTrace([["aabb"], ["aabb"]])
        belady_oracle.TRACE = trace
        obs = ArrivalObserver()
        obs._observe(FakeRequest("r1", [b"\xaa\xbb"]))
        obs._observe(FakeRequest("r1", [b"\xaa\xbb"]))
        self.assertEqual(obs.replayed, 1)
        obs._on_free(FakeRequest("r1", []))
        self.assertEqual(trace.consumed, 1)

    def test_inflight_blocks_stay_maximally_protected(self):
        """THE REGRESSION THAT INVALIDATED THE l200 ORACLE ARM.

        Between arrival and completion a request's blocks are needed NOW. If
        the future is spent at arrival they instead report their NEXT use,
        which under concurrency is thousands of positions away, and the oracle
        evicts blocks the in-flight requests are about to demand.
        """
        # Trace keys are hex of the raw BlockHash, so build both from the same
        # bytes -- a mismatch here makes the test pass for the wrong reason.
        HOT, COLD = b"\x01\x01", b"\x02\x02"
        hot, cold = HOT.hex(), COLD.hex()
        # `hot` is used by request 0 (position 0) and again by request 1.
        trace = FutureTrace([[hot, cold], [hot]])
        belady_oracle.TRACE = trace
        obs = ArrivalObserver()
        policy = BeladyOracle(TierTracker({Tier.DRAM: 4}))

        obs._observe(FakeRequest("r0", [HOT, COLD]))
        # r0 has arrived but not finished: its blocks must look imminent.
        self.assertEqual(trace.next_use(hot), 0)
        self.assertEqual(trace.next_use(cold), 1)
        # ...so neither is a better victim than a block with no future.
        self.assertEqual(
            policy.rank_eviction(Tier.DRAM,
                                 candidates=[hot, cold, "unused"])[0],
            "unused")

        obs._on_free(FakeRequest("r0", []))
        # Now r0 is done: `hot` advances to request 1, `cold` is never again
        # and becomes the first thing to go.
        self.assertEqual(trace.next_use(hot), 2)
        self.assertEqual(trace.next_use(cold), INF)
        self.assertEqual(
            policy.rank_eviction(Tier.DRAM, candidates=[hot, cold])[0], cold)

    def test_free_without_observe_is_harmless(self):
        belady_oracle.TRACE = FutureTrace([["a"]])
        obs = ArrivalObserver()
        obs._on_free(FakeRequest("never-seen", []))
        self.assertEqual(obs.freed, 0)
        self.assertEqual(belady_oracle.TRACE.consumed, 0)

    def test_double_free_consumes_once(self):
        K = b"\x0a\x0b"
        trace = FutureTrace([[K.hex()], [K.hex()]])
        belady_oracle.TRACE = trace
        obs = ArrivalObserver()
        obs._observe(FakeRequest("r0", [K]))
        obs._on_free(FakeRequest("r0", []))
        obs._on_free(FakeRequest("r0", []))
        self.assertEqual(obs.freed, 1)
        self.assertEqual(trace.consumed, 1)
        self.assertEqual(trace.underrun, 0)

    def test_inflight_overflow_releases_the_oldest(self):
        """A request that never reaches _free_request would otherwise protect
        its blocks forever."""
        K = b"\x0c\x0d"
        trace = FutureTrace([[K.hex()]] * 4)
        belady_oracle.TRACE = trace
        obs = ArrivalObserver()
        with mock.patch.object(belady_oracle, "_INFLIGHT_MAX", 2):
            for i in range(4):
                obs._observe(FakeRequest(f"r{i}", [K]))
        self.assertEqual(len(obs._inflight), 2)
        self.assertEqual(obs.dropped, 2)
        self.assertEqual(trace.consumed, 2)
        self.assertEqual(trace.underrun, 0)

    def test_request_without_hashes_is_counted_not_crashed(self):
        obs = ArrivalObserver()
        obs._observe(FakeRequest("r1", []))
        self.assertEqual(obs.no_hashes, 1)

    def test_install_refuses_record_and_replay_together(self):
        with mock.patch.dict(os.environ, {"RLKV_TRACE_OUT": "/tmp/a",
                                          "RLKV_TRACE_IN": "/tmp/b"}):
            with self.assertRaises(ValueError):
                ArrivalObserver().install()

    def test_install_is_a_noop_without_either_var(self):
        """The hook sits on the engine's arrival path; it must not be paid for
        by runs that do not use it."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("RLKV_TRACE_OUT", "RLKV_TRACE_IN")}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(ArrivalObserver().install())


class TestKeySpace(unittest.TestCase):
    def test_agrees_with_adapter_key_mapping(self):
        """The oracle keys off Request.block_hashes (no group suffix); the
        adapter keys off OffloadKey (block hash + 4-byte group id). They must
        land on the same string or the oracle never matches a candidate --
        the exact bug that made PCR silently degenerate to LRU in Phase 1."""
        import rlkv_engine_ext
        block_hash = b"\x01\x02\x03\x04\x05\x06\x07\x08"
        offload_key = block_hash + (0).to_bytes(4, "big")
        self.assertEqual(
            belady_oracle._key_to_str(block_hash),
            rlkv_engine_ext.PolicyBackedCachePolicy._k(offload_key))

    def test_scheduler_free_request_still_exists(self):
        """The completion hook the corrected clock depends on. If vLLM renames
        it, install() raises rather than silently reverting to the
        consume-at-arrival behaviour that invalidated the l200 oracle arm."""
        from vllm.v1.core.sched.scheduler import Scheduler
        self.assertTrue(hasattr(Scheduler, "_free_request"),
                        "Scheduler._free_request is gone -- the oracle's "
                        "clock has no completion signal")

    def test_registered_in_make_policy(self):
        import baselines
        belady_oracle.TRACE = None
        policy = baselines.make_policy("belady_oracle",
                                       TierTracker({Tier.DRAM: 4}))
        self.assertIsInstance(policy, BeladyOracle)

    def test_unknown_policy_error_lists_the_instrument(self):
        import baselines
        with self.assertRaises(ValueError) as cm:
            baselines.make_policy("nope", TierTracker({Tier.DRAM: 4}))
        self.assertIn("belady_oracle", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class TestChunkBeladyOracle(unittest.TestCase):
    """Evicting RUNS rather than blocks. Exists because per-block scoring
    shattered prefixes live -- +23.7% load operations for +2.3% bytes -- and
    cost 109ms of TTFT despite a BETTER hit rate than LRU."""

    def _tracker(self, spec):
        """spec: {key: (req_id, block_idx)}; provenance is what defines a run."""
        from tier_tracker import Tier, TierTracker
        tr = TierTracker({Tier.SSD: 1 << 20})
        for k, (req, idx) in spec.items():
            tr.on_store(k, Tier.SSD, 1, block_idx=idx, req_blocks=8, req_id=req)
        return tr

    def test_adjacent_blocks_of_one_request_form_a_run(self):
        import belady_oracle as bo
        tr = self._tracker({"a": ("r0", 0), "b": ("r0", 1), "c": ("r0", 2)})
        runs = bo.ChunkBeladyOracle(tr)._runs(["a", "b", "c"])
        self.assertEqual(runs, [["a", "b", "c"]])

    def test_a_gap_breaks_the_run(self):
        import belady_oracle as bo
        tr = self._tracker({"a": ("r0", 0), "b": ("r0", 1), "d": ("r0", 5)})
        runs = bo.ChunkBeladyOracle(tr)._runs(["a", "b", "d"])
        self.assertEqual(runs, [["a", "b"], ["d"]])

    def test_different_requests_never_share_a_run(self):
        """Adjacent indices from DIFFERENT requests are not contiguous in any
        transfer -- treating them as one run would invent adjacency."""
        import belady_oracle as bo
        tr = self._tracker({"a": ("r0", 0), "b": ("r1", 1)})
        self.assertEqual(bo.ChunkBeladyOracle(tr)._runs(["a", "b"]),
                         [["a"], ["b"]])

    def test_unknown_provenance_degrades_to_per_block(self):
        from tier_tracker import Tier, TierTracker
        import belady_oracle as bo
        tr = TierTracker({Tier.SSD: 1 << 20})
        self.assertEqual(bo.ChunkBeladyOracle(tr)._runs(["x", "y"]),
                         [["x"], ["y"]])

    def test_run_is_scored_by_its_SOONEST_needed_block(self):
        """The whole point. Scoring a run by its max next-use would evict it
        because one member is cold while another is needed imminently -- the
        fragmentation mistake in a different costume."""
        import belady_oracle as bo
        tr = self._tracker({"a": ("r0", 0), "b": ("r0", 1),
                            "c": ("r1", 0), "d": ("r1", 1)})
        # run(a,b) has a block needed at 1; run(c,d) soonest is 50.
        bo.TRACE = _FakeTrace({"a": 1, "b": 900, "c": 50, "d": 60})
        try:
            out = bo.ChunkBeladyOracle(tr).rank_eviction(Tier.SSD,
                                                         ["a", "b", "c", "d"])
        finally:
            bo.TRACE = None
        self.assertEqual(out, ["c", "d", "a", "b"],
                         "run containing an imminently-needed block evicted first")

    def test_runs_stay_together_in_the_output(self):
        import belady_oracle as bo
        tr = self._tracker({"a": ("r0", 0), "b": ("r0", 1),
                            "c": ("r1", 0), "d": ("r1", 1)})
        bo.TRACE = _FakeTrace({"a": 10, "b": 11, "c": 20, "d": 21})
        try:
            out = bo.ChunkBeladyOracle(tr).rank_eviction(Tier.SSD,
                                                         ["a", "b", "c", "d"])
        finally:
            bo.TRACE = None
        for pair in (("a", "b"), ("c", "d")):
            i, j = out.index(pair[0]), out.index(pair[1])
            self.assertEqual(abs(i - j), 1, f"run {pair} was split")

    def test_no_trace_returns_candidates_unchanged(self):
        """Same degradation contract as the block oracle: without a trace it is
        LRU order, not an arbitrary permutation."""
        import belady_oracle as bo
        tr = self._tracker({"a": ("r0", 0), "b": ("r0", 1)})
        bo.TRACE = None
        self.assertEqual(bo.ChunkBeladyOracle(tr).rank_eviction(Tier.SSD,
                                                                ["a", "b"]),
                         ["a", "b"])


class _FakeTrace:
    def __init__(self, m):
        self._m = m
    def next_use(self, k):
        return self._m.get(k, float("inf"))
