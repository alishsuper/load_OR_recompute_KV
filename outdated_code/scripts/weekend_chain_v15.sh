#!/bin/bash
# CHAIN v15 (08-31 15:50, post-reboot): re-run the held queue if the reboot fixed the state. T27 is already
# running by hand; this chain waits for its marker, then T29 (cap sweep) -> T26 (cost_pair). Every runner's
# own guard aborts slow arms; the no-unguarded-third policy is enforced by the session on the monitor's wake.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.weekend_chain_v15.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate weekend_chain_v15, exiting" >> logs/weekend_chain_v15.log; exit 0; }
LOG=logs/weekend_chain_v15.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
step() { local S=$1 L=$2; shift 2; [ -f "scripts/$S" ] || { say "=== $S MISSING ==="; return 0; }; say "=== $S $* START ==="; bash "scripts/$S" "$@"; say "=== $S exit $? — $(tail -1 "logs/$L" 2>/dev/null | cut -c1-100) ==="; }
say "waiting for NOGATE ADAPTIVE PAIR llama2 (COMPLETE|FAILED)"
while ! grep -qE "NOGATE ADAPTIVE PAIR llama2 (COMPLETE|FAILED)" logs/nogate_adaptive_llama2_chain.log 2>/dev/null; do sleep 60; done
say "T27 marker seen"
step cap_sweep.sh cap_sweep_chain.log
step cost_pair.sh cost_pair_chain.log
echo "=== WEEKEND CHAIN V15 COMPLETE ===" >> $LOG
