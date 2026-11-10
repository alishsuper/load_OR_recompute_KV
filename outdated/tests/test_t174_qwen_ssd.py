"""T174 (10-18) -- Qwen2.5's SSD load at one request in flight and at a batch of 8. The runner is T173's verbatim but the named lines
(Qwen2.5 only, the three cells); the reader's cells; the registration precedes every arm; the launcher waits for T170b."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t174_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R173, L = "scripts/t174_qwen_ssd.sh", "scripts/t173_ssd_rest.sh", "scripts/gated_t174_launch.sh"
NOTE = "docs/notes/t174_qwen_ssd_rest_2026-10-18.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}q_{c}.json" for s in ("x9", "y9") for c in ("s0b4", "s1b4", "s32b8")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t173s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t174_qwen_ssd.sh")
        theirs = _body(_read(R173), "#   usage: scripts/t173_ssd_rest.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?qwen}", 'case "$PHASE" in qwen)', "LOG=logs/t174_ssd_", "for S in light_p15 light_p8 stoch_a_w32; do",
                 "for W in hiloc4800; do", 'say "T174 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t174-",
                 'LIST="${LMP}q_s0b4', ".venv/bin/python3 tools/t174_analysis.py", 'echo "=== T174 COMPLETE')
        self.assertEqual(sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added), list(range(len(named))), added)
        self.assertIn('LIST="${LMP}q_s0b4|4|light_p15|hiloc4800|400 ${LMP}q_s1b4|4|light_p8|hiloc4800|400 '
                      '${LMP}q_s32b8|8|stoch_a_w32|hiloc4800|1000"; ME="$MEASURE_ENV_Q"   # T174: the cells', added)
        body = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "FUSED COPY FIX NOT ACTIVE", "RLKV_SCHED_COIN=0.5", "phase_$PHASE"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)

    def test_a_llama_phase_is_refused_before_anything_runs(self):
        r = subprocess.run(["bash", os.path.join(REPO, R), "llama", "zz", "1"], capture_output=True, text=True, cwd=REPO)
        self.assertEqual(r.returncode, 2); self.assertIn("phase must be qwen", r.stdout)


class TheReader(unittest.TestCase):
    def test_the_cells_and_the_floor(self):
        self.assertEqual([c[0] for c in T.CELLS], ["s0b4", "s1b4", "s32b8"])
        self.assertEqual(T.FLOOR, 9.4)
        self.assertIn("2026-10-18, before any arm ran", T.REGISTRATION)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_before_any_arm_and_the_launcher_after_t170b(self):
        n = _read(NOTE)
        for s in ("70 and 76 in the first 400", "x9 (seed 641", "y9 (seed 642", "RLKV_FUSED_COPY_FIX=1", "not measured"):
            self.assertIn(s, n, s)
        t = _read(L)
        self.assertIn('until grep -qE "=== T170b (FINISHED|NOT RUN)" logs/t170b_launch.log', t)
        self.assertLess(t.index("=== T170b (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "qwen x9 641 forward" "qwen y9 642 reverse"; do', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t174_analysis.py lm_x9 lm_y9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
