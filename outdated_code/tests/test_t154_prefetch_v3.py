"""T154 (2026-10-12): prefetch pilot 3 -- the realized drive rate in lmcache_hook/rlkv_prefetch.py, its runner, reader and launcher.

Pinned here, and why:
  * with RLKV_PREFETCH_RATE unset or "read" the fit is priced at R_S (T152 exactly); with "realized" it is priced at the promotions'
    own rate once REAL_MIN of them have completed, and at R_S x REAL_BOOT before -- a slower rate makes fewer hits fit;
  * every completed promotion feeds the realized rate (its bytes over the wall time of its reads);
  * the decision note carries the wait in line only in a T154 arm (T150's and T152's note is unchanged);
  * the runner is T150's machinery verbatim, three busy-load arms with the treatment lw and the pinned share 0.25;
  * the reader compares loaded and recomputed prefetched requests AFTER their waits; the launcher waits for T152, lands T73's exit
    line first, merges t154 and runs i1 / i2 on unused names.
"""
import os
import re
import subprocess
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import test_rlkv_prefetch as T  # noqa: E402
P, S = T.P, T.S
MB = T.MB
R, R150, L = "scripts/t154_prefetch_v3.sh", "scripts/t150_prefetch_pilot.sh", "scripts/gated_t154_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheRealizedRate(unittest.TestCase):
    def setUp(self):
        T.reset()
        with P._lock:
            P._real["bps"] = None; P.stats["pf_real_samples"] = 0; P.stats["pf_real_mbps"] = 0

    def test_read_mode_is_t152(self):
        self.assertEqual(P.fit_rate(2000 * MB, mode="read"), 2000 * MB)

    def test_realized_mode_boots_at_half_of_r_s_then_follows_the_promotions(self):
        self.assertEqual(P.fit_rate(2000 * MB, mode="realized"), 2000 * MB * P.REAL_BOOT)
        self.assertIsNone(P.fit_rate(None, mode="realized"))
        for _ in range(P.REAL_MIN):
            P.note_realized(300 * MB, 1.0)
        self.assertAlmostEqual(P.fit_rate(2000 * MB, mode="realized"), 300 * MB)
        P.note_realized(800 * MB, 1.0)
        self.assertAlmostEqual(P.fit_rate(2000 * MB, mode="realized"), 0.8 * 300 * MB + 0.2 * 800 * MB)
        self.assertEqual(P.stats["pf_real_samples"], P.REAL_MIN + 1)

    def test_a_slower_rate_fits_fewer_chunks(self):
        sizes = [100 * MB] * 10
        self.assertEqual(P.fit_prefix(sizes, 1.0, 1000 * MB, frac=0.8), 8)
        self.assertEqual(P.fit_prefix(sizes, 1.0, 300 * MB, frac=0.8), 2)

    def test_a_promotion_feeds_the_realized_rate(self):
        eng, cpu, disk, keys = T.world(n=3, size=MB)
        with P._lock:
            P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        P.promote(eng, "rlkvpf:r1", "r1", keys)
        self.assertEqual(P.stats["pf_real_samples"], 1); self.assertGreater(P._real["bps"], 0)

    def test_the_note_carries_the_wait_only_in_a_t154_arm(self):
        lev, mode = P.LEVERS, P.RATE_MODE
        try:
            P.LEVERS, P.RATE_MODE = True, "realized"
            with P._lock:
                P._sent["r9"] = (time.time() - 2.0, 1500)
            self.assertRegex(P.pf_note("r9", 13, 0), r"^ pf=1 wait_ms=(19|20|21)\d\d$")
            P.RATE_MODE = "read"
            with P._lock:
                P._sent["r8"] = (time.time() - 2.0, 1500)
            self.assertEqual(P.pf_note("r8", 13, 0), " pf=1")
        finally:
            P.LEVERS, P.RATE_MODE = lev, mode

    def test_every_variable_is_stamped_and_off_by_default(self):
        src = read("lmcache_hook/rlkv_prefetch.py")
        for v in ("RLKV_PREFETCH_RATE", "RLKV_PREFETCH_REAL_MIN", "RLKV_PREFETCH_REAL_BOOT"):
            self.assertIn(v, src)
        self.assertIn('RATE_MODE = os.environ.get("RLKV_PREFETCH_RATE", "read")', src)
        self.assertIn("PREFETCH REALIZED RATE ACTIVE", src)


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t150s_verbatim_except_the_task_name(self):
        self.assertEqual(mach(read(R)).replace("rlkv-t154-", "rlkv-t150-"), mach(read(R150)))

    def test_the_env_the_banners_and_three_busy_arms(self):
        t = read(R)
        self.assertIn("RLKV_PREFETCH_PIN_FRAC=0.25", t); self.assertIn("RLKV_PREFETCH_RATE=realized", t); self.assertIn("RLKV_PREFETCH_LEVERS=1", t)
        self.assertIn('REAL_BANNER=$(echo "$BANNERS" | grep -c "PREFETCH REALIZED RATE ACTIVE")', t)
        a = t.index('ENV_N="$TIMERS_ENV $MINRET_ENV"'); b = t.index('say "cell order', a)
        out = subprocess.run(["bash", "-c", "LMP=lm_i2; ORDER=reverse\n" + t[a:b] + 'for C in $LIST; do echo "${C%%|*}"; done\n'],
                             capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ["lm_i2lw_s8b4", "lm_i2lz_s8b4", "lm_i2ln_s8b4"])
        self.assertIn("tools/t154_analysis.py", t); self.assertIn("=== T154 COMPLETE", t); self.assertNotIn("s32b4", t.split("phase_$PHASE")[1])


