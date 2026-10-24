"""T189 (10-21) -- the tie on Llama-2 at the overloaded load, re-run with a bar that fits the load. The runner is T183's verbatim but the
named lines; the reader judges a 1 % share of never-load's mean, both sessions, and prints the sign-flip null beside the bar; the
launcher waits for T186 and gates before two sessions; T188's launcher follows T189; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t189_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R183, L, L188 = "scripts/t189_overloaded_tie.sh", "scripts/t183_overloaded.sh", "scripts/gated_t189_launch.sh", "scripts/gated_t188_launch.sh"
NOTE = "docs/notes/t189_overloaded_tie_2026-10-21.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s32b4.json" for s in ("n0", "o0") for k in "nz"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t183s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t189_overloaded_tie.sh")
        theirs = _body(_read(R183), "#   usage: scripts/t183_overloaded.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama}", 'case "$PHASE" in llama)', "LOG=logs/t189_tie_", 'mkdir "$LOCK"', 'say "T189 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t189-",
                 'LIST="${LMP}${P}n_s32b4|4|stoch_a_w32|N ${LMP}${P}z_s32b4|4|stoch_a_w32|Z"', ".venv/bin/python3 tools/t189_analysis.py", 'echo "=== T189 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        self.assertNotIn("a_s32b4", body)                                                   # LMCache as shipped is not re-run
        for keep in ("FUSED COPY FIX NOT ACTIVE", "RLKV_FUSED_COPY_FIX=1", "LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS", "tools/arm_banked.sh", "--max-model-len 8192",
                     "stoch_a_w32|N", "stoch_a_w32|Z", "phase_llama()"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_bar_the_null_and_the_registration(self):
        self.assertEqual((T.STATE, T.LETTER, T.SHARE, T.T183_FIRST_PAIR), ("s32b4", "l", 0.01, (437, 24)))
        self.assertTrue(T.REGISTRATION.startswith("2026-10-21, before any arm ran"))
        out = []
        ds, v = T.report(["lm_zx", "lm_zy"], out=out.append)                                # prefixes no run banks: the PENDING path
        self.assertEqual((ds, v), ([None, None], "PENDING")); self.assertTrue(any("not banked" in l for l in out))
        self.assertTrue(any("never replaced" in l for l in out))
        self.assertEqual(T.T7.verdict([(400, 426), (24, 427)], lambda x: x[0] <= x[1], lambda x: x[0] > x[1]), "CONFIRMS")
        self.assertEqual(T.T7.verdict([(437, 426), (24, 427)], lambda x: x[0] <= x[1], lambda x: x[0] > x[1]), "INCONCLUSIVE")
        self.assertEqual(T.T7.verdict([(500, 426), (450, 427)], lambda x: x[0] <= x[1], lambda x: x[0] > x[1]), "REFUTES")
        d = [100.0] * 500 + [-100.0] * 500                                                  # a symmetric sample: the null's 95th percentile is a few ms, not hundreds
        self.assertLess(T.null95(d, flips=400), 20.0); self.assertGreater(T.null95(d, flips=400), 0.0)


class TheRegistrationAndTheLaunchers(unittest.TestCase):
    def test_after_t186_the_gate_then_two_sessions_and_t188_follows(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T186 (FINISHED|NOT RUN)" logs/t186_launch.log', t); self.assertIn("waiting for T186's FINISHED marker", t)
        self.assertLess(t.index("=== T186 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama n0 forward" "llama o0 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for W in hiloc4800L; do", t); self.assertIn("logs/T189_HOLD", t); self.assertIn("logs/T189_RESUME", t)
        self.assertIn("RUNNER=scripts/t189_overloaded_tie.sh", t); self.assertIn("logs/t189_launch.log", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t189_analysis.py lm_n0 lm_o0", t); self.assertIn('echo "=== T189 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        t8 = _read(L188)
        self.assertIn('until grep -qE "=== T192 (FINISHED|NOT RUN)" logs/t192_launch.log', t8); self.assertNotIn("logs/t186_launch.log", t8)   # 10-24 (the user): T188 last, after T192   # 10-24 (the user): T188 last, after T190
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L188)]).returncode, 0)
        n = _read(NOTE)
        for s in ("d <= 1 % of never-load's mean TTFT in that session", "CONFIRMS** if it holds in both sessions", "never used to move it",
                  "n0 (cells forward) and o0 (reverse)", "after T186's FINISHED marker", "Expectation, stated before the run:** CONFIRMS", "the first pair is\nnot hidden"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
