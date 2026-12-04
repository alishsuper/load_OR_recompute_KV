"""T196 (10-26) -- the gain follows the wait: the plain preload and the gated timing choice at up to 16 and up to 32 offered, Llama-3.
The runner is T193's verbatim but the named lines (Llama-3 only, the two schedules, the cells, the names, the reading); the reader
judges four bars stated before the run; the launcher waits for T195, checks T175's answers and gates before two sessions; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t196_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R193, L = "scripts/t196_wait_sweep.sh", "scripts/t193_outcome_gate.sh", "scripts/gated_t196_launch.sh"
NOTE = "docs/notes/t196_wait_sweep_2026-10-26.md"
CELLS = [("z", "s16b4"), ("p", "s16b4"), ("z", "s32b4"), ("p", "s32b4"), ("o", "s32b4")]
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_{st}.json" for s in ("g4", "h4") for k, st in CELLS]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t193s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t196_wait_sweep.sh")
        theirs = _body(_read(R193), "#   usage: scripts/t193_outcome_gate.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', "LOG=logs/t196_wait_sweep_", 'mkdir "$LOCK"', "for S in stoch_a_w16 stoch_a_w32; do",
                 'say "T196 the gain follows the wait', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t196-", 'LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z',
                 ".venv/bin/python3 tools/t196_analysis.py", 'echo "=== T196 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        lst = next(l for l in ours if l.startswith('LIST="'))
        for k, st in CELLS:
            self.assertIn("${LMP}${P}%s_%s|4|%s|%s" % (k, st, "stoch_a_w16" if st == "s16b4" else "stoch_a_w32", k.upper()), lst)
        for keep in ('PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5', 'O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8', "RLKV_FUSED_COPY_FIX=1",
                     "LM_REQS=1000", 'if [ "$PHASE" = llama3 ]; then P=t; else P=l; fi'):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReader(unittest.TestCase):
    def test_the_four_bars_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        self.assertEqual(T.CELLS, (("s16b4", ("z", "p")), ("s32b4", ("z", "p", "o"))))
        self.assertEqual(T.T185_BUSY, {"z": 4680, "p": 4071})
        out = []
        v = T.report(["lm_zx", "lm_zy"], out=out.append)                                  # prefixes no run banks: the PENDING path
        self.assertEqual(v, {"p32": [None, None], "p16": [None, None], "o32": [None, None], "grow": [None, None]})
        for n in ("(1)", "(2)", "(3)", "(4)"):
            self.assertTrue(any(l.startswith(f"VERDICT {n}") and l.endswith("PENDING") for l in out), (n, out[-4:]))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t195_the_answer_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T195 (FINISHED|NOT RUN)" logs/t195_launch.log', t); self.assertIn("waiting for T195's FINISHED marker", t)
        self.assertLess(t.index("=== T195 (FINISHED|NOT RUN)"), t.index("T.answer_check()"))
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama3 g4 forward" "llama3 h4 reverse"; do', t)
        self.assertIn("for W in hiloc4800T3L; do", t); self.assertIn("logs/T196_HOLD", t); self.assertIn("logs/T196_RESUME", t)
        self.assertIn("RUNNER=scripts/t196_wait_sweep.sh", t); self.assertIn("for S in stoch_a_w16 stoch_a_w32; do", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t196_analysis.py lm_g4 lm_h4", t); self.assertIn('echo "=== T196 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(p - z) < -300 ms in both sessions", "the gain at up to 32 exceeds the gain at up to 16", "g4 (cells forward) and h4 (reverse)",
                  "after T195's", "Expectation, stated before the run", "All three", "pf_skipped_idle", "0.61 s"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
