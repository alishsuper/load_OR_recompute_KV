"""T89's forced-deferral dose and T90's congestion price, in the tier and in the guards (2026-09-11).

T68 and T80 both lost on requests they never decided: the extra deferrals a policy makes add prefill to the GPU
queue everyone waits behind, and the two arms price that externality at -4.35 and -4.48 s per excess deferral.
Both sit at LARGE excess (44 and 20 points of deferral share) and nothing is known below that, which is exactly
the range a learner would operate in. T89 dials the excess with a seeded dose so the curve can be measured near
the rule's own operating point; T90 raises the learner's bar from "est > 0" to "est > the measured price".

These tests pin: both knobs are off by default and parsed when set; every refusal that would let a dose or a price
run as something else; the dose only ever ADDS deferrals, only on priced sticky decisions, never touches the rule's
own answer, and is seeded; the price raises the learner's bar and 0 reproduces T80 exactly; the banners carry the
phrases the guards key on; the effect gate fails a dose that never fired; and all three variables are stamped.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO); sys.path.insert(0, os.path.join(REPO, "tests"))
import bounded_fs_tier                                                   # noqa: E402
from bounded_fs_tier import gate_config_from_env, online_policy_state    # noqa: E402
import test_t68_restricted_policy as T68T                                # noqa: E402
from test_t79_live_quantiles import go                                   # noqa: E402

MB = T68T.MB
SRC = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()


def dosed_tier(frac=0.5, seed=89, log=None):
    t = T68T.wait_tier(); t._wait_policy = None; t._wait_policy_live = None; t._wait_policy_online = None
    t._wait_force_defer_frac = frac
    import random
    t._wait_force_defer_rng = random.Random(seed)
    if log:
        t._wait_log_path = log
    return t


def priced_learner(price_ms, warmup=5, window=50):
    t = T68T.wait_tier(); t._wait_policy = None; t._wait_policy_live = None
    t._wait_policy_online = online_policy_state(1e-9, 10, window, warmup, 80, 0)
    t._wait_policy_online["price_s"] = price_ms / 1000.0
    t._ttft_feed = None; t._ttft_feed_pos = 0; t._ttft_feed_err = 0; t._ttft_ema = None; t._ttft = None
    t._wait_force_defer_frac = 0.0
    return t


def seed_stats(t, q, follow=(), invert=()):
    row = t._wait_policy_online["stats"].setdefault(q, [0.0] * 6)
    for v in follow:
        row[0] += 1; row[1] += v; row[2] += v * v
    for v in invert:
        row[3] += 1; row[4] += v; row[5] += v * v


class Config(unittest.TestCase):
    def test_both_knobs_are_off_by_default(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "wait", "RLKV_FETCH_GATE_BYTES": str(256 * MB)})
        self.assertEqual(g["wait_force_defer_frac"], 0.0)
        self.assertEqual(g["wait_policy_price_ms"], 0.0)
        t = T68T.wait_tier()
        self.assertEqual(getattr(t, "_wait_force_defer_frac", 0.0), 0.0)

    def test_they_are_parsed_when_set(self):
        g = gate_config_from_env({"RLKV_WAIT_FORCE_DEFER_FRAC": "0.22", "RLKV_WAIT_FORCE_DEFER_SEED": "7",
                                  "RLKV_WAIT_POLICY_PRICE_MS": "1800"})
        self.assertEqual((g["wait_force_defer_frac"], g["wait_force_defer_seed"], g["wait_policy_price_ms"]),
                         (0.22, 7, 1800.0))

    def test_all_three_are_stamped_in_provenance(self):
        with open(os.path.join(REPO, "tools", "provenance.py")) as fh:
            src = fh.read()
        for k in ("RLKV_WAIT_FORCE_DEFER_FRAC", "RLKV_WAIT_FORCE_DEFER_SEED", "RLKV_WAIT_POLICY_PRICE_MS"):
            self.assertIn(f'"{k}"', src, f"{k} is read by the tier and unstamped: the pair would read as A/A")


class ItRefusesRatherThanRunAsSomethingElse(unittest.TestCase):
    BLK = SRC.split('self._wait_force_defer_frac = float(_g.get("wait_force_defer_frac") or 0.0)', 1)[1][:900]

    def test_a_dose_of_one_is_refused_because_it_is_the_never_fetch_constant(self):
        self.assertIn("0.0 <= self._wait_force_defer_frac <= 0.9", self.BLK)
        self.assertIn("not a dose", self.BLK)

    def test_a_dose_outside_the_wait_rule_is_refused(self):
        self.assertIn("needs the wait rule", self.BLK)

    def test_a_negative_price_is_refused(self):
        blk = SRC.split('_price = float(_g.get("wait_policy_price_ms") or 0.0)', 1)[1][:400]
        self.assertIn("cannot be negative", blk)
        self.assertIn("raise RuntimeError", blk)

    def test_nothing_is_swallowed(self):
        self.assertNotIn("except", self.BLK)


class TheDose(unittest.TestCase):
    def test_it_only_ever_adds_deferrals_never_removes_one(self):
        """A decision the rule already deferred must be untouched: the excess is exactly the dose."""
        t = dosed_tier(frac=0.9); plain = T68T.wait_tier(); plain._wait_policy = None
        for i in range(8):
            a = go(t, f"d{i}", inflight=900 * MB)       # the rule DEFERS these
            b = go(plain, f"d{i}", inflight=900 * MB)
            self.assertTrue(a and b, "the fixture must defer here for this test to mean anything")
        self.assertEqual(t.stats.get("wait_forced_defer", 0), 0, "the dose fired on a decision the rule already deferred")

    def test_it_doses_the_rules_fetch_decisions(self):
        t = dosed_tier(frac=0.9); plain = T68T.wait_tier(); plain._wait_policy = None
        flipped = 0
        for i in range(8):
            a = go(t, f"f{i}", inflight=0)              # the rule FETCHES these
            b = go(plain, f"f{i}", inflight=0)
            self.assertFalse(b, "the fixture must fetch here for this test to mean anything")
            flipped += int(a)
        self.assertGreater(flipped, 0)
        self.assertEqual(t.stats["wait_forced_defer"], flipped)

    def test_the_dose_is_seeded_and_reproducible(self):
        """One tier, many decisions -- a fresh tier per decision would only ever draw the RNG's first value."""
        def run(seed):
            t = dosed_tier(frac=0.5, seed=seed)
            return [go(t, f"s{i}", inflight=0) for i in range(12)]
        self.assertEqual(run(3), run(3))
        self.assertNotEqual(run(3), run(11), "two seeds produced the same dose pattern over twelve decisions")

    def test_the_log_keeps_the_rules_own_answer_beside_the_dosed_one(self):
        d = tempfile.mkdtemp(); log = os.path.join(d, "dec.jsonl")
        t = dosed_tier(frac=0.9, log=log)
        for i in range(24):                       # _wait_log buffers twenty rows before it writes
            go(t, f"L{i}", inflight=0)
        with open(log) as fh:
            rows = [json.loads(x) for x in fh if x.strip()]
        forced = [r for r in rows if r.get("forced")]
        self.assertTrue(forced, "no row was marked forced")
        for r in forced:
            self.assertTrue(r["defer"], "a forced row must have deferred")
            self.assertFalse(r["rule_defer"], "the rule's own answer must survive the dose")

    def test_a_zero_dose_is_byte_identical_to_the_rule(self):
        t = dosed_tier(frac=0.0); plain = T68T.wait_tier(); plain._wait_policy = None
        for i in range(6):
            self.assertEqual(go(t, f"z{i}", inflight=0), go(plain, f"z{i}", inflight=0))
        self.assertEqual(t.stats.get("wait_forced_defer", 0), 0)


