"""tools/five_terms.py (2026-10-07): the five-term estimates read from banked arms.

Pinned: the decision line is parsed field by field (a wrong group index would put the hit size where the price belongs); a load is
assigned to a tier only when the OTHER tier has no part in it, so a blended CPU+SSD load is never read as either; the request id
joins the scheduler's decision to the workers' retrieve lines.
"""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import five_terms as F  # noqa: E402

DEC = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{rid}-0-ab L=6767 gpu={gpu} hits=3328 hC={hc} hS={hs} p_us={p} rC_mbps=0 rS_mbps=0 "
       "waitS_ms=0 cut=3328 class={cls} tie=0 t_load_ms=0 t_rec_ms=0 rtt_us={rtt} rule_us={rule} would=all pr_load_ms=0 pr_rec_ms=771\n")
RET = ("(Worker_TP0 pid=2) [2026-10-07 03:01:56,084] LMCache INFO: [req_id=cmpl-rlkv{rid}-0-ab] Retrieved 3328 out of 3328 required tokens "
       "(from 3328 total tokens). size: 0.8125 gb, cost {ms} ms, throughput: 2.3 GB/s; (cache_engine.py:958:lmcache.v1.cache_engine)\n")


class Reading(unittest.TestCase):
    def test_the_decision_line_is_parsed_field_by_field(self):
        d = F.decisions(DEC.format(rid="000023", gpu=16, hc=0, hs=13, p=233, cls="coin_rec", rtt=966, rule=459))
        self.assertEqual(d["rlkv000023"], dict(L=6767, gpu=16, hits=3328, hC=0, hS=13, p=233, cls="coin_rec", rtt=966, rule=459))

    def test_a_load_counts_for_a_tier_only_when_the_other_tier_has_no_part(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "logs"))
            text = (DEC.format(rid="000001", gpu=0, hc=0, hs=13, p=233, cls="coin_load", rtt=1000, rule=500)
                    + DEC.format(rid="000002", gpu=0, hc=13, hs=0, p=233, cls="all", rtt=1000, rule=500)
                    + DEC.format(rid="000003", gpu=0, hc=6, hs=7, p=233, cls="all", rtt=1000, rule=500)
                    + DEC.format(rid="000004", gpu=0, hc=0, hs=13, p=233, cls="coin_rec", rtt=1000, rule=500)
                    + RET.format(rid="000001", ms="665.6") + RET.format(rid="000002", ms="33.28")
                    + RET.format(rid="000003", ms="300.0"))
            with open(os.path.join(root, "logs", "serve_lmcache_lm_x.log"), "w") as fh:
                fh.write(text)
            r = F.read("lm_x", root)
            self.assertEqual([round(x) for x in r["ssd"]], [200], "only the SSD-only LOADED hit; not the blend, not the recomputed one")
            self.assertEqual([round(x) for x in r["cpu"]], [10])
            self.assertEqual(r["tdec"], [1.5, 1.5, 1.5, 1.5])
            self.assertEqual(r["p"], [233] * 4)

    def test_the_hit_rate_counts_requests_and_splits_by_tier(self):
        decs = {"a": dict(hS=13, hC=0, gpu=0), "b": dict(hS=0, hC=13, gpu=16), "c": dict(hS=7, hC=6, gpu=0)}
        self.assertEqual(F.hit_rate(decs, 6), (0.5, 2 / 3, 2 / 3, 1 / 3))
        self.assertIsNone(F.hit_rate({}, 6)); self.assertIsNone(F.hit_rate(decs, 0))

    def test_quantile(self):
        self.assertEqual(F.quantile(list(range(10)), 0.9), 9)
        self.assertIsNone(F.quantile([], 0.5))


if __name__ == "__main__":
    unittest.main()
