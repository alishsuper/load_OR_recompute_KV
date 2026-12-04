#!/bin/bash
# ENGINE START WATCHDOG — kills an engine that came up wedged, so the runner's retry can take over.
#
# WHY (09-01 23:05, before an unattended 15 h chain). vLLM 0.26's shm_broadcast has a lost-wakeup
# race that wedges TP=2 init during the cudagraph-capture command broadcast: rank 0 captures, rank 1
# never sees the command (py-spy'd 2026-08-15). It hits roughly one start in four.
#
# run_baseline.sh's readiness loop handles the server DYING but not the server HANGING:
#     until curl .../health; do  if ! kill -0 $SRV; then exit 1; fi;  sleep 5;  done
# A wedged engine is alive and never healthy, so that loop spins forever and the runner waits with
# it. With four engine starts queued tonight that is a ~68% chance of losing the night.
#
# This watchdog never touches the serving path. It kills only an engine that has been ALIVE and
# UNHEALTHY past the deadline; run_baseline then sees `kill -0` fail, prints SERVER DIED, exits 1,
# and the runner's run_guarded retries the arm. A healthy engine is never touched, and a slow start
# is not a wedged one -- the deadline is generous.
#
# Usage: engine_start_watchdog.sh [deadline_s=900] [poll_s=30]
set -u
cd "$(dirname "$0")/../.."
DEADLINE=${1:-900}; POLL=${2:-30}
LOG=${ENGINE_WD_LOG:-logs/engine_start_watchdog.log}
# 09-02: overridable so a TEST cannot write into the production alert file. The first test run did,
# and a stale monitor reported ENGINE_WEDGED on port 50231 — an ephemeral test port, age 1s — which
# read exactly like a real incident for a minute. A guard that can be forged by its own test is a
# guard you stop trusting.
FLAG=${ENGINE_WD_FLAG:-logs/ARM_ALERT}
say() { echo "$(date +'%m-%d %H:%M:%S') $*" >> "$LOG"; }
say "watchdog up (deadline ${DEADLINE}s, poll ${POLL}s)"
declare -A SEEN_HEALTHY
while true; do
  # bracketed literal: this script's own text must never match the pattern it greps for
  for PID in $(pgrep -f 'vll[m] serv[e]' 2>/dev/null); do
    PORT=$(tr '\0' ' ' < /proc/$PID/cmdline 2>/dev/null | grep -oE '\-\-port [0-9]+' | awk '{print $2}')
    [ -n "$PORT" ] || continue
    AGE=$(ps -o etimes= -p "$PID" 2>/dev/null | tr -d ' ')
    [ -n "$AGE" ] || continue
    if curl -s --max-time 3 "http://localhost:$PORT/health" >/dev/null 2>&1; then
      [ -z "${SEEN_HEALTHY[$PID]:-}" ] && { SEEN_HEALTHY[$PID]=1; say "pid $PID port $PORT healthy after ${AGE}s"; }
      continue
    fi
    # alive, not healthy. Only act past the deadline, and only if it was never healthy.
    if [ -z "${SEEN_HEALTHY[$PID]:-}" ] && [ "$AGE" -gt "$DEADLINE" ]; then
      say "WEDGED START: pid $PID port $PORT alive ${AGE}s and never healthy (> ${DEADLINE}s) — SIGTERM so the runner can retry"
      echo "ENGINE_WEDGED $(date '+%m-%d %H:%M') pid=$PID port=$PORT age=${AGE}s — killed so run_baseline exits and the arm retries" >> "$FLAG"
      kill -TERM "$PID" 2>/dev/null
      sleep 30
      kill -0 "$PID" 2>/dev/null && { say "pid $PID still up after SIGTERM; leaving it — a human should look"; }
    fi
  done
  sleep "$POLL"
done