class ThePrice(unittest.TestCase):
    def test_a_price_of_zero_is_t80s_bar(self):
        t = priced_learner(0)
        t._wait_policy_online["window"].extend([1e6] * 20)          # bottom quintile
        seed_stats(t, 0, follow=[8.0] * 10, invert=[4.0] * 10)      # est +4,000 ms
        plain = T68T.wait_tier(); plain._wait_policy = None; plain._wait_policy_online = None
        self.assertNotEqual(go(t, "a", inflight=0), go(plain, "a", inflight=0), "at price 0 a positive estimate must invert, as T80 did")

    def test_a_price_above_the_estimate_stops_the_inversion(self):
        t = priced_learner(5000)                                     # 5,000 ms price
        t._wait_policy_online["window"].extend([1e6] * 20)
        seed_stats(t, 0, follow=[8.0] * 10, invert=[4.0] * 10)       # est +4,000 ms < price
        plain = T68T.wait_tier(); plain._wait_policy = None; plain._wait_policy_online = None
        self.assertFalse(go(plain, "b", inflight=0), "the fixture must FETCH here: the inversion under test is a deferral")
        self.assertEqual(go(t, "b", inflight=0), go(plain, "b", inflight=0), "an estimate below the price must NOT buy an inversion that defers")
        self.assertEqual(t.stats.get("wait_policy_inverted", 0), 0)

    def test_a_price_below_the_estimate_still_allows_it(self):
        t = priced_learner(1800)
        t._wait_policy_online["window"].extend([1e6] * 20)
        seed_stats(t, 0, follow=[8.0] * 10, invert=[4.0] * 10)       # est +4,000 ms > 1,800
        plain = T68T.wait_tier(); plain._wait_policy = None; plain._wait_policy_online = None
        self.assertNotEqual(go(t, "c", inflight=0), go(plain, "c", inflight=0))
        self.assertEqual(t.stats["wait_policy_inverted"], 1)

    def test_the_price_does_not_apply_where_the_inversion_fetches(self):
        """An inversion on a decision the rule DEFERS removes a deferral -- it relieves the queue rather than loading it,
        so T80's bar of 0 stays. Only inversions that add a deferral pay the price."""
        t = priced_learner(5000)
        t._wait_policy_online["window"].extend([-1e6] * 20)         # a huge queue ranks at the TOP: q4
        seed_stats(t, 4, follow=[8.0] * 10, invert=[4.0] * 10)       # est +4,000 ms, below the 5,000 price
        plain = T68T.wait_tier(); plain._wait_policy = None; plain._wait_policy_online = None
        self.assertTrue(go(plain, "d", inflight=900 * MB), "the fixture must DEFER here")
        self.assertNotEqual(go(t, "d", inflight=900 * MB), go(plain, "d", inflight=900 * MB),
                            "a fetching inversion must not be charged the deferral price")

    def test_the_bar_is_conditional_on_the_rules_own_decision_in_the_source(self):
        blk = SRC.split('_greedy = _e[0] >', 1)[1][:120]
        self.assertIn('(0.0 if defer else _bar)', blk)

    def test_the_bar_is_the_price_not_zero_in_the_source(self):
        blk = SRC.split('_bar = _onl.get("price_s", 0.0)', 1)[1][:900]
        self.assertIn('_greedy = _e[0] > (0.0 if defer else _bar)', blk)


