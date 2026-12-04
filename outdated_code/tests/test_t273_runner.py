"""T273 (2026-11-26): the busy-onset fix on Qwen3-8B -- the runner (scripts/t273_abandon_qwen3.sh), its launcher
(scripts/gated_t273_launch.sh) and its reader (tools/t273_analysis.py).

Pinned here: the runner is T262's with the named changes K1-K6 only (three arms s v n; v = s + the onset rule + the 0.2 s flag; the
engine exactly as shipped -- no failure policy, no async-scheduling flag, no abandon switch; the onset banner on v only, read from the
loop's KIND; the smoke mode never banked); the launcher holds without logs/T273_GO, has no predecessor, honours a not-before time,
refuses a taken session name; the reader's bars do what the registration says on made-up sessions.
"""
import os
import random
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t273_analysis as T  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class Runner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = read("scripts/t273_abandon_qwen3.sh")
        cls.base = read("experiments/ttft_under_changing_load/run_changing_load_three_models.sh")
        cls.code = "\n".join(l for l in cls.c.splitlines() if not l.lstrip().startswith("#"))

    def test_three_arms_in_both_orders(self):
        self.assertIn('LIST="${LMP}${P}s_s16b4|4|stoch_a_w16|${WL}|2000|S ${LMP}${P}v_s16b4|4|stoch_a_w16|${WL}|2000|V ${LMP}${P}n_s16b4|4|stoch_a_w16|${WL}|2000|N"', self.c)
        self.assertIn('[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr \' \' \'\\n\' | tac | tr \'\\n\' \' \')', self.c)
        self.assertIn('case "$KIND" in V) E="$ENV_V";; N) E="$ENV_N";;', self.c)

    def test_v_is_s_plus_the_onset_fix(self):
        self.assertIn('ON_ENV="RLKV_SCHED_DEVQ_ONSET=1 RLKV_SCHED_DEVQ_PERIOD_S=0.2"; ENV_V="$ENV_S $ON_ENV"', self.c)
        self.assertLess(self.c.index('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"'), self.c.index('ENV_V="$ENV_S $ON_ENV"'))

    def test_the_engine_is_as_shipped(self):
        for s in ("kv_load_failure_policy", "--no-async-scheduling", "ASYNC_ARG", "RLKV_ABANDON"):
            self.assertNotIn(s, self.code)
        self.assertIn("""--kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}'""", self.c)

    def test_banner_check_and_preflight(self):
        self.assertIn('grep -c "RLKV: SCHED DEVICE BUSY ONSET ACTIVE dev=$TIER_DEV period_s=0.20 "', self.c)
        self.assertIn("ABORT: the T273 preflight FAILED", self.c)
        self.assertLess(self.c.index("TIER_DEV=$(basename"), self.c.index('ON_OUT=$(env $ENV_V'))

    def test_banner_check_reads_the_loops_kind(self):
        # 11-26 smoke smk1: a check that read $7 inside lm_arm ended a v arm ("kind ,")
        i = self.c.index("T273 (K4): the onset switch announced itself on v only"); blk = self.c[i:i + 1200]
        self.assertIn('[ "$KIND" = V ]', blk); self.assertNotIn('"$7"', blk)

    def test_smoke_mode_is_never_a_result(self):
        self.assertIn('[ "$SMOKE" = 1 ] && case "$SUFFIX" in smk*) ;;', self.c)
        self.assertIn('[ "$SMOKE" = 1 ] && LIST="${LMP}${P}v_s16b4|4|stoch_a_w16|${WL}|400|V"', self.c)
        self.assertIn('[ "$SMOKE" = 1 ] || .venv/bin/python3 tools/t273_analysis.py', self.c)

    def test_own_names(self):
        for s in ("logs/T273_HOLD", "--unit=rlkv-t273-${ARM}", "LOG=logs/t273_abandon_${SUFFIX}${PHASE}_chain.log", "=== T273 COMPLETE"):
            self.assertIn(s, self.c)
        self.assertNotIn("T262_HOLD", self.code)

    def test_setting_unchanged_from_t262(self):
        for s in ('COTENANT_SCHEDULE="q,s,c,b,q,c,s,q,b,q"', "COTENANT_PH=200; COTENANT_MAX_GB=10000",
                  'phase_qwen3() { MODEL=Qwen/Qwen3-8B;              TP=2; KV_BYTES=4294967296;  LM_DISK_GB=200; }',
                  'ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', "--scheduling-policy priority \\"):
            self.assertIn(s, self.base); self.assertIn(s, self.c)


