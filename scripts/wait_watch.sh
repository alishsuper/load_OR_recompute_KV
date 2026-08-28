#!/bin/bash
# WAIT WATCH — the live lookup-wait guard for EVERY engine, not only the guarded runners.
#
# WHY (08-28 23:20). The slow substrate state (SSD service latency) is caught inside
# gate_pair_llama_v2 / adaptive_pair / bandit_pair by their own milestone guard, but llama3_pair,
# ol375_pair, ctx_sweep and gate_pair_qwen have no such guard: a slow-state onset there runs to the
# end and is only voided afterwards by check 9. This watcher reads the engine's own counters from
# /metrics every POLL seconds, logs them, and raises ARM_ALERT WAIT_SLOW when a Llama engine's mean
# wait per SSD lookup exceeds WARN_S over at least MIN_LOOKUPS lookups (12.8 s = 1.6x the same-state
# reference; slow-state arms sit at 14.3-15.6). Qwen engines are logged, never alerted (their wait is
# ~2-3 s and the gate is not built for them). It never kills anything: the alert is for the hourly
# check and the operator; the runners' own guards keep their abort authority.
#
# Usage: wait_watch.sh [poll_s=120] [warn_s=12.8] [min_lookups=1200] [port=8055]
# Test hooks: WAIT_WATCH_METRICS_FILE (read this file instead of curl), WAIT_WATCH_LOG, WAIT_WATCH_FLAG.
set -u
POLL=${1:-120}; WARN=${2:-12.8}; MINL=${3:-1200}; PORT=${4:-8055}
cd /home/alisher/RL_KV
LOG=${WAIT_WATCH_LOG:-logs/wait_watch.csv}
FLAG=${WAIT_WATCH_FLAG:-logs/ARM_ALERT}
[ -s "$LOG" ] || echo "t,model,lookups,wait_s,alerted" > "$LOG"
LAST_COUNT=0; ALERTED=0
metrics() {
  if [ -n "${WAIT_WATCH_METRICS_FILE:-}" ]; then cat "$WAIT_WATCH_METRICS_FILE"; else curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null; fi
}
while true; do
  M=$(metrics)
  if [ -n "$M" ]; then
    read -r MODEL CNT SUM <<< "$(echo "$M" | awk '
      $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2; match($1,/model_name="[^"]*"/); m=substr($1,RSTART+12,RLENGTH-13)}
      $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
      END {if (c>0) printf "%s %d %s", m, c, s; else printf "none 0 0"}')"
    if [ "${CNT:-0}" -gt 0 ]; then
      W=$(awk -v s="$SUM" -v c="$CNT" 'BEGIN{printf "%.2f", s/c}')
      # a smaller count than last time means a new engine: re-arm the alert
      [ "$CNT" -lt "$LAST_COUNT" ] && ALERTED=0
      LAST_COUNT=$CNT
      A=0
      case "$MODEL" in
        *[Ll]lama*)
          if [ "$CNT" -ge "$MINL" ] && awk -v w="$W" -v l="$WARN" 'BEGIN{exit !(w > l)}' && [ "$ALERTED" = 0 ]; then
            echo "WAIT_SLOW $(date '+%m-%d %H:%M') model=$MODEL wait=${W}s over $CNT lookups (> ${WARN}s)" > "$FLAG"
            echo "$(date '+%m-%d %H:%M:%S') WAIT_SLOW model=$MODEL wait=$W s/lookup over $CNT lookups" >> logs/wait_watch.log
            ALERTED=1; A=1
          fi;;
      esac
      echo "$(date +%s),$MODEL,$CNT,$W,$A" >> "$LOG"
    fi
  fi
  sleep "$POLL"
done
