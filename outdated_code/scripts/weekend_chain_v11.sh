#!/bin/bash
# CHAIN v11 (08-30 14:30) — the user's decision: the afternoon box is in a hot slow state (drive sensor 89 C,
# T1 throttled ~85%, CPU clocks -10% vs yesterday); the night is the fast-state window. Order by substrate:
#   now  : nogate_adaptive_pair llama3 (T25) -> qwen (T28)  -- GQA pairs, insensitive to the drive's state
#   night: cost_pair (T26, the fast-state pre-registration) -> nogate_adaptive_pair llama2 (T27)
# T26's first attempt (12:16 / 13:45) was stopped by hand; its runner resumes from scratch (no banked arm).
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v11.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v11, exiting" >> logs/weekend_chain_v11.log; exit 0; }
LOG=logs/weekend_chain_v11.log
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
step nogate_adaptive_pair.sh nogate_adaptive_llama3_chain.log llama3
step nogate_adaptive_pair.sh nogate_adaptive_qwen_chain.log qwen
step cost_pair.sh cost_pair_chain.log
step nogate_adaptive_pair.sh nogate_adaptive_llama2_chain.log llama2
echo "=== WEEKEND CHAIN V11 COMPLETE ===" >> $LOG
