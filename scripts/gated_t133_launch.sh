#!/bin/bash
# T133 LAUNCHER (2026-09-30) -- T118's FIFTH session: the scheduler-side rule (shipped / K=4096 / the rule x 2 loads, llama then
# qwen) WITH T132's fixes (estimator floor, the CPU tier never priced free, the runner's final check), T118's runner verbatim with
# suffix z5. Built for LATER, so it waits on the previous marker (the 09-25 lesson): T132's merge launcher writes "=== T132 MERGED"
# once T95 has finished and the branch is merged and verified; "=== T132 NOT MERGED" stops this launcher. Everything from the quiet
# wait on is T126's launcher verbatim except the names, the runner and the session list (the test diffs it).
#
# NOT NAMED t133_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t133_launch.log
RUNNER=scripts/t118_sched_rule.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t133] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T133 NOT RUN: $1 ===" >> "$LOG"; echo "T133_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T132's merge marker in logs/t132_merge.log"
until grep -q "=== T132 MERGED" logs/t132_merge.log 2>/dev/null; do
  if grep -qE "=== T132 NOT MERGED" logs/t132_merge.log 2>/dev/null; then
    say "T132 was not merged -- T133 is NOT started"; echo "=== T133 NOT RUN: T132 not merged ===" >> "$LOG"; exit 1
  fi
  sleep 60
done
say "T132 merged: $(grep '=== T132 MERGED' logs/t132_merge.log | tail -1)"
grep -q "# T132" "$RUNNER" || stop "$RUNNER does not carry T132's final check -- the merge did not land what it should"
HELD=0
while [ -f logs/T133_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T133_HOLD present -- waiting; remove the hold to proceed"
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
  say "REFUSED by chain_gate: T133 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t133 T118 session 5 (suffix z5), llama then qwen" > logs/ARM_ALERT
  echo "=== T133 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; T118 session 5 (suffix z5), llama then qwen"

RC_ALL=0
for SESSION in "z5 llama" "z5 qwen"; do
  set -- $SESSION; SFX=$1; PHASE=$2
  [ -f logs/T133_HOLD ] && { say "logs/T133_HOLD appeared before $SFX $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX $PHASE: the runner verbatim with suffix $SFX"
  bash "$RUNNER" "$PHASE" "$SFX"; RC=$?
  say "session $SFX $PHASE: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T133 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
