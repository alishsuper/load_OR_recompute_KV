"""T198 (10-26) -- the preload under the Mooncake conversation trace, Llama-3: the rule alone, + the plain preload, + the gated timing
choice. The runner is T190's verbatim but the named lines (Llama-3 only, the arm letter t, the preload's envs and their preflight, the
cells, the names, the reading); the launcher waits for T197, checks T175's answers and gates before two sessions; the registration
precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_preload_conversation_trace as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R190, L = "scripts/t198_trace_preload.sh", "scripts/t190_trace_two_models.sh", "scripts/gated_t198_launch.sh"
NOTE = "docs/notes/t198_trace_preload_2026-10-26.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_mc.json" for s in ("k4", "m4") for k in "zpo"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t190s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t198_trace_preload.sh")
        theirs = _body(_read(R190), "#   usage: scripts/t190_trace_two_models.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama3)', "LOG=logs/t198_trace_preload_", 'mkdir "$LOCK"', 'PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1', 'F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1',
                 'O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8', "PF_ON=$(env $RULE_ENV $PREFETCH_ENV", "OUT_ON=$(env $RULE_ENV $O_ENV", 'say "  T198: the preload',
                 '[ "${PF_ON:-0}" -ge 1 ]', 'say "T198 the rule alone', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t198-", "P=t   # T198",
                 'LIST="${LMP}${P}z_mc|4|trace|Z ${LMP}${P}p_mc|4|trace|P', '    P) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $PREFETCH_ENV"',
                 '    O) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $O_ENV"', "    *p_*|*o_*) say", ".venv/bin/python3 tools/analyze_preload_conversation_trace.py", 'echo "=== T198 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        r193 = _read("scripts/t193_outcome_gate.sh").splitlines()
        for k in ("PREFETCH_ENV=", "F_ENV=", "O_ENV="):
            self.assertIn(next(l for l in r193 if l.startswith(k)), body, k)
        for keep in ("--arrivals trace --time-scale $TIME_SCALE", "mcconv1500t", "LM_REQS=1500", "RLKV_FUSED_COPY_FIX=1"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReader(unittest.TestCase):
    def test_the_bars_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        self.assertEqual((T.LETTER, T.STATE), ("t", "mc"))
        out = []
        self.assertEqual(T.report(["lm_zx", "lm_zy"], out=out.append), ([None, None], [None, None]))
        self.assertTrue(any(l.startswith("VERDICT (1)") and l.endswith("PENDING") for l in out))
        self.assertTrue(any(l.startswith("VERDICT (2)") and l.endswith("PENDING") for l in out))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t197_the_answer_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T197 (FINISHED|NOT RUN)" logs/t197_launch.log', t); self.assertIn("waiting for T197's FINISHED marker", t)
        self.assertLess(t.index("=== T197 (FINISHED|NOT RUN)"), t.index("T.answer_check()"))
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertNotIn("git merge", t); self.assertNotIn("RLKV_T197_AFFINE", t)
        self.assertIn('for SESSION in "llama3 k4 forward" "llama3 m4 reverse"; do', t)
        self.assertIn("for W in mcconv1500t; do", t); self.assertIn("logs/T198_HOLD", t); self.assertIn("logs/T198_RESUME", t)
        self.assertIn("RUNNER=scripts/t198_trace_preload.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/analyze_preload_conversation_trace.py lm_k4 lm_m4", t); self.assertIn('echo "=== T198 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(o - z) <= +300 ms in both sessions", "(p - z) < -300 ms in both sessions", "k4 (cells forward) and m4 (reverse)", "after T197's",
                  "Expectation, stated before the run", "All three", "1.2 s"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
