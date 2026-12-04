#!/bin/bash
# WEEKEND CHAIN v5 (08-29 09:00) — inserts T22 v3 (tier replay under engine contention; the user's go at
# 08:45: "queue T22 v3 after the bandit pair") after the bandit pair, before ol375; otherwise v4's order.
# v4 was ended (SIGKILL, no trap) while its adaptive_pair step ran -- that runner continues on its own;
# v5 waits for the pair's marker, exactly as v4 waited for v3's replay marker.
# WEEKEND CHAIN v4 (08-29 01:35) — tier-pattern replay (T22 v2) after the fio replay, before Llama-3.
# Each runner is synchronous and does its own 5-quiet-minute wait; nothing here starts an engine.
# A runner that fails writes its own FAILED marker; the chain continues to the next step.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v5.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v5, exiting" >> logs/weekend_chain_v5.log; exit 0; }
LOG=logs/weekend_chain_v5.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG

step() {  # script log
  [ -f "scripts/$1" ] || { say "=== $1 MISSING — skipped ==="; return 0; }
  say "=== $1 START ==="
  bash "scripts/$1"; local RC=$?
  say "=== $1 exit $RC — $(tail -1 "logs/$2" 2>/dev/null | cut -c1-100) ==="
}

say "waiting for ADAPTIVE PAIR (COMPLETE|FAILED)"
while ! grep -qE "ADAPTIVE PAIR (COMPLETE|FAILED)" logs/adaptive_pair_chain.log 2>/dev/null; do sleep 60; done
say "adaptive pair marker seen"

if [ -f scripts/bandit_pair.sh ] && [ -f logs/BANDIT_READY ]; then
  step bandit_pair.sh bandit_pair_chain.log
else
  say "=== bandit_pair.sh skipped: $( [ -f scripts/bandit_pair.sh ] && echo 'no logs/BANDIT_READY marker' || echo 'script not written yet' ) ==="
fi
step tier_replay_v3.sh tier_replay_v3_chain.log
touch logs/OL375_GO
step ol375_pair.sh    ol375_pair_chain.log
echo "=== FRIDAY CHAIN COMPLETE (written by weekend_chain $(date '+%m-%d %H:%M')) ===" >> logs/friday_chain.log
step ctx_sweep.sh     ctx_sweep_chain.log
echo "=== WEEKEND CHAIN V5 COMPLETE ===" >> $LOG
