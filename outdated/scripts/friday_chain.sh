#!/bin/bash
# FRIDAY CHAIN — fills the GPU from the end of stock_dram (~08:20 Fri) to Saturday morning.
#
# Order and priorities set by the user 08-27 20:10:
#   P1  lmcache_set.sh      LMCache 3-arm set at equal length (~1.5 h)   removes the R5 caveat
#   P1  gate_pair_llama.sh  closed-loop Llama gate pair (~5 h)           replaces the FAILed gated_v4 pair
#   P2  llama3_pair.sh      Llama-3-8B smoke + keep + bypass (~6 h)      risk 5 step 1 (GO marker set here)
#   P3  gate_pair_qwen.sh   closed-loop Qwen gate pair (~4 h)            GQA side of the gate claim
#
# Every runner is strictly serial (each arm needs both GPUs), holds its own lock, waits for a
# quiet box before each arm, and writes COMPLETE or FAILED -- a failed runner does not stop
# the chain, the next one simply starts on a quiet box. This driver only sequences them.
#
# START CONDITION: stock_dram has finished (its runner writes only a COMPLETE marker, so a
# failed stock arm is detected as: claim-1 pair marker present AND no stock runner process),
# 14 h cap from launch.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.friday_chain.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate friday_chain, exiting" >> logs/friday_chain.log; exit 0; }
LOG=logs/friday_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
say "waiting for stock_dram to finish (or to be skipped)"
for i in $(seq 1 840); do
  grep -q "STOCK TIER CONTROL COMPLETE" logs/stock_tier_chain.log 2>/dev/null && { say "stock marker seen"; break; }
  if grep -qE "CLAIM1 PAIR (COMPLETE|FAILED)" logs/claim1_pair_chain.log 2>/dev/null && ! pgrep -f 'stock_tier_[c]ontrol\.sh' >/dev/null 2>&1; then
    say "claim-1 pair done and no stock runner alive -- proceeding"; break
  fi
  sleep 60
done

step() { say "=== $1 START ==="; bash "scripts/$1"; say "=== $1 exit $? — $(grep -hoE '=== .*(COMPLETE|FAILED)[^=]*===' "logs/${2}" 2>/dev/null | tail -1) ==="; }
step lmcache_set.sh      lmcache_set_chain.log
step gate_pair_llama.sh  gate_pair_llama_chain.log
touch logs/LLAMA3_GO
step llama3_pair.sh      llama3_pair_chain.log
step gate_pair_qwen.sh   gate_pair_qwen_chain.log
echo "=== FRIDAY CHAIN COMPLETE ===" >> $LOG
