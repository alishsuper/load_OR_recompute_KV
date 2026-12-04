"""T192 (10-24) -- the probe priced from the last disk read, on Llama-2 with another job writing to the same SSD. The runner is T191's
verbatim but the named lines (the last-read env on the rule arm and its preflight); the reader judges by T191's two bars, stated before
the run; the launcher waits for T190, merges the branch in that gap with T192's tests on the merged tree, refuses without the knob on
the tree, and gates before two sessions; T188 waits for T192; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t192_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R191, L, L188 = "scripts/t192_probe_last.sh", "scripts/t191_probe_priced.sh", "scripts/gated_t192_launch.sh", "scripts/gated_t188_launch.sh"
NOTE = "docs/notes/t192_probe_last_2026-10-24.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("a2", "b2") for k in "nz"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t191s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t192_probe_last.sh")
        theirs = _body(_read(R191), "#   usage: scripts/t191_probe_priced.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama) ;; *) echo "phase must be llama (T192', "LOG=logs/t192_probe_", 'mkdir "$LOCK"', 'LAST_ENV="RLKV_SCHED_PROBE_LAST=1"',
                 "LAST_BANNER=$(env $RULE_ENV $PROBE_ENV $PRICED_ENV $LAST_ENV", "NOLAST=$(env $RULE_ENV $PROBE_ENV $PRICED_ENV RLKV_SCHED_KEY=preflight",
                 '[ "${LAST_BANNER:-0}" -ge 1 ] ||', '[ "${NOLAST:-0}" = 0 ] ||', 'say "T192 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t192-",
                 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PROBE_ENV $PRICED_ENV $LAST_ENV $FIX_ENV"',
                 '    *lz_*) say "    RULE + PROBE PRICED FROM THE LAST READ: last-read banner=', ".venv/bin/python3 tools/t192_analysis.py", 'echo "=== T192 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("la_s8b4", body); self.assertNotIn("ENV_A=", body)                     # no as-shipped arm: T184's bar 2 is banked
        for keep in ("MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184", "FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1",
                     "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", 'PROBE_ENV="RLKV_SCHED_PROBE_S=15"',
                     'PRICED_ENV="RLKV_SCHED_PROBE_DUTY=100 RLKV_SCHED_PROBE_MAX_S=300"', "tools/arm_banked.sh", "COTENANT_PH=250",
                     "--max-model-len 8192", "stoch_a|hiloc4800L|1000|Z", 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"'):
            self.assertIn(keep, body, keep)
        self.assertEqual(body.split('ENV_N="', 1)[1].split('"', 1)[0], "$TIMERS_ENV $MINRET_ENV $FIX_ENV")   # never-load carries no rule env
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_state_the_letters_the_bars_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, tuple(k for k, _ in T.ARMS), T.BAND_HALF, T.BAND_D), ("s8b4", "l", ("ln", "lz"), 300.0, 500.0))
        self.assertEqual(T.T191, {"w0": (1363, 329, 846), "x0": (1515, 223, 869)})
        self.assertEqual(T.T184, {"a0": (2767, 396, 1582), "b0": (2557, 264, 1411)})
        self.assertTrue(T.REGISTRATION.startswith("2026-10-24, before any arm ran"))
        out = []
        b1, b2 = T.report(["lm_zx", "lm_zy"], out=out.append)                           # prefixes no run banks: the PENDING path
        self.assertEqual((b1, b2), ([None, None], [None, None])); self.assertTrue(any("not banked" in l for l in out))
        self.assertTrue(any("VERDICT (1, Llama-2, the probe priced from the last read)" in l and l.endswith("PENDING") for l in out), out[-4:])
        self.assertTrue(any("VERDICT (2, Llama-2, the probe priced from the last read)" in l and l.endswith("PENDING") for l in out), out[-4:])

    def test_a_t191_arm_is_not_a_t192_arm(self):
        """The rule arm must carry BOTH banners; T191's carries only the priced one."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            with open(os.path.join(d, "logs", "serve_lmcache_lm_q9lz_s8b4.log"), "w") as fh:
                fh.write("RLKV: SCHED PROBE PRICED duty=100 max_s=300 -- x\n")
            self.assertFalse(T.last_banner("lm_q9lz_s8b4", d))
            with open(os.path.join(d, "logs", "serve_lmcache_lm_q9lz_s8b4.log"), "a") as fh:
                fh.write("RLKV: SCHED PROBE PRICED FROM THE LAST READ -- x\n"
                         "(EngineCore pid=1) RLKV-SCHED sched_probe=4 sched_probe_held=9 sched_probe_iv_s=300 sched_probe_last=40\n")
            self.assertTrue(T.last_banner("lm_q9lz_s8b4", d))
            self.assertEqual(T.probe_counters("lm_q9lz_s8b4", d), (4, 40, 300))

    def test_the_hook_prices_t191s_trap_at_the_cap(self):
        sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
        import rlkv_sched_rule as S  # noqa: E402
        r, used = S.probe_rate(850e6, 39 << 20, True)
        self.assertTrue(used); self.assertEqual(S.probe_interval(15.0, 100.0, 300.0, 128 << 20, r), 300.0)


class TheRegistrationAndTheLaunchers(unittest.TestCase):
    def test_after_t190_the_merge_the_code_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T190 (FINISHED|NOT RUN)" logs/t190_launch.log', t); self.assertIn("waiting for T190's FINISHED marker", t)
        self.assertLess(t.index("=== T190 (FINISHED|NOT RUN)"), t.index('git merge --no-ff'))
        self.assertLess(t.index('git merge --no-ff'), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn("BRANCH=t192-probe-last", t); self.assertIn('git reset --hard "$BEFORE"', t)        # a red merged tree is rolled back
        self.assertIn("tests.test_t192_probe_last tests.test_sched_rule_probe_last", t)
        self.assertIn('grep -q "RLKV_SCHED_PROBE_LAST" lmcache_hook/rlkv_sched_rule.py', t)   # the serving-path change must be on the tree
        self.assertIn('for SESSION in "llama a2 forward" "llama b2 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in hiloc4800L; do", t); self.assertIn("logs/T192_HOLD", t); self.assertIn("logs/T192_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t192_analysis.py lm_a2 lm_b2", t); self.assertIn('echo "=== T192 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_t188_waits_for_t192(self):
        t = _read(L188)
        self.assertIn('until grep -qE "=== T192 (FINISHED|NOT RUN)" logs/t192_launch.log', t)
        self.assertNotIn('until grep -qE "=== T190 (FINISHED|NOT RUN)"', t)

    def test_the_registration_precedes_every_arm(self):
        n = _read(NOTE)
        for s in ("(writer-on loss) <= (quiet loss) + 300 ms in both sessions", "d <= +500 ms in both sessions", "a2 (cells forward) and b2 (cells reverse)",
                  "after T190", "RLKV_SCHED_PROBE_LAST=1", "RLKV_SCHED_PROBE_DUTY=100", "Expectation, stated before the run", "Price from the last probe",
                  "T188's launcher waits for"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
