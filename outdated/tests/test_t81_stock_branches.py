"""T81's stock-arm branches in the effect gate and the arm verdict -- judged by the banner, never by the name (2026-09-11).

This module lives on branch t81 and reaches main with the merge; its tests can only pass where the branches exist,
which is why they are not in tests/test_t81_stock_anchor.py (the hook runs that one on main when the runner is
committed there). The launcher runs both on the merged tree before the anchor starts.
"""
import importlib.util
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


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
