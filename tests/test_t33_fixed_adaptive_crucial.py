"""T33: fixed 256 MB constant vs the adaptive rule, on the Crucial, same session (user: "go, run t33", 2026-09-02).

Derived from t26_cost_learner_crucial.sh, the reviewed Crucial runner. These tests pin what a generated
copy got wrong twice on 09-02 (log/lock names, the effective guard) and what this pair must do differently
(the arms, the verify-by-effect, the registered bands).
"""
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))
from test_crucial_runners import effective  # noqa: E402

S = "t33_fixed_adaptive_crucial.sh"
B = (REPO / "scripts" / S).read_text()
T26 = (REPO / "scripts" / "t26_cost_learner_crucial.sh").read_text()


class ConfigIsTheReviewedCrucialConfig(unittest.TestCase):
    def test_engine_and_workload_lines_verbatim_from_t26(self):
        for k in ("SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184",
                  "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2", "hiloc4800L/requests.jsonl",
                  "REF_WAIT=12.5", "REL_LIMIT=1.4", 'elif [ "$M" -ge 1200 ]; then',
                  'MILESTONES="600 1200 1800 2400 3000 3600 4200"', 'RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json'):
            self.assertIn(k, T26, k); self.assertIn(k, B, k)

    def test_effective_guard_and_tier_are_the_crucials(self):
        self.assertEqual(effective(S, "ABS_LIMIT"), "20")
        self.assertEqual(effective(S, "TIER_DIR"), "/mnt/tier/ssd_tier")

    def test_tier_dir_is_exported_and_cool_down_resolves_its_own_floor(self):
        self.assertTrue(re.search(r"^export TIER_DIR=/mnt/tier/ssd_tier", B, re.M), "T39: a subprocess must see the tier")
        self.assertIn('tools/cool_down.sh auto 1200 "$LOG"', B)
        self.assertNotIn("cool_down.sh 45", B, "a hard-coded 45 C is the Kingston's floor")

    def test_preflight_runs_before_every_engine(self):
        self.assertIn(".venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say \"PREFLIGHT FAILED for $ARM\"; return 1; }", B)


class FreeSpaceCheckSeesTheSpaceTheRunWillHave(unittest.TestCase):
    """17:27 abort: 453G free with 402G of the previous arm's tier residue, which the engine clears anyway."""

    def test_residue_is_cleared_before_the_check_only_under_the_mount_and_only_with_no_engine(self):
        clear = B.index('find "${TIER_DIR:?}" -mindepth 1 -delete'); check = B.index('[ "${FREE:-0}" -ge 500 ]')
        self.assertLess(clear, check, "the clear must precede the free-space check")
        self.assertLess(B.index('case "$TIER_DIR" in /mnt/tier/*) ;; *)'), clear, "guard the path before rm -rf")
        self.assertLess(B.index('if ! pgrep -f "${V}serve"'), clear, "never clear under a running engine")

    def test_no_self_matching_literals_anywhere_in_the_runner(self):
        """17:28: the guard read `pgrep -f 'vllm serve'` and matched the LAUNCHING shell, whose argv carried
        the literal; the clear was skipped and the runner aborted a second time. The memory rule
        (pkill-self-kill-literals) is now a test: the engine and client names are only ever split."""
        for lit in ("vllm serve", "bench_client"):
            self.assertNotIn(lit, B, f"literal {lit!r} in the runner can match a launcher or a pkill")
        self.assertIn("=== [$POLICY] clearing SSD tier at $SSD_DIR (cold start) ===", (REPO / "run_baseline.sh").read_text(),
                      "the engine's own cold-start clear is what makes the residue dead data")


class ExactlyOneVariableDiffers(unittest.TestCase):
    def test_arms_and_envs(self):
        self.assertIn("KEEP=fixed_$SUFFIX; GATE=adaptive_$SUFFIX", B)
        self.assertIn('FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"', B)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"', B)
        self.assertIn('run_guarded "$KEEP" first none "$FIXED_ENV"', B)
        self.assertIn('run_guarded "$GATE" second "$KEEP" "$GATE_ENV"', B)

    def test_no_learner_knobs_survive_the_derivation(self):
        for k in ("RLKV_TTFT_BANDIT", "MARGIN=", "CAP=${", "COST-REWARD", "cost_obs", "cost_override"):
            self.assertNotIn(k, B, k)


class VerifyByEffect(unittest.TestCase):
    def test_fixed_arm_is_gated_but_not_adaptive(self):
        self.assertIn("grep -c 'CONGESTION-GATED FETCH ACTIVE' \"logs/serve_standard_lru_$KEEP.log\"", B)
        self.assertIn("AK=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' \"logs/serve_standard_lru_$KEEP.log\"", B)
        self.assertIn('[ "${AK:-0}" = 0 ] || GB=0', B)
        self.assertIn('[ "${FB:-0}" -gt 0 ] || GB=0', B)

    def test_adaptive_arm_needs_a_moving_cap_and_both_gates_must_have_fired(self):
        self.assertIn("grep -c 'ADAPTIVE FETCH GATE ACTIVE' \"logs/serve_standard_lru_$1.log\"", B)
        self.assertIn('[ "$MX" -le "$MN" ] && GD=0', B)
        self.assertIn('[ "${DK:-0}" -gt 0 ] || GD=0', B)
        self.assertIn('[ "${GB:-0}" -gt 0 ] && [ "${GD:-0}" -gt 0 ]', B)


class PreRegistration(unittest.TestCase):
    def test_prior_bands_and_falsifiers_are_in_the_runner_and_in_the_verdict(self):
        self.assertIn("PRE-REGISTERED 2026-09-02 17:40, before any arm ran", B)
        self.assertIn("V = -211 +/- ~141", B)
        for band in ("CONSTANT WINS", "ADAPTIVE WINS", "TIE", "VOID"):
            self.assertIn(band, B)
        self.assertIn("(v < -100 and t < -3)", B)
        self.assertIn("(v > 100 and t > 3)", B)
        self.assertIn("(abs(v) <= 100 or abs(t) < 2)", B)
        self.assertIn("ADAPTIVE-RULE VALUE (fixed 256 MB constant minus adaptive rule", B)


class MarkersLockLog(unittest.TestCase):
    def test_names_are_distinct_from_every_other_runner(self):
        self.assertIn("LOG=logs/t33_fixed_adaptive_crucial_chain.log", B)
        self.assertIn("LOCK=logs/.t33_fixed_adaptive_crucial${SFX}.lock", B)
        self.assertIn("=== T33 PAIR COMPLETE ($KEEP vs $GATE) ===", B)
        self.assertIn("=== T33 PAIR FAILED", B)
        self.assertIn("ARM_FAILED t33_fixed_adaptive", B)
        self.assertNotIn("t26_cost_learner_crucial_chain.log", B)
        log = re.search(r"^LOG=(\S+)", B, re.M).group(1); self.assertNotIn("$", log)


if __name__ == "__main__":
    unittest.main()
