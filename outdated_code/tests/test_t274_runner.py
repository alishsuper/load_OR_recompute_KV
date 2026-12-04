"""T274 (2026-11-28): decision 1 sees each rank's chunks, on Qwen3-8B -- the runner (scripts/t274_every_rank_qwen3.sh), its launcher
(scripts/gated_t274_launch.sh) and its reader (tools/t274_analysis.py).

Pinned here: the runner is T273's with the named changes L1-L5 only (three arms s y n; y = s + T194's beyond-GPU split + T274's
every-rank split; no onset fix anywhere; the engine exactly as shipped; y's two banners on y only, read from the loop's KIND; the smoke
mode never banked); the launcher holds without logs/T274_GO, has no predecessor and no chain, refuses a taken session name, checks the
fix is on the tree; the reader's bars do what the registration says on made-up sessions, and its mechanism counts read the lines.
"""
import os
import random
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t274_analysis as T  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class Runner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = read("scripts/t274_every_rank_qwen3.sh")
        cls.base = read("scripts/t273_abandon_qwen3.sh")
        cls.code = "\n".join(l for l in cls.c.splitlines() if not l.lstrip().startswith("#"))

    def test_three_arms_in_both_orders(self):
        self.assertIn('LIST="${LMP}${P}s_s16b4|4|stoch_a_w16|${WL}|2000|S ${LMP}${P}y_s16b4|4|stoch_a_w16|${WL}|2000|Y ${LMP}${P}n_s16b4|4|stoch_a_w16|${WL}|2000|N"', self.c)
        self.assertIn('[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr \' \' \'\\n\' | tac | tr \'\\n\' \' \')', self.c)
        self.assertIn('case "$KIND" in Y) E="$ENV_Y";; N) E="$ENV_N";;', self.c)

    def test_y_is_s_plus_the_two_switches_and_nothing_else(self):
        self.assertIn('Y_ENV="RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_CPU_EVERY_RANK=1"; ENV_Y="$ENV_S $Y_ENV"', self.c)
        self.assertLess(self.c.index('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"'), self.c.index('ENV_Y="$ENV_S $Y_ENV"'))
        for s in ("RLKV_SCHED_DEVQ_ONSET", "RLKV_SCHED_DEVQ_PERIOD_S", "ENV_V", "ON_ENV"):
            self.assertNotIn(s, self.code)

    def test_the_engine_is_as_shipped(self):
        for s in ("kv_load_failure_policy", "--no-async-scheduling", "ASYNC_ARG", "RLKV_ABANDON"):
            self.assertNotIn(s, self.code)
        self.assertIn("""--kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}'""", self.c)

    def test_banner_check_and_preflight(self):
        self.assertIn('BGB=$(grep -c "RLKV: SCHED CPU PART COUNTED BEYOND THE GPU PREFIX" "$SL" 2>/dev/null)', self.c)
        self.assertIn('ERB=$(grep -c "RLKV: SCHED CPU PART COUNTED ON EVERY RANK" "$SL" 2>/dev/null)', self.c)
        self.assertIn("ABORT: the T274 preflight FAILED", self.c)
        self.assertLess(self.c.index("TIER_DEV=$(basename"), self.c.index('Y_OUT=$(env $ENV_Y'))
        # the banners the runner checks are the ones the hook prints
        hook = read("lmcache_hook/rlkv_sched_rule.py")
        for b in ("RLKV: SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "RLKV: SCHED CPU PART COUNTED ON EVERY RANK"):
            self.assertIn(b, hook)

    def test_banner_check_reads_the_loops_kind(self):
        # T273's smoke smk1 (11-26): a check that read $7 inside lm_arm ended the arm ("kind ,")
        i = self.c.index("T274 (L3): y announces both switches"); blk = self.c[i:i + 1400]
        self.assertIn('[ "$KIND" = Y ]', blk); self.assertIn('[ "$KIND" != Y ]', blk); self.assertNotIn('"$7"', blk)
        self.assertIn('grep -q "BUSY ONSET" "$SL"', blk); self.assertIn('grep -q "ABANDON ACTIVE" "$SL"', blk)

    def test_smoke_mode_is_never_a_result(self):
        self.assertIn('SMOKE=${RLKV_T274_SMOKE:-0}; [ "$SMOKE" = 1 ] && case "$SUFFIX" in smk*) ;;', self.c)
        self.assertIn('[ "$SMOKE" = 1 ] && LIST="${LMP}${P}y_s16b4|4|stoch_a_w16|${WL}|400|Y"', self.c)
        self.assertIn('[ "$SMOKE" = 1 ] || .venv/bin/python3 tools/t274_analysis.py', self.c)

    def test_own_names(self):
        for s in ("logs/T274_HOLD", "--unit=rlkv-t274-${ARM}", "LOG=logs/t274_every_rank_${SUFFIX}${PHASE}_chain.log", "=== T274 COMPLETE"):
            self.assertIn(s, self.c)
        for s in ("T273_HOLD", "rlkv-t273-", "t273_analysis", "RLKV_T273_"):
            self.assertNotIn(s, self.code)

    def test_setting_unchanged_from_t273(self):
        for s in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "COTENANT_PH=200; COTENANT_MAX_GB=10000",
                  'phase_qwen3() { MODEL=Qwen/Qwen3-8B;              TP=2; KV_BYTES=4294967296;  LM_DISK_GB=200; }',
                  'ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', 'NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"',
                  "--scheduling-policy priority \\", 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"'):
            self.assertIn(s, self.base); self.assertIn(s, self.c)


class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = read("scripts/gated_t274_launch.sh")

    def test_held_without_the_users_word(self):
        self.assertIn("[ -f logs/T274_GO ] || touch logs/T274_HOLD", self.c)
        self.assertIn('[ -f logs/T274_GO ] || stop "logs/T274_GO is absent', self.c)

    def test_no_predecessor_no_chain_and_a_not_before_time(self):
        self.assertNotIn("PRED=", self.c); self.assertNotIn("better", self.c)
        self.assertIn('NOT_BEFORE=${RLKV_T274_NOT_BEFORE:-}', self.c)

    def test_sessions_and_names(self):
        self.assertIn("SESSIONS_STR=${RLKV_T274_SESSIONS:-qwen3 ec1 forward|qwen3 ec2 reverse}", self.c)
        self.assertIn("for A in $(for K in s y n; do echo lm_${SFX}${P}${K}_s16b4; done); do", self.c)
        self.assertIn("RUNNER=scripts/t274_every_rank_qwen3.sh", self.c)
        self.assertIn(".venv/bin/python3 tools/t274_analysis.py", self.c)
        for s in ("T273_GO", "T273_HOLD", "RLKV_T273_", "t273_analysis", "t273_abandon_qwen3.sh"):
            self.assertNotIn(s, "\n".join(l for l in self.c.splitlines() if not l.lstrip().startswith("#")))

    def test_the_fix_must_be_on_the_tree(self):
        self.assertIn('stop "the every-rank split (T274) is not on the tree"', self.c)
        self.assertIn("""grep -q 'bg += " hCb=%d hSb=%d"' lmcache_hook/rlkv_sched_rule.py""", self.c)
        self.assertIn('grep -q "def dec_fields" tools/effect_gate.py', self.c)
        self.assertIn("docs/notes/t274_every_rank_qwen3_2026-11-28.md", self.c)
        self.assertTrue(os.path.exists(os.path.join(REPO, "docs", "notes", "t274_every_rank_qwen3_2026-11-28.md")))

    def test_the_reader_names_the_same_sessions(self):
        self.assertEqual(T.SESSIONS, ("lm_ec1", "lm_ec2")); self.assertEqual(T.LETTER, "w"); self.assertEqual(T.KINDS, ("s", "y", "n"))
        self.assertEqual({m: (v[1], v[2]) for m, v in T.MODELS.items()},
                         {"qwen3": ("w", ("lm_ec1", "lm_ec2")), "llama31": ("v", ("lm_ec3", "lm_ec4")), "mistral": ("m", ("lm_ec5", "lm_ec6"))})
        # the session names are unused (tools/arm_banked.sh would skip a cell whose file exists)
        for p in T.SESSIONS:
            for k in T.KINDS:
                arm = f"{p}w{k}_s16b4"
                if not os.path.exists(os.path.join(REPO, "logs", "t274_launch.log")):
                    self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", arm + ".json")), arm)

    def test_each_model_is_read_after_its_run(self):
        self.assertIn('.venv/bin/python3 tools/t274_analysis.py --model "$PH"', self.c)
        self.assertIn('.venv/bin/python3 tools/t274_analysis.py --model "$PHASE"', read("scripts/t274_every_rank_qwen3.sh"))


def fake_session(prefix, shift):
    """Three arms of 2,000 requests: n recomputes; s ties n where busy and wins elsewhere; y = s + `shift` on the busy requests."""
    rng = random.Random(sum(map(ord, prefix)))           # deterministic: str hash() is randomized per process
    out = {}
    for k in T.KINDS:
        by = {}
        for i in range(2000):
            c = T.R.cond_of(i)
            base = {"q": 11.3, "s": 22.4, "c": 25.1, "b": 39.5}[c] if k != "n" else {"q": 17.9, "s": 22.3, "c": 32.3, "b": 39.7}[c]
            by[i] = base + (shift if k == "y" and c in T.BUSY else 0.0) + rng.gauss(0, 0.3)
        out[k] = {"arm": f"{prefix}w{k}_s16b4", "by": by, "n": 2000, "whole": sum(by.values()) / 2000,
                  "cond": {c: sum(t for i, t in by.items() if T.R.cond_of(i) == c) / sum(1 for i in by if T.R.cond_of(i) == c) for c in "qscb"},
                  "bad": [], "mech": T.mechanism("") if k in "sy" else None}
    return out


class Bars(unittest.TestCase):
    def run_with(self, shift, bad=None):
        keep = T.one
        T.one = lambda p, root=None, letter=None: (lambda s: (s["y"]["bad"].append(bad) if bad and p == "lm_ec2" else None, s)[1])(fake_session(p, shift))
        try:
            return T.reading()
        finally:
            T.one = keep

    def test_a_fix_that_helps(self):
        r = self.run_with(-0.4)
        self.assertEqual((r["g1"], r["g2"]), ("HELPS", "HOLDS")); self.assertTrue(r["better"])
        self.assertEqual((r["g3"]["s"], r["g3"]["b"]), ("YES", "YES"))
        self.assertEqual(r["trigger"], [])

    def test_a_fix_that_does_nothing(self):
        r = self.run_with(0.0)
        self.assertEqual(r["g1"], "LEVEL"); self.assertFalse(r["better"])

    def test_a_fix_that_hurts(self):
        self.assertEqual(self.run_with(+0.5)["g1"], "HURTS")

    def test_not_read(self):
        r = self.run_with(-0.4, bad="RLKV: SCHED CPU PART COUNTED ON EVERY RANK missing")
        self.assertEqual((r["g1"], r["g2"]), ("NOT READ", "NOT READ"))

    def test_running_until_both_sessions(self):
        keep = T.one
        T.one = lambda p, root=None, letter=None: fake_session(p, -0.4) if p == "lm_ec1" else {}
        try:
            self.assertEqual(T.reading()["g1"], "RUNNING")
        finally:
            T.one = keep

    def test_unknown_model(self):
        self.assertEqual(T.main(["--model", "nope"]), 2)


class Mechanism(unittest.TestCase):
    def test_the_counts_read_the_lines(self):
        dec = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{:06d}-0-ab L=6763 gpu={} hits=6656 hC={} hS={} p_us=308 rC_mbps=0 rS_mbps=19 "
               "waitS_ms=0 cut=3072 class={} tie=0 t_load_ms=17 t_rec_ms=0 rtt_us=1 rule_us=1 devq=0{} pf=1 admit_ms=1\n")
        ret = ("(Worker_TP{} pid=2) [2026-11-28 20:00:00,000] LMCache INFO: [req_id=cmpl-rlkv{:06d}-0-ab] Retrieved 3072 out of 3120 required "
               "tokens (from 6448 total tokens). size: 0.2109 gb, cost {} ms, throughput: 0.0187 GB/s;\n")
        serve = (dec.format(1208, 3376, 13, 13, "cpu", "") + ret.format(0, 1208, "11297.5") + ret.format(1, 1208, "20.0")   # s 1208: slow
                 + dec.format(1209, 0, 13, 0, "cpu", "") + ret.format(0, 1209, "18.0") + ret.format(1, 1209, "17.0")            # a fast CPU part
                 + dec.format(1204, 0, 13, 0, "recompute", " hCe=0 hSe=13 ranks=2")                                            # lowered by a rank
                 + dec.format(1214, 3376, 13, 13, "recompute", " hCe=13 hSe=13 ranks=2 hCb=0 hSb=13")                          # moved by the GPU
                 + dec.format(50, 0, 0, 13, "all", ""))                                                                          # a quiet SSD load
        m = T.mechanism(serve)
        self.assertEqual(m["slow_cpu"]["s"], 1); self.assertAlmostEqual(m["slow_cpu_s"]["s"], 11.2975)
        self.assertEqual(m["rank_lowered"]["s"], 1); self.assertEqual(m["gpu_moved"]["s"], 1)
        self.assertEqual(m["ssd_loads"]["q"], 1); self.assertEqual(m["ssd_loads"]["s"], 0)

    def test_on_t273s_own_log_when_present(self):
        p = os.path.join(REPO, "logs", "serve_lmcache_lm_ab1ws_s16b4.log")
        if not os.path.exists(p):
            self.skipTest("T273's serve log is not here")
        with open(p, errors="ignore") as fh:
            m = T.mechanism(fh.read())
        self.assertEqual(m["slow_cpu"]["s"], 3); self.assertAlmostEqual(m["slow_cpu_s"]["s"], 18.4, places=1)   # the deep dive's 1204 1207 1214
        self.assertEqual((m["ssd_loads"]["s"], m["ssd_loads"]["b"]), (3, 3))                                      # T273's reader's counts


if __name__ == "__main__":
    unittest.main()
