"""T170 (10-17) -- the measured defer's smoke. The runner is T165's verbatim but the named lines (the defer's env and its banners in the
preflight, one cell); the reader says WORKS only when every banner, every answer, a deferral that ended and a stopped preload are
there and no error line is; the launcher waits for T173, merges the side branch at the quiet point (rolled back if the task's tests
fail on the merged tree) and gates before the one arm; the registration precedes the arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t170_smoke as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R165, L = "scripts/t170_defer_smoke.sh", "scripts/t165_ssd_seen.sh", "scripts/gated_t170_launch.sh"
NOTE = "docs/notes/t170_measured_defer_2026-10-17.md"
ARMS = ["results/prefetch_ceiling/lm_s0ld_s8b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t165s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t170_defer_smoke.sh")
        theirs = _body(_read(R165), "#   usage: scripts/t165_ssd_seen.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("LOG=logs/t170_defer_smoke_", 'mkdir "$LOCK"', "DEFER_ENV=", "DFB=$(env", "DF_BANNER=", "DF_INERT=", 'say "  T170: defer banner',
                 '[ "${DF_BANNER', '[ "${RB_BANNER', '[ "${DF_INERT', 'say "T170 the measured defer', 'say "  disk=1', "    nohup systemd-run",
                 'ENV_D=', 'LIST="${LMP}ld_s8b4', '  case "$KIND" in D)', "    *ld_*) say", ".venv/bin/python3 tools/t170_smoke.py", 'echo "=== T170 SMOKE COMPLETE')
        hit = sorted(next(i for i, n in enumerate(named) if l.startswith(n)) for l in added)
        self.assertEqual(hit, list(range(len(named))), added)
        self.assertIn('DEFER_ENV="RLKV_PREFETCH_READ_BATCH=2 RLKV_PREFETCH_STOP_AT_ADMISSION=1 RLKV_PREFETCH_DEFER=measured RLKV_FUSED_COPY_FIX=1"   # T170: the treatment', added)
        self.assertIn('LIST="${LMP}ld_s8b4|4|stoch_a|hiloc4800L|400|D"', added)
        body = "\n".join(ours)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "FUSED COPY FIX NOT ACTIVE", 'ENV_D="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PREFETCH_ENV $DEFER_ENV"'):
            self.assertIn(keep, body, keep)
        self.assertNotIn("RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165 RLKV_FUSED_COPY_FIX=1 RLKV", body.split("ENV_D=")[1].split("\n")[0])
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


GOOD = ("RLKV: SCHED RULE ACTIVE -- x\nRLKV: PREFETCH AT ARRIVAL ACTIVE -- x\nRLKV: PREFETCH READ BATCHES ACTIVE k=2 stop_at_admission=1 -- x\n"
        "RLKV: PREFETCH DEFER ACTIVE mode=measured -- x\nRLKV FUSED COPY FIX ACTIVE (x)\n"
        "RLKV-DEFER-STATS df_checked=50 df_deferred_reqs=2\nRLKV-PF-STATS pf_stopped=3\n"
        "RLKV-DEC req=rlkv000001 L=1 cut=0 class=cpu pf=1 defer_ms=812 defers=40 defer_end=ready admit_ms=5000\n"
        "RLKV-DEC req=rlkv000002 L=1 cut=0 class=recompute pf=1 defer_ms=300 defers=12 defer_end=bar admit_ms=5100\n"
        "RLKV-DEC req=rlkv000003 L=1 cut=0 class=cpu pf=1 defer_ms=0 defers=0 defer_end=none admit_ms=4000\n")
RES = [{"error": None, "ttft": 7.5} for _ in range(400)]
# 10-18 (the amendment before the re-run): what the first smoke's log carried -- one of ours, vLLM's own, and two of our reporter
# threads printing at once (the second's frames land after the next traceback header)
OURS_TB = ('Exception ignored in atexit callback: <function _start_reporter.<locals>.<lambda> at 0x7f>\nTraceback (most recent call last):\n'
           '  File "/home/alisher/RL_KV/lmcache_hook/rlkv_defer.py", line 317, in <lambda>\nValueError: I/O operation on closed file.\n')
VLLM_TB = ('(APIServer pid=1) ERROR 10-18 08:08:27 [async_llm.py:724] Traceback (most recent call last):\n'
           '(APIServer pid=1) ERROR 10-18 08:08:27 [async_llm.py:724] vllm.v1.engine.exceptions.EngineDeadError: EngineCore encountered an issue.\n')
INTERLEAVED = ('Exception in thread rlkv-prefetch-stats:\nTraceback (most recent call last):\n  File "/usr/lib/python3.12/threading.py", line 1073\n'
               'Exception in thread rlkv-defer-stats:\nTraceback (most recent call last):\n  File "/home/alisher/RL_KV/lmcache_hook/rlkv_prefetch.py", line 659\n'
               '  File "/home/alisher/RL_KV/lmcache_hook/rlkv_defer.py", line 315\n')


class TheReader(unittest.TestCase):
    def test_works_with_every_banner_answer_deferral_and_stop(self):
        works, bad, rep = T.check(GOOD, RES)
        self.assertTrue(works, bad)
        self.assertEqual((rep["deferred"], rep["ends"], rep["defer_ms_max"]), (2, {"ready": 1, "bar": 1, "none": 1}, 812))

    def test_each_failure_is_named(self):
        for text, res, needle in ((GOOD.replace("RLKV FUSED COPY FIX ACTIVE", "x"), RES, "banner missing"),
                                  (GOOD, RES[:399], "399 of 400"),
                                  (GOOD.replace("defers=40", "defers=0").replace("defers=12", "defers=0"), RES, "no request was deferred"),
                                  (GOOD.replace("defer_end=ready", "defer_end=none"), RES, "has no ending"),
                                  (GOOD.replace("pf_stopped=3", "pf_stopped=0"), RES, "pf_stopped=0"),
                                  (GOOD + "RLKV-DEFER failed: KeyError('x')\n", RES, "RLKV-DEFER failed"),
                                  (GOOD + OURS_TB, RES, "1 traceback(s) through our hook code")):
            works, bad, _ = T.check(text, res)
            self.assertFalse(works, needle); self.assertTrue(any(needle in b for b in bad), (needle, bad))

    def test_the_registration_is_dated(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-17, before any arm ran"))
        self.assertIn("AMENDED 2026-10-18, before the re-run (session s1", T.REGISTRATION)

    def test_vllms_own_tracebacks_are_reported_ours_fail_and_interleaved_printers_count_as_ours(self):
        self.assertEqual(T.tracebacks(VLLM_TB), (0, 1)); self.assertEqual(T.tracebacks(OURS_TB), (1, 0))
        self.assertEqual(T.tracebacks(INTERLEAVED), (2, 0))
        works, bad, rep = T.check(GOOD + VLLM_TB * 4, RES)
        self.assertTrue(works, bad); self.assertEqual((rep["tb_ours"], rep["tb_vllm"]), (0, 4))


class TheLauncher(unittest.TestCase):
    def test_after_t173_the_merge_then_its_tests_then_the_gate_then_one_arm(self):
        t = _read(L)
        i_wait = t.index('until grep -qE "=== T173 (FINISHED|NOT RUN)" logs/t173_launch.log')
        i_dirt, i_merge = t.index("main's tree is dirty"), t.index('git merge --no-ff -m "merge $BRANCH')
        i_tests, i_gate = t.index("tests.test_rlkv_defer"), t.index('tools/chain_gate.sh "$RUNNER"')
        self.assertLess(i_wait, i_dirt); self.assertLess(i_dirt, i_merge); self.assertLess(i_merge, i_tests); self.assertLess(i_tests, i_gate)
        self.assertIn("BRANCH=t170-defer", t); self.assertIn('git reset --hard "$BEFORE"', t); self.assertIn("git merge --abort", t)
        self.assertIn('for SESSION in "llama s0 0 forward"; do', t); self.assertIn('bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"', t)
        self.assertIn("for A in lm_s0ld_s8b4; do", t); self.assertIn("tools/t170_smoke.py lm_s0", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_the_re_run_after_t170_no_merge_session_s1(self):
        t = _read("scripts/gated_t170b_launch.sh")
        self.assertIn('until grep -qE "=== T170 (FINISHED|NOT RUN)" logs/t170_launch.log', t)
        self.assertLess(t.index("=== T170 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"'))
        self.assertNotIn("git merge", t); self.assertNotIn("lm_s0", t)
        self.assertIn('for SESSION in "llama s1 0 forward"; do', t); self.assertIn("for A in lm_s1ld_s8b4; do", t)
        self.assertIn("tools/t170_smoke.py lm_s1", t); self.assertIn("=== T170b FINISHED", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts/gated_t170b_launch.sh")]).returncode, 0)
        n = _read(NOTE)
        self.assertIn("## Amendment 2026-10-18, before the smoke's re-run (session s1; no arm of it had run)", n)
        self.assertEqual(RO.banked_before(NOTE, ["results/prefetch_ceiling/lm_s1ld_s8b4.json"]), [])

    def test_the_registration_precedes_the_arm(self):
        n = _read(NOTE)
        for s in ("lm_s0ld_s8b4", "No verdict", "400 requests", "min(30, 2.0 + 0.1 x tokens / 1024)", "Not admitting such a request is OUR extension"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
