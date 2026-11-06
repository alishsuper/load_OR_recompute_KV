"""T230 (11-06) -- slide 17_2's missing always-recompute cells: never-load on Llama-3 at up to 16 and at up to 32 (the quiet drive). The runner
is T218's verbatim but the named lines; the launcher waits for P2 and runs one arm at each load; slide 17_2 pools them; the registration
precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import attainment as A  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t230_never_load.sh", "scripts/gated_t230_launch.sh", "docs/notes/t230_never_load_16_32_2026-11-06.md"
ARMS = ["results/prefetch_ceiling/lm_r8tn_s16b4.json", "results/prefetch_ceiling/lm_t5tn_s32b4.json"]
NAMED = ("PHASE=${1:?llama3}", 'case "$LOAD" in 16|32)', "LOG=logs/t230_never_load_", "for S in stoch_a_w16 stoch_a_w32; do", 'say "T230 slide 17_2',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t230-", "SCHED=stoch_a_w${LOAD}   # T230", 'LIST="${LMP}${P}n_s${LOAD}b4|4|${SCHED}|N"',
         ".venv/bin/python3 tools/attainment.py", 'echo "=== T230 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T230(unittest.TestCase):
    def test_the_runner_is_t218s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t218_l3_up16.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added), "every named line replaces one of T218's")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_slide_17_2_pools_the_new_cells(self):
        g = {x[0].split(", ")[1]: x[3] for x in A.CELLS["17_2"]}
        self.assertEqual(g["up to 16"]["n"], ["lm_r8tn_s16b4"]); self.assertEqual(g["up to 32"]["n"], ["lm_t5tn_s32b4"])
        self.assertEqual(g["up to 8"]["n"], ["lm_c0tn_s8b4", "lm_d0tn_s8b4"])

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T228; PREDLOG=logs/t228_launch.log", t); self.assertIn("RUNNER=scripts/t230_never_load.sh", t)
        self.assertIn("RLKV_T230_SESSIONS:-llama3 r8 forward 16|llama3 t5 forward 32", t); self.assertIn("logs/T230_HOLD", t); self.assertIn("=== T230 FINISHED", t)
        self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t230_launch.sh|logs/t230_launch.log|=== T230 FINISHED"', _read("tools/launcher_watchdog.sh"))
        self.assertIn("PRED=T230; PREDLOG=logs/t230_launch.log", _read("scripts/gated_t231_launch.sh"))     # L31 follows these two cells (11-06 22:10)
        n = _read(NOTE)
        for s in ("r8", "t5", "up to 16", "up to 32", "17_2", "one session", "Fails if"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
