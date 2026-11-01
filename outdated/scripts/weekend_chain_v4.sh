#!/bin/bash
# WEEKEND CHAIN v4 (08-29 01:35) — inserts the tier-pattern replay (T22 v2) after the fio replay, before
# Llama-3; otherwise v3's order. v3's remaining steps were cancelled with it.
# WEEKEND CHAIN v3 (08-28 23:35) — inserts T22 drive_replay (no GPU, disk exclusive, ~1.5 h) right after
# recovery v2, before Llama-3; otherwise v2's order. v2's remaining steps were cancelled with it.
# WEEKEND CHAIN v2 (08-28 22:30) — v1's recovery test was VOID (keeper conflict); v2 waits for v1's marker,
# runs recovery_test_v2 first, then the same order. v1's remaining steps were cancelled with it.
# WEEKEND CHAIN (08-28 19:40) — the queue reordered for Monday's meeting, agreed with the user:
#   wait for the Qwen gate pair's marker (it is running under the old chain, untouched), then
#   1. recovery_test.sh   risk 1, two-sided test on the on-demand trigger        (~1.7 h)
#   2. llama3_pair.sh     sign flip inside one model family (smoke gate)          (~5 h)
#   3. adaptive_pair.sh   learned-controller lane step 1: fixed gate vs adaptive  (~5 h)
#   4. bandit_pair.sh     step 2 — ONLY if the script exists AND logs/BANDIT_READY is present
#                         (the code is written while 1-3 run; a missing marker skips it)  (~5 h)
#   5. ol375_pair.sh      the 0.375 point (parked runner replaced: GO is touched here)     (~3 h)
#   6. ctx_sweep.sh       prefix-length sweep, last so that it drops off if anything slipped (~9 h)
# Each runner is synchronous and does its own 5-quiet-minute wait; nothing here starts an engine.
# A runner that fails writes its own FAILED marker; the chain continues to the next step.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v4.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v4, exiting" >> logs/weekend_chain_v4.log; exit 0; }
LOG=logs/weekend_chain_v4.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG

step() {  # script log
  [ -f "scripts/$1" ] || { say "=== $1 MISSING — skipped ==="; return 0; }
  say "=== $1 START ==="
  bash "scripts/$1"; local RC=$?
  say "=== $1 exit $RC — $(tail -1 "logs/$2" 2>/dev/null | cut -c1-100) ==="
}

say "waiting for DRIVE REPLAY (COMPLETE|FAILED)"
while ! grep -qE "DRIVE REPLAY (COMPLETE|FAILED)" logs/drive_replay_chain.log 2>/dev/null; do sleep 60; done
say "fio replay marker seen"

step tier_replay.sh tier_replay_chain.log
touch logs/LLAMA3_GO
step llama3_pair.sh   llama3_pair_chain.log
step adaptive_pair.sh adaptive_pair_chain.log
if [ -f scripts/bandit_pair.sh ] && [ -f logs/BANDIT_READY ]; then
  step bandit_pair.sh bandit_pair_chain.log
else
  say "=== bandit_pair.sh skipped: $( [ -f scripts/bandit_pair.sh ] && echo 'no logs/BANDIT_READY marker' || echo 'script not written yet' ) ==="
fi
touch logs/OL375_GO
step ol375_pair.sh    ol375_pair_chain.log
echo "=== FRIDAY CHAIN COMPLETE (written by weekend_chain $(date '+%m-%d %H:%M')) ===" >> logs/friday_chain.log
step ctx_sweep.sh     ctx_sweep_chain.log
echo "=== WEEKEND CHAIN V4 COMPLETE ===" >> $LOG
