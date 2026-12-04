#!/bin/bash
# CHAIN v10 (08-30 10:25) — the three "tonight" pairs the user asked for, after T26 and only on TONIGHT_GO:
#   nogate_adaptive_pair llama2 (the rule's headline) -> llama3 (T25, no harm) -> qwen (step 4, no harm).
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v10.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v10, exiting" >> logs/weekend_chain_v10.log; exit 0; }
LOG=logs/weekend_chain_v10.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
step() {  # script log [args...]
  local S=$1 L=$2; shift 2
  [ -f "scripts/$S" ] || { say "=== $S MISSING — skipped ==="; return 0; }
  say "=== $S $* START ==="
  bash "scripts/$S" "$@"; local RC=$?
  say "=== $S exit $RC — $(tail -1 "logs/$L" 2>/dev/null | cut -c1-100) ==="
}
say "waiting for COST PAIR (COMPLETE|FAILED) and logs/TONIGHT_GO"
while ! { grep -qE "COST PAIR (COMPLETE|FAILED)" logs/cost_pair_chain.log 2>/dev/null && [ -f logs/TONIGHT_GO ]; }; do sleep 60; done
rm -f logs/TONIGHT_GO
say "T26 marker and GO seen"
step nogate_adaptive_pair.sh nogate_adaptive_llama2_chain.log llama2
step nogate_adaptive_pair.sh nogate_adaptive_llama3_chain.log llama3
step nogate_adaptive_pair.sh nogate_adaptive_qwen_chain.log qwen
echo "=== WEEKEND CHAIN V10 COMPLETE ===" >> $LOG
