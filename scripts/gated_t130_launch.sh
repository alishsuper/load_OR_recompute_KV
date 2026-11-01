#!/bin/bash
# T130 LAUNCHER (2026-09-27 17:30) -- T114's THIRD session: the GPU-load sweep (2x2 schedule x B per model, CPU tier only, timers on),
# T114's runner verbatim with suffixes g3l / g3q, chained behind T128's FINISHED marker (T128 = session 2, running when this was built).
#
# Everything from the quiet wait on is T126's launcher verbatim except the names, the runner and the session list (the test diffs
# it): a hold (logs/T130_HOLD) is honoured before the gate and before every session, ARM_ALERT stops it the same way, the chain
# gate runs ONCE (full suite + host/DRAM/GPU/drive gates). Built in the scratchpad while T128 ran and applied at a cool-down; waits
# on T128's marker (never on the box being quiet alone -- the 09-25 lesson). No tier writes: T114's cells run disk=0.
#
# NOT NAMED t130_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t130_launch.log
RUNNER=scripts/t114_gpu_load_sweep.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t130] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T130 NOT RUN: $1 ===" >> "$LOG"; echo "T130_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T128's FINISHED marker -- T114 session 3 (suffixes g3l / g3q), llama then qwen"
TRIES=0
until grep -q "=== T128 FINISHED" logs/t128_launch.log 2>/dev/null; do
  if grep -qE "=== T128 NOT RUN" logs/t128_launch.log 2>/dev/null; then
    stop "T128 did not run: $(grep -E '=== T128 NOT RUN' logs/t128_launch.log | tail -1 | cut -c1-140)"
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T128 never finished"
done
say "T128 finished: $(grep '=== T128 FINISHED' logs/t128_launch.log | tail -1)"
HELD=0
while [ -f logs/T130_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T130_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s)); an arm must stamp a clean tree"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree -- the merge did not carry it"

if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: T130 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t130 T114 session 3 (suffixes g3l / g3q), llama then qwen" > logs/ARM_ALERT
  echo "=== T130 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; T114 session 3 (suffixes g3l / g3q), llama then qwen"

RC_ALL=0
for SESSION in "g3l llama" "g3q qwen"; do
  set -- $SESSION; SFX=$1; PHASE=$2
  [ -f logs/T130_HOLD ] && { say "logs/T130_HOLD appeared before $SFX $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX $PHASE: the runner verbatim with suffix $SFX"
  bash "$RUNNER" "$PHASE" "$SFX"; RC=$?
  say "session $SFX $PHASE: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T130 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
