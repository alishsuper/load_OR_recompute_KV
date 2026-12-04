"""T58's runner: three arms that separate MTDS's wrong CONSTANT from its wrong FORM (2026-09-08).

T41 beat their Eq. 9 at a nominal bandwidth. The objection is one line -- you beat a badly chosen constant -- and it is
fair, because Eq. 9's B_w is the PCIe bandwidth and their paper models no SSD at all. These three arms remove it:
nominal -> measured is the constant, measured -> ours is the form. The registration and the verify block are what stop
the arm from being run on a coefficient that never reached the engine, which is how T37b w7 and T49 c9/c10 were lost.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "scripts", "t58_mtds_measured.sh")
B = open(S).read()
T41 = open(os.path.join(REPO, "scripts", "t41_mtds_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i)]


class Arms(unittest.TestCase):
    def _runs(self, block):
        return re.findall(r'run_guarded\s+"\$(\w+)"\s+(\w+)\s+(\S+)\s+"\$(\w+)"', block)

    def test_three_arms_in_order_against_one_reference(self):
        """The default session. Indented since 09-09 -- the runner branches on T58_NOMINAL_ARM."""
        full = B.split('if [ -z "${T58_NOMINAL_ARM:-}" ]; then')[1].split("\nelse")[0]
        runs = self._runs(full)
        self.assertEqual([r[0] for r in runs], ["MTDSN", "MTDSM", "WAIT"])
        self.assertEqual([r[1] for r in runs], ["first", "second", "second"])
        self.assertEqual([r[2] for r in runs[1:]], ['"$MTDSN"', '"$MTDSN"'],
                         "both later arms are guarded against the SAME reference or the comparison is not one session")

    def test_the_pair_only_session_puts_OURS_first_never_the_mtds_arm(self):
        """09-09. ROLE=first takes the absolute guard AND becomes the reference every later arm is relatively
        guarded against. MTDSM is predicted to defer ~100%, so it barely fetches and its lookup delay is near zero;
        making it the reference would abort OUR arm for being slower than what is effectively a bypass arm. That is
        the 09-04 Qwen mistake (3.70 vs 1.54) and the standing rule that a bypass arm is watched, never relatively
        guarded. So ours goes first, and MTDSM follows where deferring more can only lower its delay."""
        pair = B.split('if [ -z "${T58_NOMINAL_ARM:-}" ]; then')[1].split("\nelse")[1].split("\nfi")[0]
        runs = self._runs(pair)
        self.assertEqual([r[0] for r in runs], ["WAIT", "MTDSM"], "ours runs first in a pair-only session")
        self.assertEqual([r[1] for r in runs], ["first", "second"])
        self.assertEqual(runs[1][2], '"$WAIT"', "MTDSM is guarded against ours, not the other way round")
        self.assertNotIn('second "$MTDSM"', pair, "the MTDS arm must never be a relative-guard reference")

    def test_the_nominal_arm_name_can_be_reused_from_a_banked_session(self):
        self.assertIn("MTDSN=${T58_NOMINAL_ARM:-mtdsn_$SUFFIX}", B)
        self.assertIn("CROSS-SESSION", B, "reusing a banked arm must announce that its comparison is cross-session")

    def test_the_only_difference_between_the_two_mtds_arms_is_the_bandwidth(self):
        n = re.search(r'^MTDSN_ENV="([^"]*)"', B, re.M).group(1).split()
        m = re.search(r'^MTDSM_ENV="([^"]*)"', B, re.M).group(1).split()
        self.assertEqual([x for x in n if not x.startswith("RLKV_MTDS_BW")],
                         [x for x in m if not x.startswith("RLKV_MTDS_BW")],
                         "their FORM must be identical in both arms; only B_w may differ")
        self.assertIn("RLKV_MTDS_BW_BPS=3500000000", n)
        self.assertIn("RLKV_MTDS_BW_MODE=measured", m)
        self.assertIn("RLKV_FETCH_GATE_MODE=mtds", n)
        self.assertIn("RLKV_FETCH_GATE_MODE=mtds", m)

    def test_the_nominal_arm_reproduces_T41s(self):
        """It is this session's own control: if it does not match T41's arm, the sessions cannot be compared."""
        t41 = re.search(r'^MTDS_ENV="([^"]*)"', T41, re.M).group(1)
        self.assertEqual(re.search(r'^MTDSN_ENV="([^"]*)"', B, re.M).group(1), t41)

    def test_machinery_is_t41s_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {"):
            self.assertEqual(block(B, fn), block(T41, fn), fn)

    def test_its_own_log_lock_and_markers(self):
        self.assertIn("LOG=logs/t58_mtds_measured_${SUFFIX}_chain.log", B)
        self.assertIn("LOCK=logs/.t58_mtds_measured_${SUFFIX}.lock", B)
        self.assertIn("=== T58 COMPLETE", B)
        self.assertIn("=== T58 FAILED", B)
        self.assertIn("ARM_FAILED t58_mtds_measured", B)
        self.assertNotIn("t41_mtds_rule", CODE)

    def test_no_self_matching_literals(self):
        for lit in ("vllm serve", "bench_client"):
            for line in CODE.splitlines():
                if "pgrep" in line or "pkill" in line:
                    self.assertNotIn(lit, line, line)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_proves_the_measured_bandwidth_reached_the_engine(self):
        body = block(B, "verify_arms() {")
        self.assertIn("MTDS BANDWIDTH = MEASURED", body)
        self.assertIn("mtds_bw_mbps", body)
        self.assertIn('[ "${BW:-0}" -gt 0 ]', body,
                      "a measured arm whose B_w never arrived is INVALID, not merely odd -- T37b w7's failure class")

    def test_each_arm_is_checked_for_the_ABSENCE_of_the_others_banners(self):
        body = block(B, "verify_arms() {")
        self.assertIn('[ "${NM:-0}" = 0 ]', body)     # nominal arm must NOT carry the measured banner
        self.assertIn('[ "${NW:-0}" = 0 ]', body)     # nor the wait banner
        self.assertIn('[ "${MW:-0}" = 0 ]', body)
        self.assertIn('[ "${WM:-0}" = 0 ]', body)

    def test_registration_precedes_the_arms_and_names_every_outcome(self):
        self.assertLess(B.index("PRE-REGISTERED 2026-09-08"), B.index('run_guarded "$MTDSN"'))
        for k in ("> 500 ms at t > 3", "within 500 ms", "INCONCLUSIVE", "defers > 95%",
                  "PCIe transfer bandwidth", "mtds_eq9_fidelity.md"):
            self.assertIn(k, B, k)

    def test_the_analysis_reports_both_decompositions_and_the_collapse_watch(self):
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        for k in ("COST OF THE CONSTANT", "COST OF THE FORM", "collapsed to never-fetch", "OUR extension"):
            self.assertIn(k, py, k)

    def test_the_deferral_share_is_aggregated_across_processes(self):
        """09-08: a per-process tail line reads zero and made a healthy arm look inert. Take the max, as the runner does."""
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        self.assertIn("max(best.get(k, 0), int(v))", py)


class Launcher(unittest.TestCase):
    L = os.path.join(REPO, "scripts", "t58_launch.sh")

    def test_it_refuses_rather_than_starts_an_engine_on_a_bad_tree(self):
        b = open(self.L).read()
        for k in ("git merge --abort", "ARM_FAILED", "-m unittest", "no engine started",
                  "git merge-base --is-ancestor", "git status --porcelain --"):
            self.assertIn(k, b, k)
        self.assertEqual(subprocess.run(["bash", "-n", self.L]).returncode, 0)

    def test_it_runs_the_tier_tests_that_prove_the_default_is_still_nominal(self):
        b = open(self.L).read()
        self.assertIn("tests.test_t58_mtds_measured", b)
        self.assertIn("tests.test_t41_mtds_rule", b, "T41's arm must still behave as banked after this merge")


if __name__ == "__main__":
    unittest.main()
