#!/bin/bash
# RERUN CHAIN (08-28 12:20) — the queue after the confounded gate pair, in the order agreed:
#   1. gate_pair_llama_v2.sh  closed-loop Llama gate pair with the same-state guard (~5.5 h)
#   2. llama3_pair.sh         Llama-3-8B smoke + keep + bypass; the smoke failed at 11:45 on
#                             7.2 GiB/GPU in use at startup — the 1 s GPU trace is running, and a
#                             second failure skips the pair in ~5 min (smoke gate)     (~5 h)
#   3. gate_pair_qwen.sh      closed-loop Qwen gate pair (its 11:55 start was stopped for 1) (~4.5 h)
#   4. write FRIDAY CHAIN COMPLETE for ctx_sweep and launch it fresh (14 h cap starts then);
#      ol375_pair stays parked on ctx_sweep's GO.
# Each runner is synchronous (lock, arms, markers) so the steps are simply sequential; every
# runner does its own 5-quiet-minute wait, so nothing here starts an engine.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.rerun_chain.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate rerun_chain, exiting" >> logs/rerun_chain.log; exit 0; }
LOG=logs/rerun_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG

step() {  # script log
  say "=== $1 START ==="
  bash "scripts/$1"; local RC=$?
  say "=== $1 exit $RC — $(tail -1 "logs/$2" 2>/dev/null | cut -c1-100) ==="
}

step gate_pair_llama_v2.sh gate_pair_llama_v2_chain.log
touch logs/LLAMA3_GO
step llama3_pair.sh        llama3_pair_chain.log
step gate_pair_qwen.sh     gate_pair_qwen_chain.log
echo "=== FRIDAY CHAIN COMPLETE (written by rerun_chain $(date '+%m-%d %H:%M')) ===" >> logs/friday_chain.log
say "friday marker written; launching ctx_sweep (it waits for the marker, then 5 quiet minutes)"
nohup setsid bash scripts/ctx_sweep.sh > /dev/null 2>&1 < /dev/null &
echo "=== RERUN CHAIN COMPLETE ===" >> $LOG
