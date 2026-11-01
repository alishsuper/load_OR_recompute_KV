#!/bin/bash
# WEEKEND CHAIN v9 (08-29 21:40) — v8's remainder, started by hand after T20 landed and the user and I
# talked (their ask at 21:35: "stop before going to the next tasks"). v8 was ended (SIGKILL, no trap)
# while T20 ran under it; T20 finished on its own. v9 expects T20's marker to be present and takes the
# same branch v8 would have: win -> robust ttft, ol375, second seed g14, stock control; else -> ol375,
# robust adaptive, stock control; then SUNDAY_GO for extras. Edit the branch lines before launching if
# the talk changed the plan.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v9.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v9, exiting" >> logs/weekend_chain_v9.log; exit 0; }
LOG=logs/weekend_chain_v9.log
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

grep -qE "TTFT BANDIT PAIR (COMPLETE|FAILED)" logs/ttft_bandit_pair_chain.log 2>/dev/null || { say "T20 marker not present — refusing to start (v9 is v8's remainder)"; exit 1; }
say "T20 marker present; continuing v8's plan"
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
echo "=== WEEKEND CHAIN V9 COMPLETE ===" >> $LOG
