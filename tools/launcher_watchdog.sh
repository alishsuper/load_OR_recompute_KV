#!/bin/bash
# KEEP AN ARMED LAUNCHER ARMED (2026-09-22, 23:45).
#
# WHY. Tonight's chain is pilot -> merge the term timers -> the GPU-load sweep, and each stage waits for the previous stage's
# MARKER. At 23:39 a routine check found `scripts/gated_t113_merge.sh` simply gone: logs/t113_merge.log did not exist at all, so
# it had not merely exited, it had never written its first line since being started. Its most likely end is the one I watched
# happen to the SMART archiver an hour earlier -- a detached process dying with the shell task that spawned it. Nothing noticed,
# because a launcher that is waiting and a launcher that is dead look identical from outside: both are silent. The sweep would
# have waited twelve hours for a marker nobody was left to write, and the night would have been lost with no alert.
#
# WHAT IT DOES. Every 60 s, for each (script, marker-file, marker-string) it is given: if the marker is already written, stop
# watching that one -- its job is done. Otherwise, if no process is running that script, start it again, detached, and say so.
#
# WHY THIS IS SAFE TO RESTART. It restarts a LAUNCHER, never an arm. Every launcher here is written to be re-runnable: it waits
# for its predecessor's marker, then re-checks holds, alerts, a clean tree and a quiet box immediately before acting, and
# refuses rather than guesses. Starting a second copy is prevented by the process check; starting a copy after the work is done
# is prevented by the marker check. It will not restart anything once logs/ARM_ALERT or its own hold marker exists, because at
# that point a human has to look.
#
# TESTING THIS FILE. The watch list is overridable with RLKV_WATCHDOG_LIST (entries separated by ";"), and the test MUST use it
# with script names that cannot match production. Writing the test against the real names cost the chain twice on 09-22: a bare
# `pkill -f "bash scripts/gated_t113_merge.sh"` in a throwaway directory matches the REAL launcher, because pkill -f reads every
# process's whole command line and does not care which directory you are standing in. Kill by PID in tests, never by pattern
# (09-06, exit 144).
#
# Usage: tools/launcher_watchdog.sh [period_s]     (the watch list is below, edited per chain)
set -u
cd "$(dirname "$0")/.." || exit 1
PERIOD=${1:-60}
LOG=logs/launcher_watchdog.log
say() { echo "$(date '+%m-%d %H:%M:%S') [wd] $*" >> "$LOG"; }

# script | marker file | marker string that means "this launcher's work is finished, stop watching"
if [ -n "${RLKV_WATCHDOG_LIST:-}" ]; then
  IFS=';' read -r -a WATCH <<< "$RLKV_WATCHDOG_LIST"
