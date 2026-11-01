#!/bin/bash
# WEEKEND CHAIN v6 (08-29 13:30) — the user's decisions at 13:00: DEFER ctx_sweep (T7) to next week and
# use Sunday's GPU for the run the bandit verdict makes most valuable. Order after the bandit pair:
#   tier_replay_v3 (T22 v3) -> OL375_GO -> ol375_pair (T6, guarded) -> wait for logs/SUNDAY_GO ->
#   the runner named in logs/SUNDAY_PLAN (robust_pair.sh [bandit|ttft|adaptive] or ttft_bandit_pair.sh)
#   -> optional second line in SUNDAY_PLAN -> COMPLETE. Nothing on Sunday starts without the GO file.
# v5 was ended (SIGKILL, no trap) during its bandit_pair step -- that runner continues on its own; v6
# waits for the pair's marker, as v5 did for the adaptive pair. No FRIDAY CHAIN COMPLETE marker is
# written (ctx_sweep would have keyed on it).
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v6.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v6, exiting" >> logs/weekend_chain_v6.log; exit 0; }
LOG=logs/weekend_chain_v6.log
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

say "waiting for BANDIT PAIR (COMPLETE|FAILED)"
while ! grep -qE "BANDIT PAIR (COMPLETE|FAILED)" logs/bandit_pair_chain.log 2>/dev/null; do sleep 60; done
say "bandit pair marker seen"

step tier_replay_v3.sh tier_replay_v3_chain.log
touch logs/OL375_GO
step ol375_pair.sh    ol375_pair_chain.log

say "waiting for logs/SUNDAY_GO (plan in logs/SUNDAY_PLAN: one runner per line)"
while [ ! -f logs/SUNDAY_GO ]; do sleep 60; done
rm -f logs/SUNDAY_GO
while read -r RUNNER ARG; do
  case "$RUNNER" in
    robust_pair.sh)      step robust_pair.sh robust_pair_chain.log "${ARG:-bandit}" ;;
    ttft_bandit_pair.sh) step ttft_bandit_pair.sh ttft_bandit_pair_chain.log ;;
    "") ;;
    *) say "=== '$RUNNER' is not an allowed Sunday runner — skipped ===" ;;
  esac
done < logs/SUNDAY_PLAN
echo "=== WEEKEND CHAIN V6 COMPLETE ===" >> $LOG
