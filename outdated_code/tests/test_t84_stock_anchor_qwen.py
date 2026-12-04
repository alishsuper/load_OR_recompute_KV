"""T84: the stock-vLLM anchor ON QWEN -- native vLLM / LMCache cpu-only / LMCache disk + both, one session (2026-09-11).

Pins: the three arms in order with the right flags; the stock arm's launch carries NO connector, NO LMCACHE_*
variable and NO hook, and writes its banner before the engine starts; the LMCache-hook preflight proves the BOTH env
reaches both mechanisms and the control neither; the runtime verify refuses a stock arm that is not native; the
registration prints before any number; the markers a chain waits on; every guard T76 has is here. The gate's and
the verdict's stock branches are pinned in tests/test_t81_stock_branches.py, which lives on the branch.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t84_stock_anchor_qwen.sh")
BODY = open(R, errors="ignore").read()
SIB = open(os.path.join(REPO, "scripts", "t81_stock_anchor.sh"), errors="ignore").read()


class Hygiene(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)
        self.assertTrue(os.access(R, os.X_OK))

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertNotRegex(BODY, r"bench_client\.py")
        self.assertIn("V='vllm '", BODY)

    def test_it_writes_its_own_log_and_lock(self):
        self.assertIn("logs/t84_stock_anchor_qwen${SFX}_chain.log", BODY)
        self.assertIn("logs/.t84_stock_anchor_qwen${SFX}.lock", BODY)
        code = "\n".join(l for l in BODY.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("t81_stock_anchor", code); self.assertNotIn("t76_lmcache_ladder", code)


class TheArmsAreDistinct(unittest.TestCase):
    def test_three_arms_in_order_with_the_right_flags(self):
        runs = re.findall(r"^lm_run\s+\$\{LMP\}_(\S+)\s+(\S+)\s+\"?\$?(\w*)\"?", BODY, re.M)
        self.assertEqual([r[0] for r in runs], ["stock", "cpuonly", "both"])
        self.assertEqual([r[1] for r in runs], ["stock", "0", "1"])
        self.assertEqual([r[2] for r in runs], ["", "CTRL_ENV", "BOTH_ENV"])

    def test_the_stock_launch_carries_nothing_tiered(self):
        i = BODY.index('if [ "$DISK" = "stock" ]; then')
        blk = BODY[i:BODY.index("  else", i)]
        code = "\n".join(l for l in blk.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("kv-transfer-config", code)
        self.assertNotIn("LMCACHE_", code)
        self.assertNotIn("PYTHONPATH", code)
        self.assertIn("--kv-cache-memory-bytes $KV_BYTES", code, "the GPU KV budget must match the LMCache arms")
        self.assertLess(code.index('STOCK VLLM ARM'), code.index("systemd-run"), "the banner must precede the engine")
        self.assertIn('> "$SL"', code); self.assertIn('>> "$SL"', code)

    def test_the_lmcache_launch_is_unchanged_from_t81(self):
        def launch(body):
            s = body.index("env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True"); e = body.index('> "$SL" 2>&1 &', s)
            return re.sub(r"\s+", " ", re.sub(r"rlkv-t\d+-", "rlkv-tXX-", body[s:e])).strip()
        self.assertEqual(launch(SIB), launch(BODY))

    def test_the_client_labels_the_stock_arm_as_stock(self):
        self.assertIn('--label "$( [ "$DISK" = stock ] && echo stock || echo lmcache )"', BODY)

    def test_the_preflight_proves_both_and_refuses_the_control(self):
        pre = BODY[BODY.index("PRE_OK=1"):BODY.index('if [ "$PRE_OK" != 1 ]')]
        self.assertIn('--env "$BOTH_ENV"', pre)
        for c in ("wait_decisions", "wait_defer", "wait_fetch", "admit_declined", "admit_stored"):
            self.assertIn(f"--expect {c}", pre)
        self.assertEqual(pre.count('--env "$CTRL_ENV"'), 2)
        self.assertEqual(pre.count("&& PRE_OK=0"), 2, "the control moving a mechanism's counter must FAIL the preflight")

    def test_the_verify_refuses_a_stock_arm_that_is_not_native(self):
        ver = BODY[BODY.index("verify_anchor() {"):BODY.index("verify_anchor\n")]
        for p in ("STOCK VLLM ARM", "RLKV-SSD tier=", "LMCache hit tokens", "kv_connector", "OffloadingConnector"):
            self.assertIn(p, ver)
        self.assertIn("LMCACHE WAIT RULE ACTIVE", ver); self.assertIn("LMCACHE STORE ADMISSION ACTIVE", ver)


class TheRegistrationAndMarkers(unittest.TestCase):
    def test_it_is_an_anchor_with_an_expected_band_not_a_contest(self):
        self.assertIn("EXPECTED within +/- 300 ms of T53's", BODY)
        self.assertIn("abs(tb - ref) <= 300", BODY)
        self.assertIn("tb - ref > 500", BODY)
        self.assertIn('rows("lm_q1_cpuonly"), rows("lm_q1_both")', BODY, "the reference is READ from T53's banked arms, not typed in")

    def test_the_registration_is_printed_before_any_number(self):
        a = BODY[BODY.index("<<'PY2'"):]
        self.assertLess(a.index("registered:"), a.index("for a, lab in"))

    def test_markers(self):
        for m in ("=== T84 COMPLETE ($ARMS) ===", "=== T84 FAILED:", "=== T84 NOT RUN:", "ARM_FAILED t84_stock_anchor_qwen"):
            self.assertIn(m, BODY, m)
        self.assertNotIn("=== T76", BODY); self.assertNotIn("=== T81", BODY)

    def test_all_three_arms_are_checked_before_the_analysis_runs(self):
        self.assertIn('ARMS="${LMP}_stock ${LMP}_cpuonly ${LMP}_both"', BODY)
        self.assertLess(BODY.index("ALL=1; for A in $ARMS"), BODY.index("analysis (the registration"))


class TheMachineryMatchesItsSibling(unittest.TestCase):
    GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh", "tools/device_reads.sh begin",
              "tools/effect_gate.py", "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown",
              "Application startup complete", "PYTHONHASHSEED=0", "tier_ident.sh", 'LMV" = "0.5.4"', "MemorySwapMax=0",
              "check_mem_budget.py"]

    def test_every_guard_t81_has_is_here_too(self):
        missing = [g for g in self.GUARDS if g in SIB and g not in BODY]
        self.assertEqual(missing, [], f"T84 dropped guards its sibling has: {missing}")

    def test_the_systemd_scope_name_is_distinct(self):
        self.assertIn("--unit=rlkv-t84-", BODY); self.assertNotIn("--unit=rlkv-t81-", BODY)

    def test_qwens_constants_are_t53s(self):
        for k in ("LM_DISK_GB=400", "LM_REQS=1000", "KV_BYTES=3758096384", "PREFILL_US=240", "TP=1", "MODEL=Qwen/Qwen2.5-7B-Instruct", "PORT=8070", "hiloc4800/requests.jsonl"):
            self.assertIn(k, BODY, k)
        self.assertNotIn("hiloc4800L", BODY); self.assertNotIn("llama-2-7b", BODY)


if __name__ == "__main__":
    unittest.main()
