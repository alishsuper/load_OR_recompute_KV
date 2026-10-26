"""T200 (10-26) -- the read's fixed cost capped at 0.1 s, Llama-3 with another job on the SSD. The runner is T195's verbatim but the named
lines (the bound in the rule's env and its preflight, the names, the reading); the reader is T195's with T200's registration; the
launcher waits for T199; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t200_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R195, L = "scripts/t200_t0_cap.sh", "scripts/t195_read_affine.sh", "scripts/gated_t200_launch.sh"
NOTE = "docs/notes/t200_t0_cap_2026-10-26.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("s5", "u5") for k in "naz"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t195s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t200_t0_cap.sh")
        theirs = _body(_read(R195), "#   usage: scripts/t195_read_affine.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama3)', "LOG=logs/t200_t0_cap_", 'mkdir "$LOCK"',
                 'RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_READ_AFFINE=1 RLKV_SCHED_READ_T0_MAX=0.1"',
                 'CAP_ON=$(echo "$BANNERS" | grep -c "FIXED COST PLUS BYTES t0_max=0.1 ")', 'say "  T200: the fix', '[ "${CAP_ON:-0}" -ge 1 ]',
                 'say "T200 (T195 with the fixed cost capped', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t200-",
                 ".venv/bin/python3 tools/t200_analysis.py", 'echo "=== T200 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_banner_carries_the_bound_the_preflight_greps_for(self):
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_READ_AFFINE="1",
                   RLKV_SCHED_READ_T0_MAX="0.1", RLKV_SCHED_KEY="t200test")
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")                       # the engine's env: the hook wraps only with lmcache present
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        r = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn("FIXED COST PLUS BYTES t0_max=0.1 ", r.stdout + r.stderr)


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_the_launcher_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        self.assertEqual(T.T195_REF["quiet"], (432, 473))
        t = _read(L)
        self.assertIn('until grep -qE "=== T199 (FINISHED|NOT RUN)" logs/t199_launch.log', t)
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama3 s5 forward" "llama3 u5 reverse"; do', t); self.assertIn("RUNNER=scripts/t200_t0_cap.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t200_analysis.py lm_s5 lm_u5", t); self.assertIn('echo "=== T200 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("RLKV_SCHED_READ_T0_MAX=0.1", "(the rule - always-load) in the quiet half <= +300 ms in both sessions", "s5 (cells forward) and u5 (reverse)",
                  "after T199's", "Expectation, stated before the run", "Add all three", "106-150 ms", "59-63 ms"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
