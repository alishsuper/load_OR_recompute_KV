"""T276 (2026-12-03, step 21): the runner's named changes, the launcher and the reader -- experiments/cpu_tier_rate_live/run_cpu_tier_rate_live.sh,
experiments/cpu_tier_rate_live/launch_cpu_tier_rate_live.sh, tools/analysis/analyze_cpu_tier_rate_live.py, docs/notes/cpu_tier_rate_live_2026-12-03.md.

Pinned: two arms, s exactly slide 56's (T269's) and u = s + RLKV_SCHED_CPU_LIVE=1; the preflight proves the two new banners on u
and their absence on s; T276's own names (chain log, HOLD file, reader); the launcher holds on T276_GO, waits for T275's launcher,
checks the code on the tree and names the registration; the reader's price ratio and its twice-priced decision count on synthetic
lines. Nothing here reads a file the run itself creates."""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
RUN = open(os.path.join(REPO, "experiments", "cpu_tier_rate_live", "run_cpu_tier_rate_live.sh")).read()
LAUNCH = open(os.path.join(REPO, "experiments", "cpu_tier_rate_live", "launch_cpu_tier_rate_live.sh")).read()
NOTE = os.path.join(REPO, "docs", "notes", "cpu_tier_rate_live_2026-12-03.md")


