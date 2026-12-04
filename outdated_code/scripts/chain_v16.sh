#!/bin/bash
# CHAIN v16 (09-01 20:15, user's ask: "no tasks after 2am") — T21 -> T27 -> T26, all on the Crucial.
#
# WHY THIS SHAPE. T30 is NOT in the chain: it is unbuilt (the zero-constant rule needs new
# serving-path code), and queueing an unbuilt experiment only idles the GPU differently.
#
# TWO RULES ENCODED HERE, both learned the hard way:
#   1. WAIT ON ARTEFACTS, NEVER ON PROCESS NAMES. A pgrep wait loop whose pattern appears in its own
#      command line matches itself and waits forever (09-01, the fifth self-match: a monitor sat for
#      30 minutes after its measurement had already finished). This waits on marker LINES in logs.
#   2. RE-VERIFY STATE BEFORE EACH ENGINE. A handover that trusts the previous step is how the
#      profile keeper voided the 08-28 recovery test. Each step clears the tier and checks the
#      substrate itself; the runners then check again.
#
# The 402 GB tier left by the previous experiment is what blocked T21's first launch attempt at
# 19:46 (the free-space guard refused, correctly), so the chain clears it between steps.
set -u
cd "$(dirname "$0")/.."
LOG=logs/chain_v16.log
say() { echo "$(date +'%m-%d %H:%M:%S') $*" >> $LOG; }
LOCK=logs/.chain_v16.lock
mkdir "$LOCK" 2>/dev/null || { say "duplicate chain_v16, exiting"; exit 0; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

# wait_marker <logfile> <extended-regex> <label> — polls an ARTEFACT, never a process name.
wait_marker() {
  local f=$1 pat=$2 label=$3 n=0
  say "waiting for $label"
  while true; do
    [ -f "$f" ] && grep -qE "$pat" "$f" 2>/dev/null && { say "$label seen"; return 0; }
    n=$((n+1))
    [ $n -gt 1440 ] && { say "TIMEOUT after 12 h waiting for $label — chain stops, GPU left idle"; return 1; }
    sleep 30
  done
}

clear_tier() {
  local free
  while pgrep -f 'vll[m] serv[e]' > /dev/null 2>&1; do sleep 20; done
  if [ -d /mnt/tier/ssd_tier ] && [ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ]; then
    rm -rf /mnt/tier/ssd_tier && say "cleared /mnt/tier/ssd_tier"
  fi
  sync
  free=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  say "tier free: ${free}G"
  [ "${free:-0}" -ge 500 ] || { say "ABORT: only ${free}G free after clearing"; return 1; }
}

# 09-02 00:52: a runner stopped by hand left its lock behind, and the next launch would have hit
# `mkdir "$LOCK"` failing and exited 0 as a "duplicate" -- silently, looking exactly like success.
# Clear a lock ONLY when no process is running that script; a lock with a live owner stays.
clear_stale_lock() {
  local sh=$1 base lock
  base=$(basename "$sh" .sh)
  if pgrep -f "^bash $sh" > /dev/null 2>&1; then say "$base already running — not touching its lock"; return 1; fi
  for lock in logs/.${base}*.lock; do
    [ -d "$lock" ] || continue
    rmdir "$lock" 2>/dev/null && say "cleared stale lock $lock (no $base process alive)"
  done
  return 0
}

step() {  # step <script> <logfile> <marker-regex> <label>
  local sh=$1 f=$2 pat=$3 label=$4
  [ -e logs/CHAIN_HOLD ] && { say "CHAIN_HOLD present — stopping before $label"; return 1; }
  clear_stale_lock "$sh" || return 1
  clear_tier || return 1
  say "=== starting $label ($sh) ==="
  setsid nohup bash "$sh" > /dev/null 2>&1 < /dev/null &
  sleep 60
  wait_marker "$f" "$pat" "$label completion" || return 1
}

say "=== CHAIN v16 START: waiting on T21, then T27, then T26 ==="
wait_marker logs/t21_admission_pair_chain.log 'T21 ADMISSION PAIR (COMPLETE|FAILED)' "T21" || exit 1
step scripts/t27_nogate_rule_crucial.sh   logs/t27_nogate_rule_crucial_chain.log   'NOGATE ADAPTIVE PAIR .* (COMPLETE|FAILED)' "T27" || exit 1
step scripts/t26_cost_learner_crucial.sh  logs/t26_cost_learner_crucial_chain.log  'COST PAIR (COMPLETE|FAILED)'               "T26" || exit 1
say "=== CHAIN v16 COMPLETE ==="
