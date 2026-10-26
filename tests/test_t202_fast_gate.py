"""T202 (10-26) -- the outcome gate that forgets faster: its window 20 -> 8. Each cell's runner is its base runner verbatim but the named
lines (the names, the window's env and its preflight, the cells, the reading); the window-8 env differs from the base's gated env in that
one setting; the reader judges three bars and the overall bar; the launcher waits for T201 and runs the two cells; the registration
precedes every arm."""
import difflib
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t202_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t202_launch.sh", "docs/notes/t202_fast_gate_2026-10-26.md"
BASES = {"shared3": "t197_shared_preload", "busyl": "t193_outcome_gate"}
ARMS = ([f"results/prefetch_ceiling/lm_{s}t{k}_s8b4.json" for s in ("j6", "k6") for k in "zg"]
        + [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("m6", "n6") for k in "zg"])
NAMED = {
    "shared3": ('case "$PHASE" in llama3)', "LOG=logs/t202_fast_gate_shared3_", 'mkdir "$LOCK"', 'RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T202',
                'G_ENV="${O_ENV/RLKV_PREFETCH_OUTCOME_N=20/RLKV_PREFETCH_OUTCOME_N=8}"', "AFF_WANT=0   # T202", 'say "  T202: T195\'s read-fix banner', "G_ON=$(env $RULE_ENV $G_ENV",
                "G_OLD=$(env $RULE_ENV $O_ENV", 'say "  T202: the gate\'s banner with window 8', '[ "${G_ON:-0}" -ge 1 ] && [ "${G_OLD:-0}" -ge 1 ] || PRE_OK=0', 'say "T202 (T197 with the outcome window 8',
                "    nohup systemd-run --user --scope --quiet --unit=rlkv-t202-", 'ENV_N="$TIMERS_ENV', 'LIST="${LMP}tz_s8b4|4|stoch_a|hiloc4800T3L|1000|Z ${LMP}tg_s8b4',
                '  case "$KIND" in N) E="$ENV_N";;', ".venv/bin/python3 tools/t202_analysis.py --cell shared3", 'echo "=== T202 COMPLETE'),
    "busyl": ('case "$PHASE" in llama)', "LOG=logs/t202_fast_gate_busyl_", 'mkdir "$LOCK"', 'G_ENV="${O_ENV/RLKV_PREFETCH_OUTCOME_N=20/RLKV_PREFETCH_OUTCOME_N=8}"',
              "G_ON=$(env $RULE_ENV $G_ENV", 'say "  T202: the gate\'s banner with window 8', '[ "${G_ON:-0}" -ge 1 ] || PRE_OK=0', 'say "T202 the faster outcome gate',
              "    nohup systemd-run --user --scope --quiet --unit=rlkv-t202-", 'LIST="${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}g_s8b4|4|stoch_a|G"',
              '    G) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $G_ENV"', "    *g_*) say \"    RULE + THE FASTER GATE (T202)",
              ".venv/bin/python3 tools/t202_analysis.py --cell busyl", 'echo "=== T202 COMPLETE'),
}


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunners(unittest.TestCase):
    def test_each_is_its_base_but_the_named_lines(self):
        for cell, base in BASES.items():
            ours, theirs = _body(_read(f"scripts/t202_fast_gate_{cell}.sh")), _body(_read(f"scripts/{base}.sh"))
            added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
            named = NAMED[cell]
            hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
            self.assertNotIn(None, hit, (cell, [l for l, h in zip(added, hit) if h is None]))
            self.assertEqual(sorted(set(hit)), list(range(len(named))), (cell, added))
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, f"scripts/t202_fast_gate_{cell}.sh")]).returncode, 0)
            self.assertTrue(os.access(os.path.join(REPO, f"scripts/t202_fast_gate_{cell}.sh"), os.X_OK))

    def test_the_window_is_the_only_change_to_the_gated_env(self):
        for cell, base in BASES.items():
            t = _read(f"scripts/t202_fast_gate_{cell}.sh")
            o = re.search(r'^O_ENV="(.*?)"', t, re.M).group(1)
            self.assertIn(re.search(r'^O_ENV=.*$', _read(f"scripts/{base}.sh"), re.M).group(0), t)          # the base's gated env, verbatim
            self.assertIn("RLKV_PREFETCH_OUTCOME_N=20", o); self.assertIn("RLKV_PREFETCH_OUTCOME_EXPLORE=8", o)
            r = subprocess.run(["bash", "-c", f'F_ENV=F; O_ENV="{o}"; ' + re.search(r'^G_ENV=.*$', t, re.M).group(0).split("   #")[0] + '; echo "$G_ENV"'],
                               capture_output=True, text=True)
            g = r.stdout.strip()
            self.assertEqual(g, o.replace("$F_ENV", "F").replace("RLKV_PREFETCH_OUTCOME_N=20", "RLKV_PREFETCH_OUTCOME_N=8"), cell)

    def test_the_window_8_banner(self):
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=os.path.join(REPO, "lmcache_hook"), RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t202test", RLKV_PREFETCH_AT_ARRIVAL="1",
                   RLKV_PREFETCH_LEVERS="1", RLKV_PREFETCH_OUTCOME="0.8", RLKV_PREFETCH_OUTCOME_N="8", RLKV_PREFETCH_OUTCOME_EXPLORE="8")
        out = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn(T.GATE8, out.stdout + out.stderr)


