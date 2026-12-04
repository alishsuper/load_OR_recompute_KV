#!/bin/bash
# Progress watchdog for the s2_trough leg. The anchor chain has no retry loop,
# so killing the client makes the chain advance; RLKV_CHECKPOINT_EVERY=200 means
# the prefix survives as <out>.partial.json. 3 strikes x 5min = 15min of zero
# completions with both processes alive => wedged (the 23:12 signature).
set -u
cd "$(dirname "$0")/.."
LAST=-1; STRIKES=0
for i in $(seq 1 300); do
  sleep 300
  SLOG=logs/serve_standard_lru_s2_trough.log
  [ -f "$SLOG" ] || continue
  N=$(grep -c "200 OK" "$SLOG" 2>/dev/null || echo 0)
  V='vllm '; B='bench_cl'
  if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
     && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
    STRIKES=$((STRIKES+1))
    echo "$(date +%H:%M:%S) strike $STRIKES at n=$N" >> logs/s2_watchdog.log
    if [ "$STRIKES" -ge 3 ]; then
      echo "$(date +%H:%M:%S) WEDGED at $N, killing client to advance chain" >> logs/s2_watchdog.log
      pkill -TERM -f "${B}ient.py" 2>/dev/null
      STRIKES=0
    fi
  else
    STRIKES=0
  fi
  LAST=$N
done
