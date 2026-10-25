"""T195 (10-25) -- a disk read priced as a fixed cost plus its bytes, Llama-3 with another job on the SSD. The runner is T178's verbatim
but the named lines (the names, the fix in the rule's env and its preflight, the reading); the reader adds the quiet-half and
writer-half bars to T178's; the launcher waits for T194, checks T175's answers on Llama-3 and gates before two sessions; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t195_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R178, L = "scripts/t195_read_affine.sh", "scripts/t178_llama3_cotenant.sh", "scripts/gated_t195_launch.sh"
NOTE = "docs/notes/t195_read_affine_2026-10-25.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("c3", "d3") for k in "naz"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t178s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t195_read_affine.sh")
        theirs = _body(_read(R178), "#   usage: scripts/t178_llama3_cotenant.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama3)', "LOG=logs/t195_read_affine_", 'mkdir "$LOCK"',
                 'RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_READ_AFFINE=1"',
                 'AFF_ON=$(echo "$BANNERS"', "AFF_OFF=$(env RLKV_SCHED_RULE=1", 'say "  T195: the fix', '[ "${AFF_ON:-0}" -ge 1 ]', 'say "T195 (T178',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t195-", ".venv/bin/python3 tools/t195_analysis.py", 'echo "=== T195 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        for keep in ('PROBE_ENV="RLKV_SCHED_PROBE_S=15"', "hiloc4800T3L", "RLKV_FUSED_COPY_FIX=1", 'LIST="${LMP}tn_s8b4|4|stoch_a|hiloc4800T3L|1000|N'):
            self.assertIn(keep, body, keep)
        self.assertNotIn("RLKV_SCHED_CPU_BEYOND_GPU", body)                                # one change: the read model alone
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReader(unittest.TestCase):
    def test_the_bars_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-25, before any arm ran"))
        self.assertEqual(T.verdict([100, 250], lambda d: d <= 300, lambda d: d > 300), "CONFIRMS")
        self.assertEqual(T.verdict([400, 1677], lambda d: d <= 300, lambda d: d > 300), "REFUTES")
        self.assertEqual(T.verdict([100, 1677], lambda d: d <= 300, lambda d: d > 300), "INCONCLUSIVE")
        self.assertEqual(T.verdict([100, None], lambda d: d <= 300, lambda d: d > 300), "PENDING")
        out = []
        self.assertEqual(T.session("lm_zx", out=out.append), (None, None, None))           # a prefix no run banks: nothing reads a bar
        self.assertEqual(T.T178_REF["quiet"], (1677, 1688))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t194_the_answer_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T194 (FINISHED|NOT RUN)" logs/t194_launch.log', t); self.assertIn("waiting for T194's FINISHED marker", t)
        self.assertLess(t.index("=== T194 (FINISHED|NOT RUN)"), t.index("T.answer_check()"))
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertNotIn("git merge", t)
        self.assertIn('grep -q "RLKV_SCHED_READ_AFFINE" lmcache_hook/rlkv_sched_rule.py', t)
        self.assertIn('for SESSION in "llama3 c3 forward" "llama3 d3 reverse"; do', t)
        self.assertIn("for W in hiloc4800T3L; do", t); self.assertIn("logs/T195_HOLD", t); self.assertIn("logs/T195_RESUME", t)
        self.assertIn("RUNNER=scripts/t195_read_affine.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t195_analysis.py lm_c3 lm_d3", t); self.assertIn('echo "=== T195 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(the rule - always-load) in the quiet half <= +300 ms in both sessions", "(the rule - never-load) with the writer on <= +300 ms",
                  "c3 (cells forward) and d3 (reverse)", "after T194's FINISHED marker", "Expectation, stated before the run",
                  "59 / 63 ms + bytes / 3 GB/s", "No, wait for a gap"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
