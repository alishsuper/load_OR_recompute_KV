"""T290 (2026-12-23): the effect gate's and the arm verdict's "is the preload acting" checks when no request waits BY CONSTRUCTION.

The preload is asked for a request that will wait. With no more clients than running slots none does, and the five checks that
want a preload counter above zero (lookups at arrival, promoted chunks, a promotion reaching an admission, hits weighed, full-rate
samples) would stop a correct arm. They read a zero as a NOTE only when BOTH hold: the runner declared the load
(logs/.offered_load_<arm>: peak <= slots) and the arm's own counters agree (arrivals counted, at most 10 % sent a lookup). Pinned
here on synthetic serve-log text: the exemption, and each way it must NOT apply -- no declaration, more clients than slots, the
counters contradicting the declaration, an arrival hook that counted nothing. The arm names are fixtures (lm_zx...)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as eg  # noqa: E402
import arm_verdict  # noqa: E402

ARM = "lm_zx1vs_s4b4"
# no TERM TIMERS banner: with it a running arm with no SSD load yet is excused by another rule (12-03), and these tests are about this one
HEAD = ("RLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
        "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\nRLKV: PREFETCH LEVERS ACTIVE -- x\nRLKV: PREFETCH FULL RATE ACTIVE -- x\n")
SCHED = ("RLKV-SCHED sched_decisions=280 sched_recompute=90 sched_cut_cpu=20 sched_load_all=170 sched_tie=5 sched_split_missing=3 "
         "sched_p_us=380 sched_rule_us_max=900 sched_rtt_us_max=3000 sched_r_s_mbps=900 sched_r_c_mbps=0\n")
FIVE = ("the scheduler looked up at arrival", "the workers promoted disk chunks into the CPU tier", "prefetched requests admitted with a CPU-resident hit",
        "the levers fit each hit to its predicted wait", "the full promotion rate is measured")


def pf(**kw):
    base = dict(pf_arrivals=2000, pf_sent=0, pf_skipped_idle=2000, pf_promoted_keys=0, pf_promote_bytes=0, pf_no_room=0, pf_stale=0,
                pf_admit_cpu_only=0, pf_admit_mixed=0, pf_admit_disk_only=0, pf_lookup_us_max=0, pf_errors=0, pf_admits_seen=2000, pf_no_rate=0,
                pf_fit_checked=0, pf_full_samples=0)
    base.update(kw)
    return "RLKV-PF-STATS " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


ACTING = dict(pf_sent=1890, pf_skipped_idle=110, pf_promoted_keys=12000, pf_promote_bytes=9000000000, pf_admit_cpu_only=640, pf_fit_checked=1600, pf_full_samples=700)


def judge(text, declared, n=2000):
    with mock.patch.object(eg, "offered_load", return_value=declared):
        return eg.judge(ARM, text, n, lmcache=True)


def lines_of(lines, what):
    return [x for x in lines if what in x]


class TheDeclaration(unittest.TestCase):
    def test_read_from_the_runners_marker(self):
        d = tempfile.mkdtemp(); m = os.path.join(d, "m")
        with open(m, "w") as fh:
            fh.write("peak=4 slots=4 sched=data/sched/stoch_a_w4.json\n")
        self.assertEqual(eg.offered_load(ARM, marker=m), (4, 4))
        with open(m, "w") as fh:
            fh.write("peak=32 slots=4 sched=x\n")
        self.assertEqual(eg.offered_load(ARM, marker=m), (32, 4))

    def test_absent_or_unreadable_is_no_declaration(self):
        d = tempfile.mkdtemp(); m = os.path.join(d, "m")
        self.assertIsNone(eg.offered_load(ARM, marker=m))
        for junk in ("", "peak=four slots=4", "peak=4", "slots=4 peak=4"):
            with open(m, "w") as fh:
                fh.write(junk)
            self.assertIsNone(eg.offered_load(ARM, marker=m), junk)

    def test_the_runner_writes_the_line_the_gate_reads(self):
        with open(os.path.join(REPO, "experiments", "client_count_sweep", "run_client_count_sweep.sh")) as fh:
            run = fh.read()
        self.assertIn('echo "peak=$LEVEL slots=$MNS sched=$SCHED" > "logs/.offered_load_${ARM}"', run)
        with mock.patch.object(eg.os.path, "join", side_effect=os.path.join) as j:
            eg.offered_load("lm_zx1vs_s4b4")
        self.assertIn(mock.call("logs", ".offered_load_lm_zx1vs_s4b4"), j.call_args_list)


class NoRequestWaitsByConstruction(unittest.TestCase):
    def test_the_five_checks_are_notes_not_failures(self):
        for sent in (0, 60, 200):                                   # none, 3 % (the 2-client stretches of the 12-17 logs), exactly a tenth
            v, lines = judge(HEAD + SCHED + pf(pf_sent=sent, pf_skipped_idle=2000 - sent), (4, 4))
            for what in FIVE:
                got = lines_of(lines, what)
                self.assertTrue(got, (what, lines))
                self.assertFalse([x for x in got if "FAIL" in x], (sent, got))
            self.assertFalse([x for x in lines if "FAIL" in x and "pf_" in x], lines)
            self.assertTrue(lines_of(lines, "the offered load: at most 4 client(s) for 4 running slot(s)"), lines)
        v, lines = judge(HEAD + SCHED + pf(), (4, 4))
        for what in FIVE:
            self.assertTrue([x for x in lines_of(lines, what) if "declared by the runner" in x and "not judged" in x], (what, lines))

    def test_fewer_clients_than_slots_too(self):
        v, lines = judge(HEAD + SCHED + pf(), (2, 4))
        self.assertFalse([x for x in lines if "FAIL" in x and "pf_" in x], lines)

    def test_also_at_the_live_check_at_300_requests(self):
        v, lines = judge(HEAD + SCHED + pf(pf_arrivals=310, pf_skipped_idle=310, pf_admits_seen=310), (4, 4), n=300)
        self.assertFalse([x for x in lines if "FAIL" in x and "pf_" in x], lines)

    def test_counters_above_zero_still_pass_as_they_did(self):
        v, lines = judge(HEAD + SCHED + pf(pf_sent=150, pf_skipped_idle=1850, pf_promoted_keys=40, pf_admit_cpu_only=9, pf_fit_checked=12, pf_full_samples=3), (4, 4))
        for what in FIVE:
            self.assertTrue([x for x in lines_of(lines, what) if "PASS" in x], (what, lines))


class WhereItMustNotApply(unittest.TestCase):
    def fails(self, text, declared, needle="pf_sent=0"):
        v, lines = judge(text, declared)
        self.assertEqual(v, "FAIL", lines)
        self.assertTrue([x for x in lines if "FAIL" in x and needle in x], lines)
        self.assertFalse(lines_of(lines, "not judged"), lines)
        return lines

    def test_no_declaration_is_judged_as_before(self):
        self.fails(HEAD + SCHED + pf(), None)

    def test_more_clients_than_slots_is_judged_as_before(self):
        for peak in (8, 16, 32):
            self.fails(HEAD + SCHED + pf(), (peak, 4))
            self.fails(HEAD + SCHED + pf(**{**ACTING, "pf_promoted_keys": 0}), (peak, 4), "pf_promoted_keys=0")

    def test_a_declaration_the_counters_contradict(self):
        """Declared at most 4 for 4, but 45 % of the arrivals were sent a lookup: requests DID wait, so a preload that moved nothing fails."""
        lines = self.fails(HEAD + SCHED + pf(pf_sent=900, pf_skipped_idle=1100), (4, 4), "pf_promoted_keys=0")
        self.assertTrue(lines_of(lines, "judged as every preload arm"), lines)
        self.fails(HEAD + SCHED + pf(pf_sent=201, pf_skipped_idle=1799), (4, 4), "pf_promoted_keys=0")          # just above a tenth

    def test_an_arrival_hook_that_counted_nothing(self):
        """No arrival counted: the hook is not installed or not alive. The declaration does not excuse an inert treatment."""
        self.fails(HEAD + SCHED + pf(pf_arrivals=0, pf_skipped_idle=0), (4, 4))
        text = HEAD + SCHED + "RLKV-PF-STATS pf_sent=0 pf_promoted_keys=0 pf_admit_cpu_only=0\n"                    # no arrivals counter at all
        self.fails(text, (4, 4))

    def test_at_16_clients_an_acting_arm_passes_and_carries_no_note_of_it(self):
        v, lines = judge(HEAD + SCHED + pf(**ACTING), (16, 4))
        self.assertFalse([x for x in lines if "FAIL" in x and "pf_" in x], lines)
        self.assertFalse(lines_of(lines, "offered load"), lines)
        v0, lines0 = judge(HEAD + SCHED + pf(**ACTING), None)
        self.assertEqual(lines, lines0, "a declaration above the slots changes no line of the judgement")

    def test_a_control_is_not_excused(self):
        ctl = "RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n" + SCHED + pf(pf_sent=5)
        v, lines = judge(ctl, (4, 4))
        self.assertTrue(lines_of(lines, "CONTROL arm shows prefetch counters"), lines)


class TheArmVerdict(unittest.TestCase):
    def verdict(self, text, declared):
        with mock.patch.object(eg, "offered_load", return_value=declared):
            return arm_verdict.judge(ARM, text, lmcache=True)

    def line(self, lines):
        got = [x for x in lines if "prefetch during the wait" in x]
        self.assertEqual(len(got), 1, lines)
        return got[0]

    def test_no_wait_by_construction_does_not_void_the_arm(self):
        l = self.line(self.verdict(HEAD + SCHED + pf(), (4, 4))[1])
        self.assertIn("at most 4 client(s) for 4 running slot(s)", l); self.assertIn("not required", l); self.assertNotIn("VOID", l)

    def test_every_other_case_voids_as_before(self):
        for text, declared in ((HEAD + SCHED + pf(), None), (HEAD + SCHED + pf(), (16, 4)), (HEAD + SCHED + pf(pf_sent=900), (4, 4)),
                               (HEAD + SCHED + pf(pf_arrivals=0), (4, 4))):
            l = self.line(self.verdict(text, declared)[1])
            self.assertIn("all three must be > 0", l); self.assertNotIn("not required", l)
            base = self.line(self.verdict(text, None)[1])
            self.assertEqual(l, base)

    def test_an_acting_arm_reads_the_same_with_and_without_a_declaration(self):
        a = self.line(self.verdict(HEAD + SCHED + pf(**ACTING), (4, 4))[1]); b = self.line(self.verdict(HEAD + SCHED + pf(**ACTING), None)[1])
        self.assertEqual(a, b); self.assertIn("all three must be > 0", a)


if __name__ == "__main__":
    unittest.main()
