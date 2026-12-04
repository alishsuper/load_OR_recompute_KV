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
# It never relaunches anything: diagnosis is a human decision. Blind action is what wedged the
# box twice on 08-24. ONE protective exception since 08-28: at the DISK floor it ends the bench
# client (the runner's own teardown path), because a writer filling the OS disk gives no time
# for a human -- stock_dram wrote 42 GB/min. Never the engine, never a restart.
# 09-09 AUDIT: the bare literal matched any process merely NAMING an engine or client -- including every
# health check on this box. In a pgrep that invents a phantom engine; in a pkill it SIGKILLs a stranger.
# One bracketed character matches the real process and never a command that talks about it.
set -u
cd "$(dirname "$0")/.."
POLL=${1:-120}; STALL_N=${2:-4}; ERR_PCT=${3:-5}; DISK_GB=${4:-100}; SHM_GB=${5:-20}
READY_MIN=${6:-25}   # minutes an engine may take to report startup-complete
LOG=logs/arm_health.log
FLAG=logs/ARM_ALERT
HOLD=logs/.arm_health_orphan_hold   # 09-06 18:44: the test suite's fake client (tests/test_orphaned_client_check.py) tripped the
                                    # LIVE guard into an ORPHANED_CLIENT alert; the test raises this hold while its fake runs.
                                    # Honoured only while younger than 10 min, so a forgotten hold cannot blind the guard.
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> $LOG; }