class TheLockedExploration(unittest.TestCase):
    def _learner(self, eps, eps_locked):
        t = priced_learner(0)
        t._wait_policy_online["eps"] = eps
        t._wait_policy_online["eps_locked"] = eps_locked
        return t

    def test_default_keeps_t80s_rate(self):
        g = gate_config_from_env({"RLKV_WAIT_POLICY_ONLINE": "1"})
        self.assertEqual(g["wait_policy_eps_locked"], -1.0)
        onl = getattr(T68T.wait_tier(), "_wait_policy_online", None)
        if onl is not None:
            self.assertIsNone(onl.get("eps_locked"))

    def test_a_stratum_without_an_estimate_still_explores_at_eps(self):
        t = self._learner(eps=1.0, eps_locked=0.0)                  # eps 100%, locked 0%
        t._wait_policy_online["window"].extend([1e6] * 20)
        plain = T68T.wait_tier(); plain._wait_policy = None; plain._wait_policy_online = None
        # no stats at all -> no estimate -> eps applies -> the coin (100%) inverts
        self.assertNotEqual(go(t, "e", inflight=0), go(plain, "e", inflight=0))
        self.assertEqual(t.stats["wait_policy_explored"], 1)

    def test_a_stratum_with_an_estimate_explores_at_eps_locked(self):
        t = self._learner(eps=1.0, eps_locked=0.0)
        t._wait_policy_online["window"].extend([1e6] * 20)
        seed_stats(t, 0, follow=[4.0] * 10, invert=[8.0] * 10)      # est -4,000 ms: greedy = follow
        plain = T68T.wait_tier(); plain._wait_policy = None; plain._wait_policy_online = None
        # estimate present -> eps_locked (0%) applies -> no coin -> follows the rule
        self.assertEqual(go(t, "f", inflight=0), go(plain, "f", inflight=0))
        self.assertEqual(t.stats.get("wait_policy_explored", 0), 0)

    def test_a_rate_above_one_is_refused_in_the_source(self):
        blk = SRC.split('_el = float(_g.get("wait_policy_eps_locked")', 1)[1][:300]
        self.assertIn("raise RuntimeError", blk)
        self.assertIn("a probability", blk)

    def test_it_is_stamped(self):
        with open(os.path.join(REPO, "tools", "provenance.py")) as fh:
            self.assertIn('"RLKV_WAIT_POLICY_EPS_LOCKED"', fh.read())


