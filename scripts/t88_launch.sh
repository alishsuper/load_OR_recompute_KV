#!/bin/bash
# T88 LAUNCHER — the THIRD replicate of the Llama anchor, held until Sunday 09:00 (2026-09-11).
#
# WHY. T76 (09-11 05:38) and T81 (09-11 21:40) disagree on cpu-only -> both: +20 +/- 63 against -291 +/- 61,
# non-overlapping, same configuration, same 2 x 200 GB budget, similar hit volume (2.40M vs 2.43M hit tokens).
# One of them is session noise and the report cannot say which with two points. This runs scripts/t81_stock_anchor.sh
# VERBATIM under suffix n2 -- three arms (native vLLM / LMCache cpu-only / LMCache disk + both), so the +641 ms
# stock result gets a replicate too, at no extra cost, and nothing about the measured configuration can drift.
#
# WHY IT HOLDS UNTIL SUNDAY. The chain ends Saturday ~12:30 and Saturday afternoon is kept as re-run slack for
# anything that aborted (user, 09-11). This launcher is armed on T87's marker, then waits for the target time,
# then for five quiet minutes with no engine, then gates and starts.
#
# WHY IT DOES NOT exec. It keeps its own log (logs/t88_launch.log) because the runner truncates its chain log at
# start, and tests/test_chain_log_paths.py requires that a launcher with its own log write a terminal marker on
# EVERY path rather than exec away -- otherwise a reader of that log can never tell a hold from a death.
SUFFIX=n2
LOG=logs/t88_launch.log
say() { echo "$(date '+%m-%d %H:%M:%S') [t88] $*" >> "$LOG"; }
cd /home/alisher/RL_KV || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TARGET=$(date -d "2026-09-13 09:00" +%s 2>/dev/null) || {
  say "ABORT: cannot resolve the target time"
  echo "=== T88 NOT RUN: the target time could not be resolved ===" >> "$LOG"; exit 1; }
say "armed; holding until $(date -d @"$TARGET" '+%a %m-%d %H:%M') before the third replicate (suffix $SUFFIX)"
while [ "$(date +%s)" -lt "$TARGET" ]; do sleep 300; done
say "target time reached; waiting for five quiet minutes (no engine)"
Q=0; TRIES=0
while [ $Q -lt 30 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  TRIES=$((TRIES+1))
  if [ "$TRIES" -gt 2160 ]; then
    say "ABORT: six hours past the target and the box never went quiet"
    echo "=== T88 NOT RUN: the box never went quiet ===" >> "$LOG"; exit 1
  fi
  sleep 10
done
if ! tools/chain_gate.sh scripts/t81_stock_anchor.sh "$SUFFIX" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: not starting the third replicate"
  echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t88 third replicate" > logs/ARM_ALERT
  echo "=== T88 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; starting scripts/t81_stock_anchor.sh $SUFFIX (arms lm_${SUFFIX}_stock / _cpuonly / _both)"
bash scripts/t81_stock_anchor.sh n2; RC=$?
say "runner exit $RC; the set's own verdict is in logs/t81_stock_anchor_${SUFFIX}_chain.log"
echo "=== T88 FINISHED: the third replicate ran; its verdict is in the runner's chain log ===" >> "$LOG"
exit $RC
