#!/bin/bash
# WEEKEND CHAIN v7 (08-29 16:20) — the user's decision at 16:15: risks 9 and 1 first this weekend. After
# T22 v3 (running under v6, untouched): T20 ttft_bandit_pair -> robust_pair ttft ONLY IF T20 met its
# expected outcome (>= +300 at t > 3) -> OL375_GO + ol375_pair (moved to the end, not dropped) -> wait for
# logs/SUNDAY_GO and run any extra runner named in logs/SUNDAY_PLAN -> COMPLETE.
# v6 was ended (SIGKILL, no trap) during its tier_replay_v3 step -- that runner continues on its own;
# v7 waits for its marker, as v6 did for the bandit pair.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v7.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v7, exiting" >> logs/weekend_chain_v7.log; exit 0; }
LOG=logs/weekend_chain_v7.log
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
  say "T20 met its expected outcome — running step 3 with the TTFT-reward controller"
  step robust_pair.sh robust_pair_chain.log ttft
else
  say "=== robust_pair.sh ttft skipped: T20 did not meet its expected outcome (or did not bank) ==="
fi
touch logs/OL375_GO
step ol375_pair.sh ol375_pair_chain.log

say "waiting for logs/SUNDAY_GO (extra runners in logs/SUNDAY_PLAN, one per line; empty = nothing)"
while [ ! -f logs/SUNDAY_GO ]; do sleep 60; done
rm -f logs/SUNDAY_GO
while read -r RUNNER ARG; do
  case "$RUNNER" in
    robust_pair.sh)      step robust_pair.sh robust_pair_chain.log "${ARG:-ttft}" ;;
    ttft_bandit_pair.sh) step ttft_bandit_pair.sh ttft_bandit_pair_chain.log ;;
    "") ;;
    *) say "=== '$RUNNER' is not an allowed Sunday runner — skipped ===" ;;
  esac
done < logs/SUNDAY_PLAN
echo "=== WEEKEND CHAIN V7 COMPLETE ===" >> $LOG
