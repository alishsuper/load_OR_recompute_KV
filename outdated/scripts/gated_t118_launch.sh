#!/bin/bash
# T118 LAUNCHER (2026-09-23) -- at T117's MERGED marker, gate once and run the scheduler-side rule's first run, llama then qwen.
#
# WHY CHAINED HERE. T117 is a serving-path change built on a side branch; it merges into main at a marker the merge launcher
# writes only when the box is quiet and the merged tree passes the rule's own tests. This launcher waits for that marker, so
# the first run can never start on a tree the rule is not on. Ten arms, ~7.5 h: llama (shipped / K / rule x two loads), then
# qwen (shipped / rule x two loads) -- one night if the llama half ends before ~02:00, else the qwen half is T118b's.
#
# THE HOLD WAITS, IT DOES NOT REFUSE (the same choice as the previous launcher's): logs/T118_HOLD is placed when there is a
# reason to look before launching and removed by hand; while it exists this waits, logging once, and re-checks every minute.
#
# NOT NAMED t118_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t118_launch.log
RUNNER=scripts/t118_sched_rule.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t118] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T118 NOT RUN: $1 ===" >> "$LOG"; echo "T118_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T117's MERGED marker"
TRIES=0
until grep -q "=== T117 MERGED" logs/t117_merge.log 2>/dev/null; do
  if grep -qE "=== T117 NOT MERGED" logs/t117_merge.log 2>/dev/null; then
    stop "T117 refused to merge: $(grep -E '=== T117 NOT MERGED' logs/t117_merge.log | tail -1 | cut -c1-140)"
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 4320 ] && stop "three days and T117 never merged"
done
say "T117 merged: $(grep '=== T117 MERGED' logs/t117_merge.log | tail -1)"
HELD=0
while [ -f logs/T118_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T118_HOLD present -- waiting; remove the hold to proceed"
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
  say "REFUSED by chain_gate: T118 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t118 sched rule" > logs/ARM_ALERT
  echo "=== T118 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; llama then qwen"

RC_ALL=0
for PHASE in llama qwen; do
  [ -f logs/T118_HOLD ] && { say "logs/T118_HOLD appeared before $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session: $PHASE ($( [ "$PHASE" = llama ] && echo 'shipped / K=4096 / the scheduler-side rule' || echo 'shipped / the scheduler-side rule' ), two loads, disk on, timers on)"
  bash "$RUNNER" "$PHASE"; RC=$?
  say "session $PHASE: runner exit $RC; verdict in logs/t118_sched_rule_z1${PHASE:0:1}_chain.log"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T118 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
