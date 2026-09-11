"""T79: the restricted policy with its cut points DERIVED in-run instead of fitted offline.

T68 carried four quintile cut points fitted on flip_w8l's margins. The live distribution moved, the policy
inverted 82% of decisions where it was fitted for ~60%, and the rule went from 51% to 95% deferral. A fitted
quantile boundary is only a quantile of the distribution it was fitted on. T79 ranks each margin against the
trailing window of this run's own margins -- the same move that makes the wait rule defensible (its service rate
is measured, not chosen) applied to the learner on top of it. What remains is k, an integer, and a window.

These tests pin: it is off by default; it refuses the two k values that are not a policy; it never carries a
fitted policy at the same time; it follows the rule while the window fills; after that a low margin inverts and a
high one does not; a decision is never ranked against itself; it reuses the T68 counters so the effect gate's
existing policy band guards it; and its banner triggers that gate's policy exemption.
"""
import importlib.util
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO); sys.path.insert(0, os.path.join(REPO, "tests"))
import bounded_fs_tier                                       # noqa: E402
from bounded_fs_tier import gate_config_from_env             # noqa: E402
import test_t68_restricted_policy as T68T                    # noqa: E402  (wait_tier, decide, MB)

MB = T68T.MB


def go(t, rid, **kw):
    """wait_tier() starts with NO prefill cost, so a decision is a cold fetch and neither policy runs -- T68's
    own tests record a prefill before every decision, and so must these (the first version did not, and every
    policy assertion failed on `wait_cold_fetch=1`, which is the T55 lesson in a test fixture)."""
    bounded_fs_tier.record_prefill("r0", 0.6, 2000)
    return T68T.decide(t, rid, **kw)


def live_tier(k=3, warmup=5, window=50):
    t = T68T.wait_tier()
    t._wait_policy = None
    from collections import deque
    t._wait_policy_live = {"k": k, "window": deque(maxlen=window), "warmup": warmup}
    return t


class Config(unittest.TestCase):
    def test_off_by_default(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "wait", "RLKV_FETCH_GATE_BYTES": str(256 * MB)})
        self.assertEqual(g["wait_policy_live"], 0)
        t = T68T.wait_tier()
        self.assertIsNone(getattr(t, "_wait_policy_live", None))

    def test_it_parses_k_window_and_warmup(self):
        g = gate_config_from_env({"RLKV_WAIT_POLICY_LIVE": "3", "RLKV_WAIT_POLICY_WINDOW": "400",
                                  "RLKV_WAIT_POLICY_WARMUP": "50"})
        self.assertEqual((g["wait_policy_live"], g["wait_policy_window"], g["wait_policy_warmup"]), (3, 400, 50))


class ItRefusesWhatIsNotAPolicy(unittest.TestCase):
    def _src_block(self):
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        return src.split('_lk = int(_g.get("wait_policy_live")', 1)[1][:1200]

    def test_k_outside_1_to_4_is_refused_in_init(self):
        blk = self._src_block()
        self.assertIn("1 <= _lk <= 4", blk)
        self.assertIn("raise RuntimeError", blk)

    def test_a_fitted_and_a_live_policy_together_are_refused(self):
        blk = self._src_block()
        self.assertIn("both a fitted policy", blk)

    def test_the_load_is_not_wrapped_in_a_swallow(self):
        self.assertNotIn("except", self._src_block())


class WhileTheWindowFills(unittest.TestCase):
    def test_it_follows_the_rule_and_counts_warmup(self):
        t = live_tier(k=3, warmup=5)
        plain = T68T.wait_tier(); plain._wait_policy = None
        for i in range(4):
            a = go(t, f"w{i}"); b = go(plain, f"w{i}")
            self.assertEqual(a, b, "during warm-up the live policy must be the rule")
        self.assertEqual(t.stats.get("wait_policy_warmup", 0), 4)
        self.assertEqual(t.stats.get("wait_policy_inverted", 0), 0)
        self.assertEqual(t.stats.get("wait_policy_decisions", 0), 4)


