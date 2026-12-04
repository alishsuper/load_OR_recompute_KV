"""tools/drive/drive_case.py (T120, 2026-09-22): the one page that answers "can we still use this drive?".

WHY THESE TESTS EXIST. This page is meant to be put in front of the advisor to justify buying a drive, so the way it can fail is
not a crash -- it is being WRONG in a direction that costs money or costs weeks. Two directions, both pinned here:

  * saying REPLACE about a working drive. The strongest temptation is the endurance rating: the Crucial sits at 99 % of its
    600 TBW today and is byte-for-byte as fast as the day it was installed. The rating is a warranty term, and this project has
    already watched a drive collapse at 9 % of its rating (the Kingston, 08-30). So `past the rating` must NEVER, alone, produce
    a REPLACE -- test_the_rating_alone_never_says_replace is the test this file exists for.
  * saying KEEP about a dead one. Each hard counter must fire on its own, and the performance tier must fire on the shape the
    rule states (two failures, >= 12 h apart) and not on a single bad afternoon.

The rule itself was proposed on 09-21, before any tier had fired, which is what makes it evidence rather than an argument; these
tests are what stop it drifting afterwards.
"""
import datetime as dt
import json
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)

import drive_case as dc  # noqa: E402

HOUR = 3600
DAY = 24 * HOUR
NOW = 1790000000


def smart_row(t=NOW, **kw):
    """A healthy archived SMART row; keywords override one counter at a time."""
    r = {"t": t, "iso": dt.datetime.fromtimestamp(t).isoformat(), "dev": "nvme1n1",
         "pct_used": 58, "spare": 99, "spare_thresh": 5, "media_errors": 0, "critical_warning": 0,
         "unsafe_shutdowns": 36, "power_on_hours": 242, "data_units_written": 1163093281,
         "tb_written": 595.50, "temp_c": 62}
    r.update(kw)
    return r


def probe(t, passed):
    return {"t": t, "path": "p%d.csv" % t, "p25": 1.24, "mean": 1.25, "p75": 1.27,
            "slow": 0.0, "n": 34, "passed": passed, "is_baseline": False}


class TheRuleKeepsAWorkingDrive(unittest.TestCase):
    def test_a_healthy_drive_is_kept(self):
        state, why, _ = dc.verdict([smart_row()], [probe(NOW, True)], [], 600)
        self.assertEqual(state, "KEEP", why)

    def test_the_rating_alone_never_says_replace(self):
        """THE test. Today's drive is at 99 % of rating, passes its probe, and must not be replaced on that basis."""
        for tb in (595.5, 600.0, 900.0, 5000.0):
            state, why, f = dc.verdict([smart_row(tb_written=tb)], [probe(NOW, True)], [], 600)
            self.assertNotEqual(state, "REPLACE", "%.1f TB of 600 produced REPLACE: %s" % (tb, why))
            if tb >= 600:
                self.assertEqual(state, "WATCH", why)
                self.assertTrue(f["supporting"][0], "past the rating should still be REPORTED")

    def test_one_bad_afternoon_is_not_a_replacement(self):
        """A single probe failure is a reason to probe again, not to buy: the rule asks for two, >= 12 h apart."""
        state, why, _ = dc.verdict([smart_row()], [probe(NOW - DAY, True), probe(NOW, False)], [], 600)
        self.assertEqual(state, "WATCH", why)

    def test_two_failures_inside_twelve_hours_do_not_fire(self):
        """Back-to-back failures can be one bad state of the host; the rule wants the second after TRIM and an idle period."""
        state, why, _ = dc.verdict([smart_row()], [probe(NOW - 3 * HOUR, False), probe(NOW, False)], [], 600)
        self.assertNotEqual(state, "REPLACE", why)

    def test_a_drive_with_no_record_at_all_is_not_condemned(self):
        state, why, _ = dc.verdict([], [], [], 600)
        self.assertEqual(state, "KEEP", why)


