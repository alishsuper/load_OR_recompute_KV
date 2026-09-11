"""T82's runner: MTDS's Eq. 9 inside LMCache, five rungs in one session (2026-09-11).

Pins: the rungs in order with the right flags and envs; each MTDS env carries mode=mtds with its own bandwidth
variant and no admission; the preflight proves each rule decides both ways in its own env and that no env reaches
another rung's rule; the runtime verify refuses a rung carrying the wrong rule; the registration (bars and the
prediction) prints before any number; the markers a chain waits on; every guard T76 has is here.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t82_lmcache_mtds.sh")
BODY = open(R, errors="ignore").read()
SIB = open(os.path.join(REPO, "scripts", "t76_lmcache_ladder.sh"), errors="ignore").read()


class Hygiene(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)
        self.assertTrue(os.access(R, os.X_OK))

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve"); self.assertNotRegex(BODY, r"bench_client\.py"); self.assertIn("V='vllm '", BODY)

    def test_it_writes_its_own_log_and_lock(self):
        self.assertIn("logs/t82_lmcache_mtds${SFX}_chain.log", BODY); self.assertIn("logs/.t82_lmcache_mtds${SFX}.lock", BODY)
        code = "\n".join(l for l in BODY.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("t76_lmcache_ladder", code)


class TheRungsAreDistinct(unittest.TestCase):
    def test_five_rungs_in_order_with_the_right_flags(self):
        runs = re.findall(r"^lm_run\s+\$\{LMP\}_(\S+)\s+(\d)\s+\"\$(\w+)\"", BODY, re.M)
        self.assertEqual([r[0] for r in runs], ["cpuonly", "disk", "disk_mtdsn", "disk_mtdsm", "disk_wait"])
        self.assertEqual([r[1] for r in runs], ["0", "1", "1", "1", "1"])
        self.assertEqual([r[2] for r in runs], ["CTRL_ENV", "CTRL_ENV", "MTDSN_ENV", "MTDSM_ENV", "WAIT_ENV"])

    def test_the_envs_carry_exactly_their_rule(self):
        assigns = [l for l in BODY.split("\n") if re.match(r"^(PREFILL_US|CTRL_ENV|WAIT_ENV|BOTH_ENV|MTDSN_ENV|MTDSM_ENV)=", l)]
        def resolve(var):
            r = subprocess.run(["bash", "-c", "\n".join(assigns) + f'\necho "${var}"'], cwd=REPO, capture_output=True, text=True, timeout=60)
            return r.stdout.strip()
        n, m, w, c = resolve("MTDSN_ENV"), resolve("MTDSM_ENV"), resolve("WAIT_ENV"), resolve("CTRL_ENV")
        for e in (n, m):
            self.assertIn("RLKV_LMCACHE_GATE_MODE=mtds", e); self.assertIn("RLKV_LMCACHE_GATE_BYTES=268435456", e)
            self.assertNotIn("ADMIT_MIN_TOUCH", e); self.assertIn("RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300", e)
        self.assertIn("RLKV_LMCACHE_MTDS_BW_MODE=nominal", n); self.assertIn("RLKV_LMCACHE_MTDS_BW_BPS=3.5e9", n)
        self.assertIn("RLKV_LMCACHE_MTDS_BW_MODE=measured", m); self.assertNotIn("MTDS_BW_BPS", m)
        self.assertIn("RLKV_LMCACHE_GATE_MODE=wait", w); self.assertNotIn("mtds", w)
        self.assertEqual(c, "")

    def test_the_preflight_proves_each_rule_both_ways_and_no_crossover(self):
        pre = BODY[BODY.index("PRE_OK=1"):BODY.index('if [ "$PRE_OK" != 1 ]')]
        for env, counters in (("MTDSN_ENV", ("mtds_decisions", "mtds_defer", "mtds_fetch")),
                              ("MTDSM_ENV", ("mtds_decisions", "mtds_defer", "mtds_fetch")),
                              ("WAIT_ENV", ("wait_decisions", "wait_defer", "wait_fetch"))):
            blk = pre[pre.index(f'--env "${env}"'):]
            blk = blk[:blk.index("|| PRE_OK=0")]
            for c in counters:
                self.assertIn(f"--expect {c}", blk, (env, c))
        self.assertEqual(pre.count("&& PRE_OK=0"), 5, "five crossover checks: mtds->wait, wait->mtds, mtds->admit, ctrl->wait, ctrl->mtds")
        self.assertIn("(must NOT run the wait rule)", pre); self.assertIn("(must NOT run mtds)", pre)

    def test_the_runtime_verify_refuses_a_rung_carrying_the_wrong_rule(self):
        ver = BODY[BODY.index("verify_mtds() {"):BODY.index("verify_mtds\n")]
        self.assertIn("carries the WAIT RULE too", ver); self.assertIn("carries MTDS too", ver)
        self.assertIn("nominal 3.50 GB/s", ver); self.assertIn("measured per-read service rate", ver)
        self.assertIn("this ladder is the fetch side only", ver)


class TheRegistrationAndMarkers(unittest.TestCase):
    def test_the_bars_and_the_prediction_are_stated_before_the_run(self):
        self.assertIn("PASSES if t_reg > +500 ms at t > 3", BODY); self.assertIn("PREDICTION, written before the run: BOTH variants fetch every hit", BODY)
        self.assertIn("tr < -500 and zr < -3 and const", BODY); self.assertIn("abs(tr) <= 500", BODY)

    def test_the_registration_is_printed_before_any_number(self):
        a = BODY[BODY.index("<<'PY2'"):]
        self.assertLess(a.index("registered:"), a.index("for a, lab in"))
        self.assertLess(a.index("PREDICTION (before the run)"), a.index("for a, lab in"))

    def test_constancy_is_judged_from_the_serve_logs_not_assumed(self):
        self.assertIn('share(N, "mtds"), share(M, "mtds"), share(W, "wait")', BODY)
        self.assertIn("PREDICTION CHECK", BODY)

    def test_markers(self):
        for m in ("=== T82 COMPLETE ($ARMS) ===", "=== T82 FAILED:", "=== T82 NOT RUN:", "ARM_FAILED t82_lmcache_mtds"):
            self.assertIn(m, BODY, m)
        self.assertNotIn("=== T76", BODY)

    def test_all_five_arms_are_checked_before_the_analysis_runs(self):
        self.assertIn('ARMS="${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_mtdsn ${LMP}_disk_mtdsm ${LMP}_disk_wait"', BODY)
        self.assertLess(BODY.index("ALL=1; for A in $ARMS"), BODY.index("analysis (the registration"))


class TheMachineryMatchesItsSibling(unittest.TestCase):
    GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh", "tools/device_reads.sh begin",
              "tools/effect_gate.py", "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown",
              "Application startup complete", "PYTHONHASHSEED=0", "tier_ident.sh", 'LMV" = "0.5.4"', "MemorySwapMax=0", "check_mem_budget.py"]

    def test_every_guard_t76_has_is_here_too(self):
        self.assertEqual([g for g in self.GUARDS if g in SIB and g not in BODY], [])

    def test_the_systemd_scope_name_is_distinct(self):
        self.assertIn("--unit=rlkv-t82-", BODY); self.assertNotIn("--unit=rlkv-t76-", BODY)

    def test_same_budget_model_and_request_count_as_t76(self):
        for k in ("LM_DISK_GB=200", "LM_REQS=1000", "KV_BYTES=17179869184", "PREFILL_US=300", "TP=2"):
            self.assertIn(k, BODY, k)


if __name__ == "__main__":
    unittest.main()
