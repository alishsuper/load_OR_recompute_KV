"""T54 (2026-09-07): store admission on LMCache's write path -- T46's runner machinery, two arms, one variable.

T46 w9 left LMCache's disk tier +1,095 +/- 40 ms worse than no disk even with 90% of its reads declined, and that arm
wrote 2,966 GB per 1,000 requests. This task tests whether the residual is the write side, by adding C11's criterion
(admit a chunk on its 2nd offer, the threshold our live arms use) to an arm that is otherwise T46 w9's.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t54_lmcache_admission.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
T46 = open(os.path.join(REPO, "scripts", "t46_lmcache_wait.sh")).read()
T44 = open(os.path.join(REPO, "scripts", "t44_lmcache_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i)]


class Arms(unittest.TestCase):
    def test_two_arms_differ_only_in_the_admission_switch(self):
        runs = re.findall(r'^lm_run (\S+)\s+(\d)\s+"([^"]*)"', B, re.M)
        self.assertEqual(len(runs), 2, runs)
        (a_name, a_disk, a_env), (b_name, b_disk, b_env) = runs
        self.assertEqual((a_name, b_name), ("${LMP}_rule", "${LMP}_rule_admit"))
        self.assertEqual((a_disk, b_disk), ("1", "1"), "both arms use the disk tier")
        self.assertEqual(b_env, a_env + " RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", "the ONE variable must be the admission switch")
        self.assertIn("RLKV_LMCACHE_GATE_MODE=wait", a_env, "both arms carry the wait rule (T46 w9's arm is the reference)")

    def test_the_threshold_matches_the_live_arms_on_our_own_stack(self):
        """09-07: our live admission arms run RLKV_STORE_ADMIT_SEEN=2 (T21, T36). A different threshold here would make
        the LMCache result incomparable with the result it is meant to extend. The counted event differs by construction
        (our tier counts lookups of a key, this counts store offers) and the correspondence is exact for the decision:
        an unstored chunk produces one lookup and one offer per request that wants it."""
        ours = open(os.path.join(REPO, "scripts", "t36_admission_attest.sh")).read()
        mine = re.search(r"RLKV_LMCACHE_ADMIT_MIN_TOUCH=(\d+)", B).group(1)
        theirs = re.search(r"RLKV_STORE_ADMIT_SEEN=(\d+)", ours).group(1)
        self.assertEqual(mine, theirs, "T54's threshold must equal the live arms' RLKV_STORE_ADMIT_SEEN")
        self.assertIn("THE THRESHOLD IS 2, NOT 3", B)

    def test_lm_arm_machinery_is_t44_verbatim_with_the_seed_and_cap(self):
        for fn in ("lm_arm() {", "lm_run() {"):
            i, j = T44.index(fn), B.index(fn)
            self.assertEqual(T44[i:T44.index("\n}\n", i)].splitlines(), B[j:B.index("\n}\n", j)].splitlines(), fn)
        self.assertIn("PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True", B)
        self.assertIn("LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB", B)
        self.assertIn("LM_DISK_GB=400", B, "T46 w9's disk budget, so the residual is comparable")

    def test_own_log_lock_and_markers(self):
        for k in ("LOG=logs/t54_lmcache_admission${SFX}_chain.log", "logs/.t54_lmcache_admission",
                  "=== T54 COMPLETE (${LMP}_rule/${LMP}_rule_admit) ===", "=== T54 FAILED", "ARM_FAILED t54_lmcache_admission"):
            self.assertIn(k, B, k)
        self.assertNotIn("t46_lmcache_wait_chain.log", CODE); self.assertNotIn("T46", CODE)
        self.assertIn("SUFFIX=${1:-s1}", B)

    def test_the_repeating_effect_gate_and_no_self_matching_literals(self):
        self.assertIn('tools/effect_gate.py "$ARM" --at "$EDONE"', B)
        self.assertIn('NEXT=$(( (N / 300) * 300 ))', B)
        for lit in ("vllm serve", "bench_client"):
            for line in CODE.splitlines():
                if "pgrep" in line or "pkill" in line:
                    self.assertNotIn(lit, line, line)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_requires_both_banners_and_both_decisions(self):
        body = block(B, "verify_admit() {")
        for k in ("LMCACHE WAIT RULE ACTIVE", "LMCACHE STORE ADMISSION ACTIVE", "admit_declined", "admit_stored", "WOK=1"):
            self.assertIn(k, body, k)
        self.assertIn('[ "${RA:-0}" = 0 ]', body, "the reference arm must NOT carry the admission banner")
        self.assertIn('[ "${DEC:-0}" -gt 0 ] && [ "${STO:-0}" -gt 0 ]', body, "all-decline or all-admit is not a policy")

    def test_registration_precedes_the_arms_and_states_both_failure_directions(self):
        self.assertLess(B.index("PRE-REGISTERED 2026-09-07 16:20"), B.index("lm_run ${LMP}_rule"))
        for k in ("device WRITES at least halve", "V > +500 ms at t > 3", "the residual is the write side",
                  "the writes were not the residual", "the hook missed the store path"):
            self.assertIn(k, B, k)

    def test_the_verdict_logic_covers_every_outcome(self):
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace('def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}',
                        'def rows(a): return ROWS[a]')
        py = py.replace('def dev(a):', 'def dev(a): return DEV[a]\ndef _unused(a):')
        py = py.replace("LMP=sys.argv[1]", "LMP='x'")
        import io, contextlib

        def run(delta_s, write_share):
            base = {i: 8.0 + 0.001 * (i % 7) for i in range(400)}
            g = {"ROWS": {"x_rule": base, "x_rule_admit": {i: v - delta_s + 0.0002 * (i % 3) for i, v in base.items()}},
                 "DEV": {"x_rule": (100.0, 3000.0), "x_rule_admit": (100.0, 3000.0 * write_share)}}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(py, g)
            return out.getvalue()

        self.assertIn("VERDICT: PASS", run(0.8, 0.40))                          # writes halved, TTFT moved
        self.assertIn("residual is NOT the write side", run(0.0, 0.40))         # writes halved, TTFT flat
        self.assertIn("missed the store path", run(0.8, 0.95))                  # writes barely fell: a build failure
        self.assertIn("INCONCLUSIVE", run(0.8, 0.60))                           # writes fell 30-50%


if __name__ == "__main__":
    unittest.main()
