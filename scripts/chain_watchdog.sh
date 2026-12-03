#!/bin/bash
# CHAIN WATCHDOG — detects a DEAD or STALLED experiment chain.
#
# WHY. The memory guards protect the machine; nothing watched whether the experiment was
# still running. On 08-24 the LMCache smoke test failed at 23:40 and the box then sat idle
# until 00:09 -- 28 minutes of a shared GPU wasted, invisible until someone asked. Earlier
# the same night, 4 h were lost the same way. The loss is never the failure itself; it is
# the silence afterwards.
#
# WHAT IT DOES. Every 2 min it asks two questions:
#   1. is any chain script alive?        (lmcache_probe / byte_dose / openloop_gate / fetch_gate)
#   2. is the GPU doing anything?        (a vllm serve process)
# If neither, for 3 consecutive checks (~6 min), it writes a loud IDLE record with the last
# lines of every chain log, so the next status check surfaces it immediately.
#
# It deliberately does NOT auto-restart. Blindly restarting a failing arm is what wedged
# the box a second time on 08-24; a human (or Claude) decides what to relaunch.
set -u
cd "$(dirname "$0")/.."
POLL=${1:-120}
STRIKES=${2:-3}
LOG=logs/chain_watchdog.log
FLAG=logs/CHAIN_IDLE          # presence of this file = chain is down, check it
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> $LOG; }
say "chain_watchdog start (poll=${POLL}s, alert after ${STRIKES} idle checks)"
IDLE=0; BEAT=0
while true; do
  # `pgrep -c` PRINTS 0 and EXITS 1 when nothing matches, so `|| echo 0` appended a
  # SECOND zero: CHAIN became "0\\n0", the -eq test errored, and the idle branch was
  # never taken. That is why 3h19m of idle GPU went unflagged on 08-25 06:52-10:11.
  # Count with pgrep | wc -l, which always yields exactly one integer.
  # Every runner that writes a *_chain.log. A runner parked on a marker or in its 5-minute
  # quiet wait IS the chain being alive: on 08-27 21:14 the watchdog flagged CHAIN IDLE in the
  # middle of drift_ab's designed quiet wait because this list did not know the new runners.
  # tests/test_chain_watchdog.py fails when a runner is added without being listed here.
  # Generic: any runner launched as `bash scripts/<name>.sh` or `bash experiments/<what>/<name>.sh` (12-03), minus the guards themselves. A
  # hand-kept list went stale the day it was written (30 runners missing on 08-27).
  # 09-09: ENGINE used the bare literal 'vllm serve', so it matched ANY process whose command line merely mentions
  # it -- including every Claude health check that greps for an engine. A phantom engine resets the idle counter,
  # which is why an hour of idle GPU (15:44-16:46) went unflagged and the user noticed before the watchdog did.
  # The bracket form matches a real engine and never a command that names one; it is what the rest of the tree uses.
  CHAIN=$(pgrep -af 'bash (scripts|experiments/[a-z0-9_]+)/[a-z0-9_]+\.sh' 2>/dev/null | grep -vcE 'chain_watchdog|mem_guard|arm_health|guards_up')
  ENGINE=$(pgrep -f 'vll[m] serv[e]' 2>/dev/null | wc -l)
  if [ "$CHAIN" -eq 0 ] && [ "$ENGINE" -eq 0 ]; then
    IDLE=$((IDLE+1))
    if [ "$IDLE" -eq "$STRIKES" ]; then
      say "=== CHAIN IDLE: no experiment script and no engine for $((STRIKES*POLL/60)) min ==="
      for f in $(ls -t logs/*_chain.log 2>/dev/null | head -6); do
        [ -f "$f" ] && say "  $(basename $f): $(tail -1 $f | cut -c1-100)"
      done
      say "  GPUs: $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr '\n' ' ')"
      say "  ACTION NEEDED: nothing is running. Decide what to relaunch (no auto-restart by design)."
      date '+%m-%d %H:%M:%S' > $FLAG
    fi
  else
    if [ "$IDLE" -ge "$STRIKES" ]; then say "chain alive again (chain=$CHAIN engine=$ENGINE)"; rm -f $FLAG; fi
    IDLE=0
  fi
  # 09-09: a watchdog that is silent while healthy cannot be told apart from a wedged one. Working out whether this
  # loop was even running took process archaeology -- /proc wchan and watching the sleep child change. One line an
  # hour costs nothing and makes liveness readable straight from the log.
  BEAT=$((BEAT+1))
  if [ $((BEAT % (3600 / POLL) )) -eq 0 ]; then say "alive (chain=$CHAIN engine=$ENGINE idle_strikes=$IDLE)"; fi
  sleep "$POLL"
done
