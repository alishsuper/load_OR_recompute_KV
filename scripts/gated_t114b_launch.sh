#!/bin/bash
# T114b LAUNCHER (2026-09-23) -- at T115's FINISHED marker, gate once and run the host-CPU pair (Llama-2, the anchor cell twice).
#
# WHY CHAINED HERE. T115's qwen session banks around 20:30 and T114b was registered for Thursday night: without this the box
# idles ~24 hours (user, 09-23 16:00: "pull t114b forward to tonight, chain it behind t115"). Everything after the hold is
# T115's launcher verbatim (tests/test_t114b_host_cpu.py diffs it): quiet box, alerts, clean tree, chain gate ONCE, the session.
# The hold (logs/T114B_HOLD) WAITS rather than refuses, as T115's does, so a commit landing at the marker cannot cost the night.
#
# THE KNOB IS MACHINE-WIDE: before gating, refuse if another user's process is busy on the host (hw_etiquette covers the GPUs;
# the power profile also slows a CPU job that is not ours, and the registration says another user's job INVALIDATES the session).
#
# NOT NAMED t114b_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t114b_launch.log
RUNNER=scripts/t114b_host_cpu.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t114b] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T114B NOT RUN: $1 ===" >> "$LOG"; echo "T114B_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T115's FINISHED marker"
TRIES=0
until grep -q "=== T115 FINISHED" logs/t115_launch.log 2>/dev/null; do
  if grep -qE "=== T115 NOT RUN" logs/t115_launch.log 2>/dev/null; then
    stop "T115 did not run: $(grep -E '=== T115 NOT RUN' logs/t115_launch.log | tail -1 | cut -c1-140)"
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 1440 ] && stop "a day and T115 never finished"
done
say "T115 finished: $(grep '=== T115 FINISHED' logs/t115_launch.log | tail -1)"
HELD=0
while [ -f logs/T114B_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T114B_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
FOREIGN=$(ps -eo user:20,pcpu,comm --no-headers | awk -v me="$(id -un)" '$1 != me && $1 != "root" && $1 !~ /^(systemd|message|_|nobody|daemon|www-data|colord|rtkit|avahi|polkitd|gdm|sshd|syslog|dbus)/ && $2 > 20.0 {print $1"/"$3"@"$2"%"}' | head -3 | tr '\n' ' ')
[ -z "$FOREIGN" ] || stop "another user's process is busy on the host ($FOREIGN) -- the power profile is machine-wide"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s)); an arm must stamp a clean tree"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree -- the merge did not carry it"

if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: T114b is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t114b host-cpu pair" > logs/ARM_ALERT
  echo "=== T114B NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; llama: performance then power-saver"

RC_ALL=0
for PHASE in llama; do
  [ -f logs/T114B_HOLD ] && { say "logs/T114B_HOLD appeared before $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session: $PHASE (the anchor cell under performance, then under power-saver with the keeper held; CPU tier only, timers on)"
  bash "$RUNNER" "$PHASE"; RC=$?
  say "session $PHASE: runner exit $RC; verdict in logs/t114b_host_cpu_h1${PHASE:0:1}_chain.log"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T114B FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
