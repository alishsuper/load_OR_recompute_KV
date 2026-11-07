"""T233 (11-05) -- P2: E at up to 16. The runner is H's (T222) verbatim but the named lines; the reader (no pilot, the futility rule, the
bars); the launcher runs i7 then j7 with the futility check between; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t233_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t233_e2_at16.sh", "scripts/gated_t233_launch.sh", "docs/notes/t233_e2_2026-11-07.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s16b4.json" for s in ("i7", "j7") for k in "nzpgdf"]
NAMED = ('case "$PHASE" in llama|qwen|llama3) ;; *) echo "phase must be llama, qwen or llama3 (T233', "LOG=logs/t233_e2_at16_", 'mkdir "$LOCK"', 'say "T233 ',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t233-", ".venv/bin/python3 tools/t233_analysis.py", 'echo "=== T233 COMPLETE', "ENV_F=", '  case "$KIND" in', "    *f_s16b4) say", 'LIST="')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: ")) + 1:]


class T233(unittest.TestCase):
    def test_the_runner_is_p2s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t228_e_at16.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - 2, "every named line replaces one of P2's, plus the new lines (ENV_F, the f check)")
        t = _read(R)
        self.assertEqual(t.count("_s16b4|4|stoch_a_w16|"), 6); self.assertNotIn("s32b4", t); self.assertIn('F) E="$ENV_F";;', t)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-07, before any arm ran"))
        self.assertEqual((T.STATE, T.PILOT, T.PREFIXES, T.KINDS, T.BAND), ("s16b4", (), ("lm_i7", "lm_j7"), ("n", "z", "p", "g", "d", "f"), 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(set(v.values()), {"PENDING"}); self.assertEqual(T.futility("lm_zq"), "PENDING"); self.assertIsNone(T.pilot())

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T235; PREDLOG=logs/t235_launch.log", t); self.assertIn("RUNNER=scripts/t233_e2_at16.sh", t)
        self.assertIn("RLKV_T233_SESSIONS:-llama3 i7 forward|llama3 j7 reverse", t); self.assertIn('FUT=$(.venv/bin/python3 tools/t233_analysis.py --futility lm_i7', t)
        self.assertIn('[ "$FUT" = STOP ] && {', t); self.assertIn("=== T233 FINISHED", t); self.assertIn("logs/T233_HOLD", t)
        self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t233_launch.sh|logs/t233_launch.log|=== T233 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("i7 (forward)", "j7 (reverse)", "4 GB", "0.5 s", "futility", "re-opens", "Fails if", "abandons"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
