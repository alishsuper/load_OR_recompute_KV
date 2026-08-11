"""
Tests for BatchedCacheEnv -- the recency-faithful v2 environment.

Each test pins one of the mechanisms v1 got wrong, so a regression here is a
regression to the exact defect that made the simulator predict the wrong sign
for both live arms.
"""
import unittest

from rl_env2 import BatchedCacheEnv, lru_ranker, make_belady_ranker


def blocks(req: str, n: int) -> list[str]:
    return [f"{req}b{i:03d}" for i in range(n)]


class TestSchedule(unittest.TestCase):
    def test_round_robin_interleaves_chunks(self):
        env = BatchedCacheEnv([blocks("r0", 4), blocks("r1", 4)],
                              gpu_blocks=0, tier_blocks=100, dram_blocks=50,
                              chunk_blocks=2, interleave=2)
        self.assertEqual(env.schedule(),
                         [(0, 0, 2), (1, 0, 2), (0, 2, 4), (1, 2, 4)])

    def test_interleave_one_is_sequential(self):
        env = BatchedCacheEnv([blocks("r0", 3), blocks("r1", 3)],
                              gpu_blocks=0, tier_blocks=100, dram_blocks=50,
                              chunk_blocks=2, interleave=1)
        self.assertEqual(env.schedule(),
                         [(0, 0, 2), (0, 2, 3), (1, 0, 2), (1, 2, 3)])

    def test_schedule_is_deterministic(self):
        reqs = [blocks(f"r{i}", 7) for i in range(5)]
        env = BatchedCacheEnv(reqs, gpu_blocks=0, tier_blocks=100,
                              dram_blocks=50, chunk_blocks=3, interleave=3)
        self.assertEqual(env.schedule(), env.schedule())


class TestBatchRecency(unittest.TestCase):
    """THE v1 DEFECT. Per-block touches age a request's prefix first; batch
    recency ages the chunk together, so interleaved chunks -- not prefixes --
    reach the cold end."""

    def test_interleaved_cold_end_mixes_requests(self):
        env = BatchedCacheEnv([blocks("r0", 4), blocks("r1", 4)],
                              gpu_blocks=0, tier_blocks=100, dram_blocks=100,
                              chunk_blocks=2, interleave=2)
        order = []
        real_run = env.run

        def spy(cands, tracker, needed, qd):
            return cands
        env.run(spy)
        # No eviction pressure, so inspect via a fresh run with capacity 6:
        # after all 8 stores the coldest two evicted must be r0's FIRST CHUNK
        # (the oldest batch), not r0's whole prefix interleaved with r1's.
        evicted = []

        def recording(cands, tracker, needed, qd):
            evicted.extend(cands[:2])
            return cands
        env2 = BatchedCacheEnv([blocks("r0", 4), blocks("r1", 4)],
                               gpu_blocks=0, tier_blocks=6, dram_blocks=6,
                               chunk_blocks=2, interleave=2)
        env2.run(recording)
        self.assertEqual(evicted[:2], ["r0b000", "r0b001"],
                         "coldest batch should be r0's first CHUNK, whole")

    def test_conservation(self):
        reqs = [blocks("r0", 10), blocks("r0", 10), blocks("r1", 10)]
        env = BatchedCacheEnv(reqs, gpu_blocks=0, tier_blocks=100,
                              dram_blocks=50, chunk_blocks=4, interleave=2)
        s = env.run(lru_ranker)
        self.assertEqual(s["hits"] + s["misses"], s["accesses"])
        self.assertEqual(s["accesses"], 30)
        # Request 1 repeats r0's keys (10 hits); request 2 brings 10 new keys.
        self.assertEqual(s["misses"], 20)

    def test_gpu_front_end_filters(self):
        reqs = [blocks("r0", 4), blocks("r0", 4)]
        env = BatchedCacheEnv(reqs, gpu_blocks=100, tier_blocks=50,
                              dram_blocks=25, chunk_blocks=4, interleave=1)
        s = env.run(lru_ranker)
        # Second pass hits the GPU cache and never reaches the tier.
        self.assertEqual(s["accesses"], 4)


class TestBurstEviction(unittest.TestCase):
    def test_evicts_exactly_the_overshoot_in_ranker_order(self):
        reqs = [blocks("r0", 8)]
        seen = {}

        def reversing(cands, tracker, needed, qd):
            seen["cands"] = list(cands)
            return list(reversed(cands))      # evict the HOTTEST first
        env = BatchedCacheEnv(reqs, gpu_blocks=0, tier_blocks=6,
                              dram_blocks=6, chunk_blocks=8, interleave=1)
        s = env.run(reversing)
        self.assertEqual(s["bursts"], 1)
        self.assertEqual(s["need_p50"], 2)     # 8 stored - 6 capacity
        # Ranker got the coldest-first window and its order was obeyed:
        # reversed means the newest blocks died.
        self.assertEqual(seen["cands"][0], "r0b000")

    def test_inclusive_ssd_eviction_removes_dram_copy(self):
        reqs = [blocks("r0", 8), blocks("r0", 8)]
        env = BatchedCacheEnv(reqs, gpu_blocks=0, tier_blocks=6,
                              dram_blocks=6, chunk_blocks=8, interleave=1)
        s = env.run(lru_ranker)
        # r0b000/r0b001 were SSD-evicted after pass 1; pass 2 must MISS them
        # (an un-removed DRAM copy would have produced phantom hits).
        self.assertEqual(s["misses"], 8 + 2)


class TestBeladyRanker(unittest.TestCase):
    def test_never_again_evicted_before_needed_again(self):
        # r0's blocks recur in pass 2; "solo" blocks never recur.
        reqs = [blocks("r0", 4) + blocks("solo", 4), blocks("r0", 4)]
        env = BatchedCacheEnv(reqs, gpu_blocks=0, tier_blocks=6,
                              dram_blocks=6, chunk_blocks=8, interleave=1)
        s = env.run(make_belady_ranker(env))
        # Belady evicts the 2 overshoot from the solo (never-again) blocks,
        # so pass 2 of r0 is all hits: misses = first-pass 8 only.
        self.assertEqual(s["misses"], 8)

        s_lru = env.run(lru_ranker)
        # LRU evicts coldest = r0's first chunk... whole chunk batching puts
        # r0+solo in ONE batch (chunk_blocks=8), so LRU evicts r0b000, r0b001
        # -> two extra misses in pass 2.
        self.assertEqual(s_lru["misses"], 10)


if __name__ == "__main__":
    unittest.main()
