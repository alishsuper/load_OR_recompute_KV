"""T214 (11-02) -- the tight CPU tier on Llama-3: where decision 1 + 2 can beat both fixed policies in one run. The runner is T212's
verbatim but the named lines (the model, the tier size, three cells, the names, the reading); the reader judges the preload's harm and
the gated choice beating both; the launcher waits for T210's marker and takes its sessions from an environment variable; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t214_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t214_tight_tier.sh", "scripts/gated_t214_launch.sh", "docs/notes/t214_tight_tier_2026-11-02.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s16b4.json" for s in ("b8", "c8") for k in "zpc"]
NAMED = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', "LOG=logs/t214_", 'mkdir "$LOCK"', "LM_CPU_GB=4;", "for S in stoch_a_w16; do   # T214",
         'say "T214 the tight', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t214-", 'LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z ${LMP}${P}p_s16b4|4|stoch_a_w16|P ${LMP}${P}c_s16b4',
         ".venv/bin/python3 tools/t214_analysis.py", 'echo "=== T214 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T214(unittest.TestCase):
    def test_the_runner_is_t212s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t212_cpu_room.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn("LM_CPU_GB=4; LM_REQS=1000;", t)                                                                    # the tight tier
        self.assertIn('C_ENV="$W_ENV RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30"', t)                      # T212's env, kept
        self.assertIn('LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z ${LMP}${P}p_s16b4|4|stoch_a_w16|P ${LMP}${P}c_s16b4|4|stoch_a_w16|C"', t)
        self.assertIn('if [ "$PHASE" = llama3 ]; then P=t; else P=l; fi', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_two_bars(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-02, before any arm ran"))
        self.assertEqual([(s, k) for s, _, k in T.LOADS], [("s16b4", ("z", "p", "c"))]); self.assertEqual((T.LETTER, T.BAND, T.TIER_GB), ("t", 300.0, 4))
        self.assertEqual(T.BANNERS["c"][-1], "PREFETCH CPU ROOM ACTIVE")
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {"s16b4": {"preload_hurts": "PENDING", "beats_both": "PENDING"}})
        v = T.T7.verdict([(-500, -400), (-600, -350)], lambda b: b[0] < -300 and b[1] < -300, lambda b: b[0] >= -300 or b[1] >= -300)
        self.assertEqual(v, "CONFIRMS")
        v = T.T7.verdict([(-500, -100), (-600, -350)], lambda b: b[0] < -300 and b[1] < -300, lambda b: b[0] >= -300 or b[1] >= -300)
        self.assertEqual(v, "INCONCLUSIVE")

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T210 (FINISHED|NOT RUN)" logs/t210_launch.log', t); self.assertIn("RUNNER=scripts/t214_tight_tier.sh", t)
        self.assertIn('RLKV_T214_SESSIONS:-llama3 b8 forward|llama3 c8 reverse', t); self.assertIn("logs/T214_HOLD", t); self.assertNotIn("git merge", t)
        self.assertIn('"PREFETCH CPU ROOM ACTIVE"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('"run (a) first', "b8 (forward", "c8 (reverse", "Expectation, stated before the run", "Fails if", "4 GB", "beat both"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
