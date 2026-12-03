"""T216 (11-03, D) -- Llama-3 with another job on the SSD at up to 16: the rule alone, the plain preload, the gated timing choice with
window 8. The runner is T202's shared-drive runner verbatim but the named lines (up to 16, the preload arm, the names, the reading); the
reader judges the preload over the writer's phases and the gated choice over the run; the launcher waits for T215; the registration
precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_shared_ssd_three_models as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t216_shared_up16.sh", "scripts/gated_t216_launch.sh", "docs/notes/t216_shared_up16_2026-11-03.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{m}{k}_s16b4.json" for s in ("i8", "j8") for m in "tlq" for k in "zpg"]
NAMED = ("PHASE=${1:?llama|qwen|llama3}", 'case "$PHASE" in llama|qwen|llama3)', "LOG=logs/t216_", 'mkdir "$LOCK"', "phase_llama() {", "phase_qwen()  {", "PREFILL_US_Q=240",
         'MEASURE_ENV_Q="', '[ "$PHASE" = qwen ] && MEASURE_ENV_L="$MEASURE_ENV_Q"', "for S in stoch_a stoch_a_w16 stoch_a_w32; do", 'say "T216 (T202 at up to 16',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t216-", 'case "$PHASE" in llama) P=l; WL=hiloc4800L;;', 'LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|${WL}|1000|Z ${LMP}${P}p_s16b4',
         '    *p_s16b4) say "    RULE + PRELOAD (T216)', '    *g_s16b4) say "    RULE + THE GATED TIMING CHOICE, WINDOW 8 (T202 / T216)',
         ".venv/bin/python3 tools/analyze_shared_ssd_three_models.py", 'echo "=== T216 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T216(unittest.TestCase):
    def test_the_runner_is_t202s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t202_fast_gate_shared3.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|${WL}|1000|Z ${LMP}${P}p_s16b4|4|stoch_a_w16|${WL}|1000|P ${LMP}${P}g_s16b4|4|stoch_a_w16|${WL}|1000|G"', t)
        self.assertIn("phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; }", t)
        self.assertIn('case "$KIND" in N) E="$ENV_N";; A) E="$ENV_A";; Z) E="$ENV_Z";; P) E="$ENV_P";; O) E="$ENV_O";; G) E="$ENV_G";; esac', t)
        self.assertIn('G_ENV="${O_ENV/RLKV_PREFETCH_OUTCOME_N=20/RLKV_PREFETCH_OUTCOME_N=8}"', t); self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-03, before any arm ran"))
        self.assertEqual(([m[0] for m in T.MODELS], T.STATE, T.PREFIXES, T.KINDS), (["t", "l", "q"], "s16b4", ("lm_i8", "lm_j8"), ("z", "p", "g"))); self.assertEqual(T.BAND, 300)
        self.assertEqual([p[2] for p in T.PHASES], ["quiet", "writing", "quiet", "writing"]); self.assertEqual(T.phase_of("rlkv000250"), "writing"); self.assertEqual(T.phase_of("rlkv000749"), "quiet")
        fa = {f"rlkv{i:06d}": 1.0 + (0.5 if 250 <= i < 500 or i >= 750 else 0.0) for i in range(1000)}; fb = {k: 1.0 for k in fa}
        self.assertAlmostEqual(T.paired_phase({"feed": fa}, {"feed": fb}, "writing")[0], 500.0, places=6)
        self.assertAlmostEqual(T.paired_phase({"feed": fa}, {"feed": fb}, "quiet")[0], 0.0, places=6)
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(sorted(v), ["Llama-2-7B", "Llama-3-8B", "Qwen2.5-7B"]); self.assertTrue(all(x == {"preload_hurts_writing": "PENDING", "gated_beats_both": "PENDING"} for x in v.values()))
        self.assertEqual(sum("PENDING --" in l for l in out), 6)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('PRED=${RLKV_T216_AFTER:-T215}', t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t); self.assertIn("RUNNER=scripts/t216_shared_up16.sh", t)
        self.assertIn("RLKV_T216_SESSIONS:-llama3 i8 forward|llama3 j8 reverse|llama i8 forward|llama j8 reverse|qwen i8 forward|qwen j8 reverse", t); self.assertIn("logs/T216_HOLD", t); self.assertNotIn("git merge", t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?', t); self.assertIn("for S in stoch_a stoch_a_w16 stoch_a_w32; do", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("i8 (forward)", "j8 (reverse)", "window 8", "250-499 and 750-999", "+300", "unpaced", "three models", "Qwen2.5"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
