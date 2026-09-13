"""T80: the rule-anchored causal bandit -- the restricted policy with NOTHING fitted (2026-09-11).

T68 fitted four cut points and a k offline and lost 1,008 ms: the live margin distribution moved, it inverted 76%
of decisions where it was fitted for 60%, and the requests that paid were the ones it FOLLOWED the rule on -- the
policy changed the state it had been measured in. T79 derives the cut points in-run but still carries k=3, a
fitted choice of WHICH quintiles to invert. T80 carries neither: within each live margin quintile it randomises
a share of its own decisions, keeps the mean TTFT of followed and inverted decisions from the client's feed, and
inverts iff its own estimate says inverting is faster. Within a quintile the action depends on nothing but the
coin, so the estimate is causal -- the confound T77 found in every off-policy reward on this system cannot arise
-- and because the rewards come from the regime the policy itself creates, it can notice when acting stops paying.

These tests pin: off by default; every refusal that stops the RULE running under a policy's name; the rule while
the window fills; follow-by-default until both actions have nmin rewards; inversion where and only where the
estimate is positive; the coin at its share and every explored decision logged as such; the reward path from the
client's feed to the (quintile, action) that decided; forgetting; the log fields; the effect gate's own checks for
this arm and the band it no longer applies; and the preflight refusing an arm with no feed.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO); sys.path.insert(0, os.path.join(REPO, "tests"))
import bounded_fs_tier                                                          # noqa: E402
from bounded_fs_tier import gate_config_from_env, online_policy_state, online_policy_estimate   # noqa: E402
import test_t68_restricted_policy as T68T                                       # noqa: E402
from test_t79_live_quantiles import go                                          # noqa: E402

MB = T68T.MB
SRC = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()


def online_tier(eps=0.2, nmin=10, warmup=5, window=50, seed=80, forget=0, feed=None, log=None):
    t = T68T.wait_tier(); t._wait_policy = None; t._wait_policy_live = None
    t._wait_policy_online = online_policy_state(eps, nmin, window, warmup, seed, forget)
    t._ttft_feed = feed; t._ttft_feed_pos = 0; t._ttft_feed_err = 0; t._ttft_ema = None; t._ttft = None
    if log:
        t._wait_log_path = log
    return t


def plain_tier():
    p = T68T.wait_tier(); p._wait_policy = None; p._wait_policy_live = None; p._wait_policy_online = None
    return p


def fill(t, margins):
    t._wait_policy_online["window"].extend(margins)


def seed_stats(t, q, follow=(), invert=()):
    row = t._wait_policy_online["stats"].setdefault(q, [0.0] * 6)
    for v in follow:
        row[0] += 1; row[1] += v; row[2] += v * v
    for v in invert:
        row[3] += 1; row[4] += v; row[5] += v * v


class Config(unittest.TestCase):
    def test_off_by_default(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "wait", "RLKV_FETCH_GATE_BYTES": str(256 * MB)})
        self.assertEqual(g["wait_policy_online"], 0)
        self.assertIsNone(getattr(T68T.wait_tier(), "_wait_policy_online", None))

    def test_it_parses_its_knobs(self):
        g = gate_config_from_env({"RLKV_WAIT_POLICY_ONLINE": "1", "RLKV_WAIT_POLICY_EPS": "0.1",
                                  "RLKV_WAIT_POLICY_NMIN": "5", "RLKV_WAIT_POLICY_SEED": "7",
                                  "RLKV_WAIT_POLICY_FORGET": "300"})
        self.assertEqual((g["wait_policy_online"], g["wait_policy_eps"], g["wait_policy_nmin"],
                          g["wait_policy_seed"], g["wait_policy_forget"]), (1, 0.1, 5, 7, 300))

    def test_every_knob_is_stamped_in_provenance(self):
        with open(os.path.join(REPO, "tools", "provenance.py")) as fh:
            src = fh.read()
        for k in ("RLKV_WAIT_POLICY_ONLINE", "RLKV_WAIT_POLICY_EPS", "RLKV_WAIT_POLICY_NMIN", "RLKV_WAIT_POLICY_SEED",
                  "RLKV_WAIT_POLICY_FORGET", "RLKV_TTFT_FEED", "RLKV_WAIT_POLICY_LIVE", "RLKV_WAIT_POLICY"):
            self.assertIn(f'"{k}"', src, f"{k} is read by the tier and not stamped: the pair would read as A/A")


class ItRefusesRatherThanFallingBack(unittest.TestCase):
    """Every refusal is a refusal to run the RULE under a policy's name."""
    BLK = SRC.split('if int(_g.get("wait_policy_online") or 0):', 1)[1][:2400]

    def test_it_refuses_to_run_beside_a_fitted_or_live_policy(self):
        self.assertIn("cannot run beside", self.BLK)

    def test_it_refuses_an_exploration_share_that_is_not_a_share(self):
        self.assertIn("0.0 < _eps <= 0.5", self.BLK)

    def test_it_refuses_to_run_without_the_clients_feed(self):
        self.assertIn("needs RLKV_TTFT_FEED", self.BLK)

    def test_it_refuses_a_memory_shorter_than_nmin(self):
        self.assertIn("_fg < _nmin", self.BLK)

    def test_every_refusal_raises_and_nothing_is_swallowed(self):
        self.assertGreaterEqual(self.BLK.count("raise RuntimeError"), 5)
        self.assertNotIn("except", self.BLK)


