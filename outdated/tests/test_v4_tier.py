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
    t.stats = {"loads": 0, "stores": 0, "store_failed": 0, "resident_peak": 0}
    t._capacity_blocks = None      # capacity enforcement is not what these test
    t._sync_lookup = sync == "1"
    t._read_bypass = os.environ.get("RLKV_TIER_READ_BYPASS") == "1"
    t._fetch_gate_bytes = int(os.environ.get("RLKV_FETCH_GATE_BYTES", "0"))
    t._inflight_load_bytes = 0
    # 08-31: this hand-built fixture predates the adaptive gate (08-28), whose completion path feeds the
    # load-rate window on every finished load. Production sets these unconditionally in __init__
    # (bounded_fs_tier.py: self._load_rate = LoadRateWindow(...)); the fixture must too, or
    # get_finished_jobs raises AttributeError here and nowhere else.
    from bounded_fs_tier import LoadRateWindow
    t._load_rate = LoadRateWindow(2.0)
    t._fetch_gate_adaptive = False
    t._fetch_gate_wait_s = 0.5
    t._fetch_gate_cap_lo = 64 * 1024**2
    t._fetch_gate_cap_hi = 2 * 1024**3
    t._recent_hits = OrderedDict()
    t._recent_hits_ttl = 60.0
    t._store_backlog_cap = cap if cap is not None else 4 * 1024**3
    t._inflight_store_bytes = 0
    t._synthetic_finished = []
    t._jobs = {}
    t._job_pins = Counter()
    t._block_size = 8 * 1024 * 1024
    # 09-01: same trap as the adaptive-gate one above -- T21's store admission adds attributes that
    # production sets unconditionally in __init__, so this fixture must set them too or lookup()
    # and submit_store() raise AttributeError here and nowhere else. Default OFF = store everything.
    t._admit_min_seen = int(os.environ.get("RLKV_STORE_ADMIT_SEEN", "0"))
    t._admit_track = 500000
    t._seen = OrderedDict()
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


class TestCongestionGatedFetch(unittest.TestCase):
    """The method claim: serve a tier hit only while the load path is quiet.

    Measured motivation (per-tier accounting, Llama MHA 08-24): serving every
    hit buys p50 -1.77s and sells p95 +33.9s. The gate keeps the median win and
    drops the tail cost by recomputing while transfers are backed up.
    """
    def tearDown(self):
        os.environ.pop("RLKV_FETCH_GATE_BYTES", None)

    def test_hit_served_when_load_path_quiet(self):
        os.environ["RLKV_FETCH_GATE_BYTES"] = str(256 * 1024**2)
        t = _bare()
        t._resident["k1"] = None
        t._inflight_load_bytes = 0
        self.assertEqual(t.lookup("k1", Ctx()), LookupResult.HIT)
        self.assertEqual(t.stats.get("fetch_gate_deferred", 0), 0)

    def test_hit_deferred_to_recompute_when_congested(self):
        os.environ["RLKV_FETCH_GATE_BYTES"] = str(256 * 1024**2)
        t = _bare()
        t._resident["k1"] = None
        t._inflight_load_bytes = 300 * 1024**2      # over the cap
        self.assertEqual(t.lookup("k1", Ctx()), LookupResult.MISS)
        self.assertEqual(t.stats["fetch_gate_deferred"], 1)
        self.assertEqual(t.stats["sync_misses"], 1)
        self.assertFalse(t._pinned("k1", ()))       # deferred hit is not pinned

    def test_gate_off_by_default_always_fetches(self):
        os.environ.pop("RLKV_FETCH_GATE_BYTES", None)
        t = _bare()
        t._resident["k1"] = None
        t._inflight_load_bytes = 10 * 1024**3       # hugely congested
        self.assertEqual(t.lookup("k1", Ctx()), LookupResult.HIT)
        self.assertNotIn("fetch_gate_deferred", t.stats)

    def test_absent_key_still_misses_under_gate(self):
        os.environ["RLKV_FETCH_GATE_BYTES"] = str(1)
        t = _bare()
        t._inflight_load_bytes = 10 * 1024**2
        self.assertEqual(t.lookup("absent", Ctx()), LookupResult.MISS)
        self.assertEqual(t.stats.get("fetch_gate_deferred", 0), 0)  # not a deferral

    def test_inflight_load_bytes_accounted_and_released(self):
        from unittest import mock
        t = _bare()
        t._block_size = 8 * 1024**2
        # The parent's submit_load hands the job to a worker pool; the gate only
        # cares about the byte accounting our override adds around it.
        with mock.patch.object(bounded_fs_tier.FileSystemTierManager,
                               "submit_load", lambda *a, **k: None):
            t.submit_load(Job(11, ["a", "b"]))
        self.assertEqual(t._inflight_load_bytes, 16 * 1024**2)
        class R:
            job_id = 11; success = True
        t._synthetic_finished = [R()]
        with mock.patch.object(bounded_fs_tier.FileSystemTierManager,
                               "get_finished_jobs", lambda *a, **k: []):
            list(t.get_finished_jobs())
        self.assertEqual(t._inflight_load_bytes, 0)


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
