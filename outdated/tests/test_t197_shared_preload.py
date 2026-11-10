"""T197 (10-26) -- the wait used on a shared drive: the rule alone, + the plain preload, + the gated timing choice, Llama-3 (T178's
writer design). The runner is T195's verbatim but the named lines (the names, the rule's env with T195's fix by the launcher's word,
the preload's envs and their preflight, the cells, the reading); the launcher waits for T196, decides T195's fix from T195's own
verdict lines, checks T175's answers and gates before two sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t197_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R195, L = "scripts/t197_shared_preload.sh", "scripts/t195_read_affine.sh", "scripts/gated_t197_launch.sh"
NOTE = "docs/notes/t197_shared_preload_2026-10-26.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("i4", "j4") for k in "zpo"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t195s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t197_shared_preload.sh")
        theirs = _body(_read(R195), "#   usage: scripts/t195_read_affine.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama3)', "LOG=logs/t197_shared_preload_", 'mkdir "$LOCK"', 'RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 ${RLKV_T197_AFFINE:-}"',
                 'PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1', 'F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1', 'O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8', "AFF_WANT=$(",
                 "say \"  T197: T195's read-fix banner", '{ [ "$AFF_WANT" = 1 ]', "PF_ON=$(env $RULE_ENV $PREFETCH_ENV", "OUT_ON=$(env $RULE_ENV $O_ENV",
                 'say "  T197: the preload', '[ "${PF_ON:-0}" -ge 1 ]', 'say "T197 (T178 + the preload', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t197-",
                 'ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A=', 'LIST="${LMP}tz_s8b4|4|stoch_a|hiloc4800T3L|1000|Z ${LMP}tp_s8b4', '  case "$KIND" in N) E="$ENV_N";;',
                 ".venv/bin/python3 tools/t197_analysis.py", 'echo "=== T197 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        r193 = _read("scripts/t193_outcome_gate.sh").splitlines()
        for k in ("PREFETCH_ENV=", "F_ENV=", "O_ENV="):                                         # T193's envs, verbatim
            self.assertIn(next(l for l in r193 if l.startswith(k)), body, k)
        for keep in ('PROBE_ENV="RLKV_SCHED_PROBE_S=15"', "RLKV_FUSED_COPY_FIX=1", 'ENV_P="$ENV_Z $PREFETCH_ENV"; ENV_O="$ENV_Z $O_ENV"', "cotenant_phases.sh", "pagecache_evictor.py"):
            self.assertIn(keep, body, keep)
        self.assertNotIn("RLKV_SCHED_READ_AFFINE=1", next(l for l in ours if l.startswith('RULE_ENV="')))     # never hard-wired: the launcher's word
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReader(unittest.TestCase):
    def test_the_bars_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        self.assertEqual(T.verdict([100, 250], lambda d: d <= 300, lambda d: d > 300), "CONFIRMS")
        self.assertEqual(T.verdict([-400, -350], lambda d: d < -300, lambda d: d >= -300), "CONFIRMS")
        self.assertEqual(T.verdict([-400, None], lambda d: d < -300, lambda d: d >= -300), "PENDING")
        out = []
        self.assertEqual(T.session("lm_zx", out=out.append), (None, None))


class TheLauncher(unittest.TestCase):
    def _decide(self, v1, v2):
        """Run the launcher's own T195-verdict lines against a fake log; return what it exports."""
        t = _read(L)
        block = t[t.index("V1=$(grep"):t.index('say "T195\'s verdicts')]
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            open(os.path.join(d, "logs", "t195_launch.log"), "w").write(
                f"VERDICT (1) the rule follows the drive back (quiet half within +300 ms of always-load): {v1}\n"
                f"VERDICT (2) no cost while the job writes (writer half within +300 ms of never-load): {v2}\n")
            r = subprocess.run(["bash", "-c", block + 'echo "AFF=[$RLKV_T197_AFFINE]"'], cwd=d, capture_output=True, text=True)
            return r.stdout.strip()

    def test_t195s_fix_rides_only_on_two_confirms(self):
        self.assertEqual(self._decide("CONFIRMS", "CONFIRMS"), "AFF=[RLKV_SCHED_READ_AFFINE=1]")
        for v1, v2 in (("CONFIRMS", "INCONCLUSIVE"), ("REFUTES", "CONFIRMS"), ("INCONCLUSIVE", "INCONCLUSIVE"), ("PENDING", "PENDING")):
            self.assertEqual(self._decide(v1, v2), "AFF=[]", (v1, v2))

    def test_after_t196_the_answer_check_the_gate_then_two_sessions(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T196 (FINISHED|NOT RUN)" logs/t196_launch.log', t); self.assertIn("waiting for T196's FINISHED marker", t)
        self.assertLess(t.index("=== T196 (FINISHED|NOT RUN)"), t.index("V1=$(grep"))
        self.assertLess(t.index("V1=$(grep"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama3 i4 forward" "llama3 j4 reverse"; do', t)
        self.assertIn("for W in hiloc4800T3L; do", t); self.assertIn("logs/T197_HOLD", t); self.assertIn("logs/T197_RESUME", t)
        self.assertIn("RUNNER=scripts/t197_shared_preload.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t197_analysis.py lm_i4 lm_j4", t); self.assertIn('echo "=== T197 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(o - z) with the writer on <= +300 ms in both sessions", "(o - z) on the quiet drive < -300 ms in both sessions",
                  "i4 (cells forward) and j4 (reverse)", "after T196's", "Expectation, stated before the run", "All three",
                  "only if T195 CONFIRMED both its bar 1"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