else
  WATCH=(
    "scripts/gated_t113_merge.sh|logs/t113_merge.log|=== T113 MERGED"
    "scripts/gated_t114_launch.sh|logs/t114_launch.log|=== T114 FINISHED"
    "scripts/gated_t115_launch.sh|logs/t115_launch.log|=== T115 FINISHED"
    "scripts/gated_t114b_launch.sh|logs/t114b_launch.log|=== T114B FINISHED"
    "scripts/gated_t126_launch.sh|logs/t126_launch.log|=== T126 FINISHED"
    "scripts/gated_t117_merge.sh|logs/t117_merge.log|=== T117 MERGED"
    "scripts/gated_t118_launch.sh|logs/t118_launch.log|=== T118 FINISHED"
    "scripts/gated_t127_launch.sh|logs/t127_launch.log|=== T127 FINISHED"
    "scripts/gated_t128_launch.sh|logs/t128_launch.log|=== T128 FINISHED"
    "scripts/gated_t129_launch.sh|logs/t129_launch.log|=== T129 FINISHED"
    "scripts/gated_t130_launch.sh|logs/t130_launch.log|=== T130 FINISHED"
    "scripts/gated_t131_launch.sh|logs/t131_launch.log|=== T131 FINISHED"
    "scripts/gated_t215_launch.sh|logs/t215_launch.log|=== T215 FINISHED"   # 11-02 night: the offline-estimate rule, three models, both loads (the user: "let's run overnight")
    "scripts/gated_t216_launch.sh|logs/t216_launch.log|=== T216 FINISHED"   # 11-03 night: D, the shared drive at up to 16
    "scripts/gated_t217_launch.sh|logs/t217_launch.log|=== T217 FINISHED"   # 11-04 morning: A, mixed hit lengths
    "scripts/gated_t220_launch.sh|logs/t220_launch.log|=== T220 FINISHED"   # 11-03 night: P, the shared host pilot (six arms)
    "scripts/gated_t219_launch.sh|logs/t219_launch.log|=== T219 FINISHED"   # 11-04: decision 1 against the three baselines on the shared drive
    "scripts/gated_t221_launch.sh|logs/t221_launch.log|=== T221 FINISHED"   # 11-04: P', P's second run + decision 2 with the CPU-room check (after B)
    "scripts/gated_t222_launch.sh|logs/t222_launch.log|=== T222 FINISHED"   # 11-04: H, P at up to 32 (pilot picks the tier; after T221)
    "scripts/gated_t225_launch.sh|logs/t225_launch.log|=== T225 FINISHED"   # 11-04: Q, H on Qwen2.5 with long hits (after H)
    "scripts/gated_t226_launch.sh|logs/t226_launch.log|=== T226 FINISHED"   # 11-05: the re-run of T221's gated arm (after Q)
    "scripts/gated_t227_launch.sh|logs/t227_launch.log|=== T227 FINISHED"   # 11-05: the re-run of H's voided gated arm (after H, before Q)
    "scripts/gated_t223_launch.sh|logs/t223_launch.log|=== T223 FINISHED"   # 11-05: L, B on Llama-2 for slide 16_2 (the user: to complete goal 2)
    "scripts/gated_t228_launch.sh|logs/t228_launch.log|=== T228 FINISHED"   # 11-05: P2, E at up to 16 (after L, before Q)
    "scripts/gated_t230_launch.sh|logs/t230_launch.log|=== T230 FINISHED"   # 11-06: C', never-load at 16 and 32 for slide 17_2 (after P2)
    "scripts/gated_t229_launch.sh|logs/t229_launch.log|=== T229 FINISHED"   # 11-06: Q3, P2's design on Qwen3-8B (after T232, last in the chain)
    "scripts/gated_t231_launch.sh|logs/t231_launch.log|=== T231 FINISHED"   # 11-06: L31, P2's design on Llama-3.1-8B (after T230)
    "scripts/gated_t232_launch.sh|logs/t232_launch.log|=== T232 FINISHED"   # 11-06: Q14, P2's design on Qwen3-14B (after T231)
    "scripts/gated_t235_launch.sh|logs/t235_launch.log|=== T235 FINISHED"   # 11-07: E2 on Llama-3.1, six arms (after T232; the user: "I like this plan")
    "scripts/gated_t233_launch.sh|logs/t233_launch.log|=== T233 FINISHED"   # 11-07: E2, the drive gate v2 on Llama-3, six arms (after T235, before T229)
    "scripts/gated_t241_launch.sh|logs/t241_launch.log|=== T241 FINISHED"   # 11-11: HW, the heavy decoupled-writer pilot (after T240; HELD by logs/T241_HOLD until the user's word, logs/T241_GO)
    "scripts/gated_t242_launch.sh|logs/t242_launch.log|=== T242 FINISHED"   # 11-11: CW, the clock writer (after T241; HELD by logs/T242_HOLD until the user's word, logs/T242_GO)
    "scripts/gated_t240_launch.sh|logs/t240_launch.log|=== T240 FINISHED"   # 11-10: PR, plain preload against the throughput rule (after T239; runs only if T239 did not refute the fix)
    "scripts/gated_t239_launch.sh|logs/t239_launch.log|=== T239 FINISHED"   # 11-10: RN, decision 1 at the current rate (HELD by logs/T239_HOLD until the user's go)
    "scripts/gated_t238_launch.sh|logs/t238_launch.log|=== T238 FINISHED"   # 11-10: FW, the fixed-writer pilot on Llama-3.1 (the user: "go ahead")
    "scripts/gated_t237_launch.sh|logs/t237_launch.log|=== T237 FINISHED"   # 11-08: H31, P2's nine arms on Llama-3.1-8B at up to 32 (after T236; the user: "yes to llama-3.1 at 32")
    "scripts/gated_t236_launch.sh|logs/t236_launch.log|=== T236 FINISHED"   # 11-08: Q14*, Qwen3-14B's second session (after T229; the user: "go"); G3 (T234) left the chain, planned
  )
fi

say "up (period ${PERIOD}s), watching ${#WATCH[@]} launcher(s)"
while true; do
  if [ -f logs/LAUNCHER_WATCHDOG_HOLD ]; then sleep "$PERIOD"; continue; fi
  LIVE=0
  for spec in "${WATCH[@]}"; do
    SCRIPT=${spec%%|*}; REST=${spec#*|}; MARKFILE=${REST%%|*}; MARK=${REST#*|}
    # done? then this one is finished, not missing
    grep -q "$MARK" "$MARKFILE" 2>/dev/null && continue
    # a launcher that REFUSED wrote why; restarting it would only make it refuse again, and loudly
    grep -qE "=== [A-Z0-9]+ (NOT MERGED|NOT RUN|REFUSED)" "$MARKFILE" 2>/dev/null && continue
    LIVE=$((LIVE+1))
    pgrep -f "bash $SCRIPT" >/dev/null 2>&1 && continue
    if [ -f logs/ARM_ALERT ]; then
      say "$SCRIPT is not running and its marker is unwritten, but logs/ARM_ALERT is present -- NOT restarting: $(head -c 120 logs/ARM_ALERT)"
      continue
    fi
    say "RESTARTING $SCRIPT: no process, no marker in $MARKFILE, no alert"
    nohup setsid bash "$SCRIPT" >/dev/null 2>&1 </dev/null &
    disown 2>/dev/null
    sleep 5
    if pgrep -f "bash $SCRIPT" >/dev/null 2>&1; then say "  $SCRIPT is up again"; else say "  $SCRIPT DID NOT COME UP -- a human has to look"; fi
  done
  # NEVER exit when nothing is currently watched. 09-23: this stood down three times in one day -- each time a launcher had
  # just written a terminal marker (a refusal, or FINISHED after a stop) seconds before that launcher's log was rotated and
  # the launcher relaunched. Every one of those relaunches ran unguarded. A launcher with a rotated log is a launcher to watch.
  if [ "$LIVE" = "0" ]; then
    [ "${IDLE_SAID:-0}" = 0 ] && say "every watched launcher has written its marker; nothing to watch right now, still polling"
    IDLE_SAID=1
  else
    IDLE_SAID=0
  fi
  sleep "$PERIOD"
done
