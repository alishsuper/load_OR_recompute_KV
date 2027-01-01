"""T292 (2026-12-31): the effect gate's "the levers fit each hit to its predicted wait" check while nothing is on the SSD yet.

The worker weighs a hit only after its lookup at arrival found one of the hit's chunks on the SSD (lmcache_hook/rlkv_prefetch.py,
after_prefetch_lookup: a hit with no disk key is unpinned before the fit). On the tool-agent trace with Mistral-7B the first hit with
an SSD part came at about request 300, so at the 300-request check the workers had answered 270 lookups, found no chunk on the SSD
and weighed nothing, and two arms of the levers were ended there. The reading is a NOTE while the arm is RUNNING, the workers
answered lookups and none found a chunk on the SSD; it stays a FAIL at the END of the arm, for workers that never answered a
lookup, and as soon as one lookup found a chunk on the SSD. Pinned on synthetic serve-log text; the arm names are fixtures."""
import os
import sys
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as eg  # noqa: E402

ARM = "lm_zx1ms_s16b4"
HEAD = ("RLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
        "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\nRLKV: PREFETCH LEVERS ACTIVE -- x\n")
SCHED = ("RLKV-SCHED sched_decisions=4 sched_recompute=0 sched_cut_cpu=3 sched_load_all=1 sched_tie=0 sched_split_missing=0 "
         "sched_p_us=380 sched_rule_us_max=900 sched_rtt_us_max=3000 sched_r_s_mbps=0 sched_r_c_mbps=0\n")
END = "[shutdown] API server: shutdown triggered\n"
LINE = "the levers fit each hit to its predicted wait"


def pf(**kw):
    base = dict(pf_arrivals=319, pf_sent=294, pf_skipped_idle=24, pf_promoted_keys=0, pf_promote_bytes=0, pf_no_room=0, pf_stale=0,
                pf_admit_cpu_only=3, pf_admit_mixed=1, pf_admit_disk_only=0, pf_lookup_us_max=11000, pf_errors=0, pf_admits_seen=307, pf_no_rate=1,
                pf_lookups=270, pf_disk_keys=0, pf_fit_checked=0)
    base.update(kw)
    return "RLKV-PF-STATS " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


def the_line(text, n=300):
    with mock.patch.object(eg, "offered_load", return_value=None):
        _, lines = eg.judge(ARM, text, n, lmcache=True)
    got = [x for x in lines if LINE in x]
    assert len(got) == 1, got
    return got[0]


class NothingOnTheSsdYet(unittest.TestCase):
    def test_a_running_arm_whose_lookups_found_no_chunk_on_the_ssd_is_a_note(self):
        got = the_line(HEAD + SCHED + pf())
        self.assertTrue(got.lstrip().startswith("NOTE"), got)
        for s in ("pf_fit_checked=0", "270 lookup(s) at arrival", "pf_disk_keys=0", "nothing to weigh", "judged at the next check point and at the end of the arm"):
            self.assertIn(s, got)

    def test_the_same_reading_at_the_end_of_the_arm_still_fails(self):
        got = the_line(HEAD + SCHED + pf() + END, n=2000)
        self.assertTrue(got.lstrip().startswith("FAIL"), got)
        self.assertIn("the worker never weighed a hit; the arm is not the levers", got)

    def test_workers_that_never_answered_a_lookup_still_fail(self):
        got = the_line(HEAD + SCHED + pf(pf_lookups=0))
        self.assertTrue(got.lstrip().startswith("FAIL"), got)

    def test_a_chunk_found_on_the_ssd_and_nothing_weighed_still_fails(self):
        got = the_line(HEAD + SCHED + pf(pf_disk_keys=26))
        self.assertTrue(got.lstrip().startswith("FAIL"), got)
        self.assertIn("the arm is not the levers", got)

    def test_a_weighed_hit_passes_as_before(self):
        got = the_line(HEAD + SCHED + pf(pf_disk_keys=26, pf_fit_checked=6))
        self.assertTrue(got.lstrip().startswith("PASS"), got)

    def test_before_300_requests_the_check_is_not_made(self):
        with mock.patch.object(eg, "offered_load", return_value=None):
            _, lines = eg.judge(ARM, HEAD + SCHED + pf(), 200, lmcache=True)
        self.assertEqual([x for x in lines if LINE in x], [])

    def test_the_gate_names_the_run_it_was_written_for_and_the_hook_still_returns_before_the_fit(self):
        src = open(os.path.join(REPO, "tools", "guards", "effect_gate.py")).read()
        self.assertIn("nothing_on_ssd_yet = (not ended) and lk > 0 and dk == 0", src)
        hook = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        a = hook.index("def after_prefetch_lookup(engine, lid, hits):"); b = hook.index("if not disk_keys:", a)
        self.assertLess(b, hook.index('stats["pf_fit_checked"] += 1', b), "a hit with no disk key must leave before any fit is counted")
        self.assertNotIn("pf_fit_checked", hook[a:b], "nothing may be weighed before the disk-key test")


if __name__ == "__main__":
    unittest.main()
