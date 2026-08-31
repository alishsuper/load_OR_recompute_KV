#!/bin/bash
# GPU-MEMORY TRACE (08-31 20:35: made a real script so it can be started and checked like every other
# sampler -- the inline `bash -c 'while true...'` form could not be found by pgrep and was silently absent
# after the cold boot). One line per second: timestamp, gpu index, memory.used, utilization.
set -u
cd /home/alisher/RL_KV
OUT=${1:-logs/gpu_mem.csv}
INTERVAL=${2:-1}
while true; do
  nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader 2>/dev/null | head -1 | \
    awk -v t="$(date '+%Y/%m/%d %H:%M:%S.%3N')" '{print t ", " $0}' >> "$OUT"
  sleep "$INTERVAL"
done