class TheRuleCondemnsADeadOne(unittest.TestCase):
    def test_each_hard_counter_fires_on_its_own(self):
        for field, bad in (("critical_warning", 1), ("media_errors", 3), ("spare", 10), ("pct_used", 100)):
            state, why, _ = dc.verdict([smart_row(**{field: bad})], [probe(NOW, True)], [], 600)
            self.assertEqual(state, "REPLACE", "%s = %s did not fire: %s" % (field, bad, why))
            self.assertIn(field, why)

    def test_the_hard_counters_do_not_fire_one_step_early(self):
        for field, ok in (("spare", 11), ("pct_used", 99), ("media_errors", 0), ("critical_warning", 0)):
            state, _, _ = dc.verdict([smart_row(**{field: ok})], [probe(NOW, True)], [], 600)
            self.assertEqual(state, "KEEP", "%s = %s fired early" % (field, ok))

    def test_two_failures_twelve_hours_apart_replace_the_drive(self):
        state, why, _ = dc.verdict([smart_row()], [probe(NOW - 13 * HOUR, False), probe(NOW, False)], [], 600)
        self.assertEqual(state, "REPLACE", why)
        self.assertIn("probe", why)

    def test_a_hard_counter_beats_a_passing_probe(self):
        """The drive can still be fast while its own controller reports it is failing; the counters win."""
        state, why, _ = dc.verdict([smart_row(media_errors=1)], [probe(NOW, True)] * 3, [], 600)
        self.assertEqual(state, "REPLACE", why)

    def test_the_latest_smart_row_is_the_one_judged(self):
        old, new = smart_row(t=NOW - DAY, media_errors=0), smart_row(t=NOW, media_errors=5)
        state, _, _ = dc.verdict([new, old], [probe(NOW, True)], [], 600)      # deliberately out of order
        self.assertEqual(state, "REPLACE")


class VoidedProbes(unittest.TestCase):
    """10-05 (the user's word). The 10-04 22:08 probe ran on top of 361 GB of residue -- the drive 85 % full -- and failed; the
    same drive passed at its registered footprint thirteen hours later. With the 09-24 failure the tool counted two and
    printed REPLACE. A probe that did not measure the registered condition is kept on record and NOT counted."""

    def test_a_voided_failure_is_not_counted_by_the_rule(self):
        bad = dict(probe(NOW, False), void="ran at 85 % fill")
        state, why, f = dc.verdict([smart_row()], [probe(NOW - 251 * HOUR, False), bad], [], 600)
        self.assertNotEqual(state, "REPLACE", why)
        self.assertFalse(f["performance"][0]); self.assertIn("1 probe failure(s)", f["performance"][1])

    def test_two_real_failures_still_replace_the_drive_whatever_is_voided_beside_them(self):
        bad = dict(probe(NOW - 5 * HOUR, False), void="ran at 85 % fill")
        state, why, _ = dc.verdict([smart_row()], [probe(NOW - 30 * HOUR, False), bad, probe(NOW, False)], [], 600)
        self.assertEqual(state, "REPLACE", why)

    def test_a_failure_the_drive_recovered_from_is_not_the_first_of_two(self):
        # 11-03: 09-24 FAIL, passes, 10-30 FAIL, PASS 12 minutes later, passes -- the page printed FIRED; the drive was working
        probes = [probe(NOW - 900 * HOUR, False), probe(NOW - 800 * HOUR, True), probe(NOW - 100 * HOUR, False), probe(NOW - 99.8 * HOUR, True), probe(NOW, True)]
        state, why, f = dc.verdict([smart_row()], probes, [], 600)
        self.assertFalse(f["performance"][0], f["performance"][1]); self.assertIn("each passed again afterwards", f["performance"][1])

    def test_two_failures_in_a_row_fire_the_tier(self):
        state, why, f = dc.verdict([smart_row()], [probe(NOW - 40 * HOUR, True), probe(NOW - 20 * HOUR, False), probe(NOW, False)], [], 600)
        self.assertTrue(f["performance"][0]); self.assertEqual(state, "REPLACE", why)

    def test_a_voided_probe_stays_on_the_page_with_its_reason(self):
        rec = {"serial": "TESTSERIAL", "model": "CT1000P5PSSD8", "tbw": 600, "device": "/dev/nvme1n1"}
        probes = [probe(NOW - 251 * HOUR, False), dict(probe(NOW - 13 * HOUR, False), void="ran at 85 % fill"), probe(NOW, True)]
        state, why, f = dc.verdict([smart_row()], probes, [], 600)
        page = dc.render("crucial", rec, [smart_row()], probes, None, [], (), state, why, f)
        self.assertIn("VOID (fail)", page)
        self.assertIn("kept on record, not counted by the rule: ran at 85 % fill", page)
        self.assertNotIn("Verdict: **REPLACE**", page)

    def test_the_list_is_read_from_the_tracked_file_and_a_missing_file_voids_nothing(self):
        self.assertEqual(dc.voided_probes("/nonexistent/file.json"), {})
        real = dc.voided_probes()
        self.assertIn("22333AE0D6F7_1791122930.csv", real)
        self.assertIn("85 % full", real["22333AE0D6F7_1791122930.csv"])
        self.assertEqual(len(real), 1, "one probe is voided; a second entry needs its own reason and the user's word")

    def test_a_probe_is_never_voided_for_failing(self):
        with open(dc.VOIDED) as fh:
            doc = json.load(fh)
        self.assertIn("never because it failed", doc["_what"])
        for name, rec in doc["probes"].items():
            self.assertTrue(rec.get("why") and rec.get("voided_by") and rec.get("when"), name)


