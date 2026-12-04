"""T173 (10-17) -- slide 4's last cells on the fixed copy. The runner is T166's verbatim but the named lines (the phase as an argument,
the cells per phase); the reader compares each cell with the same cell on LMCache's copy and refuses an arm without the fix; the
registration precedes every arm; the launcher waits for T169 and runs Llama-2 before Qwen2.5."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t173_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R166, L = "scripts/t173_ssd_rest.sh", "scripts/t166_ssd_fixed.sh", "scripts/gated_t173_launch.sh"
NOTE = "docs/notes/t173_slide4_rest_fixed_copy_2026-10-17.md"
ARMS = ([f"results/prefetch_ceiling/lm_{s}l_{c}.json" for s in ("x8", "y8") for c in ("s0b4", "s1b4")]
        + [f"results/prefetch_ceiling/lm_{s}q_{c}.json" for s in ("x8", "y8") for c in ("s8b4", "s32b4")])


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t166s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t173_ssd_rest.sh")
        theirs = _body(_read(R166), "#   usage: scripts/t166_ssd_fixed.sh")
        d = list(difflib.ndiff(theirs, ours))
        added = [l[2:] for l in d if l.startswith("+ ")]
        self.assertIn('if [ "$PHASE" = llama ]; then LIST="${LMP}l_s0b4|4|light_p15|hiloc4800L|400 ${LMP}l_s1b4|4|light_p8|hiloc4800L|400"; '
                      'ME="$MEASURE_ENV_L"', added)
        self.assertIn('else LIST="${LMP}q_s8b4|4|stoch_a|hiloc4800|1000 ${LMP}q_s32b4|4|stoch_a_w32|hiloc4800|1000"; ME="$MEASURE_ENV_Q"; '
                      'fi   # T173: the cells', added)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $ME $RULE_ENV $COIN_ENV $FIX_ENV"', added)
        named = ("PHASE=${1:?llama|qwen}", 'case "$PHASE" in llama|qwen)', "LOG=logs/t173_ssd_", "for S in light_p15 light_p8 ",
                 "for W in hiloc4800L hiloc4800; do", 'say "T173 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t173-",
                 'if [ "$PHASE" = llama ]', "else LIST=", "ENV_ARMS=", ".venv/bin/python3 tools/t173_analysis.py", 'echo "=== T173 COMPLETE')
        self.assertEqual(sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added), list(range(len(named))), added)
        body = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "RLKV_SCHED_COIN=0.5", "FUSED COPY FIX NOT ACTIVE", "phase_$PHASE"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)

    def test_a_wrong_phase_is_refused_before_anything_runs(self):
        r = subprocess.run(["bash", os.path.join(REPO, R), "mistral", "zz", "1"], capture_output=True, text=True, cwd=REPO)
        self.assertEqual(r.returncode, 2)
        self.assertIn("phase must be llama or qwen", r.stdout)


class TheReader(unittest.TestCase):
    def test_the_cells_and_the_arms_they_are_compared_with(self):
        self.assertEqual([(c[0], c[1]) for c in T.CELLS], [("l", "s0b4"), ("l", "s1b4"), ("q", "s8b4"), ("q", "s32b4")])
        self.assertEqual(T.CELLS[0][3], ["lm_n1l_s0b4", "lm_n2l_s0b4"])      # T145, idle
        self.assertEqual(T.CELLS[1][3], ["lm_m1l_s1b4", "lm_m2l_s1b4"])      # T144, light, long hits
        self.assertEqual(T.CELLS[2][3], ["lm_k1ql_s8b4", "lm_k2ql_s8b4"])    # T143, long hits at B = 4
        self.assertEqual(len(T.CELLS[3][4]), 8)                              # the card's pool: two lengths x B = 4, 8 x two sessions

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_n1l_s0b4.log")), "banked logs not on this tree")
    def test_the_before_cells_are_slide_4s_and_an_unfixed_arm_is_refused(self):
        self.assertEqual(round(T.pooled(T.CELLS[0][3])[0]), 220)              # slide 4: idle 220, light 322 (five-terms note)
        self.assertEqual(round(T.pooled(T.CELLS[1][3])[0]), 322)
        self.assertEqual(round(T.pooled(T.CELLS[2][4])[0]), 18)               # the card: 18
        arm, v, share, bad = T.arm_cell("lm_n1", "l", "s0b4")
        self.assertIn("the fused-copy fix's banner is not in the serve log", bad)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_before_any_arm_and_the_launcher_after_t169(self):
        n = _read(NOTE)
        for s in ("mean / P90 / max", "x8 (seed 631", "y8 (seed 632", "220 / 396", "322 / 494", "17.4 / 20.3", "17.6 / 20.5",
                  "RLKV_FUSED_COPY_FIX=1", "Corrected before the first commit"):
            self.assertIn(s, n, s)
        t = _read(L)
        self.assertIn('until grep -qE "=== T169 (FINISHED|NOT RUN)" logs/t169_launch.log', t)
        self.assertLess(t.index("=== T169 (FINISHED|NOT RUN)"), t.index("chain_gate.sh"))
        self.assertIn('"llama x8 631 forward" "llama y8 632 reverse" "qwen x8 631 forward" "qwen y8 632 reverse"', t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$SEED" "$ORDER"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
