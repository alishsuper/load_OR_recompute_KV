"""T201 (10-26) -- one rule, every fix on. Each cell's runner is its base runner verbatim but the named lines (the phase, the names, the
one rule's env and its preflight, the reading); the reader judges each cell by its base design's bars and the overall bar; the launcher
waits for T200, decides T200's cap from T200's verdict, and runs the four cells; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t201_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t201_launch.sh", "docs/notes/t201_one_rule_2026-10-26.md"
BASES = {"trace": "t194_cpu_beyond_gpu", "busyq": "t167_rule_fixed", "sharedl": "t192_probe_last", "shared3": "t195_read_affine"}
ARMS = ([f"results/prefetch_ceiling/lm_{s}q{k}_s8b4.json" for s in ("c6", "d6") for k in "nza"]
        + [f"results/prefetch_ceiling/lm_{s}l{k}_mc.json" for s in ("v5", "w5") for k in "nza"]
        + [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("x5", "y5") for k in "nz"]
        + [f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("a6", "b6") for k in "naz"])


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunners(unittest.TestCase):
    def test_each_is_its_base_but_the_named_lines(self):
        named = ('case "$PHASE" in', "LOG=logs/t201_", 'mkdir "$LOCK"', 'ONE_RULE="RLKV_SCHED_CPU_BEYOND_GPU=1 RLKV_SCHED_READ_AFFINE=1 ${RLKV_T201_T0MAX:-} RLKV_SCHED_PROBE_S=15',
                 "ONE_BANNERS=$(env $RULE_ENV $ONE_RULE", "ONE_N=0; for B in", 'say "  T201: the one rule', '[ "$ONE_N" = 3 ] || PRE_OK=0', 'say "T201 one rule (',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t201-", ".venv/bin/python3 tools/t201_analysis.py --cell", 'echo "=== T201 COMPLETE')
        for cell, base in BASES.items():
            ours, theirs = _body(_read(f"scripts/t201_one_rule_{cell}.sh")), _body(_read(f"scripts/{base}.sh"))
            added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
            env = [l for l in added if "# T201: the one rule on the rule arm" in l]
            self.assertEqual(len(env), 1, (cell, added))                                         # the rule arm's env line, $ONE_RULE appended
            self.assertIn("$ONE_RULE", env[0])
            rest = [l for l in added if l not in env]
            hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in rest]
            self.assertNotIn(None, hit, (cell, [l for l, h in zip(rest, hit) if h is None])); self.assertEqual(sorted(set(hit)), list(range(len(named))), (cell, rest))
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, f"scripts/t201_one_rule_{cell}.sh")]).returncode, 0)
            self.assertTrue(os.access(os.path.join(REPO, f"scripts/t201_one_rule_{cell}.sh"), os.X_OK))

    def test_the_one_rule_announces_every_fix(self):
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t201test", RLKV_SCHED_CPU_BEYOND_GPU="1",
                   RLKV_SCHED_READ_AFFINE="1", RLKV_SCHED_PROBE_S="15", RLKV_SCHED_PROBE_DUTY="100", RLKV_SCHED_PROBE_MAX_S="300", RLKV_SCHED_PROBE_LAST="1")
        out = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        txt = out.stdout + out.stderr
        for b in ("SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "SCHED READ PRICED AS A FIXED COST PLUS BYTES", "SCHED PROBE PRICED FROM THE LAST READ"):
            self.assertIn(b, txt, b)


class TheReader(unittest.TestCase):
    def test_the_overall_bar(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        ok = {"busyq": {"A": "CONFIRMS", "B": "CONFIRMS"}, "trace": {"1": "CONFIRMS", "2": "CONFIRMS"}, "sharedl": {"1": "CONFIRMS", "2": "CONFIRMS"},
              "shared3": {"1": "REFUTES", "2": "CONFIRMS", "3": "CONFIRMS"}}
        self.assertEqual(T.overall(ok), "CONFIRMS")                                            # shared3 (1) is reported, not part of the bar
        bad = {k: dict(v) for k, v in ok.items()}; bad["trace"]["1"] = "REFUTES"
        self.assertEqual(T.overall(bad), "REFUTES")
        mid = {k: dict(v) for k, v in ok.items()}; mid["sharedl"]["2"] = "INCONCLUSIVE"
        self.assertEqual(T.overall(mid), "INCONCLUSIVE")
        self.assertEqual(T.words_verdict(["ties", "beats"], ("beats", "ties"), ("loses",)), "CONFIRMS")


class TheLauncher(unittest.TestCase):
    def _decide(self, v1):
        t = _read(L)
        block = t[t.index('V1=$(grep -E "^VERDICT \\(1\\) the rule follows the drive back" logs/t200_launch.log'):t.index('say "T200\'s verdict (1)')]
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            open(os.path.join(d, "logs", "t200_launch.log"), "w").write(f"VERDICT (1) the rule follows the drive back (quiet half within +300 ms of always-load): {v1}\n")
            r = subprocess.run(["bash", "-c", block + 'echo "CAP=[$RLKV_T201_T0MAX]"'], cwd=d, capture_output=True, text=True)
            return r.stdout.strip()

    def test_t200s_cap_rides_only_on_its_confirms(self):
        self.assertEqual(self._decide("CONFIRMS"), "CAP=[RLKV_SCHED_READ_T0_MAX=0.1]")
        for v in ("REFUTES", "INCONCLUSIVE", "PENDING"):
            self.assertEqual(self._decide(v), "CAP=[]", v)

    def test_after_t200_the_answer_check_the_gate_then_the_four_cells(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T200 (FINISHED|NOT RUN)" logs/t200_launch.log', t)
        self.assertLess(t.index("=== T200 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "busyq qwen c6 forward" "busyq qwen d6 reverse" "trace llama v5 forward" "trace llama w5 reverse" '
                      '"sharedl llama x5 forward" "sharedl llama y5 reverse" "shared3 llama3 a6 forward" "shared3 llama3 b6 reverse"; do', t)
        self.assertIn("RUNNER=scripts/t201_one_rule_$CELL.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t201_analysis.py --all", t); self.assertIn('echo "=== T201 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("only if T200 CONFIRMED its bar 1", "One rule holds (overall)", "Expectation, stated before the run", "Add all three", "c6 / d6", "a6 / b6"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
