#!/bin/bash
# Ensure the protective daemons are running. Idempotent: safe to call any time, and from
# an @reboot cron entry -- both watchdogs are session-independent but do NOT survive a
# reboot, and the box rebooted twice on 08-24.
cd /home/alisher/RL_KV
pgrep -f 'scripts/mem_guard.sh'      >/dev/null || { setsid nohup scripts/mem_guard.sh 30 5 >/dev/null 2>&1 </dev/null & }
pgrep -f 'scripts/chain_watchdog.sh' >/dev/null || { setsid nohup scripts/chain_watchdog.sh 120 3 >/dev/null 2>&1 </dev/null & }
pgrep -f 'scripts/arm_health.sh'      >/dev/null || { setsid nohup scripts/arm_health.sh 120 4 5 100 20 >/dev/null 2>&1 </dev/null & }
sleep 1
echo "mem_guard: $(pgrep -cf 'scripts/mem_guard.sh') | chain_watchdog: $(pgrep -cf 'scripts/chain_watchdog.sh') | arm_health: $(pgrep -cf 'scripts/arm_health.sh')"
