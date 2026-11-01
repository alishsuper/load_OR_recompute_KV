#!/bin/bash
# T84 LAUNCHER — the Qwen stock anchor, after the T80 replication slot (2026-09-11).
#
# No merge: the stock-arm branches of the gate and the verdict landed with branch t81 at T80's marker. This checks
# they are in the tools the runner calls, and that nothing is serving, then starts the three arms. On any refusal it
# writes the NOT RUN marker so a later waiter can proceed, and starts nothing.
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
SUFFIX=qn1
SFX=""
[ "$SUFFIX" = qn1 ] || SFX="_$SUFFIX"
LOG=logs/t84_stock_anchor_qwen${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive"; echo "=== T84 NOT RUN: an engine was alive ===" >> "$LOG"; exit 0
fi
if ! grep -q 'STOCK VLLM ARM' tools/effect_gate.py || ! grep -q 'STOCK VLLM ARM' tools/arm_verdict.py; then
  say "ABORT: the stock-arm branches are not in the gate or the verdict (branch t81 never merged?)"; echo "=== T84 NOT RUN: stock branches absent ===" >> "$LOG"; exit 0
fi
say "verified: the stock-arm branches are present; starting the Qwen anchor"
exec bash scripts/t84_stock_anchor_qwen.sh qn1
