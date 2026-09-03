"""check_pairing's comparability gate: contract tests.

This check exists because checks 1-4 all PASSED on belady_rec_v4 vs bypass_v4c for four days
while those arms sat 14 h apart inside a post-outage window, and an identical config later
re-measured 3,710 ms faster. Alignment is not comparability.

Its dangerous failure is a FALSE PASS -- letting an uncontrolled pair through is exactly the
hole it was built to close. Every test here asserts that a bad pair is caught, and the
degradation path (arms banked before stamping existed) WARNs rather than silently passing.
"""
import json
import os
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)

import check_pairing as cp          # noqa: E402


def arm(tmp, name, epoch, sha="abc123", dirty=False, config=None, n=50):
    """A minimal banked arm with a provenance stamp."""
    p = os.path.join(tmp, f"{name}.json")
    json.dump({
        "summary": {"provenance": {
            "epoch": epoch, "git_sha": sha, "git_dirty": dirty,
            "config": config if config is not None else {"CONCURRENCY": "8"},
        }},
        "results": [{"index": i, "ttft": 1.0, "error": None,
                     "scheduled_at": float(i)} for i in range(n)],
    }, open(p, "w"))
    return p


class ComparabilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.flags = {}

    def flag(self, name, level, msg):
        self.flags[name] = (level, msg)

    def run_check(self, a, b, **kw):
        self.flags = {}
        cp.check_comparability(a, b, self.flag, **kw)
        return self.flags

    # -- the failure this exists to catch -----------------------------------
    def test_arms_days_apart_FAIL(self):
        a = arm(self.tmp, "a", 1_000_000)
        b = arm(self.tmp, "b", 1_000_000 + 4 * 86400)   # 4 days later
        f = self.run_check(a, b)
        self.assertEqual(f["age_gap"][0], "FAIL", f["age_gap"][1])

    def test_same_session_PASS(self):
        a = arm(self.tmp, "a", 1_000_000)
        b = arm(self.tmp, "b", 1_000_000 + 3600)        # 1 h later
        self.assertEqual(self.run_check(a, b)["age_gap"][0], "PASS")

    def test_serving_path_change_between_commits_FAILs(self):
        a = arm(self.tmp, "a", 1000.0, sha="aaa"); b = arm(self.tmp, "b", 1060.0, sha="bbb")
        f = self.run_check(a, b, diff_fn=lambda x, y: ["docs/x.md", "run_baseline.sh"])
        self.assertEqual(f["code_version"][0], "FAIL")
        self.assertIn("run_baseline.sh", f["code_version"][1])

    def test_docs_only_change_between_commits_is_a_NOTE(self):
        """ol44_full vs ol44_gated, 08-27 21:08: stamped 1836712 vs 091de10 because docs,
        runners and tests were committed between their bank times. Same serving code."""
        a = arm(self.tmp, "a", 1000.0, sha="aaa"); b = arm(self.tmp, "b", 1060.0, sha="bbb")
        f = self.run_check(a, b, diff_fn=lambda x, y: ["docs/meetings/x.md", "scripts/new_runner.sh",
                                                        "tests/test_new.py", "data/workload/hiloc4800XL/manifest.json"])
        self.assertEqual(f["code_version"][0], "NOTE")

    def test_undiffable_commits_WARN(self):
        a = arm(self.tmp, "a", 1000.0, sha="aaa"); b = arm(self.tmp, "b", 1060.0, sha="bbb")
        f = self.run_check(a, b, diff_fn=lambda x, y: None)
        self.assertEqual(f["code_version"][0], "WARN")

    def test_dirty_tree_WARNs_even_on_matching_sha(self):
        """A dirty tree means the arm cannot be reproduced from the recorded SHA."""
        a = arm(self.tmp, "a", 1_000_000, sha="aaa", dirty=True)
        b = arm(self.tmp, "b", 1_000_000 + 60, sha="aaa")
        self.assertEqual(self.run_check(a, b)["code_version"][0], "WARN")

    # -- one variable at a time ---------------------------------------------
    def test_exactly_one_config_difference_PASS(self):
        a = arm(self.tmp, "a", 1_000_000, config={"C": "8", "BYPASS": "0"})
        b = arm(self.tmp, "b", 1_000_000 + 60, config={"C": "8", "BYPASS": "1"})
        self.assertEqual(self.run_check(a, b)["one_variable"][0], "PASS")

    def test_two_config_differences_FAIL(self):
        """The capacity confound that voided the first disk sweep was exactly this."""
        a = arm(self.tmp, "a", 1_000_000, config={"C": "8", "BYPASS": "0", "SSD": "1"})
        b = arm(self.tmp, "b", 1_000_000 + 60, config={"C": "8", "BYPASS": "1", "SSD": "2"})
        f = self.run_check(a, b)
        self.assertEqual(f["one_variable"][0], "FAIL")
        self.assertIn("SSD", f["one_variable"][1])

    def test_identical_configs_WARN_as_possible_A_A(self):
        a = arm(self.tmp, "a", 1_000_000, config={"C": "8"})
        b = arm(self.tmp, "b", 1_000_000 + 60, config={"C": "8"})
        self.assertEqual(self.run_check(a, b)["one_variable"][0], "WARN")

    # -- degradation must never be a silent pass ----------------------------
    def test_unstamped_arms_NOTE_not_silent(self):
        p = os.path.join(self.tmp, "old.json")
        json.dump({"summary": {}, "results": [{"index": 0, "ttft": 1.0, "error": None}]},
                  open(p, "w"))
        f = self.run_check(p, p)
        # NOTE, not WARN: every arm banked before stamping existed lacks provenance, so
        # WARNing would make every historical pairing WARN and drain the level of meaning.
        # It must still be REPORTED — silence is the failure mode this guard exists to stop.
        self.assertEqual(f["code_version"][0], "NOTE")
        self.assertEqual(f["one_variable"][0], "NOTE")
        self.assertIn("predates", f["code_version"][1])

    def test_mtime_fallback_is_labelled_inferred(self):
        p = os.path.join(self.tmp, "old.json")
        json.dump({"summary": {}, "results": [{"index": 0, "ttft": 1.0, "error": None}]},
                  open(p, "w"))
        self.assertIn("inferred", self.run_check(p, p)["age_gap"][1])

    def test_unreadable_file_does_not_crash(self):
        bad = os.path.join(self.tmp, "bad.json")
        open(bad, "w").write("{not json")
        f = self.run_check(bad, bad)
        self.assertEqual(f["comparability"][0], "NOTE")


    def test_one_sided_stamp_is_a_note_not_ten_differences(self):
        """ol40_full (unstamped) vs ol40_gated (first stamped arm), 08-27 17:56: the gate
        reported FAIL 'one_variable: 10 config differences'. One side having no record is
        not a config mismatch."""
        a = os.path.join(self.tmp, "a.json")          # no provenance at all (pre-stamp arm)
        json.dump({"summary": {}, "results": [{"index": i, "ttft": 1.0, "error": None,
                                               "scheduled_at": float(i)} for i in range(50)]}, open(a, "w"))
        b = arm(self.tmp, "b", epoch=os.path.getmtime(a) + 60,
                config={"RATE": "0.40", "RLKV_FETCH_GATE_BYTES": "268435456"})
        f = self.run_check(a, b)
        self.assertEqual(f["one_variable"][0], "NOTE")
        self.assertIn("only one arm", f["one_variable"][1])