class TheBanners(unittest.TestCase):
    def test_the_dose_banner_names_what_it_does(self):
        blk = SRC.split('if getattr(self, "_wait_force_defer_frac", 0.0) > 0:', 1)[1][:700]
        self.assertIn("FORCED DEFERRAL DOSE ACTIVE", blk)
        self.assertIn("rule_defer", blk)

    def test_the_price_banner_says_it_was_measured_not_chosen(self):
        blk = SRC.split('if _o.get("price_s"):', 1)[1][:700]
        self.assertIn("ONLINE POLICY CONGESTION PRICE ACTIVE", blk)
        self.assertIn("not chosen", blk)


class TheEffectGate(unittest.TestCase):
    GATE = os.path.join(REPO, "tools", "effect_gate.py")

    def _judge(self, text, n, arm="t89_x10_p1l"):
        spec = importlib.util.spec_from_file_location("eg", self.GATE)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m.judge(arm, text, n)

    def _log(self, forced=180, defer=700, fetch=300):
        return ("RLKV: FORCED DEFERRAL DOSE ACTIVE (T89: ...)\nWAIT-VS-RECOMPUTE GATE ACTIVE\n"
                "model': '/home/alisher/RL_KV/models/llama-2-7b-hf'\n"
                f"RLKV-SSD tier= loads=16252 store_failed=0 wait_decisions=1000 wait_defer={defer} wait_fetch={fetch} "
                f"wait_prefill_us_per_token=271 wait_svc_mbps=761 wait_forced_defer={forced}\n")

    def test_a_dose_that_never_fired_fails(self):
        verdict, lines = self._judge(self._log(forced=0), 300)
        self.assertEqual(verdict, "FAIL", lines)
        self.assertTrue(any("FAIL" in l and "forced deferral dose acting" in l for l in lines), lines)

    def test_a_dosed_arm_passes_and_its_share_is_reported_not_banded(self):
        verdict, lines = self._judge(self._log(), 1500)
        self.assertEqual(verdict, "PASS", lines)
        self.assertTrue(any("NOTE" in l and "dosed deferral share" in l for l in lines), lines)


if __name__ == "__main__":
    unittest.main()
