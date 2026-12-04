#!/bin/bash
# T37c launcher (09-08 11:55; the user: "chain it off t56's marker"). T37c re-prices lane 4 with T37b's instrument at
# the coefficient T56 SELECTS -- so it cannot be written in advance, it has to read T56's verdict and act on it. Until
# now it was hand-started, which meant it depended on somebody noticing at 18:15.
#
# It REFUSES rather than guesses. T56's analysis prints one of three verdicts, and only one of them names a coefficient
# worth re-pricing:
#   PASS -- alpha X recovers ...      -> re-price at X; the rule changed and its bound must be re-measured
#   FAIL CONDITION MET -- no alpha... -> the rule is UNCHANGED, so re-pricing it would just repeat T37b. Do not run.
#   INCONCLUSIVE -- best alpha X ...  -> no coefficient earned the change. Do not run; report and let a human decide.
SUFFIX=${1:-c1}
cd "$(dirname "$0")/.." || exit 1
T56LOG=logs/t56_backlog_alpha_b1_chain.log
LOG=logs/t37c_launch_${SUFFIX}.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
V='vllm '
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is running; not launching"; exit 1; fi
[ -s "$T56LOG" ] || { say "ABORT: $T56LOG is missing; nothing to read a coefficient from"; exit 1; }

VERD=$(grep -oE "VERDICT: (PASS|FAIL CONDITION MET|INCONCLUSIVE)[^$]*" "$T56LOG" | tail -1)
say "T56 verdict: ${VERD:-<none found>}"
case "$VERD" in
  "VERDICT: PASS"*)
      ALPHA=$(grep -oE "VERDICT: PASS -- alpha [0-9.]+" "$T56LOG" | tail -1 | grep -oE "[0-9.]+$")
      ;;
  "VERDICT: FAIL CONDITION MET"*)
      say "NOT LAUNCHING: no alpha beat the shipped rule, so the rule is unchanged and re-pricing it would repeat T37b."
      say "The registered next step is T57/T61/T66, not this."
      echo "=== T37c NOT RUN: T56 found no better coefficient; the rule is unchanged ===" >> $LOG; exit 0 ;;
  *)
      say "NOT LAUNCHING: T56 was INCONCLUSIVE or printed no verdict; no coefficient earned a re-price. A human decides."
      echo "=== T37c NOT RUN: T56 inconclusive ===" >> $LOG; exit 0 ;;
esac
[ -n "$ALPHA" ] || { say "ABORT: T56 said PASS but no alpha could be parsed from its verdict line"; echo "ARM_FAILED t37c_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
say "T56 selected alpha $ALPHA; re-pricing lane 4 at that coefficient"
[ -z "$(git status --porcelain -- bounded_fs_tier.py rlkv_engine_ext.py tools/effect_gate.py)" ] || { say "ABORT: serving-path files are dirty"; echo "ARM_FAILED t37c_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
.venv/bin/python3 -m unittest tests.test_wait_gate tests.test_lane4_counterfactual >> $LOG 2>&1 || { say "ABORT: the tree's lane-4 tests are red; no engine started"; echo "ARM_FAILED t37c_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
say "launching t37b_counterfactual.sh llama $SUFFIX with RLKV_WAIT_BACKLOG_ALPHA=$ALPHA"
export T37C_ALPHA_ENV="RLKV_WAIT_BACKLOG_ALPHA=$ALPHA"
# NOT exec: this log must carry a terminal marker on EVERY path -- launched, refused, or failed -- so ONE waiter can
# follow T37c whatever it decides. With exec, a refusal and a completed run would end in two different files and the
# next task in the chain would have to watch both. (Found 09-08 by tests/test_chain_log_paths.py.)
bash scripts/t37b_counterfactual.sh llama "$SUFFIX"
RC=$?
say "t37b_counterfactual exited $RC (its own chain log has the arm detail)"
echo "=== T37c FINISHED (alpha $ALPHA; see logs/t37b_counterfactual_llama_chain.log) ===" >> $LOG
exit $RC