class WhileTheWindowFills(unittest.TestCase):
    def test_it_is_the_rule_and_counts_warmup(self):
        t = online_tier(warmup=5); p = plain_tier()
        for i in range(4):
            self.assertEqual(go(t, f"w{i}"), go(p, f"w{i}"))
        self.assertEqual(t.stats.get("wait_policy_warmup", 0), 4)
        self.assertEqual(t.stats.get("wait_policy_decisions", 0), 4)
        self.assertEqual(t.stats.get("wait_policy_inverted", 0), 0)
        self.assertEqual(t._wait_policy_online["pending"], {}, "nothing is rewarded before the window fills")


class AfterTheWindowFills(unittest.TestCase):
    def test_with_no_estimate_it_follows_the_rule(self):
        t = online_tier(eps=1e-9); fill(t, [1e6] * 20); p = plain_tier()
        self.assertEqual(go(t, "a"), go(p, "a"))
        self.assertEqual(t.stats.get("wait_policy_inverted", 0), 0)
        self.assertNotIn("wait_policy_online_q0_est_milli", t.stats)

    def test_it_inverts_where_its_own_estimate_says_inverting_is_faster(self):
        t = online_tier(eps=1e-9); fill(t, [1e6] * 20)          # this margin is in the bottom quintile
        seed_stats(t, 0, follow=[8.0] * 10, invert=[4.0] * 10)
        p = plain_tier()
        self.assertNotEqual(go(t, "b"), go(p, "b"))
        self.assertEqual(t.stats["wait_policy_inverted"], 1)
        self.assertEqual(t.stats["wait_policy_online_q0_est_milli"], 4000)
        self.assertEqual(t.stats["wait_policy_online_inverting_strata"], 1)

    def test_it_follows_where_inverting_is_slower(self):
        t = online_tier(eps=1e-9); fill(t, [1e6] * 20)
        seed_stats(t, 0, follow=[4.0] * 10, invert=[8.0] * 10)
        p = plain_tier()
        self.assertEqual(go(t, "c"), go(p, "c"))
        self.assertEqual(t.stats["wait_policy_online_q0_est_milli"], -4000)
        self.assertEqual(t.stats["wait_policy_online_inverting_strata"], 0)

    def test_only_the_decisions_own_quintile_counts(self):
        t = online_tier(eps=1e-9); fill(t, [-1e6] * 20)         # this margin is in the TOP quintile
        seed_stats(t, 0, follow=[8.0] * 10, invert=[4.0] * 10)  # the bottom one says invert
        p = plain_tier()
        self.assertEqual(go(t, "d"), go(p, "d"))

    def test_nmin_rewards_per_action_before_it_may_act(self):
        t = online_tier(eps=1e-9, nmin=10); fill(t, [1e6] * 20)
        seed_stats(t, 0, follow=[8.0] * 9, invert=[4.0] * 10)
        p = plain_tier()
        self.assertEqual(go(t, "e"), go(p, "e"))
        self.assertNotIn("wait_policy_online_q0_est_milli", t.stats)

    def test_a_decision_is_never_ranked_against_itself(self):
        t = online_tier(); fill(t, [1e6] * 20); n0 = len(t._wait_policy_online["window"])
        go(t, "f")
        self.assertEqual(len(t._wait_policy_online["window"]), n0 + 1)
        blk = SRC.split('_onl = getattr(self, "_wait_policy_online", None)', 1)[1][:4500]   # the block grew with T90/T91
        self.assertLess(blk.index("_rank = sum("), blk.index("_w.append(_m)"))


