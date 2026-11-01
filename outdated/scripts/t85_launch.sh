#!/bin/bash
# T85 LAUNCHER — after T84's marker; no merge, refusals by effect (2026-09-11).
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
SUFFIX=w1
SFX=""
[ "$SUFFIX" = w1 ] || SFX="_$SUFFIX"
LOG=logs/t85_workloads${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive"; echo "=== T85 NOT RUN: an engine was alive ===" >> "$LOG"; exit 0
fi
if [ ! -s data/workload/zipf4800L/requests.jsonl ] || [ ! -s data/workload/lorep4800L/requests.jsonl ]; then
  say "ABORT: a workload file is missing"; echo "=== T85 NOT RUN: workload files missing ===" >> "$LOG"; exit 0
fi
say "starting t85_workloads w1"
exec bash scripts/t85_workloads.sh w1
