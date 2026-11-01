#!/bin/bash
# T114 LAUNCHER (2026-09-22) -- at T113's MERGED marker, gate once and run the GPU-load sweep on both models overnight.
#
# WHY CHAINED HERE. The pilot ends around 01:00 and T113 merges a minute later; without this the box idles until morning, and
# Friday's meeting needs T114's table (user, 09-22: "we should be running something, please don't stop for such a long time").
# Chaining also means the first arm's effect gate reports within ~10 minutes of the merge whether the timers work in a real
# serving process, which is the one thing their unit tests cannot establish -- they exercise LMCache's real classes, never a live
# engine. A failure read at breakfast still leaves Wednesday and Thursday nights; a failure found on Wednesday evening leaves one.
#
# ORDER: wait for "=== T113 MERGED" -> two quiet minutes -> holds -> clean tree -> chain gate ONCE (host, tier, drive, GPU, full
# suite) -> llama session, then qwen. Each session runs its own preflight, cool-downs and effect gates inside the runner.
# logs/T114_HOLD runs nothing. Not past an ARM_ALERT or a DRIVE_HOLD.
#
# NOT NAMED t114_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t114_launch.log
RUNNER=scripts/t114_gpu_load_sweep.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t114] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T114 NOT RUN: $1 ===" >> "$LOG"; echo "T114_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T113's merge marker"
TRIES=0
until grep -q "=== T113 MERGED" logs/t113_merge.log 2>/dev/null; do
  if grep -qE "=== T113 NOT MERGED" logs/t113_merge.log 2>/dev/null; then
    stop "T113 refused to merge: $(grep -E '=== T113 NOT MERGED' logs/t113_merge.log | tail -1 | cut -c1-140)"
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 720 ] && stop "twelve hours and T113 never merged"
done
say "T113 merged: $(grep '=== T113 MERGED' logs/t113_merge.log | tail -1)"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/T114_HOLD ] && stop "logs/T114_HOLD present"
[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s)); an arm must stamp a clean tree"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree -- the merge did not carry it"

if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: the sweep is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t114 gpu-load sweep" > logs/ARM_ALERT
  echo "=== T114 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; llama then qwen"

RC_ALL=0
for PHASE in llama qwen; do
  [ -f logs/T114_HOLD ] && { say "logs/T114_HOLD appeared before $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session: $PHASE (2x2 over schedule x B$( [ "$PHASE" = llama ] && echo ', plus the timers-off repeat of the anchor'))"
  bash "$RUNNER" "$PHASE"; RC=$?
  say "session $PHASE: runner exit $RC; verdict in logs/t114_gpu_load_sweep_g1${PHASE:0:1}_chain.log"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T114 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
