"""T181 (10-19) -- the measured defer's pilot. The runner is the smoke's verbatim but the named lines (five arm kinds and their env, the
timeout mode's banner in the preflight, the per-arm checks, the names, the reading); the reader's per-kind checks accept the
smoke's banked measured-defer arm and refuse a wrong kind; the verdict words; the launcher waits for T180 and gates before two
sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_measured_defer_pilot as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R170, L = "scripts/t181_defer_pilot.sh", "scripts/t170_defer_smoke.sh", "scripts/gated_t181_launch.sh"
NOTE = "docs/notes/t181_defer_pilot_2026-10-19.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("p9", "q9") for k in "npbtd"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_the_smokes_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t181_defer_pilot.sh")
        theirs = _body(_read(R170), "#   usage: scripts/t170_defer_smoke.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("LOG=logs/t181_defer_pilot_", 'mkdir "$LOCK"', 'DEFER_ENV="RLKV_PREFETCH_READ_BATCH=2', "BATCH_ENV=", "STOP_ENV=", "TIMEOUT_ENV=", "TO_BANNER=$(env",
                 'say "  T181: timeout-mode banner', '[ "${TO_BANNER:-0}" = 1 ]', 'say "T181 the measured defer, the pilot', 'ENV_N="$TIMERS_ENV $MINRET_ENV',
                 'ENV_B="$TIMERS_ENV', 'LIST="${LMP}ln_s8b4|4|stoch_a|hiloc4800L|1000|N', '  case "$KIND" in N)',
                 "    *ln_*) say", "    *lp_*|*lb_*) say", "    *lt_*|*ld_*) say", ".venv/bin/python3 tools/analyze_measured_defer_pilot.py", 'echo "=== T181 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, added); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        body = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "FUSED COPY FIX NOT ACTIVE", 'DEFER_ENV="RLKV_PREFETCH_READ_BATCH=2 RLKV_PREFETCH_STOP_AT_ADMISSION=1 RLKV_PREFETCH_DEFER=measured'):
            self.assertIn(keep, body, keep)
        self.assertNotIn("RLKV_SCHED_COIN", body.split("ENV_N=")[1])          # the rule decides in every pilot arm
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_kinds_the_bars_and_the_verdict_words(self):
        self.assertEqual([k for k, _ in T.KINDS], ["n", "p", "b", "t", "d"]); self.assertEqual(T.BAND, 300.0)
        self.assertEqual(T.verdict([-400, -350]), "CONFIRMS"); self.assertEqual(T.verdict([-100, 50]), "REFUTES")
        self.assertEqual(T.verdict([-400, -100]), "INCONCLUSIVE"); self.assertEqual(T.verdict([-400, None]), "PENDING")
        self.assertTrue(T.REGISTRATION.startswith("2026-10-19, before any arm ran"))
        n, mean, mx, ends = T.deferrals("RLKV-DEC x pf=1 defer_ms=812 defers=3 defer_end=ready admit_ms=1\nRLKV-DEC x pf=1 defer_ms=0 defers=0 defer_end=none admit_ms=2\n")
        self.assertEqual((n, mean, mx, ends), (1, 812.0, 812, {"ready": 1, "none": 1}))

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_s1ld_s8b4.log")), "the smoke's logs not on this tree")
    def test_the_smokes_measured_defer_arm_passes_every_kind_d_check_but_the_pilots_answer_count(self):
        a = T.arm("lm_s1", "d")
        self.assertEqual(a["bad"], ["400 answers (need 900)"])             # the smoke ran 400; every banner check passes
        self.assertEqual(T.deferrals(a["text"])[:3], (32, 2675.78125, 11554))   # the smoke's note: 32 deferred, mean 2,676, longest 11,554
        self.assertAlmostEqual(T.resident_share(a["text"]), 0.189, places=3)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_after_t180_the_gate_then_two_sessions_of_five_arms(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T179 (FINISHED|NOT RUN)" logs/t179_launch.log', t)   # 10-20 reorder
        self.assertLess(t.index("=== T179 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertIn('for SESSION in "llama p9 0 forward" "llama q9 0 reverse"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/analyze_measured_defer_pilot.py lm_p9 lm_q9", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("TTFT(d) - TTFT(never-load) < -300 ms in both sessions", "TTFT(d) - TTFT(the timeout) < -300 ms in both sessions",
                  "min(30, 2.0 + 0.1 x hit tokens / 1024)", "p9 (cells forward) and q9 (reverse)", "about 22 TB"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