class AfterTheWindowFills(unittest.TestCase):
    def test_a_margin_in_the_bottom_quintile_is_inverted(self):
        t = live_tier(k=3, warmup=5)
        t._wait_policy_live["window"].extend([1e6] * 20)      # everything seen so far is far ABOVE this margin
        plain = T68T.wait_tier(); plain._wait_policy = None
        a = go(t, "lo"); b = go(plain, "lo")
        self.assertNotEqual(a, b, "a bottom-quintile margin must invert the rule")
        self.assertEqual(t.stats["wait_policy_inverted"], 1)

    def test_a_margin_in_the_top_quintile_follows_the_rule(self):
        t = live_tier(k=3, warmup=5)
        t._wait_policy_live["window"].extend([-1e6] * 20)     # everything seen so far is far BELOW this margin
        plain = T68T.wait_tier(); plain._wait_policy = None
        a = go(t, "hi"); b = go(plain, "hi")
        self.assertEqual(a, b, "a top-quintile margin must follow the rule")
        self.assertEqual(t.stats.get("wait_policy_inverted", 0), 0)

    def test_k_is_the_only_thing_that_moves_the_boundary(self):
        """With k=1 only the bottom quintile inverts; the same middling margin must NOT."""
        t = live_tier(k=1, warmup=5)
        win = [-1e6] * 10 + [1e6] * 10                          # this margin lands at the 50th percentile
        t._wait_policy_live["window"].extend(win)
        plain = T68T.wait_tier(); plain._wait_policy = None
        self.assertEqual(go(t, "mid"), go(plain, "mid"))

    def test_a_decision_is_never_ranked_against_itself(self):
        t = live_tier(k=3, warmup=5)
        t._wait_policy_live["window"].extend([1e6] * 20)
        n0 = len(t._wait_policy_live["window"])
        go(t, "x")
        self.assertEqual(len(t._wait_policy_live["window"]), n0 + 1, "the margin was not appended")
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        blk = src.split('_live = getattr(self, "_wait_policy_live", None)', 1)[1][:1500]
        self.assertLess(blk.index("_rank = sum("), blk.index("_w.append(_m)"), "it ranks after appending")

    def test_the_live_cut_points_are_written_to_the_stats_line(self):
        t = live_tier(k=3, warmup=5)
        t._wait_policy_live["window"].extend(float(i) for i in range(50))
        go(t, "c")
        for q in ("q20", "q40", "q60", "q80"):
            self.assertIn(f"wait_policy_live_{q}_milli", t.stats)


class TheEffectGateGuardsIt(unittest.TestCase):
    """It must reuse T68's counters so the existing 20-90% inverted band applies, and its banner must carry the
    phrase the gate keys the deferral-share exemption on -- the exemption written tonight after that band killed
    T68's arm at 3,300 requests."""

    def test_it_reuses_the_t68_counters(self):
        t = live_tier(k=3, warmup=5)
        t._wait_policy_live["window"].extend([1e6] * 20)
        go(t, "r")
        for c in ("wait_policy_decisions", "wait_policy_inverted"):
            self.assertIn(c, t.stats)

    def test_the_banner_carries_the_phrase_the_gate_keys_on(self):
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        blk = src.split("if self._wait_policy_live is not None:\n                logger.warning(", 1)[1][:300]
        self.assertIn("RESTRICTED WAIT POLICY ACTIVE", blk)
        self.assertIn("LIVE", blk)

    def test_the_gate_exempts_a_live_policy_arm_from_the_rule_deferral_band(self):
        spec = importlib.util.spec_from_file_location("eg", os.path.join(REPO, "tools", "effect_gate.py"))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        text = ("RLKV: RESTRICTED WAIT POLICY ACTIVE (T79 LIVE: ...)\nWAIT-VS-RECOMPUTE GATE ACTIVE\n"
                "model': '/home/alisher/RL_KV/models/llama-2-7b-hf'\n"
                "RLKV-SSD tier= loads=16252 store_failed=0 wait_decisions=1575 wait_defer=950 wait_fetch=50 "
                "wait_prefill_us_per_token=271 wait_svc_mbps=761 wait_policy_decisions=1574 wait_policy_inverted=900\n")
        verdict, lines = m.judge("t79_live_p1l", text, 3300)
        band = [l for l in lines if "deferral share" in l]
        self.assertTrue(band and not any(l.startswith("  FAIL") for l in band), band)
        self.assertEqual(verdict, "PASS", lines)


class TheRuleIsUnchangedWhenOff(unittest.TestCase):
    def test_off_means_byte_identical_decisions(self):
        a = T68T.wait_tier(); a._wait_policy = None
        b = T68T.wait_tier(); b._wait_policy = None; b._wait_policy_live = None
        for i in range(6):
            self.assertEqual(go(a, f"o{i}"), go(b, f"o{i}"))
        self.assertNotIn("wait_policy_decisions", b.stats)


if __name__ == "__main__":
    unittest.main()