class TheCoin(unittest.TestCase):
    def test_it_explores_at_its_share_and_every_explored_decision_is_an_inversion_here(self):
        """With no estimate the greedy action is follow, so every explored decision is the opposite: an inversion."""
        d = tempfile.mkdtemp(); log = os.path.join(d, "dec.jsonl")
        t = online_tier(eps=0.2, seed=80, log=log); fill(t, [1e6] * 20)
        for i in range(300):
            go(t, f"x{i}")
        ex = t.stats.get("wait_policy_explored", 0)
        self.assertTrue(35 <= ex <= 90, f"explored {ex} of 300 at eps=0.2")
        self.assertEqual(t.stats.get("wait_policy_inverted", 0), ex)
        with open(log) as fh:
            rows = [json.loads(l) for l in fh if l.strip()]
        self.assertEqual(sum(1 for r in rows if r["explored"]), ex)
        for r in rows:
            self.assertIn(r["stratum"], (0, 1, 2, 3, 4)); self.assertIsNone(r["online_est_milli"])
            self.assertEqual(r["policy_inverted"], r["defer"] != r["rule_defer"],
                             "rule_defer must stay the RULE's decision so policy_inverted means what it says")
            self.assertEqual(r["policy_inverted"], r["explored"])

    def test_the_coin_is_seeded_so_the_explored_set_is_reproducible(self):
        a = online_tier(eps=0.2, seed=5); b = online_tier(eps=0.2, seed=5)
        fill(a, [1e6] * 20); fill(b, [1e6] * 20)
        self.assertEqual([go(a, f"s{i}") for i in range(60)], [go(b, f"s{i}") for i in range(60)])


