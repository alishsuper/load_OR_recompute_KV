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
# 09-03 23:30: a STALE marker from an earlier run of the same chain must not fire the launch (T44's FAILED line
# would have started T29 beside T34b). Only a marker written AFTER this waiter started counts: remember the
# line count now and look past it; a relaunch truncates the log, which resets the baseline to 0.
BASE=$( [ -f "$PREV" ] && wc -l < "$PREV" || echo 0 )
say "waiting for '$PAT' in $PREV (past line $BASE), then launching $NEXT $ARG"
while true; do
  if [ -f "$PREV" ]; then
    N=$(wc -l < "$PREV"); [ "$N" -lt "$BASE" ] && BASE=0
    tail -n +$((BASE+1)) "$PREV" | grep -qE "$PAT" && break
  fi
  sleep 60
done
say "marker seen: $(tail -n +$((BASE+1)) "$PREV" | grep -E "$PAT" | tail -1 | cut -c1-100)"
for i in $(seq 1 60); do
  if ! pgrep -f "${V}serve" >/dev/null 2>&1 && [ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)" = 0 ]; then break; fi
  sleep 30
done
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is still alive 30 min after the marker; not launching $NEXT"; exit 1; fi
# 09-09: gate the launch. The chain was stopped on 09-08 after seven consecutive start failures, and re-arming it
# is only defensible if something checks the box before handing it over. tools/chain_gate.sh refuses on a host that
# still shows DMA mapping failures or an Xid, on a tier without room for the arms, or with a foreign GPU tenant --
# and warns when the tree is dirty, which stamps the coming arms "not reproducible".
if ! tools/chain_gate.sh "$NEXT" "$ARG" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: not launching $NEXT $ARG (see the gate's lines above)"
  echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') $NEXT $ARG" > logs/ARM_ALERT
  exit 1
fi
say "launching $NEXT $ARG"
setsid nohup bash "$NEXT" $ARG > /dev/null 2>&1 &
exit 0