class VoidedArms(unittest.TestCase):
    def test_voided_arms_raise_a_watch_but_do_not_replace_alone(self):
        state, why, f = dc.verdict([smart_row()], [probe(NOW, True)], ["lm_a1", "lm_a2"], 600)
        self.assertEqual(state, "WATCH", why)
        self.assertTrue(f["consequence"][0])

    def test_one_voided_arm_is_not_enough(self):
        state, _, f = dc.verdict([smart_row()], [probe(NOW, True)], ["lm_a1"], 600)
        self.assertEqual(state, "KEEP")
        self.assertFalse(f["consequence"][0])


class TheSlope(unittest.TestCase):
    def test_burn_is_read_over_the_span_not_between_neighbours(self):
        rows = [smart_row(t=NOW, tb_written=500.0), smart_row(t=NOW + 2 * DAY, tb_written=520.0)]
        rate, span = dc.burn(rows)
        self.assertAlmostEqual(rate, 10.0, places=6)
        self.assertAlmostEqual(span, 2.0, places=6)

    def test_one_reading_gives_no_slope(self):
        rate, span = dc.burn([smart_row()])
        self.assertIsNone(rate, "a single reading must not be turned into a rate -- that is the whole reason for the archive")


class ThePage(unittest.TestCase):
    def setUp(self):
        self.rec = {"serial": "TESTSERIAL", "model": "CT1000P5PSSD8", "tbw": 600, "device": "/dev/nvme1n1"}

    def page(self, smart, probes, voids, fracs=(), base=None):
        state, why, f = dc.verdict(smart, probes, voids, self.rec["tbw"])
        return dc.render("crucial", self.rec, smart, probes, base, voids, fracs, state, why, f), state

    def test_it_renders_with_nothing_on_disk_at_all(self):
        page, state = self.page([], [], [])
        self.assertIn("Verdict: **KEEP**", page)
        self.assertIn("No SMART archived yet", page)

    def test_it_renders_the_real_shape_and_states_the_verdict_first(self):
        page, state = self.page([smart_row()], [probe(NOW, True)], [], [("22", 18, 0.0, 1073.0)])
        self.assertLess(page.index("Verdict"), page.index("## 1."), "the verdict must come before the evidence")
        self.assertIn("595.50 TB written of a 600 TBW rating (99 %)", page)
        self.assertIn("never a trigger alone", page)

    def test_the_untrustworthy_counter_is_flagged_not_used(self):
        """595.50 TB against 242 power-on hours is 684 MB/s forever; the page must say so rather than quietly divide."""
        page, _ = self.page([smart_row()], [probe(NOW, True)], [])
        self.assertIn("not trustworthy", page)
        self.assertIn("242 power-on hours", page)

    def test_a_single_smart_reading_is_not_rendered_as_a_rate(self):
        page, _ = self.page([smart_row()], [probe(NOW, True)], [])
        self.assertNotIn("TB/day", page)
        self.assertIn("a trend needs a week", page)

    def test_an_unreadable_probe_does_not_sink_the_page(self):
        bad = {"t": NOW, "path": "x.csv", "error": "no steady windows"}
        page, state = self.page([smart_row()], [probe(NOW - DAY, True), bad], [])
        self.assertIn("unreadable", page)
        self.assertEqual(state, "KEEP", "an unreadable probe is not a failed probe")

    def test_it_never_tells_the_reader_to_ration_writes(self):
        """The user's standing rule: the drive exists to be spent; the only question is when to stop."""
        page, _ = self.page([smart_row()], [probe(NOW, True)], [])
        for phrase in ("reduce writes", "ration", "write less", "slow down the"):
            if phrase == "ration":
                self.assertIn("never rationed", page)
            else:
                self.assertNotIn(phrase, page.lower())


class ItReadsTheRealRepo(unittest.TestCase):
    def test_the_registry_has_the_tier_with_a_serial_and_a_rating(self):
        rec = dc.drive_record("crucial")
        self.assertTrue(rec.get("serial"))
        self.assertTrue(rec.get("tbw"))

    def test_an_unknown_drive_is_refused_rather_than_guessed(self):
        with self.assertRaises(SystemExit):
            dc.drive_record("whatever_we_buy_next")

    def test_it_does_not_reimplement_the_gate_s_device_resolution(self):
        """sar names are not identity; drive_gate.tier_days already reads the tier as whichever name was busy that day."""
        with open(os.path.join(REPO, "tools", "drive", "drive_case.py")) as fh:
            src = fh.read()
        self.assertIn("dg.tier_days", src)
        self.assertNotIn("slow_fraction(", src.split("def slow_fractions")[1].split("def ")[0])

    def test_it_runs_end_to_end_on_this_machine(self):
        self.assertEqual(dc.main(["--quiet"]), 0)


if __name__ == "__main__":
    unittest.main()
