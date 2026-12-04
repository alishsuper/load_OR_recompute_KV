"""The treatment preflight, extended to the LMCache hook (T53, 2026-09-10).

Until today tools/run/treatment_preflight.py knew only our own bounded_fs_tier. An LMCache arm's treatment was
therefore verified for the FIRST time by the effect gate -- ten minutes of engine time and hundreds of GB of
writes into a 3.3-hour run -- and that is the same blind spot that let the hook run on the wrong code path twice
(tools/guards/effect_gate.py's own header records both).

The hook cannot be probed in-process: rlkv_lmcache_gate.py reads MODE, CAP_BYTES, CHUNK_TOKENS and
PREFILL_US_PER_TOKEN into module constants at import. So --lmcache runs it in a child carrying the arm's env.
These tests pin the three properties that make that child's answer worth anything:

  1. REACHABILITY IS THE SERVING PATH'S OWN CONDITION. The hook calls _wait_declines only under
     `n and MODE == "wait"`, and install() returns early unless CAP_BYTES > 0. If the probe asked a looser
     question it would pass arms that will never run the rule.
  2. THE RULE MUST DECIDE BOTH WAYS. Running is not deciding: a branch that can only decline, or only fetch, is a
     constant. T55's priced admitter was exactly that today, with half its decisions on a default branch.
  3. THE CHILD MUST NOT INHERIT OUR SHELL. If a stray RLKV_LMCACHE_* in the environment leaked through, the probe
     would answer about a configuration no arm has.
"""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "run", "treatment_preflight.py")
VENV = os.path.join(REPO, ".venv", "bin", "python3")
PYBIN = VENV if os.path.exists(VENV) else sys.executable

WAIT_ENV = ("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait "
            "RLKV_LMCACHE_PREFILL_US_PER_TOKEN=240")


def run(env_text, expects, extra_env=None, name="t"):
    cmd = [PYBIN, TOOL, "--lmcache", "--env", env_text, "--name", name]
    for e in expects:
        cmd += ["--expect", e]
    child = dict(os.environ)
    child.update(extra_env or {})
    p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=300, env=child)
    return p.returncode, p.stdout + p.stderr


class TheTreatmentIsProvedReachable(unittest.TestCase):
    def test_the_wait_env_reaches_the_rule_and_decides_both_ways(self):
        rc, out = run(WAIT_ENV, ["wait_decisions", "wait_defer", "wait_fetch"])
        self.assertEqual(rc, 0, out)
        self.assertIn("mode=wait", out)
        self.assertIn("wait_defer=", out)
        self.assertIn("wait_fetch=", out)

    def test_it_reports_the_arms_own_constants(self):
        """The header is what let T68's empty-env bug be diagnosed at a glance -- 'mode=fixed cap_bytes=0'."""
        rc, out = run(WAIT_ENV, ["wait_decisions"])
        self.assertIn("cap_bytes=268435456", out)
        self.assertIn("prefill=240.0", out)
        self.assertIn("chunk_tokens=256", out)

    def test_a_measured_service_rate_is_established_so_decisions_are_not_all_cold(self):
        """Without one, _wait_declines takes the cold-fetch escape every time and the rule is never exercised --
        the T55 failure in a different file. The probe must not reproduce it."""
        rc, out = run(WAIT_ENV, ["wait_decisions", "wait_defer"])
        self.assertEqual(rc, 0, out)
        self.assertNotIn("wait_cold_fetch", [l.split("=")[0].strip() for l in out.split("\n") if "FAIL" in l])


class TheControlIsProvedNotToReachIt(unittest.TestCase):
    def test_a_measure_mode_arm_samples_finished_loads_and_never_decides(self):
        """T117 (09-24): the live smoke's preflight failed its measure arm because this probe's reachable set was still
        ("wait", "mtds") -- the seventh fixture drift, caught before any engine. Measure mode must move wait_fin_samples and
        must NOT move wait_decisions."""
        env = ("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300 "
               "RLKV_LMCACHE_WAIT_FINISHED=1 RLKV_TERM_TIMERS=1")
        code, out = run(env, ["wait_fin_samples"])
        self.assertEqual(code, 0, out)
        self.assertIn("mode=measure", out)
        code, out = run(env, ["wait_decisions"])
        self.assertEqual(code, 1, "measure mode decided: " + out)

    def test_an_empty_env_never_reaches_the_rule(self):
        rc, out = run("", ["wait_decisions"])
        self.assertEqual(rc, 1, out)
        self.assertIn("cap_bytes=0", out)
        self.assertIn("never moved", out)

    def test_a_fixed_mode_arm_never_reaches_the_rule(self):
        """The gate can be installed and still not be the wait rule; reachability is MODE, not just the cap."""
        rc, out = run("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=fixed", ["wait_decisions"])
        self.assertEqual(rc, 1, out)
        self.assertIn("mode=fixed", out)

    def test_a_cap_of_zero_never_reaches_the_rule_even_in_wait_mode(self):
        """install() returns early on CAP_BYTES <= 0, so wait mode alone is not enough."""
        rc, out = run("RLKV_LMCACHE_GATE_BYTES=0 RLKV_LMCACHE_GATE_MODE=wait", ["wait_decisions"])
        self.assertEqual(rc, 1, out)


class TheChildDoesNotInheritOurShell(unittest.TestCase):
    def test_a_stray_variable_in_the_environment_does_not_reach_the_probe(self):
        """Otherwise the probe answers about a configuration no arm has."""
        rc, out = run("", ["wait_decisions"],
                      extra_env={"RLKV_LMCACHE_GATE_BYTES": "268435456", "RLKV_LMCACHE_GATE_MODE": "wait"})
        self.assertEqual(rc, 1, "our shell's variables leaked into the probe:\n" + out)
        self.assertIn("cap_bytes=0", out)

    def test_the_arms_env_still_wins(self):
        rc, out = run(WAIT_ENV, ["wait_decisions"], extra_env={"RLKV_LMCACHE_GATE_MODE": "fixed"})
        self.assertEqual(rc, 0, out)
        self.assertIn("mode=wait", out)


class ItFailsLoudlyRatherThanSilently(unittest.TestCase):
    def test_a_probe_that_cannot_import_the_hook_reports_it(self):
        import tempfile, shutil
        with tempfile.TemporaryDirectory() as d:
            # point the tool at a repo with no lmcache_hook by copying only the tool
            shutil.copy(TOOL, os.path.join(d, "treatment_preflight.py"))
            p = subprocess.run([PYBIN, os.path.join(d, "treatment_preflight.py"), "--lmcache",
                                "--env", WAIT_ENV, "--expect", "wait_decisions"],
                               cwd=d, capture_output=True, text=True, timeout=300)
            self.assertNotEqual(p.returncode, 0)
            self.assertRegex(p.stdout + p.stderr, r"(no result|ModuleNotFoundError|FAIL|Traceback)")


class TheOwnTierPathIsUnchanged(unittest.TestCase):
    """A contract check: adding the hook mode must not alter what the existing runners get."""

    def test_the_default_mode_still_probes_our_own_tier(self):
        p = subprocess.run([PYBIN, TOOL, "--env", "RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait",
                            "--expect", "wait_decisions", "--name", "contract"],
                           cwd=REPO, capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("mode=wait", p.stdout)
        self.assertNotIn("[LMCache hook]", p.stdout, "the default path took the hook branch")


if __name__ == "__main__":
    unittest.main()
