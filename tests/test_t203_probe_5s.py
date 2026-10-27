"""T203 (10-27) -- the one-chunk probe every 5 s, Llama-3 with another job on the SSD. The runner is T195's verbatim but the named lines
(the probe's spacing and its preflight, the names, the reading); the reader is T195's with T203's registration; the launcher waits for
T202; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t203_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R195, L = "scripts/t203_probe_5s.sh", "scripts/t195_read_affine.sh", "scripts/gated_t203_launch.sh"
NOTE = "docs/notes/t203_probe_5s_2026-10-27.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("r6", "s6") for k in "naz"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t195s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t203_probe_5s.sh")
        theirs = _body(_read(R195), "#   usage: scripts/t195_read_affine.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama3)', "LOG=logs/t203_probe_5s_", 'mkdir "$LOCK"', 'PROBE_ENV="RLKV_SCHED_PROBE_S=5"',
                 'SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); PROBE_BANNER=$(echo "$BANNERS" | grep -c "SCHED PROBE ACTIVE probe_s=5 ")',
                 'say "T203 (T195 with the probe every 5 s', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t203-",
                 ".venv/bin/python3 tools/t203_analysis.py", 'echo "=== T203 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_banner_carries_the_spacing_the_preflight_greps_for(self):
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_PROBE_S="5", RLKV_SCHED_KEY="t203test")
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")                       # the engine's env: the hook wraps only with lmcache present
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        r = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn("SCHED PROBE ACTIVE probe_s=5 ", r.stdout + r.stderr)
        self.assertIn('RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_READ_AFFINE=1"', _read(R))   # T195's rule, unchanged


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_the_launcher_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-27, before any arm ran"))
        self.assertEqual(T.T195_REF["quiet"], (432, 473)); self.assertEqual(T.T200_REF["quiet"], (554, 606))
        t = _read(L)
        self.assertIn('until grep -qE "=== T202 (FINISHED|NOT RUN)" logs/t202_launch.log', t)
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama3 r6 forward" "llama3 s6 reverse"; do', t); self.assertIn("RUNNER=scripts/t203_probe_5s.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t203_analysis.py lm_r6 lm_s6", t); self.assertIn('echo "=== T203 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('PROBE_ENV="RLKV_SCHED_PROBE_S=5"', "(the rule - always-load) in the quiet half <= +300 ms in both sessions", "r6 (cells forward) and s6 (reverse)",
                  "after T202's", "Expectation, stated before the run", "yes, register it after T202", "+554 / +606", "+432 / +473"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
