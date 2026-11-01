"""T82: MTDS's Eq. 9 inside the LMCache hook -- mode, decisions, banner, probe, gate and verdict (2026-09-11).

Pins: MODE=mtds is accepted and the per-hit dispatch reaches _mtds_declines on both lookup paths while the per-key
cap never declines in this mode (as in wait mode); Eq. 9 decides by SIZE against the bandwidth (fetch a small hit,
decline a huge one) in both bandwidth modes; the measured variant fetches cold until a rate exists; the banner names
the variant; the probe proves both ways for both variants and never moves the wait rule's counter; the effect gate
and the verdict accept a constant (always-fetch) as the expected outcome rather than voiding it; and the two new
variables are stamped in provenance.
"""
import importlib
import importlib.util
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
SRC = open(os.path.join(REPO, "lmcache_hook", "rlkv_lmcache_gate.py")).read()
PY = os.path.join(REPO, ".venv", "bin", "python3")
ENV_KEYS = ("RLKV_LMCACHE_GATE_BYTES", "RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_MTDS_BW_MODE", "RLKV_LMCACHE_MTDS_BW_BPS",
            "RLKV_LMCACHE_PREFILL_US_PER_TOKEN")


class _Meta:
    def __init__(self, size): self.size = size


class _Backend:
    def __init__(self): self.dict = {}


def load(**env):
    for k in ENV_KEYS:
        os.environ.pop(k, None)
    os.environ.update({"RLKV_LMCACHE_GATE_BYTES": "268435456", "RLKV_LMCACHE_GATE_MODE": "mtds", **env})
    import rlkv_lmcache_gate
    importlib.reload(rlkv_lmcache_gate)
    return rlkv_lmcache_gate


def loadmod(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


class TheMode(unittest.TestCase):
    def tearDown(self):
        for k in ENV_KEYS:
            os.environ.pop(k, None)

    def test_mtds_is_an_accepted_mode_with_its_own_counters(self):
        g = load()
        self.assertEqual(g.MODE, "mtds")
        for k in ("mtds_decisions", "mtds_defer", "mtds_fetch", "mtds_cold_fetch", "mtds_bw_mbps", "mtds_last_load_ms", "mtds_last_saved_ms"):
            self.assertIn(k, g.stats)

    def test_an_unknown_bandwidth_mode_falls_back_to_nominal(self):
        self.assertEqual(load(RLKV_LMCACHE_MTDS_BW_MODE="banana").MTDS_BW_MODE, "nominal")

    def test_both_lookup_paths_dispatch_and_the_cap_never_declines_in_mtds_mode(self):
        # 09-23 (T117): a MEASURE-ONLY mode joined. The cap must never decline in it either (three sites), and it must NEVER
        # reach _declines (the two dispatch sites stay ("wait", "mtds") on purpose: measure mode decides nothing).
        self.assertEqual(SRC.count('if n and MODE in ("wait", "mtds") and _declines(self, keys[:n]):'), 2)
        self.assertEqual(SRC.count('if congested and MODE not in ("wait", "mtds", "measure"):'), 3)
        self.assertEqual(SRC.count('if congested and MODE not in ("wait", "mtds"):'), 0)
        self.assertNotIn('MODE != "wait"', SRC)
        self.assertNotIn('MODE == "wait" and _wait_declines', SRC)


class Eq9(unittest.TestCase):
    def tearDown(self):
        for k in ENV_KEYS:
            os.environ.pop(k, None)

    def _b(self):
        b = _Backend(); b.dict["small"] = _Meta(1024 ** 2); b.dict["huge"] = _Meta(200 * 1024 ** 3); return b

    def test_nominal_fetches_a_small_hit_and_declines_a_huge_one(self):
        g = load(RLKV_LMCACHE_MTDS_BW_MODE="nominal", RLKV_LMCACHE_MTDS_BW_BPS="3.5e9"); b = self._b()
        self.assertFalse(g._mtds_declines(b, ["small"]))
        self.assertTrue(g._mtds_declines(b, ["huge"]))
        self.assertEqual((g.stats["mtds_decisions"], g.stats["mtds_fetch"], g.stats["mtds_defer"]), (2, 1, 1))
        self.assertEqual(g.stats["mtds_bw_mbps"], 3500)

    def test_it_is_a_per_token_constant_tokens_cancel(self):
        """The same bytes-per-token at any hit length gives the same answer: 1 chunk or 8 chunks of 64 MB."""
        g = load(RLKV_LMCACHE_MTDS_BW_MODE="nominal", RLKV_LMCACHE_MTDS_BW_BPS="3.5e9"); b = _Backend()
        for i in range(8):
            b.dict[f"k{i}"] = _Meta(64 * 1024 ** 2)
        one, eight = g._mtds_declines(b, ["k0"]), g._mtds_declines(b, [f"k{i}" for i in range(8)])
        self.assertEqual(one, eight)
        # 64 MB / 3.5 GB/s = 19 ms per chunk vs 256 x 300 us = 77 ms saved: FETCH -- Eq. 9 with nominal bandwidth fetches
        self.assertFalse(one)

    def test_measured_fetches_cold_then_decides_on_the_rate(self):
        g = load(RLKV_LMCACHE_MTDS_BW_MODE="measured"); b = self._b()
        self.assertFalse(g._mtds_declines(b, ["huge"]), "no rate yet: cold fetch, never a cold decline")
        self.assertEqual(g.stats["mtds_cold_fetch"], 1)
        g._note_service(64 * 1024 ** 2, 0.064)          # ~1 GB/s
        self.assertFalse(g._mtds_declines(b, ["small"]))
        self.assertTrue(g._mtds_declines(b, ["huge"]))
        self.assertGreater(g.stats["mtds_bw_mbps"], 0)

    def test_measured_at_t76s_rate_fetches_every_64mb_chunk(self):
        """The registered prediction: at ~5 GB/s per read (T76's wait_svc_mbps), 64 MB / 256 tokens loses to nothing."""
        g = load(RLKV_LMCACHE_MTDS_BW_MODE="measured"); b = _Backend(); b.dict["c"] = _Meta(64 * 1024 ** 2)
        g._note_service(5 * 1024 ** 3, 1.0)
        self.assertFalse(g._mtds_declines(b, ["c"]))

    def test_the_dispatch_never_runs_the_wait_rule_in_mtds_mode(self):
        g = load(RLKV_LMCACHE_MTDS_BW_MODE="nominal"); b = self._b()
        g._declines(b, ["small"])
        self.assertEqual(g.stats["wait_decisions"], 0); self.assertEqual(g.stats["mtds_decisions"], 1)

    def test_the_banner_names_the_variant(self):
        blk = SRC[SRC.index('if MODE == "mtds":\n        _emit('):][:700]
        self.assertIn("LMCACHE MTDS RULE ACTIVE", blk); self.assertIn("NO queue term and NO backlog term", blk)
        self.assertIn("nominal %.2f GB/s", blk); self.assertIn("measured per-read service rate", blk)


class TheProbe(unittest.TestCase):
    def run_probe(self, env, expects):
        cmd = [PY, os.path.join(REPO, "tools", "treatment_preflight.py"), "--lmcache", "--env", env, "--name", "t82"]
        for e in expects:
            cmd += ["--expect", e]
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=300)
        return p.returncode, p.stdout + p.stderr

    def test_nominal_decides_both_ways(self):
        rc, out = self.run_probe("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=mtds RLKV_LMCACHE_MTDS_BW_MODE=nominal",
                                 ["mtds_decisions", "mtds_defer", "mtds_fetch"])
        self.assertEqual(rc, 0, out); self.assertIn("mtds_bw_mode=nominal", out)

    def test_measured_decides_both_ways(self):
        rc, out = self.run_probe("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=mtds RLKV_LMCACHE_MTDS_BW_MODE=measured",
                                 ["mtds_decisions", "mtds_defer", "mtds_fetch"])
        self.assertEqual(rc, 0, out); self.assertIn("mtds_bw_mode=measured", out)

    def test_mtds_never_moves_the_wait_rules_counter_and_wait_never_moves_mtds(self):
        rc, _ = self.run_probe("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=mtds", ["wait_decisions"])
        self.assertEqual(rc, 1)
        rc, _ = self.run_probe("RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait", ["mtds_decisions"])
        self.assertEqual(rc, 1)


