#!/bin/bash
# T115 LAUNCHER (2026-09-23) -- at T114's FINISHED marker, gate once and run the SSD term under both loads, llama then qwen.
#
# WHY CHAINED HERE. T114's last qwen arm banks around midday and T115 was registered for Thursday night: without this the box
# idles ~32 hours between the two (user, 09-22: "please don't stop for such a long time"; 09-23: "yes, build t115 and chain it").
#
# THE HOLD WAITS, IT DOES NOT REFUSE -- the one deliberate difference from T114's launcher. The approved one-line stamping fix to
# scripts/t114_gpu_load_sweep.sh can only land once that runner stops executing, i.e. at the same marker this launcher waits for.
# A commit in flight at the instant this checks the tree would read as dirt and refuse the night. So logs/T115_HOLD is placed
# BEFORE the marker and removed by hand after the fix commits; while it exists this launcher waits, logging once, and re-checks
# every minute. Everything after the hold is T114's launcher verbatim: quiet box, alerts, clean tree, chain gate ONCE, sessions.
#
# NOT NAMED t115_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t115_launch.log
RUNNER=scripts/t115_ssd_term.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t115] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T115 NOT RUN: $1 ===" >> "$LOG"; echo "T115_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T114's FINISHED marker"
TRIES=0
until grep -q "=== T114 FINISHED" logs/t114_launch.log 2>/dev/null; do
  if grep -qE "=== T114 NOT RUN" logs/t114_launch.log 2>/dev/null; then
    stop "T114 did not run: $(grep -E '=== T114 NOT RUN' logs/t114_launch.log | tail -1 | cut -c1-140)"
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 1440 ] && stop "a day and T114 never finished"
done
say "T114 finished: $(grep '=== T114 FINISHED' logs/t114_launch.log | tail -1)"
HELD=0
while [ -f logs/T115_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T115_HOLD present -- waiting (the T114 stamping fix lands first); remove the hold to proceed"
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
  say "REFUSED by chain_gate: T115 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t115 ssd term" > logs/ARM_ALERT
  echo "=== T115 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; llama then qwen"

RC_ALL=0
for PHASE in llama qwen; do
  [ -f logs/T115_HOLD ] && { say "logs/T115_HOLD appeared before $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session: $PHASE ($( [ "$PHASE" = llama ] && echo 'K=4096 beside the corrected rule' || echo 'LMCache as shipped' ), two loads, disk on, timers on)"
  bash "$RUNNER" "$PHASE"; RC=$?
  say "session $PHASE: runner exit $RC; verdict in logs/t115_ssd_term_s1${PHASE:0:1}_chain.log"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T115 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
