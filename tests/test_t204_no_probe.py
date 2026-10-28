"""T204 (10-28) -- every fix but the probe, Llama-2 under the Mooncake trace. The runner is T201's trace runner verbatim but the named lines
(the rule's env without the probe and its preflight, the names, the reading); the rule env prints both fixes' banners and no probe banner;
the reader reads T190's bars; the launcher waits for T203; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t204_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, BASE, L = "scripts/t204_no_probe.sh", "scripts/t201_one_rule_trace.sh", "scripts/gated_t204_launch.sh"
NOTE = "docs/notes/t204_no_probe_2026-10-28.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_mc.json" for s in ("t6", "u6") for k in "nza"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunner(unittest.TestCase):
    def test_t201s_trace_runner_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read(BASE)), _body(_read(R))) if l.startswith("+ ")]
        named = ('case "$PHASE" in llama)', "LOG=logs/t204_no_probe_", 'mkdir "$LOCK"', 'ONE_RULE="RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_READ_AFFINE=1"   # T204',
                 "ONE_BANNERS=$(env $RULE_ENV $ONE_RULE", 'ONE_N=0; for B in "SCHED CPU PART COUNTED BEYOND THE GPU PREFIX" "SCHED READ PRICED AS A FIXED COST PLUS BYTES"; do',
                 'say "  T204: the two fixes', '[ "$ONE_N" = 2 ] && [ "${NO_PROBE:-0}" = 0 ] || PRE_OK=0', 'say "T204 every fix but the probe',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t204-", ".venv/bin/python3 tools/t204_analysis.py", 'echo "=== T204 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        self.assertNotIn("RLKV_SCHED_PROBE_", next(l for l in _read(R).split("\n") if l.startswith("ONE_RULE=")))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_rule_env_prints_both_fixes_and_no_probe(self):
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t204test",
                   RLKV_SCHED_CPU_BEYOND_GPU="1", RLKV_SCHED_READ_AFFINE="1")
        out = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        txt = out.stdout + out.stderr
        for b in ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED READ PRICED AS A FIXED COST PLUS BYTES"):
            self.assertIn(b, txt, b)
        self.assertNotIn("SCHED PROBE", txt)


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_the_launcher_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-28, before any arm ran"))
        self.assertEqual(T.T194_REF["better"], (127, 227)); self.assertEqual(T.T201_REF["better"], (375, 388))
        out = []
        self.assertEqual(T.report(["lm_zq", "lm_zr"], out=out.append), ([None, None], [None, None]))
        t = _read(L)
        self.assertIn('until grep -qE "=== T203 (FINISHED|NOT RUN)" logs/t203_launch.log', t)
        self.assertLess(t.index("=== T203 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama t6 forward" "llama u6 reverse"; do', t); self.assertIn("RUNNER=scripts/t204_no_probe.sh", t)
        self.assertIn("logs/T204_HOLD", t); self.assertIn("logs/T204_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t204_analysis.py lm_t6 lm_u6", t); self.assertIn('echo "=== T204 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_READ_AFFINE=1", "+375 / +388 ms", "+127 / +227", "t6 (cells forward) and u6 (reverse)",
                  "after T203's", "Expectation, stated before the run", "yes, register it after T203"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
