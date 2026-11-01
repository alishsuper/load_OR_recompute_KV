"""T21 store admission (write less) — the write-side twin of fetch-or-recompute.

WHY. The tier stores every evicted block and fetches few of them (v9: 777k stores vs 129k loads),
and that write volume destroyed the Kingston: 172.5 TB in 4.9 days = 17.5 DWPD, 71x the drive's
own lifetime rate, with every reliability counter still reading healthy (09-01 ledger). Reuse-gated
admission makes SSD residency something a block earns by being asked for more than once.

These tests pin the contract: OFF by default (nothing changes), the threshold decides, a declined
store reports the same failure upstream as backpressure does, and the sighting table stays bounded.
"""
import os
import sys
import unittest
from collections import Counter, OrderedDict

sys.argv = [sys.argv[0]]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bounded_fs_tier  # noqa: E402
from bounded_fs_tier import BoundedFileSystemTierManager  # noqa: E402
from vllm.v1.kv_offload.tiering.base import LookupResult  # noqa: E402


class Ctx:
    req_id = "r1"


class Job:
    def __init__(self, jid, keys):
        self.job_id = jid
        self.keys = keys
        self.block_ids = list(range(len(keys)))
        self.req_context = Ctx()


def tier(admit=0, track=500000):
    import threading
    t = object.__new__(BoundedFileSystemTierManager)
    t._resident = {}
    t._lock = threading.Lock()
    t.stats = {"loads": 0, "stores": 0, "store_failed": 0, "resident_peak": 0,
               "sync_hits": 0, "sync_misses": 0}
    t._capacity_blocks = None
    t._sync_lookup = True
    t._read_bypass = False
    t._fetch_gate_bytes = 0
    t._inflight_load_bytes = 0
    t._recent_hits = OrderedDict()
    t._recent_hits_ttl = 60.0
    t._store_backlog_cap = 4 * 1024**3
    t._inflight_store_bytes = 0
    t._synthetic_finished = []
    t._jobs = {}
    t._job_pins = Counter()
    t._block_size = 8 * 1024 * 1024
    t._admit_min_seen = admit
    t._admit_track = track
    t._seen = OrderedDict()
    return t


def store(t, jid, keys):
    """Submit a store; return True if it was ADMITTED (reached the real path)."""
    calls = []
    orig = BoundedFileSystemTierManager.__mro__[1].submit_store
    try:
        BoundedFileSystemTierManager.__mro__[1].submit_store = lambda self, j: calls.append(j)
        t.submit_store(Job(jid, keys))
    finally:
        BoundedFileSystemTierManager.__mro__[1].submit_store = orig
    return bool(calls)


class TestDefaultOff(unittest.TestCase):
    def test_off_by_default_stores_everything(self):
        """REGRESSION GUARD: with admission off nothing about the store path changes."""
        t = tier(admit=0)
        for i in range(5):
            self.assertTrue(store(t, i, [f"k{i}"]), f"job {i} was declined with admission OFF")
        self.assertEqual(t.stats.get("store_declined_admission", 0), 0)
        self.assertEqual(t._synthetic_finished, [])

    def test_off_means_no_sighting_bookkeeping(self):
        t = tier(admit=0)
        t.lookup("k1", Ctx())
        self.assertEqual(len(t._seen), 0, "must not pay for tracking when the feature is off")


class TestReuseGate(unittest.TestCase):
    def test_a_key_seen_once_is_declined(self):
        """The unreused block: computed, evicted, never wanted again -- a write for a read
        that never comes."""
        t = tier(admit=2)
        t.lookup("cold", Ctx())                       # the miss that caused it to be computed
        self.assertFalse(store(t, 1, ["cold"]))
        self.assertEqual(t.stats["store_declined_admission"], 1)

    def test_a_key_seen_twice_is_admitted(self):
        t = tier(admit=2)
        t.lookup("hot", Ctx())
        t.lookup("hot", Ctx())
        self.assertTrue(store(t, 1, ["hot"]))
        self.assertEqual(t.stats.get("store_declined_admission", 0), 0)

    def test_misses_count_as_sightings_not_just_hits(self):
        """A miss is still demand -- the engine asked for the block."""
        t = tier(admit=2)
        self.assertEqual(t.lookup("k", Ctx()), LookupResult.MISS)
        self.assertEqual(t.lookup("k", Ctx()), LookupResult.MISS)
        self.assertEqual(t._seen["k"], 2)
        self.assertTrue(store(t, 1, ["k"]))

    def test_any_key_in_the_job_admits_the_run(self):
        """Deliberately permissive: dropping a needed block costs a recompute on the critical
        path, storing an unneeded one costs a write. The measured saving is a LOWER bound."""
        t = tier(admit=2)
        for _ in range(2):
            t.lookup("hot", Ctx())
        t.lookup("cold", Ctx())
        self.assertTrue(store(t, 1, ["cold", "hot", "cold2"]))

    def test_a_job_of_all_cold_keys_is_declined(self):
        t = tier(admit=2)
        for k in ("a", "b", "c"):
            t.lookup(k, Ctx())
        self.assertFalse(store(t, 1, ["a", "b", "c"]))

    def test_higher_threshold_is_stricter(self):
        t = tier(admit=3)
        for _ in range(2):
            t.lookup("k", Ctx())
        self.assertFalse(store(t, 1, ["k"]))
        t.lookup("k", Ctx())
        self.assertTrue(store(t, 2, ["k"]))


class TestUpstreamContract(unittest.TestCase):
    def test_declined_store_reports_failure_the_same_way_backpressure_does(self):
        """Upstream must see a completed-but-failed job, or the store wedges in 'deferred'
        forever (the 4A wedge)."""
        t = tier(admit=2)
        t.lookup("cold", Ctx())
        store(t, 77, ["cold"])
        self.assertEqual(len(t._synthetic_finished), 1)
        res = t._synthetic_finished[0]
        self.assertEqual(res.job_id, 77)
        self.assertFalse(res.success)

    def test_declined_bytes_are_counted_for_verify_by_effect(self):
        t = tier(admit=2)
        t.lookup("cold", Ctx())
        store(t, 1, ["cold", "cold2", "cold3"])
        self.assertEqual(t.stats["store_declined_admission_bytes"], 3 * t._block_size)

    def test_a_declined_store_does_not_pin_keys_or_reserve_bytes(self):
        t = tier(admit=2)
        t.lookup("cold", Ctx())
        store(t, 1, ["cold"])
        self.assertEqual(t._inflight_store_bytes, 0)
        self.assertEqual(t._job_pins.get("cold", 0), 0)
        self.assertNotIn(1, t._jobs)


class TestBounded(unittest.TestCase):
    def test_sighting_table_is_capped_and_evicts_oldest(self):
        t = tier(admit=2, track=10)
        for i in range(50):
            t.lookup(f"k{i}", Ctx())
        self.assertLessEqual(len(t._seen), 10)
        self.assertIn("k49", t._seen)
        self.assertNotIn("k0", t._seen)

    def test_tracked_size_is_reported(self):
        t = tier(admit=2, track=10)
        for i in range(5):
            t.lookup(f"k{i}", Ctx())
        self.assertEqual(t.stats["admit_tracked"], 5)


if __name__ == "__main__":
    unittest.main()
