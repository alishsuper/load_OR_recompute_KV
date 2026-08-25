#!/bin/bash
# ARM HEALTH WATCHER — catches a SICK arm, which neither existing guard sees.
#
# THE GAP IT FILLS. mem_guard watches the machine; chain_watchdog watches whether a chain
# script and an engine exist. Neither noticed on 08-25 03:30 when lm_disk's EngineCore died
# mid-run: the chain script was alive, bench_client was alive (hanging on a dead server),
# so everything "looked" healthy while the arm produced nothing for 9 minutes and then
# banked 4,800 rows of which only 1,051 were usable. The signature of that failure is
# PROGRESS STOPPING, not a process disappearing -- so this watcher keys on progress.
#
# Checks every POLL seconds, and alerts (logs/ARM_ALERT + loud log line) on:
#   STALLED   an engine is up but the newest partial has not grown for STALL_N checks
#   DEGRADED  the current arm's error fraction exceeds ERR_PCT
#   DISK LOW  root free space below DISK_GB (the LMCache disk tier ate 639 GB on 08-25)
#   SHM LOW   /dev/shm free below SHM_GB (leaked mmap files after a killed engine)
# It never kills anything: diagnosis is a human decision. Blind action is what wedged the
# box twice on 08-24.
set -u
cd /home/alisher/RL_KV
POLL=${1:-120}; STALL_N=${2:-4}; ERR_PCT=${3:-5}; DISK_GB=${4:-100}; SHM_GB=${5:-20}
LOG=logs/arm_health.log
FLAG=logs/ARM_ALERT
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> $LOG; }

newest_partial() { ls -t results/prefetch_ceiling/*.json.partial.json 2>/dev/null | head -1; }
rows_of() { [ -f "$1" ] && grep -o '"index"' "$1" 2>/dev/null | wc -l || echo 0; }

say "arm_health start (poll=${POLL}s stall=${STALL_N} err>${ERR_PCT}% disk<${DISK_GB}G shm<${SHM_GB}G)"
LAST_FILE=""; LAST_ROWS=-1; STALL=0
while true; do
  P=$(newest_partial)
  ENGINE=$(pgrep -f 'vllm serve' 2>/dev/null | wc -l)

  # --- STALLED: engine up, partial not growing -------------------------------
  if [ -n "$P" ] && [ "$ENGINE" -gt 0 ]; then
    R=$(rows_of "$P")
    if [ "$P" = "$LAST_FILE" ] && [ "$R" = "$LAST_ROWS" ]; then
      STALL=$((STALL+1))
      if [ "$STALL" -eq "$STALL_N" ]; then
        say "=== STALLED: $(basename $P) stuck at ${R} rows for $((STALL_N*POLL/60)) min while an engine is running ==="
        say "  engine 200-OK count: $(grep -c '200 OK' logs/serve_*$(basename $P .json.partial.json)*.log 2>/dev/null | head -1)"
        say "  last engine error: $(grep -ihE 'error|failed' logs/serve_*.log 2>/dev/null | tail -1 | cut -c1-120)"
        say "  ACTION: check whether EngineCore died and the client is hanging (08-25 03:30 pattern)"
        echo "STALLED $(basename $P) at $R rows $(date '+%m-%d %H:%M')" > $FLAG
      fi
    else
      [ "$STALL" -ge "$STALL_N" ] && { say "progress resumed on $(basename $P) ($R rows)"; rm -f $FLAG; }
      STALL=0
    fi
    LAST_FILE=$P; LAST_ROWS=$R

    # --- DEGRADED: error fraction climbing ------------------------------------
    ERRS=$(grep -o '"error": *"' "$P" 2>/dev/null | wc -l)
    if [ "$R" -gt 200 ] && [ "$ERRS" -gt 0 ]; then
      PCT=$((ERRS * 100 / R))
      if [ "$PCT" -ge "$ERR_PCT" ]; then
        say "=== DEGRADED: $(basename $P) has ${ERRS}/${R} errors (${PCT}%) ==="
        echo "DEGRADED $(basename $P) ${PCT}% errors $(date '+%m-%d %H:%M')" > $FLAG
      fi
    fi
  fi

  # --- resource floors --------------------------------------------------------
  DFREE=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
  [ "$DFREE" -lt "$DISK_GB" ] && { say "=== DISK LOW: ${DFREE}G free on / (floor ${DISK_GB}G) ==="; echo "DISK_LOW ${DFREE}G $(date '+%m-%d %H:%M')" > $FLAG; }
  SFREE=$(df -BG --output=avail /dev/shm | tail -1 | tr -dc '0-9')
  [ "$SFREE" -lt "$SHM_GB" ] && { say "=== SHM LOW: ${SFREE}G free on /dev/shm (floor ${SHM_GB}G) ==="; echo "SHM_LOW ${SFREE}G $(date '+%m-%d %H:%M')" > $FLAG; }

  sleep "$POLL"
done
