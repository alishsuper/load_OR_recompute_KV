#!/bin/bash
# T87 LAUNCHER — after T86's marker; no merge, refusals by effect (2026-09-11).
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
SUFFIX=qL
SFX=""
[ "$SUFFIX" = qL ] || SFX="_$SUFFIX"
LOG=logs/t87_qwen_load${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive"; echo "=== T87 NOT RUN: an engine was alive ===" >> "$LOG"; exit 0
fi
say "starting t87_qwen_load qL"
exec bash scripts/t87_qwen_load.sh qL
