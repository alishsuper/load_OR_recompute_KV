#!/bin/bash
# T90 LAUNCHER (conditional, 2026-09-11): armed on T89's marker. T90 runs ONLY if T89's banked analysis opened the
# gate (PRICE(+5) < 3.0 s per excess deferral, decided before T89 ran). The gate is read from results/sim/t89_price.json,
# which tools/t89_price.py writes from the banked arms -- the price is measured, never typed. Every path writes a
# terminal marker to the runner's chain log, which is what the next waiter watches.
MODEL=llama; SUFFIX=p1
SFX="_${MODEL}_${SUFFIX}"
LOG=logs/t90_priced_policy${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
T89LOG=logs/t89_deferral_price_llama_d1_chain.log
if ! grep -q "=== T89 COMPLETE" "$T89LOG" 2>/dev/null; then
  say "T89 did not complete ($(grep -o '=== T89 [A-Z ]*' "$T89LOG" 2>/dev/null | tail -1)); no price to charge"
  echo "=== T90 NOT RUN: T89 did not complete ===" >> "$LOG"; exit 0
fi
GATE=$(.venv/bin/python3 -c "import json; d=json.load(open('results/sim/t89_price.json')); print('OPEN' if d.get('valid') and d.get('t90_gate_open') else 'CLOSED')" 2>/dev/null)
PRICE=$(.venv/bin/python3 -c "import json; d=json.load(open('results/sim/t89_price.json')); print('%.2f s at +5, %.2f s at +10, shape %s' % (d['arms'][0]['price_s'], d['arms'][1]['price_s'], d.get('shape')))" 2>/dev/null)
say "T89's price: ${PRICE:-<unreadable>}; T90 gate: ${GATE:-<unreadable>}"
case "$GATE" in
  OPEN) say "the price near the rule's operating point leaves room; running the priced learner";;
  *) echo "=== T90 NOT RUN: gate closed -- the measured price (${PRICE:-unreadable}) leaves a priced learner no room ===" >> "$LOG"; exit 0;;
esac
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive"; echo "=== T90 NOT RUN: an engine was alive ===" >> "$LOG"; exit 0
fi
if ! grep -q 'price_s' bounded_fs_tier.py; then
  say "ABORT: the priced learner is not in bounded_fs_tier.py (branch t89 never merged?)"; echo "=== T90 NOT RUN: learner absent ===" >> "$LOG"; exit 0
fi
say "verified: the priced learner is in the serving path; starting the pair"
exec bash scripts/t90_priced_policy.sh llama p1