class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = read("scripts/gated_t273_launch.sh")

    def test_held_without_the_users_word(self):
        self.assertIn("[ -f logs/T273_GO ] || touch logs/T273_HOLD", self.c)
        self.assertIn('[ -f logs/T273_GO ] || stop "logs/T273_GO is absent', self.c)

    def test_no_predecessor_and_a_not_before_time(self):
        self.assertNotIn("PRED=", self.c)
        self.assertIn('NOT_BEFORE=${RLKV_T273_NOT_BEFORE:-}', self.c)

    def test_sessions_and_names(self):
        self.assertIn("SESSIONS_STR=${RLKV_T273_SESSIONS:-qwen3 ab1 forward|qwen3 ab2 reverse}", self.c)
        self.assertIn("for A in $(for K in s v n; do echo lm_${SFX}${P}${K}_s16b4; done); do", self.c)
        self.assertIn("RUNNER=scripts/t273_abandon_qwen3.sh", self.c)
        self.assertIn('stop "the busy-onset fix (T273) is not on the tree"', self.c)
        self.assertIn(".venv/bin/python3 tools/t273_analysis.py", self.c)

    def test_sessions_can_wait_after_the_gate(self):
        # 11-27 (the user): the gate now, the experiment after 23:00 -- the wait sits between the gate and the sessions, and the
        # suite's verdict is only reused if no code file changed; the other checks run again
        c = self.c
        i_gate, i_wait, i_sess = c.index('say "gate passed; sessions'), c.index("RLKV_T273_SESSIONS_NOT_BEFORE"), c.index('for SESSION in "${SESSIONS[@]}"; do\n  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER')
        self.assertLess(i_gate, i_wait); self.assertLess(i_wait, i_sess)
        self.assertIn('git diff --name-only "$GATED_HEAD" HEAD -- lmcache_hook scripts tools tests', c)
        self.assertIn('RLKV_GATE_SKIP_SUITE=1 tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused', c)
        self.assertLess(c.index("GATED_HEAD=$(git rev-parse HEAD)"), c.index('RLKV_GATE_SKIP_SUITE=1 tools/chain_gate.sh'))

    def test_the_reader_names_the_same_sessions(self):
        self.assertEqual(T.SESSIONS, ("lm_ab1", "lm_ab2")); self.assertEqual(T.LETTER, "w"); self.assertEqual(T.KINDS, ("s", "v", "n"))
        self.assertEqual({m: (v[1], v[2]) for m, v in T.MODELS.items()},
                         {"qwen3": ("w", ("lm_ab1", "lm_ab2")), "llama31": ("v", ("lm_ab3", "lm_ab4")), "mistral": ("m", ("lm_ab5", "lm_ab6"))})

    def test_each_model_is_read_after_its_run(self):
        self.assertIn('.venv/bin/python3 tools/t273_analysis.py --model "$PH"', self.c)
        self.assertIn('.venv/bin/python3 tools/t273_analysis.py --model "$PHASE"', read("scripts/t273_abandon_qwen3.sh"))


class Chain(unittest.TestCase):
    # 11-27 (the user): Qwen3 first, the sessions after 23:00; Llama-3.1 only if Qwen3's fix shows better results; Mistral only if
    # Llama-3.1's also does; the reader's registered bars decide, nothing else
    @classmethod
    def setUpClass(cls):
        cls.c = read("scripts/chain_t273.sh")

    def test_the_order_and_the_conditions(self):
        i = self.c.index("gate_ok qwen3 && run_model qwen3 ab1 ab2")
        blk = self.c[i:i + 400]
        self.assertIn('gate_ok qwen3 && run_model qwen3 ab1 ab2 "$FIRST_NB" && better qwen3', blk)
        self.assertIn('gate_ok llama31 && run_model llama31 ab3 ab4 "" && better llama31', blk)
        self.assertIn('gate_ok mistral && run_model mistral ab5 ab6 "" && better mistral', blk)
        self.assertLess(blk.index("better qwen3"), blk.index("run_model llama31")); self.assertLess(blk.index("better llama31"), blk.index("run_model mistral"))

    def test_the_chain_is_not_mistaken_for_a_runner(self):
        # 11-27 09:55: named scripts/t273_chain.sh, the chain matched the launcher's quiet test (no runner for two minutes) -- forever
        lau = read("scripts/gated_t273_launch.sh")
        pat = re.search(r"pgrep -f '(bash scripts/t\[0-9\][^']*)'", lau).group(1)
        self.assertIsNone(re.search(pat, "bash scripts/chain_t273.sh"))
        self.assertIsNotNone(re.search(pat, "bash scripts/t273_abandon_qwen3.sh"))      # the runner still counts
        self.assertFalse(os.path.exists(os.path.join(REPO, "scripts", "t273_chain.sh")))

    def test_the_first_model_waits_until_23(self):
        self.assertIn('FIRST_NB=${RLKV_T273_CHAIN_FIRST_NOT_BEFORE:-2026-11-27 23:00}', self.c)
        self.assertIn('RLKV_T273_SESSIONS_NOT_BEFORE="$4" bash scripts/gated_t273_launch.sh', self.c)

    def test_only_the_readers_yes_continues(self):
        self.assertIn('tools/t273_analysis.py --model "$1" --better', self.c)
        self.assertIn('0) say "$1: BETTER RESULTS: YES', self.c)
        self.assertIn('[ -f logs/T273_HOLD ]', self.c); self.assertIn('[ -f logs/ARM_ALERT ]', self.c)
        self.assertIn('*"NOT RUN"*) say "$1: not run -- the chain stops"; return 1;;', self.c)

    def test_better_exit_codes(self):
        keep = T.one
        try:
            T.one = lambda p, root=None, letter=None: fake_session(p, -0.4)
            self.assertEqual(T.main(["--model", "qwen3", "--better"]), 0)
            T.one = lambda p, root=None, letter=None: fake_session(p, 0.0)
            self.assertEqual(T.main(["--model", "qwen3", "--better"]), 1)
            T.one = lambda p, root=None, letter=None: {}
            self.assertEqual(T.main(["--model", "llama31", "--better"]), 2)
            self.assertEqual(T.main(["--model", "nope"]), 2)
        finally:
            T.one = keep


