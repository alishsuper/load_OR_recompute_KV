"""T191 (10-22) -- the probe priced, on Llama-2 with another job writing to the same SSD. The runner is T184's verbatim but the named
lines (the priced-probe env on the rule arm and its preflight, two cells); the reader judges by two bars stated before the run; the
launcher waits for T190, refuses without the priced probe on the tree, and gates before two sessions; the registration precedes
every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t191_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R184, L = "scripts/t191_probe_priced.sh", "scripts/t184_llama2_cotenant.sh", "scripts/gated_t191_launch.sh"
NOTE = "docs/notes/t191_probe_priced_2026-10-22.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("w0", "x0") for k in "nz"]      # 10-23: w0 / x0 (T186 took g0 / h0 on Llama-2)


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t184s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t191_probe_priced.sh")
        theirs = _body(_read(R184), "#   usage: scripts/t184_llama2_cotenant.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama) ;; *) echo "phase must be llama (T191', "LOG=logs/t191_probe_", 'mkdir "$LOCK"', 'PRICED_ENV="RLKV_SCHED_PROBE_DUTY=100 RLKV_SCHED_PROBE_MAX_S=300"',
                 "PRICED_BANNER=$(env $RULE_ENV $PROBE_ENV $PRICED_ENV", 'NOPRICED=$(echo "$BANNERS" | grep -c "SCHED PROBE PRICED")',
                 '[ "${PRICED_BANNER:-0}" -ge 1 ] ||', '[ "${NOPRICED:-0}" = 0 ] ||', 'say "T191 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t191-",
                 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PROBE_ENV $PRICED_ENV $FIX_ENV"',
                 'LIST="${LMP}ln_s8b4|4|stoch_a|hiloc4800L|1000|N ${LMP}lz_s8b4|4|stoch_a|hiloc4800L|1000|Z"', '  case "$KIND" in N) E="$ENV_N";; Z) E="$ENV_Z";; esac',
                 '    *lz_*) say "    RULE + PRICED PROBE: priced banner=', ".venv/bin/python3 tools/t191_analysis.py", 'echo "=== T191 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        removed = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("- ")]
        self.assertTrue(any(l.startswith("    *la_*) say ") for l in removed), "the as-shipped arm's check goes with the arm")
        body = "\n".join(ours)
        self.assertNotIn("la_s8b4", body); self.assertNotIn("ENV_A=", body)                     # no as-shipped arm: bar 2 is banked (T184)
        for keep in ("MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184", "FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1",
                     "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", 'PROBE_ENV="RLKV_SCHED_PROBE_S=15"', "tools/arm_banked.sh", "COTENANT_PH=250",
                     "--max-model-len 8192", "stoch_a|hiloc4800L|1000|Z"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, tuple(k for k, _ in T.ARMS), T.BAND_HALF, T.BAND_D), ("s8b4", "l", ("ln", "lz"), 300.0, 500.0))
        self.assertEqual(T.T184, {"a0": (2767, 396, 1582), "b0": (2557, 264, 1411)})
        self.assertTrue(T.REGISTRATION.startswith("2026-10-22, before any arm ran"))
        out = []
        b1, b2 = T.report(["lm_zx", "lm_zy"], out=out.append)                           # prefixes no run banks: the PENDING path
        self.assertEqual((b1, b2), ([None, None], [None, None])); self.assertTrue(any("not banked" in l for l in out))
        self.assertTrue(any("VERDICT (1, Llama-2, the probe priced)" in l and l.endswith("PENDING") for l in out), out[-3:])
        self.assertTrue(any("VERDICT (2, Llama-2, the probe priced)" in l and l.endswith("PENDING") for l in out), out[-3:])
        self.assertEqual(S_probe_interval_from_the_hook(), 300.0)


def S_probe_interval_from_the_hook():
    sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
    import rlkv_sched_rule as S  # noqa: E402
    return S.probe_interval(15.0, 100.0, 300.0, 128 << 20, 39 << 20)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t190_the_code_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T189 (FINISHED|NOT RUN)" logs/t189_launch.log', t); self.assertIn("waiting for T189's FINISHED marker", t)   # 10-24 00:25 (the user): T191 and T187 before T190
        self.assertLess(t.index("=== T189 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('grep -q "RLKV_SCHED_PROBE_DUTY" lmcache_hook/rlkv_sched_rule.py', t)   # the serving-path change must be on the tree
        self.assertIn('for SESSION in "llama w0 forward" "llama x0 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in hiloc4800L; do", t); self.assertIn("logs/T191_HOLD", t); self.assertIn("logs/T191_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t191_analysis.py lm_w0 lm_x0", t); self.assertIn('echo "=== T191 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(writer-on loss) <= (quiet loss) + 300 ms in both sessions", "<= +500 ms in both sessions", "w0 (cells forward) and x0 (cells reverse)",
                  "after T190", "RLKV_SCHED_PROBE_DUTY=100", "RLKV_SCHED_PROBE_MAX_S=300", "Expectation, stated before the run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
