#!/bin/bash
# MEMORY WATCHDOG — last line of defence for a SHARED machine.
#
# WHY. On 08-24, LMCACHE_MAX_LOCAL_CPU_SIZE=65 was applied PER WORKER; with TP=2 that asked
# for 130 GB of PINNED host memory on a 188 GB box. Pinned pages cannot be swapped or
# reclaimed, so the kernel could not recover: every process stalled in D-state, the machine
# stopped responding (twice), and a labmate had to reboot it. Nothing of ours noticed,
# because our scripts were themselves stuck.
#
# This guard runs OUTSIDE the experiment chain and watches the one number that matters:
# MemAvailable. Below the floor it SIGKILLs the whole vLLM family immediately and records
# why. It is deliberately dumb -- no parsing of our own logs, no dependence on the chain
# being healthy -- because the failure it guards against is "everything else is wedged".
#
# Usage: scripts/mem_guard.sh [floor_GB] [poll_seconds]
# 09-09 AUDIT: the bare literal matched any process merely NAMING an engine or client -- including every
# health check on this box. In a pgrep that invents a phantom engine; in a pkill it SIGKILLs a stranger.
# One bracketed character matches the real process and never a command that talks about it.
set -u
cd "$(dirname "$0")/.."
FLOOR_GB=${1:-30}
POLL=${2:-5}
LOG=logs/mem_guard.log
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> $LOG; }
say "mem_guard start: floor=${FLOOR_GB}GB poll=${POLL}s (kills vLLM below the floor)"
LOW=0
while true; do
  AVAIL_KB=$(awk '/MemAvailable/{print $2}' /proc/meminfo)
  AVAIL_GB=$((AVAIL_KB / 1024 / 1024))
  if [ "$AVAIL_GB" -lt "$FLOOR_GB" ]; then
    LOW=$((LOW+1))
    say "LOW MEMORY: ${AVAIL_GB}GB available (floor ${FLOOR_GB}GB), strike $LOW"
    # Two consecutive strikes = act. One sample could be a transient during allocation.
    if [ "$LOW" -ge 2 ]; then
      say "KILLING vLLM family to protect the machine"
      say "  top consumers: $(ps -eo rss,comm --sort=-rss | head -4 | tr '\n' '|')"
      pkill -9 -f 'vll[m] serv[e]'          2>/dev/null
      pkill -9 -f 'VLLM::EngineCor[e]'    2>/dev/null
      pkill -9 -f 'VLLM::Worke[r]'        2>/dev/null
      pkill -9 -f 'bench_clien[t].py'     2>/dev/null
      sleep 30
      say "  after kill: $(awk '/MemAvailable/{printf "%d", $2/1024/1024}' /proc/meminfo)GB available"
      LOW=0
    fi
  else
    LOW=0
  fi
  sleep "$POLL"
done
