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
# 09-01 20:59 — TWO DEFECTS FOUND BY A VERIFY-BY-EFFECT CHECK, both silent:
#   (1) THE PORT WAS PINNED. guards_up started this with port 8055, but T31 ran on 8059 and T21 on
#       8061, so the watcher polled a dead port from 02:04 onward while its pid stayed alive and the
#       process check kept reporting "alive". A live pid that is not writing is exactly the failure
#       mode that cost four hours after the cold boot. The port is now DISCOVERED: any listening
#       80xx that answers /metrics with the lookup counter. An explicit port argument still wins.
#   (2) THE THRESHOLD WAS THE KINGSTON'S. 12.8 s/lookup is 1.6x an 8.0 Kingston reference; the tier
#       moved to the Crucial on 09-01, whose healthy Llama-2 band is 11.4-12.8 — this would have
#       fired on every healthy arm. The threshold is now derived from WHICH DRIVE the tier is on.
#
# Usage: wait_watch.sh [poll_s=120] [warn_s=auto] [min_lookups=1200] [port=auto]
# Test hooks: WAIT_WATCH_METRICS_FILE (read this file instead of curl), WAIT_WATCH_LOG,
#             WAIT_WATCH_FLAG, WAIT_WATCH_TIER_SRC (pretend the tier is on this device).
set -u
POLL=${1:-120}; WARN=${2:-auto}; MINL=${3:-1200}; PORT=${4:-auto}
cd "$(dirname "$0")/.."
# The alert threshold follows the SUBSTRATE, not a constant: the Kingston's healthy Llama-2 band is
# ~8.6 s/lookup, the Crucial's is 11.4-12.8, so one number cannot serve both.
tier_src() { echo "${WAIT_WATCH_TIER_SRC:-$(findmnt -no SOURCE --target /mnt/tier 2>/dev/null)}"; }
if [ "$WARN" = auto ]; then
  # 09-10: this matched the KERNEL DEVICE NAME, and the 09-08 reboot swapped ours (Crucial nvme1n1 ->
  # nvme0n1). The Crucial therefore fell through to the Kingston's 12.8 -- a number this file's own header
  # calls "inside the Crucial's healthy band (11.4-12.8)" and says "would have fired on every healthy arm".
  # It has been watching the Crucial with the wrong threshold for two days. Commit 13b5a18 fixed four
  # places that still believed the old names on 09-09; this was the fifth and it was missed.
  # Resolve by IDENTITY instead: tier_ident.sh keys on the drive's SERIAL and already carries each
  # drive's registered limit (crucial 20, kingston 12.8), so there is one source of truth rather than two.
  WARN=$(tools/drive/tier_ident.sh "${WAIT_WATCH_TIER_DIR:-${TIER_DIR:-/mnt/tier/ssd_tier}}" 2>/dev/null \
         | sed -n 's/^TIER_ABS_LIMIT=//p')
  # An unidentified drive takes the TIGHTER number: an over-alerting watcher is recoverable, a silent one
  # is the failure this file exists to prevent.
  [ -n "$WARN" ] || WARN=12.8
fi
# Find the engine rather than assuming it. Returns empty when no engine is up.
V='vllm '   # split literal: this file must not read as an engine to anything grepping process lists
find_port() {
  # 09-10: this trusted ANY server that answered on the right path. tests/test_wait_watch_discovery.py
  # binds a real http.server on a free port in 8050-8100 and serves llama-2-7b-hf at 15.00 s/lookup -- it
  # has to, because discovery is the thing it tests -- and the LIVE keeper scraped that fixture and raised
  # WAIT_SLOW into the production logs/ARM_ALERT twice on 09-10, both times inside a pre-commit run. Each
  # side was correct alone; together they manufacture false alarms, and a watcher that cries wolf on every
  # commit gets ignored exactly like one that never fires.
  # The socket must now belong to the engine. WAIT_WATCH_TRUST_ANY_PORT=1 is the test hook, set only by the
  # discovery test, so the mechanism is still exercised while production requires real ownership.
  local p pid
  while read -r p pid; do
    [ -n "${p:-}" ] || continue
    if [ "${WAIT_WATCH_TRUST_ANY_PORT:-0}" != 1 ]; then
      [ -n "${pid:-}" ] || continue
      tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q "${V}serve" || continue
    fi
    curl -s -m 3 "localhost:$p/metrics" 2>/dev/null \
      | grep -q 'kv_offload_lookup_async_delay_seconds_count' && { echo "$p"; return 0; }
    # one source: ss reports the owning pid for our own sockets, which covers the test's fixture too
  done < <(ss -ltnpH 2>/dev/null \
             | sed -n 's/.*:\(80[0-9][0-9]\)[[:space:]].*pid=\([0-9]\{1,\}\).*/\1 \2/p' | sort -u)
  return 1
}
LOG=${WAIT_WATCH_LOG:-logs/wait_watch.csv}
FLAG=${WAIT_WATCH_FLAG:-logs/ARM_ALERT}
[ -s "$LOG" ] || echo "t,model,lookups,wait_s,alerted" > "$LOG"
LAST_COUNT=0; ALERTED=0
metrics() {
  if [ -n "${WAIT_WATCH_METRICS_FILE:-}" ]; then cat "$WAIT_WATCH_METRICS_FILE"; return; fi
  local out=""
  [ "$PORT" != auto ] && out=$(curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null)
  if [ -z "$out" ]; then
    # Re-discover every poll: engines come and go, and each runner picks its own port.
    local p; p=$(find_port) || return 0
    [ "$p" != "${FOUND_PORT:-}" ] && { FOUND_PORT=$p; echo "$(date +'%m-%d %H:%M:%S') watching port $p (warn ${WARN}s)" >> "${LOG%.csv}.log"; }
    out=$(curl -s -m 5 "localhost:$p/metrics" 2>/dev/null)
  fi
  echo "$out"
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
            echo "$(date '+%m-%d %H:%M:%S') WAIT_SLOW model=$MODEL wait=$W s/lookup over $CNT lookups" >> "${LOG%.csv}.log"
            ALERTED=1; A=1
          fi;;
      esac
      echo "$(date +%s),$MODEL,$CNT,$W,$A" >> "$LOG"
    fi
  fi
  sleep "$POLL"
done