class TheRewardPath(unittest.TestCase):
    def _feed(self, lines):
        d = tempfile.mkdtemp(); p = os.path.join(d, "feed.jsonl")
        with open(p, "w") as f:
            for rid, ttft in lines:
                f.write(json.dumps({"rid": rid, "ttft": ttft}) + "\n")
        return p

    def test_a_decision_is_pending_until_the_client_reports_its_ttft(self):
        feed = self._feed([("rlkv000123", 4.0)])
        t = online_tier(eps=1e-9, feed=feed); fill(t, [1e6] * 20)
        go(t, "cmpl-rlkv000123-0-abc")                       # vLLM's id wraps the client's fixed-width token
        self.assertEqual(list(t._wait_policy_online["pending"]), ["cmpl-rlkv000123-0-abc"])
        q, inv, _ = t._wait_policy_online["pending"]["cmpl-rlkv000123-0-abc"]
        self.assertEqual((q, inv), (0, False))
        self.assertEqual(t._poll_ttft_feed(), 1)
        self.assertEqual(t._wait_policy_online["pending"], {})
        self.assertEqual(t.stats["wait_policy_rewards"], 1)
        self.assertEqual(t._wait_policy_online["stats"][0][:2], [1.0, 4.0])
        self.assertEqual(t.stats["wait_policy_online_q0_n_follow"], 1)
        self.assertEqual(t.stats.get("wait_policy_online_q0_n_invert", 0), 0)

    def test_rewards_credit_the_action_that_was_taken_including_an_explored_one(self):
        t = online_tier(eps=1e-9)
        onl = t._wait_policy_online
        onl["pending"]["cmpl-rlkv000001-0"] = (2, True, 0.0); onl["pending"]["cmpl-rlkv000002-0"] = (2, False, 0.0)
        t._ttft_feed = self._feed([("rlkv000001", 3.0), ("rlkv000002", 9.0), ("rlkv000009", 1.0)])
        self.assertEqual(t._poll_ttft_feed(), 2, "an unknown rid is skipped, not counted")
        self.assertEqual(onl["stats"][2], [1.0, 9.0, 81.0, 1.0, 3.0, 9.0])

    def test_rewards_change_the_next_decision(self):
        t = online_tier(eps=1e-9, nmin=3); fill(t, [1e6] * 20); p = plain_tier()
        self.assertEqual(go(t, "before"), go(p, "before"), "nothing learned yet: the rule")
        onl = t._wait_policy_online
        for i in range(3):
            onl["pending"][f"cmpl-rlkv00010{i}-0"] = (0, False, 0.0); onl["pending"][f"cmpl-rlkv00020{i}-0"] = (0, True, 0.0)
        t._ttft_feed = self._feed([(f"rlkv00010{i}", 8.0) for i in range(3)] + [(f"rlkv00020{i}", 2.0) for i in range(3)])
        self.assertEqual(t._poll_ttft_feed(), 6)
        self.assertNotEqual(go(t, "after"), go(p, "after"), "its own rewards say inverting is 6 s faster here")
        self.assertEqual(t.stats["wait_policy_online_q0_est_milli"], 6000)

    def test_the_drain_leaves_the_sticky_records_alone_when_there_is_no_ttft_bandit(self):
        t = online_tier(feed=self._feed([("rlkv000123", 4.0)]))
        t._req_decision["cmpl-rlkv000123-0"] = ("defer", None, 0.0, None)
        t._poll_ttft_feed()
        self.assertIn("cmpl-rlkv000123-0", t._req_decision)

    def test_the_tick_drains_the_feed_for_the_online_policy(self):
        blk = SRC.split("def get_finished_jobs(self)", 1)[1][:400]
        self.assertIn("_wait_policy_online", blk)
        self.assertIn("_poll_ttft_feed()", blk)

    def test_forgetting_weights_recent_rewards(self):
        onl_all = online_policy_state(0.2, 3, 50, 5, 1, forget=0)
        onl_fg = online_policy_state(0.2, 3, 50, 5, 1, forget=10)
        for onl in (onl_all, onl_fg):
            for i in range(30):
                onl["pending"][f"a{i}"] = (0, False, 0.0)
                T68T.wait_tier()._online_reward(onl, f"a{i}", 8.0)
            for i in range(30):
                onl["pending"][f"b{i}"] = (0, False, 0.0)
                T68T.wait_tier()._online_reward(onl, f"b{i}", 2.0)
            for i in range(5):
                onl["pending"][f"c{i}"] = (0, True, 0.0)
                T68T.wait_tier()._online_reward(onl, f"c{i}", 5.0)
        est_all = online_policy_estimate(onl_all["stats"][0], 3)[0]
        est_fg = online_policy_estimate(onl_fg["stats"][0], 3)[0]
        self.assertAlmostEqual(est_all, 0.0, places=6, msg="remember-everything: mean followed 5.0 vs inverted 5.0")
        self.assertLess(est_fg, -2.0, "with memory ~10 the followed mean is near its recent 2.0, so inverting (5.0) reads slower")


