#!/bin/bash
# CHAIN v12 (08-30 14:55) — T29 cap sweep right after chain v11 (T25, T28, T26, T27), per the user's ask.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v12.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v12, exiting" >> logs/weekend_chain_v12.log; exit 0; }
LOG=logs/weekend_chain_v12.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
say "waiting for WEEKEND CHAIN V11 COMPLETE"
while ! grep -q "WEEKEND CHAIN V11 COMPLETE" logs/weekend_chain_v11.log 2>/dev/null; do sleep 60; done
say "=== cap_sweep.sh START ==="
bash scripts/cap_sweep.sh; RC=$?
say "=== cap_sweep.sh exit $RC — $(tail -1 logs/cap_sweep_chain.log 2>/dev/null | cut -c1-100) ==="
echo "=== WEEKEND CHAIN V12 COMPLETE ===" >> $LOG
