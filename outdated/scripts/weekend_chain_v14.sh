#!/bin/bash
# CHAIN v14 (08-30 20:30) — the NIGHT plan, held behind logs/NIGHT_GO (touched at ~21:00 by the experiment session, or
# earlier if the host slow state lifts). The afternoon host state aborted T25's guarded attempts twice (6.11 / 6.13 s/lookup
# vs the 6.0 line; yesterday's Llama-3 arm ran flat at 1.5) and the runner's unguarded third attempt was stopped by hand
# (user's policy 15:35). Order: T25 llama3 -> T28 qwen -> T26 cost_pair -> T27 llama2 -> T29 cap sweep.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v14.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v14, exiting" >> logs/weekend_chain_v14.log; exit 0; }
LOG=logs/weekend_chain_v14.log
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
# v14 (user's ask 20:30): T26 before T28 so the learner's arms can be checked before ~00:30. v13 was ended while
# its T25 step ran (the runner continues); v14 waits for T25's marker.
say "waiting for NOGATE ADAPTIVE PAIR llama3 (COMPLETE|FAILED)"
while ! grep -qE "NOGATE ADAPTIVE PAIR llama3 (COMPLETE|FAILED)" logs/nogate_adaptive_llama3_chain.log 2>/dev/null; do sleep 60; done
say "T25 marker seen"
step cost_pair.sh cost_pair_chain.log
step nogate_adaptive_pair.sh nogate_adaptive_qwen_chain.log qwen
step nogate_adaptive_pair.sh nogate_adaptive_llama2_chain.log llama2
step cap_sweep.sh cap_sweep_chain.log
echo "=== WEEKEND CHAIN V14 COMPLETE ===" >> $LOG
