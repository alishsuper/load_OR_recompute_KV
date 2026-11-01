#!/bin/bash
# T131 LAUNCHER (2026-09-28 11:00) -- T118's FOURTH session: the scheduler-side rule (shipped / K=4096 / the rule x 2 loads, llama then qwen),
# T118's runner verbatim with suffix z4. Launched into an IDLE box on the user's word ("maybe we can still run something before evening",
# back ~21:00), so it has no marker to wait for -- the one case where "no marker" is right (the 09-25 lesson applies to launchers built
# for LATER). Everything from the quiet wait on is T126's launcher verbatim except the names, the runner and the session list (the test
# diffs it): a hold (logs/T131_HOLD) is honoured before the gate and before every session, ARM_ALERT stops it the same way, the chain
# gate runs ONCE (full suite + host/DRAM/GPU/drive gates).
#
# NOT NAMED t131_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t131_launch.log
RUNNER=scripts/t118_sched_rule.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t131] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T131 NOT RUN: $1 ===" >> "$LOG"; echo "T131_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; no marker to wait for (the box is idle) -- T118 session 4 (suffix z4), llama then qwen"
HELD=0
while [ -f logs/T131_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T131_HOLD present -- waiting; remove the hold to proceed"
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
  say "REFUSED by chain_gate: T131 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t131 T118 session 4 (suffix z4), llama then qwen" > logs/ARM_ALERT
  echo "=== T131 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; T118 session 4 (suffix z4), llama then qwen"

RC_ALL=0
for SESSION in "z4 llama" "z4 qwen"; do
  set -- $SESSION; SFX=$1; PHASE=$2
  [ -f logs/T131_HOLD ] && { say "logs/T131_HOLD appeared before $SFX $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX $PHASE: the runner verbatim with suffix $SFX"
  bash "$RUNNER" "$PHASE" "$SFX"; RC=$?
  say "session $SFX $PHASE: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T131 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
