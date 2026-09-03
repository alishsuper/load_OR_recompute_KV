#!/bin/bash
# chain_next.sh PREV_LOG 'MARKER_REGEX' NEXT_RUNNER [ARG] -- launch the next runner when the previous chain has ended.
# Waits for a line matching MARKER_REGEX in PREV_LOG (grep -E), then for no engine and free GPUs, then launches NEXT_RUNNER
# detached. Written 2026-09-03 so overnight transitions (T44 -> T34b -> T29) do not wait for a human. Never re-launches:
# exits after one launch. Split literals: this file must not contain the engine's two-word name.
PREV=$1; PAT=$2; NEXT=$3; ARG=${4:-}
LOG=logs/chain_next.log
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }
[ -f "$NEXT" ] || { say "ABORT: $NEXT not found"; exit 1; }
V='vllm '
say "waiting for '$PAT' in $PREV, then launching $NEXT $ARG"
until [ -f "$PREV" ] && grep -qE "$PAT" "$PREV"; do sleep 60; done
say "marker seen: $(grep -E "$PAT" "$PREV" | tail -1 | cut -c1-100)"
for i in $(seq 1 60); do
  if ! pgrep -f "${V}serve" >/dev/null 2>&1 && [ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)" = 0 ]; then break; fi
  sleep 30
done
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is still alive 30 min after the marker; not launching $NEXT"; exit 1; fi
say "launching $NEXT $ARG"
setsid nohup bash "$NEXT" $ARG > /dev/null 2>&1 &
exit 0
