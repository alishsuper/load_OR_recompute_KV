#!/bin/bash
# T37 — LANE 4 (fetch-vs-recompute): a VALID within-run clairvoyant bound (09-05 08:10; the user: "build the t24 and t37 runners
# now"). No engine: an analysis over ONE wait-rule arm's decision log (RLKV_WAIT_DECISION_LOG, written by T24's RULE arm) joined
# to that arm's realised TTFTs. The estimator and its guarantee are REGISTERED in tools/lane4_bound.py's docstring and printed
# before any number is computed (the retracted attempt failed on method: min() across two runs manufactured 40% from noise).
#   passes if: the estimator is stated before the number and the fit is VALID (R^2 >= 0.5, MAPE <= 35%); the bound then reads
#              "a per-request clairvoyant could gain at most X ms over the rule within this run";
#   fails if:  the fit is INVALID (no headroom is claimed) or fewer than 100 decisions join.
# Chain: launched by chain_next after T24; writes the marker the T37 -> T36 waiter watches.
ARM=${1:-wait_h7}
LOCK=logs/.t37_lane4_bound.lock; mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t37, exiting" >> logs/t37_lane4_bound_chain.log; exit 0; }
LOG=logs/t37_lane4_bound_chain.log; trap 'rmdir "$LOCK" 2>/dev/null' EXIT
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
DLOG=logs/wait_decisions_$ARM.jsonl; RES=results/prefetch_ceiling/$ARM.json
say "T37 lane-4 bound on $ARM: decision log $DLOG ($(wc -l < "$DLOG" 2>/dev/null || echo 0) lines), results $RES"
if [ ! -s "$DLOG" ] || [ ! -s "$RES" ]; then
  echo "=== T37 FAILED: no decision log or results for $ARM ===" >> $LOG; exit 1
fi
if .venv/bin/python3 tools/lane4_bound.py "$DLOG" "$RES" >> $LOG 2>&1; then
  echo "=== T37 COMPLETE (lane-4 bound on $ARM: VALID) ===" >> $LOG
else
  echo "=== T37 FAILED (lane-4 bound on $ARM: INVALID or too few decisions -- no headroom claimed) ===" >> $LOG
fi
