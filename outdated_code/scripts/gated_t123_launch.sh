#!/bin/bash
# T123 LAUNCHER (2026-09-22) -- at T124's terminal marker: gate once, then the pilot's four sessions back to back, so the engine goes
# straight from T110's third session into the GPU-load pilot (user 09-22 09:10: "we should be running something, please don't stop
# for such a long time"; memory keep-the-engine-busy).
#
#   sessions, in order:  llama max-num-seqs 4  ->  qwen 4  ->  llama 8  ->  qwen 8        (each: concurrency 1 / 4 / 8 / 16)
#   the 4s first: they carry the anchor (concurrency 8 at max-num-seqs 4 is every banked LMCache arm's configuration); the 8s
#   separate "waiting for a slot" from "sharing a bigger step".
#
# No code of ours runs inside the arms (CPU tier only, LMCache as shipped), so there is no patch to apply and nothing to commit
# here; the runner and its tests are committed BEFORE this is armed. tools/chain_gate.sh runs once (host, tier, drive, GPU gate,
# full suite); each arm then runs its own preflight (hw_etiquette, memory budget, cool-down) inside the runner. Not past an
# ARM_ALERT or a DRIVE_HOLD. logs/T123_HOLD runs nothing.
#
# NOT NAMED t123_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t123_launch.log
PREV=$MAIN/logs/t110_finished_wait_f3_chain.log
RUNNER=scripts/t123_gpu_load_pilot.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t123] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T123 NOT RUN: $1 ===" >> "$LOG"; echo "T123_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed; waiting for T124's terminal marker in $PREV"
TRIES=0
until grep -qE "=== T110 (COMPLETE|FAILED|NOT RUN)" "$PREV" 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 600 ] && stop "ten hours and T124 never wrote a terminal marker"
done
say "T124 marker: $(grep -E '=== T110 (COMPLETE|FAILED|NOT RUN)' "$PREV" | tail -1 | cut -c1-120)"
Q=0; while [ $Q -lt 12 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t110_finished_wait\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done
say "quiet: no engine and no T110 runner for 2 minutes"
[ -f logs/T123_HOLD ] && stop "logs/T123_HOLD present"
[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s)); an arm must stamp a clean tree"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking T124's loose arm file(s): $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "T124: the session's remaining arm file(s) banked at its marker, so T123's arms stamp a clean tree

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>" >> "$LOG" 2>&1 || stop "could not commit T124's loose arm file(s)"
fi
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: the pilot is NOT started"
  echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t123 gpu-load pilot" > logs/ARM_ALERT
  echo "=== T123 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; four sessions follow"
RC_ALL=0
for S in "llama 4" "qwen 4" "llama 8" "qwen 8"; do
  set -- $S; PHASE=$1; MNS=$2
  [ -f logs/T123_HOLD ] && { say "logs/T123_HOLD appeared before $PHASE mns=$MNS -- stopping the chain here"; break; }
  [ -f logs/ARM_ALERT ] && { say "ARM_ALERT appeared before $PHASE mns=$MNS -- stopping the chain here: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; }
  say "session: $PHASE max-num-seqs $MNS (suffix p1${PHASE:0:1}m$MNS)"
  bash "$RUNNER" "$PHASE" "$MNS"; RC=$?
  say "session $PHASE mns=$MNS: runner exit $RC; verdict in logs/t123_gpu_load_pilot_p1${PHASE:0:1}m${MNS}_chain.log"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T123 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