class SubstrateTest(unittest.TestCase):
    """Check 9: a pair whose arms sit in different substrate states (per-lookup wait) is confounded —
    judged only when the treatment leaves the lookup path alone."""

    def _arm(self, wait_s, n=100, config=None, stamped=True, concurrency=8):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "a.json")
        kv = {} if wait_s is None else {"kv_offload_lookup_async_delay_seconds_sum": wait_s * n,
                                        "kv_offload_lookup_async_delay_seconds_count": n,
                                        "kv_offload_tiering_lookup_async_delay_seconds_sum": 0.0}
        summary = {"kv_offload": kv, "concurrency": concurrency}
        if stamped:
            summary["provenance"] = {"epoch": 1.0, "config": {"RLKV_SCHED_POLICY": "priority", **(config or {})}}
        json.dump({"summary": summary, "results": []}, open(p, "w"))
        return p

    def _run(self, a, b):
        got = {}
        cp.check_substrate(a, b, lambda name, lvl, msg: got.update({name: (lvl, msg)}))
        return got["substrate"]

    def test_the_08_28_gate_pair_is_reported_not_judged(self):
        # T32: a closed-loop gate lowers the faster arm's wait by construction, so the checker reports the ratio and
        # leaves the state judgement to the runner's per-arm same-state guard (an aborted arm never banks).
        lvl, msg = self._run(self._arm(8.1, config={"RLKV_FETCH_GATE_BYTES": "268435456"}), self._arm(15.6))
        self.assertEqual(lvl, "NOTE"); self.assertIn("1.93x", msg); self.assertIn("closed loop", msg); self.assertIn("not judged", msg)

    def test_same_state_gate_twins_pass(self):
        self.assertEqual(self._run(self._arm(7.9), self._arm(8.1, config={"RLKV_FETCH_GATE_BYTES": "268435456"}))[0], "PASS")

    def test_aa_pair_is_judged_and_between_bands_warns_either_order(self):
        self.assertEqual(self._run(self._arm(8.0), self._arm(9.6))[0], "WARN")
        self.assertEqual(self._run(self._arm(9.6), self._arm(8.0))[0], "WARN")

    def test_bypass_treatment_is_a_note_not_a_verdict(self):
        lvl, msg = self._run(self._arm(8.6), self._arm(3.6, config={"RLKV_BYPASS_SSD": "1"}))
        self.assertEqual(lvl, "NOTE"); self.assertIn("2.39x", msg); self.assertIn("RLKV_BYPASS_SSD", msg)

    def test_unstamped_arms_are_a_note_with_the_ratio(self):
        lvl, msg = self._run(self._arm(14.3, stamped=False), self._arm(7.2, stamped=False))
        self.assertEqual(lvl, "NOTE"); self.assertIn("1.99x", msg); self.assertIn("predate", msg)

    def test_open_loop_gate_pair_is_a_note_the_ol44_false_fail(self):
        lvl, msg = self._run(self._arm(5.9, concurrency=0),
                             self._arm(2.5, config={"RLKV_FETCH_GATE_BYTES": "268435456"}, concurrency=0))
        self.assertEqual(lvl, "NOTE"); self.assertIn("2.36x", msg); self.assertIn("open loop", msg)

    def test_open_loop_aa_is_still_judged_and_closed_loop_gate_pairs_too(self):
        self.assertEqual(self._run(self._arm(5.9, concurrency=0), self._arm(9.0, concurrency=0))[0], "FAIL")
        self.assertEqual(self._run(self._arm(8.1, config={"RLKV_FETCH_GATE_BYTES": "268435456"}), self._arm(15.6))[0], "NOTE")

    def test_gate_mode_treatments_are_stamped_and_judged(self):
        import os as _os, sys as _sys
        _sys.path.insert(0, _os.path.join(REPO, "tools")); import provenance
        _os.environ["RLKV_FETCH_GATE_MODE"] = "bandit"; _os.environ["RLKV_FETCH_GATE_ADAPTIVE"] = "1"
        try:
            cfg = provenance.stamp().get("config", {})
        finally:
            del _os.environ["RLKV_FETCH_GATE_MODE"], _os.environ["RLKV_FETCH_GATE_ADAPTIVE"]
        self.assertEqual((cfg.get("RLKV_FETCH_GATE_MODE"), cfg.get("RLKV_FETCH_GATE_ADAPTIVE")), ("bandit", "1"))
        base = {"RLKV_FETCH_GATE_BYTES": "268435456"}
        self.assertEqual(self._run(self._arm(6.9, config=base), self._arm(6.0, config={**base, "RLKV_FETCH_GATE_ADAPTIVE": "1"}))[0], "WARN")
        self.assertEqual(self._run(self._arm(6.0, config={**base, "RLKV_FETCH_GATE_MODE": "adaptive"}),
                                   self._arm(11.0, config={**base, "RLKV_FETCH_GATE_MODE": "bandit"}))[0], "FAIL")

    def test_no_lookups_is_a_note_not_a_verdict(self):
        self.assertEqual(self._run(self._arm(None), self._arm(8.0))[0], "NOTE")

    def test_exact_outer_key_wins_over_the_tiering_substring(self):
        self.assertAlmostEqual(cp.lookup_wait(self._arm(12.5)), 12.5)


