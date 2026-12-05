#!/bin/bash
# T279 LAUNCHER -- the network tier (experiments/network_tier/run_network_tier.sh). HELD: logs/T279_HOLD unless logs/T279_GO (the
# user's word). Before anything: the user's one sudo step (sudo bash experiments/network_tier/setup_netns.sh) must have built the
# link and started the KV server -- the launcher refuses otherwise. Then the box must be quiet (no engine, no runner, no launcher).
#   RLKV_T279_MODE=pilot  one session, arms a and x, 600 requests, phases q,n,q (fixes the cap, the request set and the flow count)
#   RLKV_T279_MODE=full   the registered sessions (x n a e, 2,000 requests, q,n x5): needs RLKV_T279_QUIET_MBPS from the pilot
# logs/ARM_ALERT stops it. logs/DRIVE_HOLD does NOT: it is the drive keeper's stop for SSD-writer runs, and this experiment writes
# nothing to the tier drive (no writer phase, no local disk tier).
# RLKV_T279_SESSIONS="suffix order|..." (default "nt1 forward|nt2 reverse"; the pilot: "ntp1 forward").
# NOT NAMED t279_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t279_launch.log
RUNNER=experiments/network_tier/run_network_tier.sh
MODE=${RLKV_T279_MODE:-full}
say() { echo "$(date '+%m-%d %H:%M:%S') [t279] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T279 NOT RUN: $1 ===" >> "$LOG"; echo "T279_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
case "$MODE" in pilot) DEF="ntp1 forward";; full) DEF="nt1 forward|nt2 reverse";; *) echo "RLKV_T279_MODE must be pilot or full"; exit 2;; esac
SESSIONS_STR=${RLKV_T279_SESSIONS:-$DEF}
[ -f logs/T279_GO ] || touch logs/T279_HOLD
say "armed (mode $MODE); logs/T279_HOLD if present; sessions $SESSIONS_STR"
HELD=0
while [ -f logs/T279_HOLD ]; do
  [ -f logs/T279_GO ] && { rm -f logs/T279_HOLD; say "logs/T279_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T279_HOLD present -- waiting; logs/T279_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ -f logs/T279_GO ] || stop "logs/T279_GO is absent -- the hold was removed without the user's word"
# the user's sudo setup: the link and the server
ip link show kvnet0 >/dev/null 2>&1 || stop "kvnet0 does not exist -- the user runs: sudo bash experiments/network_tier/setup_netns.sh"
python3 experiments/network_tier/kv_server_ctl.py stats --host 10.77.0.2 --port 65433 >/dev/null 2>&1 \
  || stop "the KV server at 10.77.0.2:65433 does not answer -- the user runs: sudo bash experiments/network_tier/setup_netns.sh"
if [ "$MODE" = full ]; then
  case "${RLKV_T279_QUIET_MBPS:-}" in ""|*[!0-9]*|0) stop "RLKV_T279_QUIET_MBPS is not set -- the pilot measures the quiet link's rate first";; esac
fi
# a quiet box: no engine, no experiment runner, no other launcher, for two minutes
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh' >/dev/null 2>&1 \
     || pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_network_tier' | grep -q .; then Q=0; else Q=$((Q+1)); fi   # its own subshells share its command line
  sleep 10
done
say "quiet: no engine, no runner and no other launcher for two minutes"
[ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
# logs/DRIVE_HOLD is deliberately not checked here (no SSD writer in this experiment); say so in the log when it is present
[ -f logs/DRIVE_HOLD ] && say "logs/DRIVE_HOLD is present -- not a stop for this experiment (no SSD writer, no disk tier)"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
grep -q "SCHED NET TIER ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the network tier's pricing (T279) is not on the tree"
grep -q "LMCACHE GATE NET TIER ACTIVE" lmcache_hook/rlkv_lmcache_gate.py 2>/dev/null || stop "the gate's remote-read timing (T279) is not on the tree"
grep -q 'NETJOB=${RLKV_COTENANT_NETJOB:-' tools/cotenants/cotenant_schedule.sh 2>/dev/null || stop "the co-tenant driver has no link phase (T279)"
[ -f tools/analysis/analyze_network_tier.py ] || stop "the reader tools/analysis/analyze_network_tier.py is not on the tree"
command -v iperf3 >/dev/null 2>&1 || stop "iperf3 is not installed"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; SFX=$1
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  for K in x n a e; do
    [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T279_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T279_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T279 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t279" > logs/ARM_ALERT
  echo "=== T279 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
say "gate passed; mode $MODE; sessions $SESSIONS_STR; the registration: docs/notes/network_tier_2026-12-05.md"
systemctl --user reset-failed 2>/dev/null
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; SFX=$1; S_ORDER=${2:-forward}
  [ -f logs/T279_HOLD ] && { say "a hold appeared before $SFX -- stopping here"; break; }
  [ -f logs/ARM_ALERT ] && { say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; }
  say "session $SFX: cells $S_ORDER"
  RLKV_T279_MODE=$MODE bash "$RUNNER" "$SFX" "$S_ORDER"; RC=$?
  say "session $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
echo "=== T279 FINISHED (mode $MODE, worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
