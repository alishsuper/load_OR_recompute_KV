"""T150 (2026-10-09): prefetch during the wait, the pilot -- its runner, its launcher and its reader.

Pinned, and why:
  * the runner's machinery is T92's VERBATIM except the task's name: the evictor (every load from the device), the effect gate in
    the run and at the end, the metrics snapshot (the wait per request) -- the pilot rides a machine that banked T92's arms;
  * three arm kinds per load, control beside treatment: never-load (LMCache's own threshold at the context), the rule (T118's
    arm) and the rule + prefetch, with the CPU tier at 24 GB per rank in ALL three; six cells, reversed on alternate sessions;
  * the preflight asks for the prefetch banner under the rule, for NO prefetch line under the rule alone, for the INERT banner
    without the rule, and reads the never-load threshold back from LMCache;
  * the launcher waits on T149's FINISHED marker, merges t150 there, refuses a merged hook without the prefetch, runs the task's
    tests on the merged tree before the gate, and runs p1 forward then p2 reverse;
  * the reader's verdict is the registration's: rule + prefetch faster than never-load by more than 300 ms at the busy load in
    every valid session (two at least); the overloaded load and the rule alone are reported; pf=1 lines are read per request.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t150_analysis as A  # noqa: E402

R, L, R92 = "scripts/t150_prefetch_pilot.sh", "scripts/gated_t150_launch.sh", "scripts/t92_externality_blocks.sh"
NOTE = "docs/notes/t150_prefetch_pilot_2026-10-09.md"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t92s_verbatim_except_the_task_name(self):
        self.assertEqual(mach(read(R)).replace("rlkv-t150-", "rlkv-t92-"), mach(read(R92)))
        self.assertIn("tools/pagecache_evictor.py", mach(read(R))); self.assertIn("logs/metrics_${ARM}.prom", mach(read(R)))

    def test_three_arm_kinds_two_loads_one_tier_for_all(self):
        t = read(R)
        self.assertIn("LM_CPU_GB=24; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve", t)
        self.assertIn("K_TOKENS=8192 ", t); self.assertIn('MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', t)
        self.assertIn('PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"', t)
        self.assertIn('ENV_N="$TIMERS_ENV $MINRET_ENV"; ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV"; ENV_P="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PREFETCH_ENV"', t)
        self.assertIn('LIST="${LMP}ln_s8b4|4|stoch_a|hiloc4800L|1000|N ${LMP}lz_s8b4|4|stoch_a|hiloc4800L|1000|Z ${LMP}lp_s8b4|4|stoch_a|hiloc4800L|1000|P '
                      '${LMP}ln_s32b4|4|stoch_a_w32|hiloc4800L|1000|N ${LMP}lz_s32b4|4|stoch_a_w32|hiloc4800L|1000|Z ${LMP}lp_s32b4|4|stoch_a_w32|hiloc4800L|1000|P"', t)
        self.assertIn('case "$PHASE" in llama) ;; *)', t)
        self.assertEqual(t.count("LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB"), 2, "the engine line and the preflight read the one tier size")

    def test_the_preflight_asks_for_the_prefetch_banners_both_ways(self):
        t = read(R)
        self.assertIn('PF_BANNER=$(echo "$BANNERS" | grep -c "PREFETCH AT ARRIVAL ACTIVE")', t)
        self.assertIn('NOPF=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL")', t)
        self.assertIn('INERT=$(env $PREFETCH_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL INERT")', t)
        for line in ('[ "${PF_BANNER:-0}" -ge 1 ] || PRE_OK=0', '[ "${NOPF:-0}" = 0 ] || PRE_OK=0', '[ "${INERT:-0}" -ge 1 ] || PRE_OK=0', '[ "$KSEEN" = "$K_TOKENS" ] || PRE_OK=0'):
            self.assertIn(line, t)

    def test_the_per_arm_checks_name_the_counters_and_the_analysis_runs(self):
        t = read(R)
        for s in ("*lp_*)", "*lz_*)", "*ln_*)", "pf_sent=$(wstat pf_sent", "pf_promoted_keys=$(wstat pf_promoted_keys", "pf_admit_cpu_only=$(wstat pf_admit_cpu_only",
                  "(sent, promoted and cpu_only MUST be > 0)", "prefetch lines=$(grep -c 'PREFETCH AT ARRIVAL' \"$SL\" 2>/dev/null) (MUST be 0)",
                  'tools/t150_analysis.py "$LMP"', 'echo "=== T150 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG'):
            self.assertIn(s, t)

    def test_reverse_order_and_the_scripts_parse(self):
        t = read(R)
        self.assertIn("[ \"$ORDER\" = reverse ] && LIST=$(echo $LIST | tr ' ' '\\n' | tac | tr '\\n' ' ')", t)
        for rel in (R, L):
            r = subprocess.run(["bash", "-n", os.path.join(REPO, rel)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)


class TheLauncher(unittest.TestCase):
    def test_the_session_names_are_unused_by_any_banked_arm(self):
        """The collision check, applied to the tree: no arm banked by another task carries the pilot's session names."""
        import glob
        if os.path.exists(os.path.join(REPO, "logs", "T150_RESUME")):
            self.skipTest("a resume is meant")
        for sfx in ("h1", "h2"):
            for k in ("n", "z", "p"):
                for ld in ("s8b4", "s32b4"):
                    arm = f"lm_{sfx}l{k}_{ld}"
                    stale = [f for f in glob.glob(os.path.join(REPO, "results", "prefetch_ceiling", arm + ".json"))
                             if os.path.getmtime(f) < 1791670000]            # banked before 10-11 06:30: another task's arm
                    self.assertEqual(stale, [], arm)

    def test_it_waits_on_t149_merges_t150_and_runs_two_sessions(self):
        t = read(L)
        self.assertIn('until grep -q "=== T149 FINISHED" logs/t149_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t150\n", t); self.assertIn("RUNNER=scripts/t150_prefetch_pilot.sh", t)
        self.assertIn('for SESSION in "h1 forward" "h2 reverse"; do', t)
        self.assertNotIn('"p1 forward"', t, "p1/p2 collided with T97's arms of 10-04 (10-11 07:12: the rule cell was skipped as already banked)")
        self.assertIn('for SFX in h1 h2; do for K in n z p; do for LD in s8b4 s32b4; do A="lm_${SFX}l${K}_${LD}"', t)
        self.assertIn("already banked under this name -- a session-name collision", t)
        self.assertIn('bash "$RUNNER" llama "$SFX" "$ORDER"; RC=$?', t)
        self.assertIn('grep -q "PREFETCH AT ARRIVAL ACTIVE" lmcache_hook/rlkv_prefetch.py || stop', t)
        self.assertIn('grep -q "rlkv_prefetch" lmcache_hook/sitecustomize.py || stop', t)
        self.assertIn("tests.test_rlkv_prefetch tests.test_t150_prefetch_pilot tests.test_sched_rule", t)
        self.assertIn("tools/t150_analysis.py lm_h1 lm_h2", t); self.assertIn("=== T150 FINISHED", t)
        self.assertLess(t.index("# THE MERGE"), t.index("tools/chain_gate.sh"))
        self.assertEqual(t.count("logs/T150_HOLD"), 4); self.assertNotIn("T149_HOLD", t)


def _rows(mean_ms):
    out = {}
    for fam in A.FAMILY:
        for load in A.LOADS:
            m = mean_ms[fam][load] / 1e3
            out[f"{fam}_{load}"] = {"arm": f"lm_p1{fam}_{load}", "banked": True, "summary": {"ttft_mean": m, "ttft_p50": m, "ttft_p95": m * 2, "n_ok": 1000},
                                    "feed": {f"rlkv{i:06d}": m + (i % 7) * 1e-3 for i in range(100)}}
    return out


class TheReader(unittest.TestCase):
    def test_the_verdict_is_the_registrations(self):
        self.assertTrue(A.verdict([{"s8b4": -800.0}, {"s8b4": -400.0}]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict([{"s8b4": -100.0}, {"s8b4": 50.0}]).startswith("REFUTES"))
        self.assertEqual(A.verdict([{"s8b4": -800.0}, {"s8b4": -100.0}]), "INCONCLUSIVE")
        self.assertTrue(A.verdict([{"s8b4": -800.0}]).startswith("PENDING"))
        self.assertTrue(A.verdict([{"s32b4": -800.0}, {"s32b4": -900.0}]).startswith("PENDING"), "the busy load decides")
        self.assertEqual((A.BUSY, A.BAND_MS, A.MIN_SESSIONS, A.NEVER_K, A.P_BAND), ("s8b4", 300.0, 2, 8192, (100, 1000)))

    def test_the_differences_are_prefetch_minus_never_load_and_the_rest_reported(self):
        rows = _rows({"ln": {"s8b4": 7000, "s32b4": 40000}, "lz": {"s8b4": 7100, "s32b4": 39000}, "lp": {"s8b4": 6200, "s32b4": 30000}})
        d = A.diffs(rows, "lp", "ln"); self.assertAlmostEqual(d["s8b4"][0], -800.0); self.assertAlmostEqual(d["s32b4"][0], -10000.0)
        self.assertAlmostEqual(A.diffs(rows, "lz", "ln")["s8b4"][0], 100.0); self.assertAlmostEqual(A.diffs(rows, "lp", "lz")["s8b4"][0], -900.0)
        pr = A.paired(rows, "s8b4", "lp", "ln"); self.assertIsNotNone(pr); self.assertAlmostEqual(pr[0], -800.0, places=3); self.assertEqual(pr[3], 100)

    def test_prefetched_decisions_and_counters_are_read_from_the_log(self):
        text = ("(EngineCore pid=7) RLKV-DEC req=rlkv000001 L=8000 gpu=0 hits=6656 hC=26 hS=0 p_us=300 rC_mbps=0 rS_mbps=900 waitS_ms=0 cut=6656 class=cpu tie=0 t_load_ms=40 t_rec_ms=1996 rtt_us=3000 rule_us=800 pf=1\n"
                "RLKV-DEC req=rlkv000002 L=8000 gpu=0 hits=6656 hC=0 hS=26 p_us=300 rC_mbps=0 rS_mbps=900 waitS_ms=0 cut=0 class=recompute tie=0 t_load_ms=4000 t_rec_ms=1996 rtt_us=3000 rule_us=800\n"
                "RLKV-PF-STATS pf_sent=120 pf_promoted_keys=300 pf_admit_cpu_only=40 pf_errors=0\n(Worker) RLKV-PF-STATS pf_sent=0 pf_promoted_keys=310\n")
        self.assertEqual(A.prefetched_decisions(text), {"rlkv000001": "cpu"})
        c = A.pf_counters(text); self.assertEqual((c["pf_sent"], c["pf_promoted_keys"], c["pf_admit_cpu_only"]), (120, 310, 40))

    def test_the_registration_is_printed_and_names_the_note(self):
        self.assertIn("2026-10-09", A.REGISTRATION); self.assertIn(NOTE, A.REGISTRATION)
        self.assertIn("CONFIRMS", A.REGISTRATION); self.assertIn("REFUTES", A.REGISTRATION)
        self.assertTrue(os.path.exists(os.path.join(REPO, NOTE)))
        note = read(NOTE)
        for s in ("scripts/t150_prefetch_pilot.sh", "tools/t150_analysis.py", "tests/test_rlkv_prefetch.py", "tests/test_t150_prefetch_pilot.py",
                  "scripts/gated_t150_launch.sh", "**Passes if.**", "**Fails if.**", "24 GB per rank", "=== T149 FINISHED"):
            self.assertIn(s, note)


if __name__ == "__main__":
    unittest.main()
