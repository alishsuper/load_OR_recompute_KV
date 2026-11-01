#!/bin/bash
# T86 LAUNCHER — after T85's marker; no merge, refusals by effect (2026-09-11).
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
SUFFIX=l1
SFX=""
[ "$SUFFIX" = l1 ] || SFX="_$SUFFIX"
LOG=logs/t86_load${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive"; echo "=== T86 NOT RUN: an engine was alive ===" >> "$LOG"; exit 0
fi
say "starting t86_load l1"
exec bash scripts/t86_load.sh l1