NOM = ("RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE\nRLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB)\n"
       "RLKV: LMCACHE MTDS RULE ACTIVE (T82: ... B_w = nominal 3.50 GB/s; NO queue term ...)\n"
       "INFO model='/home/alisher/RL_KV/models/llama-2-7b-hf'\n" + "LMCache hit tokens: 512 / 4096\n" * 300 +
       "RLKV-LMCACHE gate stats: gate_deferred=0 gate_served=300 gate_calls=300 gate_cap_bytes=268435456 mtds_decisions=280 "
       "mtds_defer=0 mtds_fetch=280 mtds_cold_fetch=0 mtds_bw_mbps=3500 mtds_last_load_ms=18 mtds_last_saved_ms=77\n")
MEA = NOM.replace("nominal 3.50 GB/s", "the measured per-read service rate, their rule at its best")


class TheGateAndTheVerdictAcceptAConstant(unittest.TestCase):
    def test_gate_passes_an_always_fetch_nominal_arm(self):
        m = loadmod("tools/effect_gate.py", "eg")
        verdict, lines = m.judge("lm_m1_disk_mtdsn", NOM, 300, lmcache=True)
        self.assertEqual(verdict, "PASS", lines)
        self.assertTrue(any("NOTE" in l and "mtds rule declined 0 of 280" in l for l in lines), lines)

    def test_gate_fails_a_measured_arm_with_no_bandwidth_and_a_rule_that_never_decided(self):
        m = loadmod("tools/effect_gate.py", "eg")
        verdict, lines = m.judge("lm_m1_disk_mtdsm", MEA.replace("mtds_bw_mbps=3500", "mtds_bw_mbps=0"), 300, lmcache=True)
        self.assertEqual(verdict, "FAIL", lines)
        verdict, lines = m.judge("lm_m1_disk_mtdsn", NOM.replace("mtds_decisions=280", "mtds_decisions=0"), 300, lmcache=True)
        self.assertEqual(verdict, "FAIL", lines)

    def test_verdict_passes_an_always_fetch_arm_instead_of_voiding_it_for_gate_deferred_0(self):
        m = loadmod("tools/arm_verdict.py", "av")
        res = {"results": [{"index": i, "ttft": 1.0} for i in range(1000)]}
        verdict, lines = m.judge("lm_m1_disk_mtdsn", NOM, res, {"bytes_read": 10 ** 9, "bytes_written": 10 ** 9}, lmcache=True)
        self.assertEqual(verdict, "PASS", lines)
        self.assertTrue(any("mtds rule decided" in l for l in lines), lines)


class Provenance(unittest.TestCase):
    def test_the_two_variables_are_stamped(self):
        src = open(os.path.join(REPO, "tools", "provenance.py")).read()
        for k in ("RLKV_LMCACHE_MTDS_BW_MODE", "RLKV_LMCACHE_MTDS_BW_BPS"):
            self.assertIn(f'"{k}"', src)


if __name__ == "__main__":
    unittest.main()
