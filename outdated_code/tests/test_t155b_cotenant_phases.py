"""T155 step b (10-12): the rule against both fixed policies on a drive whose state changes. Pins: the runner is exactly what
tools/gen_t155_runner.py makes of T154's (every change listed there); the arms and the probe; the co-tenant driver's phases on a
fake feed; the reader's phases, pairing and verdict; the registration."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys as _sys  # noqa: E402
_sys.path.insert(0, os.path.join(REPO, "tests"))   # registration_order
sys.path.insert(0, os.path.join(REPO, "tools"))
import gen_t155_runner as G  # noqa: E402
import t155_analysis as Z  # noqa: E402

R, D = "scripts/t155_cotenant_phases.sh", "tools/cotenant_phases.sh"
NOTE = "docs/notes/t155b_cotenant_phases_2026-10-12.md"


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def test_it_is_the_generators_output_of_t154s_runner(self):
        self.assertEqual(_read(R), G.generate())

    def test_it_parses(self):
        for p in (R, D):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, p)]).returncode, 0, p)

    def test_three_arms_on_qwen_and_the_probe_on_the_rule_only(self):
        t = _read(R)
        self.assertIn('LIST="${LMP}qn_s8b4|4|stoch_a|hiloc4800|1000|N ${LMP}qa_s8b4|4|stoch_a|hiloc4800|1000|A ${LMP}qz_s8b4|4|stoch_a|hiloc4800|1000|Z"', t)
        self.assertIn('ENV_N="$TIMERS_ENV $MINRET_ENV"; ENV_A="$TIMERS_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $PROBE_ENV"', t)
        self.assertIn('PROBE_ENV="RLKV_SCHED_PROBE_S=15"', t)
        self.assertIn('case "$PHASE" in qwen)', t)
        self.assertNotIn("PREFETCH", t)

    def test_the_driver_wraps_the_client_and_its_effect_is_verified(self):
        t = _read(R)
        self.assertIn('bash tools/cotenant_phases.sh "$PWD/logs/ttft_feed_${ARM}.jsonl"', t)
        self.assertIn('kill -TERM "$CT_PID" 2>/dev/null; wait "$CT_PID"', t)
        self.assertIn('the co-tenant did not run as registered -- not banked', t)
        self.assertLess(t.index("bash tools/cotenant_phases.sh"), t.index('"${B}ient.py" --requests'))


class TheDriver(unittest.TestCase):
    def test_on_in_each_writer_phase_capped_within_a_phase_and_cleaned(self):
        """10-13: a writer capped in one phase is not restarted in THAT phase, and the next writer phase starts a fresh one
        (the first version blocked it for the whole arm: T155b's session o1 ran one writer phase of two and was voided)."""
        d = tempfile.mkdtemp(dir=os.path.expanduser("~"))
        try:
            feed, log, w = os.path.join(d, "feed"), os.path.join(d, "log"), os.path.join(d, "w")
            open(feed, "w").close()
            p = subprocess.Popen(["bash", os.path.join(REPO, D), feed, log, w, "2", "0.02"], cwd=REPO)
            time.sleep(2)
            for lines, wait in (("a\nb\n", 6), ("c\nd\n", 3), ("e\nf\n", 6)):       # -> on (capped), off, on again
                with open(feed, "a") as fh:
                    fh.write(lines)
                time.sleep(wait)
            p.terminate(); p.wait(timeout=30)
            t = open(log).read()
            self.assertIn("COTENANT ON at feed 2", t)
            self.assertIn("COTENANT ON at feed 6", t, "the second writer phase starts a fresh writer")
            self.assertEqual(t.count("STOPPED BY ITSELF"), 2)
            self.assertEqual(t.count("COTENANT ON"), 2, "a capped writer is not restarted within its own phase")
            self.assertIn("DRIVER END", t)
            self.assertEqual(os.listdir(w) if os.path.isdir(w) else [], [])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_it_refuses_a_writer_dir_outside_the_tier_tmp_or_home(self):
        r = subprocess.run(["bash", os.path.join(REPO, D), "/dev/null", "/dev/null", "/etc/x"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class TheReader(unittest.TestCase):
    def test_the_phases_by_completion_order(self):
        self.assertEqual([Z.writer_on(i) for i in (0, 249, 250, 499, 500, 749, 750, 999)],
                         [False, False, True, True, False, False, True, True])

    def test_the_verdict(self):
        self.assertEqual(Z.verdict([-400, -350]), "CONFIRMS")
        self.assertEqual(Z.verdict([-100, 50]), "REFUTES")
        self.assertEqual(Z.verdict([-400, -100]), "INCONCLUSIVE")
        self.assertTrue(Z.verdict([-400, None]).startswith("PENDING"))

    def test_pairing_joins_by_request_id(self):
        a = {"feed": [(f"rlkv{i:06d}", 1000.0 + i % 3) for i in range(40)]}
        b = {"feed": [(f"rlkv{i:06d}", 1500.0) for i in range(40)]}
        m, lo, hi, n = Z.paired(a, b)
        self.assertEqual(n, 40); self.assertLess(hi, 0); self.assertAlmostEqual(m, -499.0, delta=1.0)

    def test_an_arm_without_its_writer_is_invalid(self):
        r = {"banked": True, "void": False, "effect_fail": False, "ct_on": 1, "ct_gb": 400.0, "k": 8192, "rule": False, "probe_on": False}
        self.assertTrue(any("co-tenant" in x for x in Z.problems("qn", r)))
        r["ct_on"] = 2
        self.assertEqual(Z.problems("qn", r), [])
        self.assertTrue(Z.problems("qz", r), "the rule arm needs the rule and probe banners")


class TheRegistration(unittest.TestCase):
    def test_the_note_fixes_the_bar_before_any_arm(self):
        n = _read(NOTE)
        for s in ("d < -300 ms", "d >= -300 ms", "RLKV_SCHED_PROBE_S=15", "250 to 499", "750 to 999", "o1", "o2"):
            self.assertIn(s, n, s)
        import registration_order as RO
        arms = [f"results/prefetch_ceiling/{f}" for f in os.listdir(os.path.join(REPO, "results", "prefetch_ceiling")) if re.match(r"lm_o[12]q[naz]_", f)]
        self.assertEqual(RO.banked_before(NOTE, arms), [], "registered before any arm ran")


if __name__ == "__main__":
    unittest.main()
