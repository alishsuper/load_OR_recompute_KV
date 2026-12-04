#!/bin/bash
# 08-28 04:40: detection is ANCHORED to the guard's own argv ('^bash scripts/x.sh <digit>') so a
# CALLING shell whose argv merely mentions the guard's name cannot be mistaken for the guard -- on 08-28 04:33 that mistake left
# arm_health DEAD for 8 minutes while guards_up reported it running. arm_health takes SIX args
# (the sixth is the never-ready budget in minutes); the fifth-only form was a second defect.
# Ensure the protective daemons are running. Idempotent: safe to call any time, and from
# an @reboot cron entry -- both watchdogs are session-independent but do NOT survive a
# reboot, and the box rebooted twice on 08-24.
cd "$(dirname "$0")/.."
pgrep -f '^(/bin/)?bash scripts/mem_guard\.sh [0-9]'      >/dev/null || { setsid nohup scripts/mem_guard.sh 30 5 >/dev/null 2>&1 </dev/null & }
pgrep -f '^(/bin/)?bash scripts/chain_watchdog\.sh [0-9]' >/dev/null || { setsid nohup scripts/chain_watchdog.sh 120 3 >/dev/null 2>&1 </dev/null & }
pgrep -f '^(/bin/)?bash scripts/arm_health\.sh [0-9]'      >/dev/null || { setsid nohup scripts/arm_health.sh 120 4 5 100 20 25 >/dev/null 2>&1 </dev/null & }
pgrep -f '^(/bin/)?bash scripts/wait_watch\.sh [0-9]'      >/dev/null || { setsid nohup scripts/wait_watch.sh 120 auto 1200 auto >/dev/null 2>&1 </dev/null & echo "started wait_watch"; }
pgrep -f '^(/bin/)?bash tools/guards/engine_start_watchdog\.sh' >/dev/null || { setsid nohup tools/guards/engine_start_watchdog.sh 900 30 >/dev/null 2>&1 </dev/null & echo "started engine_start_watchdog"; }
sleep 1
echo "wait_watch: $(pgrep -cf '^(/bin/)?bash scripts/wait_watch\.sh [0-9]') | " "mem_guard: $(pgrep -cf '^(/bin/)?bash scripts/mem_guard\.sh [0-9]') | chain_watchdog: $(pgrep -cf '^(/bin/)?bash scripts/chain_watchdog\.sh [0-9]') | arm_health: $(pgrep -cf '^(/bin/)?bash scripts/arm_health\.sh [0-9]')"
