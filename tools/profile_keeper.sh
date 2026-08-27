#!/bin/bash
# POWER-PROFILE KEEPER — holds the CPU power profile at one value across every runner.
#
# WHY. The drift A/B (08-27 23:17) named CPU power state as the variable behind the 3,710 ms
# drift: power-saver raised the SSD-lookup wait 1.58x (9.3 -> 14.7 s/lookup), reproducing the
# slow boot's 14.3. The pre-registered mapping pins `performance` for every arm from here on.
# But the runners already parked (claim1_pair_v9, gate_pair_llama, ctx_sweep) restore
# `balanced` in their exit traps, and the others (lmcache_set, llama3_pair, gate_pair_qwen,
# ol375_pair) never set it -- so without this, Friday's arms would alternate between profiles.
# Editing a parked runner while bash is executing it is the hazard we avoid; this keeper
# re-asserts the pinned profile instead, within POLL seconds of any change.
#
# It is a guard: it only ever calls `powerprofilesctl set`, which the scoped sudoers rule
# allows. Stop it (TERM by pid) before any experiment that must run at another profile.
#
# Usage: profile_keeper.sh [profile=performance] [poll_s=30]     -> logs/profile_keeper.log
set -u
WANT=${1:-performance}; POLL=${2:-30}
cd /home/alisher/RL_KV
LOG=logs/profile_keeper.log
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> $LOG; }
say "keeper start: pin=$WANT poll=${POLL}s"
while true; do
  CUR=$(powerprofilesctl get 2>/dev/null)
  if [ -n "$CUR" ] && [ "$CUR" != "$WANT" ]; then
    if sudo -n powerprofilesctl set "$WANT" 2>>$LOG; then
      say "re-pinned: was $CUR -> $WANT (epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null))"
    else
      say "FAILED to set $WANT (sudo?)"
    fi
  fi
  sleep "$POLL"
done