# A partial whose FINAL .json exists belongs to a COMPLETED arm -- it stopped growing
# because the arm finished, not because it hung. Skipping those fixes the false STALLED
# alert of 08-26 05:43, which fired on q_tp2_byp (4800/4800, banked 13 min earlier) while
# the next arm's engine was starting. Third guard defect this week, same root shape as the
# chain_watchdog counting bug: the detector keyed on a proxy (file not growing) instead of
# the condition it means to catch (an arm that should be progressing and is not).
# A partial is only the CURRENT arm if (a) its final .json does not exist -- otherwise the
# arm completed and the file stopped growing for a good reason -- and (b) it was written
# recently. Without (a) the watcher flagged the just-finished q_tp2_byp as STALLED on
# 08-26 05:43; without (b) it would latch onto abandoned partials forever (cap_none's is
# from 08-18, 7 days stale). Same root shape as the chain_watchdog counting bug: key on the
# condition you mean to catch, not on a proxy.
newest_partial() {
  local now=$(date +%s)
  for f in $(ls -t results/prefetch_ceiling/*.json.partial.json 2>/dev/null); do
    [ -s "${f%.partial.json}" ] && continue                       # completed arm
    [ $(( (now - $(stat -c %Y "$f")) / 60 )) -gt 30 ] && continue # abandoned/stale
    echo "$f"; return
  done
}
rows_of() { [ -f "$1" ] && grep -o '"index"' "$1" 2>/dev/null | wc -l || echo 0; }

say "arm_health start (poll=${POLL}s stall=${STALL_N} err>${ERR_PCT}% disk<${DISK_GB}G shm<${SHM_GB}G ready<${READY_MIN}m)"
LAST_FILE=""; LAST_ROWS=-1; LAST_OK=-1; STALL=0
while true; do
  P=$(newest_partial)
  ENGINE=$(pgrep -f 'vll[m] serv[e]' 2>/dev/null | wc -l)

  # --- STALLED: engine up, partial not growing -------------------------------
  if [ -n "$P" ] && [ "$ENGINE" -gt 0 ]; then
    R=$(rows_of "$P")
    # Second progress signal (08-28 08:07): the partial is checkpointed every 200 requests,
    # ~7 min at 0.5 req/s -- inside the 8-min stall window -- so a slow stretch tripped a false
    # STALLED on a healthy gated_g9 (partial advanced 7 s after the alert). The engine's 200-OK
    # count moves with every completion; require BOTH to be flat before calling it a stall.
    OK=$(cat logs/serve_*$(basename "$P" .json.partial.json)*.log 2>/dev/null | grep -c '200 OK')
    if [ "$P" = "$LAST_FILE" ] && [ "$R" = "$LAST_ROWS" ] && [ "${OK:-0}" = "${LAST_OK:-x}" ]; then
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
    LAST_FILE=$P; LAST_ROWS=$R; LAST_OK=${OK:-0}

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

  # --- NEVER READY: an engine that should have come up and has not -------------
  # 08-26 09:35: bypass_low2's Worker_TP1 died in cudagraph capture (CUDA error:
  # invalid argument). EngineCore stayed alive spinning on the dead peer for 79
  # minutes. This watcher missed it because the STALLED arm above needs a
  # .partial.json, and none exists before the first request -- so when an arm never
  # starts at all, the entire block is skipped. Fourth guard defect this week with
  # the same shape: key on the CONDITION (an engine that should be ready and is
  # not), never on a proxy. Decision logic lives in tools/run/never_ready_check.sh so
  # it can be unit-tested (tests/test_never_ready_check.py).
  if [ "$ENGINE" -gt 0 ] && [ -z "$P" ]; then
    EPID=$(pgrep -f 'vll[m] serv[e]' 2>/dev/null | head -1)
    EUP=$(ps -o etimes= -p "${EPID:-0}" 2>/dev/null | tr -dc '0-9')
    SLOG=$(ls -t logs/serve_*.log 2>/dev/null | head -1)
    if [ -n "${EUP:-}" ] && [ -n "${SLOG:-}" ]; then
      VERDICT=$(tools/run/never_ready_check.sh "$SLOG" "$EUP" "$READY_MIN" 2>/dev/null)
      case "$VERDICT" in
        ALERT*)
          say "=== NEVER READY: $(basename $SLOG) -- ${VERDICT#ALERT } ==="
          say "  engine pid $EPID up $((EUP/60)) min, no startup-complete, no partial file"
          say "  ACTION: check for a dead Worker_TP; teardown must kill the SCRIPT first so"
          say "          the chain cannot write a false COMPLETE (08-26 11:00)"
          echo "NEVER_READY $(basename $SLOG) $(date '+%m-%d %H:%M')" > $FLAG ;;
      esac
    fi
  fi

  # --- ORPHANED CLIENT: engine dead, client still hanging ----------------------
  # 08-25 03:30 and again 08-26 23:50. The STALLED check above needs a partial to stop
  # growing for STALL_N polls (8 min) before it fires, and NEVER_READY only covers
  # engines that never started. Neither names the condition itself, which is cheap to
  # test directly: a client with nothing to talk to.
  if [ -f "$HOLD" ] && [ -n "$(find "$HOLD" -mmin -10 2>/dev/null)" ]; then VERDICT="OK held: $HOLD present (a test's fake client is expected)"
  else VERDICT=$(tools/run/orphaned_client_check.sh 2>/dev/null); fi
  case "$VERDICT" in
    ALERT*)
      say "=== ORPHANED CLIENT: ${VERDICT#ALERT } ==="
      say "  ACTION: the arm is dead but will not exit on its own. Kill the client so the"
      say "          runner returns, reap, then relaunch. Teardown kills the SCRIPT first."
      echo "ORPHANED_CLIENT $(date '+%m-%d %H:%M')" > $FLAG ;;
  esac

  # --- resource floors --------------------------------------------------------
  DFREE=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
  if [ "$DFREE" -lt "$DISK_GB" ]; then
    say "=== DISK LOW: ${DFREE}G free on / (floor ${DISK_GB}G) ==="; echo "DISK_LOW ${DFREE}G $(date '+%m-%d %H:%M')" > $FLAG
    # PROTECTIVE STOP (08-28 04:23): stock_dram's unbounded fs tier filled the OS disk at 42 GB/min;
    # a flag alone gives ~2 min of margin at that rate and a full root disk takes every runner,
    # the logs and git down with it. End the CLIENT (the runner's own teardown path) -- never the
    # engine directly, and never a relaunch. The arm surfaces as not banked.
    if pgrep -f 'bench_cl[i]ent.py' >/dev/null 2>&1; then
      pkill -TERM -f 'bench_cl[i]ent.py' && say "  PROTECTIVE STOP: ended the bench client at ${DFREE}G free (writer must stop before the disk fills)"
    fi
  fi
  SFREE=$(df -BG --output=avail /dev/shm | tail -1 | tr -dc '0-9')
  [ "$SFREE" -lt "$SHM_GB" ] && { say "=== SHM LOW: ${SFREE}G free on /dev/shm (floor ${SHM_GB}G) ==="; echo "SHM_LOW ${SFREE}G $(date '+%m-%d %H:%M')" > $FLAG; }

  sleep "$POLL"
done
