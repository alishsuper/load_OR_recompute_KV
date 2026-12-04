"""T235 (11-07) -- E2 on Llama-3.1-8B: T231's runner but the named lines; six arms (n z p g d f) in sessions q7 / q8; the reader's bars
with (6) E2 best of all; the launcher after T232 with the futility check between the sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_both_decisions_llama31 as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t235_e2_llama31.sh", "scripts/gated_t235_launch.sh", "docs/notes/t235_e2_llama31_2026-11-07.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}v{k}_s16b4.json" for s in ("q7", "q8") for k in "nzpgdf"]
NAMED = ('case "$PHASE" in llama|qwen|llama3|llama31) ;; *) echo "phase must be llama, qwen, llama3 or llama31 (T235', "LOG=logs/t235_e2_llama31_", 'mkdir "$LOCK"', 'say "T235 ',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t235-", ".venv/bin/python3 tools/analyze_both_decisions_llama31.py", 'echo "=== T235 COMPLETE', "ENV_F=", '  case "$KIND" in', "    *f_s16b4) say", 'LIST="')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T235(unittest.TestCase):
    def test_the_runner_is_t231s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t231_llama31_at16.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - 2, "every named line replaces one of P2's, plus the new lines (ENV_F, the f check)")
        t = _read(R)
        self.assertEqual(t.count("_s16b4|4|stoch_a_w16|"), 6); self.assertNotIn("s32b4", t); self.assertIn('D) E="$ENV_D";;', t)
        self.assertIn("phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2;", t); self.assertIn("llama31) P=v; WL=hiloc4800T3L;;", t)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-07, before any arm ran"))
        self.assertEqual((T.LETTER, T.MODEL, T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.BAND), ("v", "Llama-3.1-8B", "s16b4", (), ("lm_q7", "lm_q8"), ("n", "z", "p", "g", "d", "f"), 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"}); self.assertEqual(T.futility("lm_zq"), "PENDING"); self.assertIsNone(T.pilot())

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T232; PREDLOG=logs/t232_launch.log", t); self.assertIn("RUNNER=scripts/t235_e2_llama31.sh", t)
        self.assertIn("RLKV_T235_SESSIONS:-llama31 q7 forward|llama31 q8 reverse", t); self.assertIn('FUT=$(.venv/bin/python3 tools/analyze_both_decisions_llama31.py --futility lm_q7', t)
        self.assertIn('[ "$FUT" = STOP ] && {', t); self.assertIn("=== T235 FINISHED", t); self.assertIn("logs/T235_HOLD", t)
        self.assertNotIn("--offc", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t235_launch.sh|logs/t235_launch.log|=== T235 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("q7 (forward)", "q8 (reverse)", "4 GB", "0.5 s", "futility", "re-opens", "Fails if", "abandons", "-1,319"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
