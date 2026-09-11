"""T81: the stock-vLLM anchor -- native vLLM / LMCache cpu-only / LMCache disk + both, one session (2026-09-11).

Pins: the three arms in order with the right flags; the stock arm's launch carries NO connector, NO LMCACHE_*
variable and NO hook, and writes its banner before the engine starts; the LMCache-hook preflight proves the BOTH env
reaches both mechanisms and the control neither; the runtime verify refuses a stock arm that is not native; the
registration prints before any number; the markers a chain waits on; every guard T76 has is here; and the effect
gate and the arm verdict judge a stock arm by its banner -- passing a native log and failing one that carries a tier.
"""
import importlib.util
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t81_stock_anchor.sh")
BODY = open(R, errors="ignore").read()
SIB = open(os.path.join(REPO, "scripts", "t76_lmcache_ladder.sh"), errors="ignore").read()


def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


class Hygiene(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)
        self.assertTrue(os.access(R, os.X_OK))

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertNotRegex(BODY, r"bench_client\.py")
        self.assertIn("V='vllm '", BODY)

    def test_it_writes_its_own_log_and_lock(self):
        self.assertIn("logs/t81_stock_anchor${SFX}_chain.log", BODY)
        self.assertIn("logs/.t81_stock_anchor${SFX}.lock", BODY)
        code = "\n".join(l for l in BODY.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("t76_lmcache_ladder", code)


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

    def test_the_lmcache_launch_is_unchanged_from_t76(self):
        def launch(body):
            s = body.index("env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True"); e = body.index('> "$SL" 2>&1 &', s)
            return re.sub(r"\s+", " ", body[s:e].replace("rlkv-t76-", "rlkv-tXX-").replace("rlkv-t81-", "rlkv-tXX-")).strip()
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
        self.assertIn("EXPECTED within +/- 300 ms of +20", BODY)
        self.assertIn("abs(tb - 20) <= 300", BODY)
        self.assertIn("tb > 500", BODY)

    def test_the_registration_is_printed_before_any_number(self):
        a = BODY[BODY.index("<<'PY2'"):]
        self.assertLess(a.index("registered:"), a.index("for a, lab in"))

    def test_markers(self):
        for m in ("=== T81 COMPLETE ($ARMS) ===", "=== T81 FAILED:", "=== T81 NOT RUN:", "ARM_FAILED t81_stock_anchor"):
            self.assertIn(m, BODY, m)
        self.assertNotIn("=== T76", BODY)

    def test_all_three_arms_are_checked_before_the_analysis_runs(self):
        self.assertIn('ARMS="${LMP}_stock ${LMP}_cpuonly ${LMP}_both"', BODY)
        self.assertLess(BODY.index("ALL=1; for A in $ARMS"), BODY.index("analysis (the registration"))


class TheMachineryMatchesItsSibling(unittest.TestCase):
    GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh", "tools/device_reads.sh begin",
              "tools/effect_gate.py", "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown",
              "Application startup complete", "PYTHONHASHSEED=0", "tier_ident.sh", 'LMV" = "0.5.4"', "MemorySwapMax=0",
              "check_mem_budget.py"]

    def test_every_guard_t76_has_is_here_too(self):
        missing = [g for g in self.GUARDS if g in SIB and g not in BODY]
        self.assertEqual(missing, [], f"T81 dropped guards its sibling has: {missing}")

    def test_the_systemd_scope_name_is_distinct(self):
        self.assertIn("--unit=rlkv-t81-", BODY); self.assertNotIn("--unit=rlkv-t76-", BODY)

    def test_same_budget_model_and_request_count_as_t76(self):
        for k in ("LM_DISK_GB=200", "LM_REQS=1000", "KV_BYTES=17179869184", "PREFILL_US=300", "TP=2"):
            self.assertIn(k, BODY, k)


STOCK_LOG = ("RLKV: STOCK VLLM ARM (native vLLM, GPU prefix cache only: no kv-transfer connector, no LMCache, no RLKV hook)\n"
             "INFO model='/home/alisher/RL_KV/models/llama-2-7b-hf'\nINFO Application startup complete\n"
             + "INFO: 127.0.0.1 POST /v1/completions HTTP/1.1 200 OK\n" * 400)


class TheEffectGateJudgesTheStockArmByItsBanner(unittest.TestCase):
    def test_a_native_log_passes(self):
        m = load("tools/effect_gate.py", "eg")
        verdict, lines = m.judge("lm_n1_stock", STOCK_LOG, 300, lmcache=True)
        self.assertEqual(verdict, "PASS", lines)
        self.assertFalse(any("lmcache hits" in l for l in lines), "the LMCache hit check must not run on a stock arm")

    def test_a_stock_log_carrying_a_tier_fails(self):
        m = load("tools/effect_gate.py", "eg")
        for bad in ("RLKV-SSD tier=fs loads=3\n", "LMCache hit tokens: 512\n", 'kv_connector":"LMCacheConnectorV1"\n'):
            verdict, lines = m.judge("lm_n1_stock", STOCK_LOG + bad, 300, lmcache=True)
            self.assertEqual(verdict, "FAIL", (bad, lines))

    def test_a_stock_arm_that_serves_nothing_fails(self):
        m = load("tools/effect_gate.py", "eg")
        verdict, lines = m.judge("lm_n1_stock", STOCK_LOG.replace("200 OK", "..."), 300, lmcache=True)
        self.assertEqual(verdict, "FAIL", lines)

    def test_an_lmcache_arm_is_still_judged_as_before(self):
        m = load("tools/effect_gate.py", "eg")
        verdict, lines = m.judge("lm_n1_cpuonly", "INFO model='llama-2-7b-hf'\n" + "200 OK\n" * 300, 300, lmcache=True)
        self.assertEqual(verdict, "FAIL", "an LMCache arm with no hits and no crash guard must still fail")


class TheArmVerdictJudgesTheStockArmByItsBanner(unittest.TestCase):
    def test_a_native_log_with_a_clean_client_passes(self):
        m = load("tools/arm_verdict.py", "av")
        res = {"results": [{"index": i, "ttft": 1.0} for i in range(1000)]}
        verdict, lines = m.judge("lm_n1_stock", STOCK_LOG, res, {"bytes_read": 0, "bytes_written": 0}, lmcache=True)
        self.assertEqual(verdict, "PASS", lines)
        self.assertFalse(any("hit tokens" in l and "VOID" in l for l in lines))

    def test_a_stock_log_carrying_a_connector_is_void(self):
        m = load("tools/arm_verdict.py", "av")
        res = {"results": [{"index": i, "ttft": 1.0} for i in range(1000)]}
        verdict, lines = m.judge("lm_n1_stock", STOCK_LOG + "OffloadingConnector loaded\n", res, None, lmcache=True)
        self.assertEqual(verdict, "VOID", lines)


if __name__ == "__main__":
    unittest.main()
