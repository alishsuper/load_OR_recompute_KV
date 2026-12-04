#!/bin/bash
# T126 LAUNCHER (2026-09-24 00:45) -- T115's owed replicates: sessions 2 and 3 of the SSD term, back to back, T115's runner verbatim.
#
# WHY NOW. The box had been idle since T114b banked (Wed 21:52) and nothing was registered for it before Saturday; the user
# (09-24 00:40): "please start something running for the night run". T110's tie was believed only after three sessions
# (T110 / T122 / T124); T115's Llama pair -- the rule ties or beats K=4096 under both loads -- is one session so far. Each
# session is ~6.5 h; two of them run into Thursday afternoon. No marker to wait for: the box is quiet and this gates once.
#
# Everything from the quiet wait on is T115's launcher verbatim except the names and the session loop (the test diffs it): a
# hold (logs/T126_HOLD) is honoured before the gate and again before every session, so the chain can be stopped between
# sessions without touching a runner; ARM_ALERT stops it the same way.
#
# NOT NAMED t126_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t126_launch.log
RUNNER=scripts/t115_ssd_term.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t126] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T126 NOT RUN: $1 ===" >> "$LOG"; echo "T126_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; no marker to wait for (the box is idle) -- sessions s2 and s3 of T115's runner"
HELD=0
while [ -f logs/T126_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T126_HOLD present -- waiting; remove the hold to proceed"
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
  say "REFUSED by chain_gate: T126 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t126 ssd-term sessions 2 and 3" > logs/ARM_ALERT
  echo "=== T126 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; sessions s2 then s3, llama then qwen in each"

RC_ALL=0
for SESSION in "s2 llama" "s2 qwen" "s3 llama" "s3 qwen"; do
  set -- $SESSION; SFX=$1; PHASE=$2
  [ -f logs/T126_HOLD ] && { say "logs/T126_HOLD appeared before $SFX $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX $PHASE: T115's runner verbatim with suffix $SFX ($( [ "$PHASE" = llama ] && echo 'K=4096 beside the corrected rule' || echo 'LMCache as shipped' ), two loads, disk on, timers on)"
  bash "$RUNNER" "$PHASE" "$SFX"; RC=$?
  say "session $SFX $PHASE: runner exit $RC; verdict in logs/t115_ssd_term_${SFX}${PHASE:0:1}_chain.log"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T126 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