class TheReader(unittest.TestCase):
    def test_the_context_is_lw_busy_only_and_restores(self):
        import t154_analysis as A
        with A.lw():
            self.assertEqual((A.B.TREAT, A.B.FAMILY, A.B.LOADS), ("lw", ("ln", "lz", "lw"), ("s8b4",)))
        self.assertEqual((A.B.TREAT, A.B.LOADS), ("lp", ("s8b4", "s32b4")))

    def test_the_after_the_wait_line_parses(self):
        import t154_analysis as A
        line = "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000042-0-x L=6000 gpu=0 hits=3328 hC=13 hS=0 p_us=300 rC_mbps=0 rS_mbps=0 waitS_ms=0 cut=3328 class=cpu tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=1 rule_us=1 pf=1 wait_ms=5200"
        m = A.DEC_WAIT.search(line)
        self.assertEqual((m.group(2), m.group(3)), ("cpu", "5200"))

    def test_the_verdict_is_the_pilots_bar(self):
        import t154_analysis as A
        self.assertTrue(A.verdict([{"s8b4": -400}, {"s8b4": -310}]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict([{"s8b4": 533}, {"s8b4": -100}]).startswith("REFUTES"))
        self.assertEqual(A.verdict([{"s8b4": -400}, {"s8b4": 10}]), "INCONCLUSIVE")


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_t152_lands_t73_first_merges_t154_and_runs_i1_i2(self):
        t = read(L)
        self.assertIn('until grep -q "=== T152 FINISHED" logs/t152_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t154\n", t); self.assertIn("RUNNER=scripts/t154_prefetch_v3.sh", t)
        self.assertIn('for SESSION in "i1 forward" "i2 reverse"; do', t)
        self.assertIn("tools/t154_analysis.py lm_i1 lm_i2", t); self.assertIn("=== T154 FINISHED", t)
        self.assertLess(t.index("gap_t73_exitline.sh"), t.index('git merge --no-ff -m "merge $BRANCH'))
        self.assertLess(t.index('git merge --no-ff -m "merge $BRANCH'), t.index('tools/chain_gate.sh "$RUNNER"'))
        for a in ("lm_i1ln_s8b4", "lm_i1lz_s8b4", "lm_i1lw_s8b4", "lm_i2ln_s8b4", "lm_i2lz_s8b4", "lm_i2lw_s8b4"):
            self.assertIn(a, t)
        self.assertIsNone(re.search(r"scripts/t[0-9][0-9a-z_]*\.sh", L))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
