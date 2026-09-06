"""T37b (2026-09-06): the lane-4 randomised counterfactual bound -- registered thresholds, the join, validity, and the verdicts."""
import json
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import lane4_counterfactual as cf  # noqa: E402


def synth(n=2400, flip_frac=0.10, flip_gain_s=0.0, seed=1):
    """A wait-rule arm: margin ~ U(-1, 1) s, tokens in two classes, TTFT = base + noise; flipped rows shift by flip_gain_s
    (negative = flipping was FASTER by that much, i.e. the rule's branch was wrong in every context)."""
    rng = random.Random(seed)
    log, results = [], []
    for i in range(n):
        margin = rng.uniform(-1.0, 1.0); tokens = rng.choice([1024, 8192]); rule_defer = margin > 0
        flipped = rng.random() < flip_frac
        ttft = 6.0 + 0.3 * rng.gauss(0, 1) + (flip_gain_s if flipped else 0.0)
        log.append({"t": i, "req_id": f"cmpl-rlkv{i:06d}-0-abc", "tokens": tokens, "sticky": True, "margin": round(margin, 4),
                    "rule_defer": rule_defer, "flipped": flipped, "defer": (not rule_defer) if flipped else rule_defer})
        results.append({"index": i, "ttft": ttft, "error": None})
    return log, results


def write(log, results):
    d = tempfile.mkdtemp()
    lp, rp = os.path.join(d, "dec.jsonl"), os.path.join(d, "res.json")
    open(lp, "w").write("\n".join(json.dumps(r) for r in log) + "\n")
    json.dump({"results": results}, open(rp, "w"))
    return lp, rp


class Registration(unittest.TestCase):
    def test_thresholds_are_the_registered_ones(self):
        self.assertEqual((cf.MIN_FLIPS, cf.MIN_PER_BUCKET, cf.TOKEN_SPLIT, cf.BOOT, cf.PERMS), (200, 10, None, 1000, 1000))
        self.assertEqual((cf.PASS_H_MS, cf.PASS_HI_MS, cf.FAIL_H_MS, cf.FAIL_LO_MS), (100.0, 200.0, 300.0, 100.0))
        for k in ("REGISTRATION", "quintiles of the rule's margin", "gain_b = mean TTFT(followed) - mean TTFT(flipped)",
                  "H = sum_b (n_b / N) x max(0, gain_b)", "no estimator is fitted", "permutation null", "H_adj = H - mean(H_null)",
                  "Amended 09-06 23:05, before the arm ran", "MEDIAN prompt"):
            self.assertIn(k, cf.__doc__, k)


class JoinAndBuckets(unittest.TestCase):
    def test_join_uses_the_wrapped_request_id_and_the_first_sticky_priced_row(self):
        log, results = synth(n=60)
        log.insert(0, dict(log[0], sticky=False, margin=9.9))          # a non-sticky pricing row for the same request: ignored
        log.insert(0, dict(log[1], margin=None))                        # a cold-start row: ignored
        lp, rp = write(log, results)
        rows = cf.load(lp, rp)
        self.assertEqual(len(rows), 60); r0 = next(r for r in rows if r["rid"] == "rlkv000000")
        self.assertNotEqual(r0["margin"], 9.9)

    def test_buckets_are_quintiles_times_two_token_classes(self):
        log, results = synth(n=1000)
        rows = cf.bucket_of(cf.load(*write(log, results)))
        keys = {r["bucket"] for r in rows}
        self.assertEqual(len(keys), 10); self.assertEqual({k[0] for k in keys}, set(range(5))); self.assertEqual({k[1] for k in keys}, {0, 1})


class Verdicts(unittest.TestCase):
    def test_rule_at_the_ceiling_passes_against_its_own_noise(self):
        out = cf.bound(cf.load(*write(*synth(flip_gain_s=0.0))))
        self.assertTrue(out["valid"], out)
        self.assertLessEqual(out["headroom_ms"], out["null_p95_ms"]); self.assertLessEqual(out["headroom_adj_ms"], 100)
        self.assertTrue(out["verdict"].startswith("PASS"), out["verdict"])
        self.assertGreater(out["null_mean_ms"], 0, "max(0, .) makes H positive under pure noise; the null must show it")

    def test_a_learner_with_room_fails(self):
        out = cf.bound(cf.load(*write(*synth(flip_gain_s=-0.6))))     # flipping is 600 ms faster everywhere
        self.assertTrue(out["valid"]); self.assertGreater(out["headroom_adj_ms"], 300); self.assertGreater(out["headroom_ms"], out["null_p95_ms"])
        self.assertTrue(out["verdict"].startswith("FAIL CONDITION MET"), out["verdict"])

    def test_too_few_flips_is_invalid_and_claims_no_number(self):
        out = cf.bound(cf.load(*write(*synth(n=600, flip_frac=0.10))))    # ~60 flips < 200
        self.assertFalse(out["valid"]); self.assertIsNone(out["headroom_ms"]); self.assertTrue(out["verdict"].startswith("INVALID"))

    def test_bound_is_never_negative_and_bootstrap_is_seeded(self):
        rows = cf.load(*write(*synth(flip_gain_s=+0.6)))                   # flipping is SLOWER everywhere: nothing to gain
        a = cf.bound(rows); b = cf.bound(rows)
        self.assertEqual(a["headroom_ms"], 0.0); self.assertEqual(a["ci_ms"], b["ci_ms"]); self.assertEqual(a["null_p95_ms"], b["null_p95_ms"])

    def test_main_prints_the_registration_before_the_number(self):
        import io, contextlib
        lp, rp = write(*synth())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cf.main(["x", lp, rp])
        out = buf.getvalue(); self.assertEqual(rc, 0)
        self.assertLess(out.index("REGISTRATION"), out.index("HEADROOM H =")); self.assertIn("permutation null", out)


    def test_token_split_is_the_runs_median_when_not_pinned(self):
        # 09-06 23:05: every priced request on hiloc4800L exceeds 4,096 tokens; a fixed split gave one class
        log, results = synth(n=400)
        for r in log: r["tokens"] = 6000 + (int(r["req_id"][9:15]) % 2) * 3000        # 6,000 / 9,000, no row under 4,096
        rows = cf.bucket_of(cf.load(*write(log, results)))
        self.assertEqual({r["bucket"][1] for r in rows}, {0, 1})


if __name__ == "__main__":
    unittest.main()
