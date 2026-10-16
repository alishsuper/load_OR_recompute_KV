"""T168 (10-16) -- T155b on the fixed copy. The runner is T155b's verbatim but the named lines (the names, the fix in every arm's env
and its banner checked by effect); the reader is T155b's with the fix required (it refuses T155b's own arms, and T155b's reading is
unchanged); the registration precedes every arm; the launcher waits for T165's SECOND marker (its re-run), not the first."""
import difflib
import io
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t155_analysis as T155  # noqa: E402
import t168_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R155, L = "scripts/t168_cotenant_fixed.sh", "scripts/t155_cotenant_phases.sh", "scripts/gated_t168_launch.sh"
NOTE = "docs/notes/t168_cotenant_fixed_copy_2026-10-16.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}q{k}_s8b4.json" for s in ("o5", "o6") for k in ("n", "a", "z")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t155bs_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t168_cotenant_fixed.sh")
        theirs = _body(_read(R155), "#   usage: scripts/t155_cotenant_phases.sh")
        d = list(difflib.ndiff(theirs, ours))
        added = [l[2:] for l in d if l.startswith("+ ")]
        removed = [l[2:] for l in d if l.startswith("- ")]
        self.assertEqual(len(removed), 8, removed)                                # each a line the additions name
        self.assertIn('FIX_ENV="RLKV_FUSED_COPY_FIX=1"                                  # T168: T163\'s copy, in EVERY arm', added)
        self.assertIn('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $PROBE_ENV $FIX_ENV"', added)
        self.assertEqual(sum("RLKV FUSED COPY FIX ACTIVE" in l for l in added), 3)     # milestone, finished arm, the report
        body = "\n".join(ours)
        for keep in ("COTENANT_PH=250; COTENANT_MAX_GB=1500; COTENANT_FOOT_GB=100", "pagecache_evictor.py", 'PROBE_ENV="RLKV_SCHED_PROBE_S=15"',
                     'LIST="${LMP}qn_s8b4|4|stoch_a|hiloc4800|1000|N ${LMP}qa_s8b4|4|stoch_a|hiloc4800|1000|A ${LMP}qz_s8b4|4|stoch_a|hiloc4800|1000|Z"'):
            self.assertIn(keep, body, keep)
        self.assertIn('echo "=== T168 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG', body)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_fix_is_required_only_when_asked(self):
        r = {"banked": True, "void": False, "effect_fail": False, "ct_on": 2, "ct_gb": 1500, "k": 8192, "rule": False, "fix": False}
        self.assertEqual(T155.problems("qn", r), [])
        self.assertEqual(T155.problems("qn", r, require_fix=True), ["the fused-copy fix's banner is not in the serve log"])
        self.assertEqual(T155.problems("qn", dict(r, fix=True), require_fix=True), [])
        self.assertIn("2026-10-16", T.REGISTRATION); self.assertIn("RLKV_FUSED_COPY_FIX=1", T.REGISTRATION)

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_o3qz_s8b4.log")), "T155b's logs not on this tree")
    def test_t155bs_reading_stands_and_its_arms_are_refused_here(self):
        out = io.StringIO()
        d = T155.session("lm_o3", out=lambda s: out.write(s + "\n"))
        self.assertEqual(round(d), -1297)                                               # T155b's note: o3 d = -1,297 ms
        self.assertIsNone(T155.session("lm_o3", out=lambda s: None, require_fix=True))


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_before_any_arm_and_the_launcher_after_t165s_rerun(self):
        n = _read(NOTE)
        for s in ("d < -300 ms in every valid session", "o5 (cells forward) and o6 (reverse)", "RLKV_FUSED_COPY_FIX=1", "SECOND marker",
                  "about 12 TB", "-1,297", "-1,366"):
            self.assertIn(s, n, s)
        t = _read(L)
        self.assertIn("""until [ "$(grep -cE '^=== T165 (FINISHED|NOT RUN)' logs/t165_launch.log 2>/dev/null)" -ge 2 ]; do sleep 60; done""", t)
        self.assertLess(t.index("-ge 2 ]; do sleep 60; done"), t.index("chain_gate.sh"))
        self.assertIn('for SESSION in "o5 forward" "o6 reverse"; do', t)
        self.assertIn('bash "$RUNNER" qwen "$SFX" "$ORDER"', t)
        self.assertIn('echo "=== T168 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