if __name__ == "__main__":
    unittest.main()


class OneVariableTreatments(unittest.TestCase):
    """09-03: a gate is ONE treatment (bytes + mode + estimator knobs); a key at its default equals the key absent."""

    def _pair(self, ca, cb):
        import json, tempfile, os as _os
        d = tempfile.mkdtemp(); out = []
        for n, c in (("a", ca), ("b", cb)):
            p = _os.path.join(d, f"{n}.json")
            json.dump({"summary": {"provenance": {"config": c, "git_sha": "abc", "git_dirty": False, "wall_clock": "2026-09-03 10:00:00", "epoch": 1000.0}, "n_requests": 10}, "results": []}, open(p, "w"))
            out.append(p)
        got = {}
        cp.check_comparability(out[0], out[1], lambda name, lvl, msg: got.__setitem__(name, (lvl, msg)), diff_fn=lambda a, b: [])
        return got["one_variable"]

    def test_keep_vs_fixed_gate_is_one_treatment(self):
        lvl, msg = self._pair({"CONCURRENCY": "8"}, {"CONCURRENCY": "8", "RLKV_FETCH_GATE_BYTES": "268435456", "RLKV_FETCH_GATE_MODE": "fixed"})
        self.assertEqual(lvl, "PASS"); self.assertIn("fetch gate", msg)

    def test_fixed_vs_adaptive_is_one_treatment(self):
        lvl, _ = self._pair({"RLKV_FETCH_GATE_BYTES": "268435456", "RLKV_FETCH_GATE_MODE": "fixed"}, {"RLKV_FETCH_GATE_BYTES": "268435456", "RLKV_FETCH_GATE_MODE": "adaptive"})
        self.assertEqual(lvl, "PASS")

    def test_lmcache_gate_bytes_plus_mode_is_one_treatment(self):
        lvl, msg = self._pair({"CONCURRENCY": "8"}, {"CONCURRENCY": "8", "RLKV_LMCACHE_GATE_BYTES": "268435456", "RLKV_LMCACHE_GATE_MODE": "adaptive"})
        self.assertEqual(lvl, "PASS"); self.assertIn("lmcache gate", msg)

    def test_two_unrelated_treatments_still_fail(self):
        lvl, msg = self._pair({"CONCURRENCY": "8"}, {"CONCURRENCY": "8", "RLKV_FETCH_GATE_BYTES": "268435456", "RLKV_STORE_ADMIT_SEEN": "3"})
        self.assertEqual(lvl, "FAIL"); self.assertIn("fetch gate", msg); self.assertIn("store admission", msg)

    def test_a_default_valued_key_is_not_a_difference(self):
        lvl, _ = self._pair({"RLKV_FETCH_GATE_BYTES": "268435456"}, {"RLKV_FETCH_GATE_BYTES": "268435456", "RLKV_FETCH_GATE_MODE": "fixed", "RLKV_FETCH_GATE_HOLD": "1"})
        self.assertEqual(lvl, "WARN")   # identical after normalisation -> the A/A warning, not a difference

    def test_warming_policy_and_its_knobs_are_one_treatment(self):
        lvl, msg = self._pair({"CONCURRENCY": "8"}, {"CONCURRENCY": "8", "RLKV_WARM_ONLINE": "1", "RLKV_WARM_LEAD": "12", "RLKV_WARM_PRIORITY": "-1", "RLKV_WARM_POLICY": "trough"})
        self.assertEqual(lvl, "PASS"); self.assertIn("warming", msg)
        lvl, _ = self._pair({"RLKV_WARM_ONLINE": "1", "RLKV_WARM_LEAD": "12", "RLKV_WARM_PRIORITY": "-1", "RLKV_WARM_POLICY": "qthresh:1"},
                            {"RLKV_WARM_ONLINE": "1", "RLKV_WARM_LEAD": "12", "RLKV_WARM_PRIORITY": "-1", "RLKV_WARM_POLICY": "trough"})
        self.assertEqual(lvl, "PASS")
