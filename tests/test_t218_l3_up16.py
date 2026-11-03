"""T218 (11-03) -- slide 17's missing comparators at up to 16 on Llama-3: never-load, the rule alone, the offline-estimate rule. The runner is
T215's verbatim but the named lines (the load 16, three arms, the names, the reading); the reader fills cells with no bar; the launcher
waits for the SECOND T216 FINISHED marker; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t218_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t218_l3_up16.sh", "scripts/gated_t218_launch.sh", "docs/notes/t218_l3_up16_2026-11-03.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s16b4.json" for s in ("p8", "q8") for k in "nze"]
NAMED = ("PHASE=${1:?llama3}", 'case "$PHASE" in llama3)', 'case "$LOAD" in 16)', "LOG=logs/t218_", 'mkdir "$LOCK"', "  llama3-16)", "for S in stoch_a_w16; do",
         'say "T218 slide 17', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t218-", "SCHED=stoch_a_w16   # T218",
         'LIST="${LMP}${P}n_s${LOAD}b4|4|${SCHED}|N ${LMP}${P}z_s${LOAD}b4|4|${SCHED}|Z ${LMP}${P}e_s${LOAD}b4|4|${SCHED}|E"', ".venv/bin/python3 tools/t218_analysis.py", 'echo "=== T218 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T218(unittest.TestCase):
    def test_the_runner_is_t215s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t215_offline_estimate.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('  llama3-16) OFF_C="RLKV_SCHED_OFFLINE_P_US=241 RLKV_SCHED_OFFLINE_RS_MBPS=3577";;', t)
        self.assertIn('    N) run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV $FIX_ENV";;', t); self.assertIn('    E) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $OFF_ENV"', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-03, before any arm ran"))
        self.assertEqual((T.LETTER, T.STATE, T.PREFIXES, T.KINDS), ("t", "s16b4", ("lm_p8", "lm_q8"), ("n", "z", "e"))); self.assertEqual(T.SLIDE_RULE_16, 11.49)
        out = []
        self.assertIsNone(T.report(("lm_zq", "lm_zr"), out=out.append))
        self.assertEqual(sum("PENDING --" in l for l in out), 2)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until [ "$(grep -cE "=== T216 (FINISHED|NOT RUN)" logs/t216_launch.log 2>/dev/null)" -ge 2 ]', t); self.assertIn("RUNNER=scripts/t218_l3_up16.sh", t)
        self.assertIn("RLKV_T218_SESSIONS:-llama3 p8 forward 16|llama3 q8 reverse 16", t); self.assertIn("logs/T218_HOLD", t); self.assertNotIn("git merge", t)
        self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER" "$LOAD"; RC=$?', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("p8 (forward)", "q8 (reverse)", "SECOND T216 FINISHED", "241 us/token", "3,577 MB/s", "No bar", "after the night runs"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
