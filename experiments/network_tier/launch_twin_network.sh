#!/bin/bash
# T280 LAUNCHER -- the network tier with a twin (experiments/network_tier/run_twin_network.sh). HELD: logs/T280_HOLD unless
# logs/T280_GO (the user's word). Before anything: the user's one sudo step (sudo bash experiments/network_tier/setup_twin_topology.sh)
# must have built the three-switch topology and started NDTwin, the KV server and the traffic agent -- the launcher refuses
# otherwise. Then the box must be quiet (no engine, no runner, no launcher).
#   RLKV_T280_MODE=pilot  one session, arms a w t o r, 600 requests, phases q,t,o,q of 150 (does the blind rule react late? the
#                         quiet path's rate; the flow count)
#   RLKV_T280_MODE=full   the registered sessions (w t o n a e, 2,000 requests, q,t,q,o,q,t,q,o,q,o): needs RLKV_T280_QUIET_MBPS
#                         from the pilot
# logs/ARM_ALERT stops it. logs/DRIVE_HOLD does NOT: it is the drive keeper's stop for SSD-writer runs, and this experiment writes
# nothing to the tier drive (no writer phase, no local disk tier).
# RLKV_T280_SESSIONS="suffix order|..." (default "tw1 forward|tw2 reverse"; the pilot: "twp1 forward").
# NOT NAMED t280_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t280_launch.log
RUNNER=experiments/network_tier/run_twin_network.sh
MODE=${RLKV_T280_MODE:-full}
say() { echo "$(date '+%m-%d %H:%M:%S') [t280] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T280 NOT RUN: $1 ===" >> "$LOG"; echo "T280_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
case "$MODE" in pilot) DEF="twp1 forward";; full) DEF="tw1 forward|tw2 reverse";; *) echo "RLKV_T280_MODE must be pilot or full"; exit 2;; esac
SESSIONS_STR=${RLKV_T280_SESSIONS:-$DEF}
[ -f logs/T280_GO ] || touch logs/T280_HOLD
say "armed (mode $MODE); logs/T280_HOLD if present; sessions $SESSIONS_STR"
HELD=0
while [ -f logs/T280_HOLD ]; do
  [ -f logs/T280_GO ] && { rm -f logs/T280_HOLD; say "logs/T280_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T280_HOLD present -- waiting; logs/T280_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ -f logs/T280_GO ] || stop "logs/T280_GO is absent -- the hold was removed without the user's word"
# the user's sudo setup: the topology, the cache, NDTwin, the traffic agent
SETUP="the user runs: sudo bash experiments/network_tier/setup_twin_topology.sh"
ip link show ndgpu0 >/dev/null 2>&1 || stop "ndgpu0 does not exist -- $SETUP"
ip link show snds2-eth2 >/dev/null 2>&1 || stop "snds2-eth2 (the middle link's port) does not exist -- $SETUP"
python3 experiments/network_tier/kv_server_ctl.py stats --host 10.78.0.2 --port 65433 >/dev/null 2>&1 \
  || stop "the KV server at 10.78.0.2:65433 does not answer -- $SETUP"
python3 experiments/network_tier/twin_poller.py --path 3-2,2-1 --out /dev/shm/rlkv_twin_launch_check.json --once >/dev/null 2>&1 \
  || { rm -f /dev/shm/rlkv_twin_launch_check.json; stop "NDTwin's API at 127.0.0.1:8000 gives no state for the path 3-2,2-1 -- $SETUP"; }
rm -f /dev/shm/rlkv_twin_launch_check.json
[ -s /dev/shm/rlkv_twin_traffic.status ] && [ -w /dev/shm/rlkv_twin_traffic.cmd ] || stop "the traffic agent's status or control file is missing -- $SETUP"
if [ "$MODE" = full ]; then
  case "${RLKV_T280_QUIET_MBPS:-}" in ""|*[!0-9]*|0) stop "RLKV_T280_QUIET_MBPS is not set -- the pilot measures the quiet path's rate first";; esac
fi
# a quiet box: no engine, no experiment runner, no other launcher, for two minutes
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh' >/dev/null 2>&1 \
     || pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_twin_network' | grep -q .; then Q=0; else Q=$((Q+1)); fi   # its own subshells share its command line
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
grep -q "SCHED NET TWIN ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the twin's switch (RLKV_SCHED_NET_TWIN, T280) is not on the tree"
grep -q 'TCMD=${RLKV_COTENANT_TWIN_CMD:-' tools/cotenants/cotenant_schedule.sh 2>/dev/null || stop "the co-tenant driver has no middle-link phases (t, o)"
[ -f experiments/network_tier/twin_poller.py ] || stop "experiments/network_tier/twin_poller.py is not on the tree"
[ -f tools/analysis/analyze_twin_network.py ] || stop "the reader tools/analysis/analyze_twin_network.py is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; SFX=$1
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  for K in w t r o n a e; do
    [ -f "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json" ] && [ ! -f logs/T280_RESUME ] && stop "results/prefetch_ceiling/lm_${SFX}v${K}_s16b4.json exists -- the session name is taken (logs/T280_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T280 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t280" > logs/ARM_ALERT
  echo "=== T280 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
say "gate passed; mode $MODE; sessions $SESSIONS_STR; the registration: docs/notes/twin_network_2026-12-07.md"
systemctl --user reset-failed 2>/dev/null
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; SFX=$1; S_ORDER=${2:-forward}
  [ -f logs/T280_HOLD ] && { say "a hold appeared before $SFX -- stopping here"; break; }
  [ -f logs/ARM_ALERT ] && { say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; }
  say "session $SFX: cells $S_ORDER"
  RLKV_T280_MODE=$MODE bash "$RUNNER" "$SFX" "$S_ORDER"; RC=$?
  say "session $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
echo "=== T280 FINISHED (mode $MODE, worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