class TheEffectGate(unittest.TestCase):
    GATE = os.path.join(REPO, "tools", "effect_gate.py")

    def _judge(self, text, n, arm="t80_online_p1l"):
        spec = importlib.util.spec_from_file_location("eg", self.GATE)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m.judge(arm, text, n)

    def _log(self, dec=1400, wu=100, ex=260, inv=800, rw=1200, est=(0, 1, 2), share_defer=0.7, online=True):
        d = int(1000 * share_defer); f = 1000 - d
        banner = ("RLKV: RESTRICTED WAIT POLICY ACTIVE (T80 ONLINE: a rule-anchored causal bandit...)\n" if online
                  else "RLKV: RESTRICTED WAIT POLICY ACTIVE (T79 LIVE: ...)\n")
        ests = " ".join(f"wait_policy_online_q{q}_est_milli={v}" for q, v in zip(est, (2500, -300, 900, 100, -50)))
        return (banner + "WAIT-VS-RECOMPUTE GATE ACTIVE\nmodel': '/home/alisher/RL_KV/models/llama-2-7b-hf'\n"
                f"RLKV-SSD tier= loads=16252 store_failed=0 wait_decisions=1575 wait_defer={d} wait_fetch={f} "
                f"wait_prefill_us_per_token=271 wait_svc_mbps=761 wait_policy_decisions={dec} wait_policy_inverted={inv} "
                f"wait_policy_warmup={wu} wait_policy_explored={ex} wait_policy_rewards={rw} {ests}\n")

    def test_a_blind_learner_is_failed_at_300(self):
        verdict, lines = self._judge(self._log(dec=200, wu=100, ex=20, inv=20, rw=0, est=()), 300)
        self.assertEqual(verdict, "FAIL", lines)
        self.assertTrue(any("FAIL" in l and "online policy rewarded" in l for l in lines), lines)

    def test_a_healthy_learner_passes_at_1500(self):
        verdict, lines = self._judge(self._log(), 1500)
        self.assertEqual(verdict, "PASS", lines)
        self.assertTrue(any("NOTE" in l and "online policy inverted" in l for l in lines), lines)

    def test_it_is_not_failed_for_inverting_nearly_everything(self):
        verdict, lines = self._judge(self._log(inv=1290, share_defer=0.97), 1500)
        self.assertEqual(verdict, "PASS", lines)
        self.assertFalse(any(l.startswith("  FAIL") and "POLICY not a constant" in l for l in lines), lines)
        self.assertFalse(any(l.startswith("  FAIL") and "deferral share" in l for l in lines), lines)

    def test_a_learner_that_stopped_exploring_is_failed(self):
        verdict, lines = self._judge(self._log(ex=0), 1500)
        self.assertEqual(verdict, "FAIL", lines)
        self.assertTrue(any("FAIL" in l and "online policy exploring" in l for l in lines), lines)

    def test_a_learner_with_estimates_in_too_few_quintiles_is_failed(self):
        verdict, lines = self._judge(self._log(est=(0,)), 1500)
        self.assertEqual(verdict, "FAIL", lines)
        self.assertTrue(any("FAIL" in l and "quintiles" in l for l in lines), lines)

    def test_the_t68_band_still_guards_the_fitted_and_live_policies(self):
        verdict, lines = self._judge(self._log(inv=1390, online=False), 1500)
        self.assertTrue(any(l.startswith("  FAIL") and "POLICY not a constant" in l for l in lines), lines)


class ThePreflight(unittest.TestCase):
    def _tool(self):
        spec = importlib.util.spec_from_file_location("tp", os.path.join(REPO, "tools", "treatment_preflight.py"))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m

    def test_build_refuses_an_online_arm_without_the_feed(self):
        m = self._tool()
        with self.assertRaises(RuntimeError):
            m.build(m.parse_env(f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait RLKV_WAIT_POLICY_ONLINE=1"))

    def test_build_wires_it_and_exercise_moves_its_counters(self):
        m = self._tool()
        tier, g = m.build(m.parse_env(f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait "
                                      f"RLKV_WAIT_POLICY_ONLINE=1 RLKV_TTFT_FEED=/tmp/rlkv_t80_test_feed.jsonl"))
        self.assertIsNotNone(tier._wait_policy_online)
        st = m.exercise(tier)
        self.assertNotIn("__error__", st, st)
        self.assertGreater(st.get("wait_policy_decisions", 0), 0)
        self.assertGreater(st.get("wait_policy_warmup", 0), 0)

    def test_a_plain_wait_arm_does_not_get_it(self):
        m = self._tool()
        tier, g = m.build(m.parse_env(f"RLKV_FETCH_GATE_BYTES={256*MB} RLKV_FETCH_GATE_MODE=wait"))
        self.assertIsNone(tier._wait_policy_online)


class TheBannerAndTheRuleWhenOff(unittest.TestCase):
    def test_the_banner_carries_the_phrase_the_gate_keys_on_and_names_the_arm(self):
        blk = SRC.split("if self._wait_policy_online is not None:\n                _o = self._wait_policy_online\n                logger.warning(", 1)[1][:300]
        self.assertIn("RESTRICTED WAIT POLICY ACTIVE", blk)
        self.assertIn("T80 ONLINE", blk)

    def test_off_means_byte_identical_decisions(self):
        a = plain_tier(); b = T68T.wait_tier(); b._wait_policy = None
        for i in range(6):
            self.assertEqual(go(a, f"o{i}"), go(b, f"o{i}"))
        self.assertNotIn("wait_policy_decisions", b.stats)


if __name__ == "__main__":
    unittest.main()