def fake_session(prefix, shift):
    """Three arms of 2,000 requests: n recomputes; s ties n where busy and wins elsewhere; v = s + `shift` on the busy requests."""
    rng = random.Random(sum(map(ord, prefix)))           # deterministic: str hash() is randomized per process
    out = {}
    for k in T.KINDS:
        by = {}
        for i in range(2000):
            c = T.R.cond_of(i)
            base = {"q": 11.3, "s": 22.4, "c": 25.1, "b": 39.5}[c] if k != "n" else {"q": 17.9, "s": 22.3, "c": 32.3, "b": 39.7}[c]
            by[i] = base + (shift if k == "v" and c in T.BUSY else 0.0) + rng.gauss(0, 0.3)
        out[k] = {"arm": f"{prefix}w{k}_s16b4", "by": by, "n": 2000, "whole": sum(by.values()) / 2000,
                  "cond": {c: sum(t for i, t in by.items() if T.R.cond_of(i) == c) / sum(1 for i in by if T.R.cond_of(i) == c) for c in "qscb"},
                  "bad": [], "mech": {"onset": {"q": 0, "s": 3, "c": 0, "b": 3}, "ssd_loads": {"q": 260, "s": 0, "c": 150, "b": 0}} if k in "sv" else None}
    return out


class Bars(unittest.TestCase):
    def run_with(self, shift, bad=None):
        keep = T.one
        T.one = lambda p, root=None, letter=None: (lambda s: (s["v"]["bad"].append(bad) if bad and p == "lm_ab2" else None, s)[1])(fake_session(p, shift))
        try:
            return T.reading()
        finally:
            T.one = keep

    def test_a_fix_that_helps(self):
        r = self.run_with(-0.4)
        self.assertEqual((r["f1"], r["f2"]), ("HELPS", "HOLDS")); self.assertTrue(r["better"])
        self.assertEqual((r["f3"]["s"], r["f3"]["b"]), ("YES", "YES"))     # the columns the fix acts on; quiet / CPU busy tie s by design
        self.assertEqual(sorted(r["f3"]), ["b", "c", "q", "s"])

    def test_a_fix_that_does_nothing(self):
        r = self.run_with(0.0)
        self.assertEqual(r["f1"], "LEVEL"); self.assertFalse(r["better"])

    def test_a_fix_that_hurts(self):
        self.assertEqual(self.run_with(+0.5)["f1"], "HURTS")

    def test_not_read(self):
        r = self.run_with(-0.4, bad="the onset banner missing")
        self.assertEqual((r["f1"], r["f2"]), ("NOT READ", "NOT READ"))

    def test_running_until_both_sessions(self):
        keep = T.one
        T.one = lambda p, root=None, letter=None: fake_session(p, -0.4) if p == "lm_ab1" else {}
        try:
            self.assertEqual(T.reading()["f1"], "RUNNING")
        finally:
            T.one = keep

    def test_mechanism_counts_onset_and_ssd_loads(self):
        serve = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000201-0-ab L=1 gpu=0 hits=1 hC=0 hS=13 p_us=1 rC_mbps=0 rS_mbps=1 waitS_ms=1 cut=1 class=recompute tie=0 devq=0 onset=1 pf=1\n"
                 "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000050-0-ab L=1 gpu=0 hits=1 hC=0 hS=13 p_us=1 rC_mbps=0 rS_mbps=1 waitS_ms=1 cut=1 class=all tie=0 devq=1 pf=1\n")
        m = T.mechanism(serve)
        self.assertEqual(m["onset"]["s"], 1); self.assertEqual(m["ssd_loads"]["q"], 1); self.assertEqual(m["ssd_loads"]["s"], 0)


if __name__ == "__main__":
    unittest.main()
