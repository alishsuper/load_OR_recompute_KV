#!/bin/bash
# WEEKEND CHAIN v8 (08-29 17:35) — the user's authorisation at 16:50 ("build the auto-fill"): the GPU is
# never left idle while they sleep. After T22 v3 (running under v7, untouched):
#   T20 ttft_bandit_pair g13
#   if T20 met its expected outcome (>= +300 at t > 3):
#       robust_pair ttft -> ol375 -> ttft_bandit_pair g14 seed 1 (second seed) -> stock_dram_v2
#   else:
#       ol375 -> robust_pair adaptive (the measured rule under the induced slow state) -> stock_dram_v2
#   then wait for logs/SUNDAY_GO for any extra runner named in logs/SUNDAY_PLAN -> COMPLETE.
# v7 was ended (SIGKILL, no trap) while waiting for T22 v3's marker; v8 waits for the same marker.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v8.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v8, exiting" >> logs/weekend_chain_v8.log; exit 0; }
LOG=logs/weekend_chain_v8.log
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

say "waiting for TIER REPLAY V3 (COMPLETE|FAILED)"
while ! grep -qE "TIER REPLAY V3 (COMPLETE|FAILED)" logs/tier_replay_v3_chain.log 2>/dev/null; do sleep 60; done
say "T22 v3 marker seen"

step ttft_bandit_pair.sh ttft_bandit_pair_chain.log
if grep -q "at t > 3. consistent" logs/ttft_bandit_pair_chain.log 2>/dev/null; then
  say "T20 met its expected outcome — win branch: robust ttft, ol375, second seed, stock control"
  step robust_pair.sh robust_pair_chain.log ttft
  touch logs/OL375_GO
  step ol375_pair.sh ol375_pair_chain.log
  step ttft_bandit_pair.sh ttft_bandit_pair_g14_chain.log g14 1
  step stock_dram_v2.sh stock_dram_v2_chain.log
else
  say "T20 did not meet its expected outcome (or did not bank) — fallback branch: ol375, robust adaptive, stock control"
  touch logs/OL375_GO
  step ol375_pair.sh ol375_pair_chain.log
  step robust_pair.sh robust_pair_chain.log adaptive
  step stock_dram_v2.sh stock_dram_v2_chain.log
fi

say "waiting for logs/SUNDAY_GO (extra runners in logs/SUNDAY_PLAN, one per line; empty = nothing)"
while [ ! -f logs/SUNDAY_GO ]; do sleep 60; done
rm -f logs/SUNDAY_GO
while read -r RUNNER ARG ARG2; do
  case "$RUNNER" in
    robust_pair.sh)      step robust_pair.sh robust_pair_chain.log "${ARG:-ttft}" ;;
    ttft_bandit_pair.sh) step ttft_bandit_pair.sh "ttft_bandit_pair_${ARG:-g15}_chain.log" "${ARG:-g15}" "${ARG2:-2}" ;;
    stock_dram_v2.sh)    step stock_dram_v2.sh stock_dram_v2_chain.log ;;
    "") ;;
    *) say "=== '$RUNNER' is not an allowed Sunday runner — skipped ===" ;;
  esac
done < logs/SUNDAY_PLAN
echo "=== WEEKEND CHAIN V8 COMPLETE ===" >> $LOG
