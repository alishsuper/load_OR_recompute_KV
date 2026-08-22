"""Substrate v4: synchronous lookup + store backpressure (bounded_fs_tier)."""
import os, sys, time, unittest
sys.argv = [sys.argv[0]]

import bounded_fs_tier
from bounded_fs_tier import BoundedFileSystemTierManager
from vllm.v1.kv_offload.tiering.base import LookupResult


def _bare(sync="1", cap=None):
    os.environ["RLKV_SYNC_LOOKUP"] = sync
    t = object.__new__(BoundedFileSystemTierManager)
    t._resident = {}
    import threading
    from collections import OrderedDict, Counter
    t._lock = threading.Lock()
    t.stats = {}
    t._sync_lookup = sync == "1"
    t._read_bypass = os.environ.get("RLKV_TIER_READ_BYPASS") == "1"
    t._recent_hits = OrderedDict()
    t._recent_hits_ttl = 60.0
    t._store_backlog_cap = cap if cap is not None else 4 * 1024**3
    t._inflight_store_bytes = 0
    t._synthetic_finished = []
    t._jobs = {}
    t._job_pins = Counter()
    t._block_size = 8 * 1024 * 1024
    return t


class Ctx: req_id = "r1"
class Job:
    def __init__(self, jid, keys):
        self.job_id = jid; self.keys = keys; self.block_ids = list(range(len(keys)))
        self.req_context = Ctx()


class TestSyncLookup(unittest.TestCase):
    def test_hit_miss_never_retry(self):
        t = _bare()
        t._resident["k1"] = None
        self.assertEqual(t.lookup("k1", Ctx()), LookupResult.HIT)
        self.assertEqual(t.lookup("nope", Ctx()), LookupResult.MISS)
        self.assertEqual(t.stats["sync_hits"], 1)
        self.assertEqual(t.stats["sync_misses"], 1)

    def test_hit_pins_against_eviction(self):
        t = _bare()
        t._resident["k1"] = None
        t.lookup("k1", Ctx())
        self.assertTrue(t._pinned("k1", ()))          # fresh hit -> pinned
        t._recent_hits["k1"] = time.monotonic() - 999  # expire
        self.assertFalse(t._pinned("k1", ()))


class TestReadBypassOnSyncPath(unittest.TestCase):
    """Regression for the inert-flag defect of 08-22: bypass_v4 ran with
    RLKV_TIER_READ_BYPASS=1 yet sync_hits == loads == baseline, because the
    flag only lived in the async override. The sync lookup must honour it."""
    def tearDown(self):
        os.environ.pop("RLKV_TIER_READ_BYPASS", None)

    def test_bypass_reports_miss_for_resident_key_and_counts_it(self):
        os.environ["RLKV_TIER_READ_BYPASS"] = "1"
        t = _bare()
        t._resident["k1"] = None
        self.assertEqual(t.lookup("k1", Ctx()), LookupResult.MISS)
        self.assertEqual(t.lookup("absent", Ctx()), LookupResult.MISS)
        self.assertEqual(t.stats["read_bypass_suppressed"], 1)
        self.assertEqual(t.stats.get("sync_hits", 0), 0)   # no hit ever answered
        self.assertFalse(t._pinned("k1", ()))              # and nothing pinned

    def test_flag_off_path_unchanged(self):
        os.environ.pop("RLKV_TIER_READ_BYPASS", None)
        t = _bare()
        t._resident["k1"] = None
        self.assertEqual(t.lookup("k1", Ctx()), LookupResult.HIT)
        self.assertNotIn("read_bypass_suppressed", t.stats)


class TestStoreBackpressure(unittest.TestCase):
    def test_decline_over_cap(self):
        t = _bare(cap=10 * 1024 * 1024)                # 10MB cap
        t._inflight_store_bytes = 20 * 1024 * 1024     # already over
        t.submit_store(Job(7, ["a", "b"]))
        self.assertEqual(t.stats["store_declined_backpressure"], 1)
        self.assertEqual(len(t._synthetic_finished), 1)
        self.assertFalse(t._synthetic_finished[0].success)
        self.assertNotIn(7, t._jobs)                   # never enqueued

    def test_accepts_under_cap_and_releases(self):
        t = _bare(cap=100 * 1024 * 1024)
        calls = []
        # intercept the real enqueue
        BoundedFileSystemTierManager.__mro__  # noqa
        orig = bounded_fs_tier.FileSystemTierManager.submit_store
        bounded_fs_tier.FileSystemTierManager.submit_store = \
            lambda self, jm: calls.append(jm.job_id)
        try:
            t.submit_store(Job(8, ["a", "b"]))         # 16MB
            self.assertEqual(calls, [8])
            self.assertEqual(t._inflight_store_bytes, 16 * 1024 * 1024)
            # simulate completion via the accounting branch
            kind, keys, _ = t._jobs.pop(8)
            with t._lock:
                t._inflight_store_bytes = max(
                    0, t._inflight_store_bytes - len(keys) * t._block_size)
            self.assertEqual(t._inflight_store_bytes, 0)
        finally:
            bounded_fs_tier.FileSystemTierManager.submit_store = orig


if __name__ == "__main__":
    unittest.main()