class TheReader(unittest.TestCase):
    def test_the_registration_and_the_bars(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        self.assertEqual(T.overall("CONFIRMS", "CONFIRMS", "CONFIRMS"), "CONFIRMS")
        self.assertEqual(T.overall("CONFIRMS", "REFUTES", "CONFIRMS"), "REFUTES")
        self.assertEqual(T.overall("CONFIRMS", "CONFIRMS", "REFUTES"), "REFUTES")
        self.assertEqual(T.overall("REFUTES", "CONFIRMS", "CONFIRMS"), "INCONCLUSIVE")       # (1) alone never refutes the whole
        self.assertEqual(T.overall("CONFIRMS", "INCONCLUSIVE", "CONFIRMS"), "INCONCLUSIVE")
        self.assertEqual(T.CELLS, {"shared3": ("lm_j6", "lm_k6"), "busyl": ("lm_m6", "lm_n6")})
        out = []
        v = T.report({"shared3": ("lm_zq", "lm_zr"), "busyl": ("lm_zs", "lm_zt")}, out=out.append)
        self.assertEqual(v, {"1": "PENDING", "2": "PENDING", "3": "PENDING"})
        for k in ("(1)", "(2)", "(3)"):
            self.assertTrue(any(l.startswith(f"VERDICT {k}") and l.endswith("PENDING") for l in out), k)


class TheLauncher(unittest.TestCase):
    def test_after_t201_the_answer_check_the_gate_then_the_two_cells(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T201 (FINISHED|NOT RUN)" logs/t201_launch.log', t)
        self.assertLess(t.index("=== T201 (FINISHED|NOT RUN)"), t.index("T.answer_check()"))
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "shared3 llama3 j6 forward" "shared3 llama3 k6 reverse" "busyl llama m6 forward" "busyl llama n6 reverse"; do', t)
        self.assertIn("RUNNER=scripts/t202_fast_gate_$CELL.sh", t)
        self.assertIn("logs/T202_HOLD", t); self.assertIn("logs/T202_RESUME", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t202_analysis.py --all", t); self.assertIn('echo "=== T202 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("RLKV_PREFETCH_OUTCOME_N`, 20 -> 8", "Expectation, stated before the run", '"ok"', "**j6** (forward), **k6** (reverse)",
                  "**m6** (forward), **n6** (reverse)", "(T197 with the window of 20: -998 / -83 ms.)", "(T193 with the window of 20: -51 / +302 ms.)"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
