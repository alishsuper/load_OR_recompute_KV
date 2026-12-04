#!/bin/bash
# LLAMA-3 PAIR RE-QUEUE (08-28 17:30) — runs llama3_pair.sh after ol375_pair ends.
# The 17:13 smoke was healthy (200/200, 11,274 loads) but refused by a traceback count that included
# the runner's own shutdown; the chain moved on to gate_pair_qwen. This waits for the OL375 marker
# (the tail of the current queue) and then hands to llama3_pair.sh, which does its own quiet wait.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.llama3_requeue.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate llama3_requeue, exiting" >> logs/llama3_requeue.log; exit 0; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
LOG=logs/llama3_requeue.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
say "waiting for OL375 PAIR (COMPLETE|FAILED)"
while ! grep -qE "OL375 PAIR (COMPLETE|FAILED)" logs/ol375_pair_chain.log 2>/dev/null; do sleep 120; done
say "OL375 marker seen; handing to llama3_pair.sh"
touch logs/LLAMA3_GO
bash scripts/llama3_pair.sh; say "llama3_pair exit $? — $(tail -1 logs/llama3_pair_chain.log | cut -c1-90)"