class TheRunner(unittest.TestCase):
    def test_it_parses(self):
        for f in ("run_cpu_tier_rate_live.sh", "launch_cpu_tier_rate_live.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "experiments", "cpu_tier_rate_live", f)]).returncode, 0, f)

    def test_two_arms_s_and_u(self):
        self.assertIn('LIST="${LMP}${P}s_s16b4|4|stoch_a_w16|${WL}|2000|S ${LMP}${P}u_s16b4|4|stoch_a_w16|${WL}|2000|U"', RUN)
        self.assertIn('CPU_LIVE_ENV="RLKV_SCHED_CPU_LIVE=1"; ENV_U="$ENV_S $CPU_LIVE_ENV"', RUN)
        self.assertIn('case "$KIND" in U) E="$ENV_U";;', RUN)

    def test_u_is_s_plus_the_flag_and_s_is_t269s(self):
        self.assertIn('ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', RUN)
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"', RUN)
        self.assertIn('FIX_ENV="RLKV_FUSED_COPY_FIX=1"', RUN)
        code = "\n".join(l for l in RUN.splitlines() if not l.lstrip().startswith("#"))
        self.assertEqual(code.count("RLKV_SCHED_CPU_LIVE=1"), 1)           # only in u's env (the header names it too)

    def test_the_preflight_proves_the_banners_on_u_and_their_absence_on_s(self):
        self.assertIn("for K in S U W; do", RUN)
        self.assertIn('CL=$(echo "$OUT" | grep -c "RLKV: SCHED CPU LIVE ACTIVE"); HT=$(echo "$OUT" | grep -c "RLKV H2D TIMER ACTIVE")', RUN)
        self.assertIn('U|W) [ "${CL:-0}" -ge 1 ] && [ "${HT:-0}" -ge 1 ]', RUN)
        self.assertIn('*) [ "${CL:-0}" = 0 ] && [ "${HT:-0}" = 0 ]', RUN)

    def test_t276_names(self):
        self.assertIn("LOG=logs/t276_cpu_live_${SUFFIX}${PHASE}_chain.log", RUN)
        self.assertIn("[ -f logs/T276_HOLD ]", RUN)
        self.assertNotIn("T269_HOLD", RUN)
        self.assertIn("tools/analysis/analyze_cpu_tier_rate_live.py", RUN)
        self.assertIn("=== T276 COMPLETE", RUN)
        self.assertIn("*vu_s16b4|*vw_s16b4)", RUN)


class StepTwentyOneB(unittest.TestCase):
    """12-16: arm w = u + RLKV_SCHED_CPU_LIVE_NOW=1 beside s, only when asked for; s u stays the default."""
    def test_w_is_u_plus_one_switch_and_not_the_default(self):
        self.assertIn('ENV_W="$ENV_U RLKV_SCHED_CPU_LIVE_NOW=1"', RUN)
        code = "\n".join(l for l in RUN.splitlines() if not l.lstrip().startswith("#"))
        self.assertEqual(code.count("RLKV_SCHED_CPU_LIVE_NOW=1"), 1)
        for f in (RUN, LAUNCH):
            self.assertIn("${RLKV_T276_ARMS:-s u}", f)
        self.assertIn('[ "$T276_ARMS" = "s w" ] && LIST="${LMP}${P}s_s16b4|4|stoch_a_w16|${WL}|2000|S ${LMP}${P}w_s16b4|4|stoch_a_w16|${WL}|2000|W"', RUN)
        self.assertIn('W) E="$ENV_W";; N)', RUN)

    def test_the_preflight_proves_the_new_banner_on_w_alone(self):
        self.assertIn('CN=$(echo "$OUT" | grep -c "RLKV: SCHED CPU LIVE NOW ACTIVE window_s=20 min_loads=2")', RUN)
        self.assertIn('case $K in W) [ "${CN:-0}" -ge 1 ]', RUN); self.assertIn('*) [ "${CN:-0}" = 0 ]', RUN)

    def test_the_registration_and_the_reader(self):
        note = open(NOTE).read()
        for s in ("**lm_cn1 forward, lm_cn2 reverse**", 'RLKV_T276_ARMS="s w"', "Correction to section 6's cause"):
            self.assertIn(s, note)
        import analyze_cpu_tier_rate_live as T
        try:
            T.treat("w")
            self.assertEqual((T.TREAT, T.KINDS, T.SESSIONS), ("w", ("s", "w"), ("lm_cn1", "lm_cn2", "lm_cn3")))
        finally:
            T.treat("u")
        self.assertEqual((T.TREAT, T.KINDS, T.SESSIONS), ("u", ("s", "u"), ("lm_cl1", "lm_cl2", "lm_cl3")))


class TheLauncher(unittest.TestCase):
    def test_held_on_the_users_word_and_after_t275(self):
        self.assertIn("[ -f logs/T276_GO ] || touch logs/T276_HOLD", LAUNCH)
        self.assertIn("pgrep -f 'gated_t275_launc[h]|launch_mooncake_trace[s]'", LAUNCH)   # 12-03: the traces launcher under either name
        self.assertIn("RUNNER=experiments/cpu_tier_rate_live/run_cpu_tier_rate_live.sh", LAUNCH)
        self.assertIn("SESSIONS_STR=${RLKV_T276_SESSIONS:-llama31 cl1 forward|llama31 cl2 reverse}", LAUNCH)

    def test_code_on_the_tree_and_the_registration(self):
        self.assertIn('grep -q "SCHED CPU LIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py', LAUNCH)
        self.assertIn('grep -q "H2D TIMER ACTIVE" lmcache_hook/rlkv_fused_copy.py', LAUNCH)
        self.assertIn("docs/notes/cpu_tier_rate_live_2026-12-03.md", LAUNCH)
        self.assertTrue(os.path.exists(NOTE))
        note = open(NOTE).read()
        for s in ("lm_cl1 forward, lm_cl2 reverse", "1/1.5 .. 1.5", "|u - s| <= 2 SE"):
            self.assertIn(s, note)

    def test_session_names_checked_for_both_arms(self):
        self.assertIn("for K in $ARMS_STR; do echo lm_${SFX}v${K}_s16b4; done", LAUNCH)
        self.assertIn("logs/T276_RESUME", LAUNCH)


class TheReader(unittest.TestCase):
    DEC = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000{i:03d}-0-ab L=6761 gpu=0 hits=3328 hC=13 hS=0 p_us=300 rC_mbps={rc} "
           "rS_mbps=2198 waitS_ms=0 cut=3328 class=cpu tie=0\n")
    RET = ("(Worker_TP0 pid=2) LMCache INFO: [req_id=cmpl-rlkv000{i:03d}-0-ab] Retrieved 3328 out of 3328 required tokens "
           "(from 3328 total tokens). size: 0.2031 gb, cost {ms} ms, throughput: 1.0 GB/s;\n")

    def test_the_price_ratio_at_the_link_and_at_a_measured_rate(self):
        import analyze_cpu_tier_rate_live as T
        text = "".join(self.DEC.format(i=i, rc=0) + self.RET.format(i=i, ms=280.0) for i in range(5))
        r = T.price_ratios(text)["q"]                                      # requests 0-4: the quiet first phase
        self.assertEqual(len(r), 5); self.assertAlmostEqual(r[0], (0.2031 * 2 ** 30 / 13.47e9 * 1e3) / 280.0, places=6)
        text = "".join(self.DEC.format(i=i, rc=780) + self.RET.format(i=i, ms=280.0) for i in range(5))
        self.assertAlmostEqual(T.price_ratios(text)["q"][0], (0.2031 * 2 ** 30 / 780e6 * 1e3) / 280.0, places=6)

    def test_the_measured_rate_alone_counts_as_a_changed_decision(self):
        import analyze_cpu_tier_rate_live as T
        same = "".join(self.DEC.format(i=i, rc=0) for i in range(4))
        self.assertEqual(T.changed_decisions(same)["q"], [0, 4])           # no measured rate: both pricings agree
        slow = "".join(self.DEC.format(i=i, rc=1) for i in range(4))      # 1 MB/s: loading the CPU part no longer pays
        self.assertEqual(T.changed_decisions(slow)["q"], [4, 4])


if __name__ == "__main__":
    unittest.main()
