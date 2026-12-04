#!/bin/bash
# GPU-MEMORY TRACE (08-31 20:35: made a real script so it can be started and checked like every other
# sampler -- the inline `bash -c 'while true...'` form could not be found by pgrep and was silently absent
# after the cold boot). One line per second PER GPU: timestamp, gpu index, memory.used, utilization.
#
# 09-19: `head -1` used to throw GPU 1 away, so for a year of TP=2 arms this file recorded half the machine. It
# mattered the day the box turned out not to be exclusively ours: a lingering user session's app allocating on
# gpu1 would have left no trace here at all. Two rows a second is still nothing.
set -u
cd "$(dirname "$0")/../.."
OUT=${1:-logs/gpu_mem.csv}
INTERVAL=${2:-1}
while true; do
  nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader 2>/dev/null | \
    awk -v t="$(date '+%Y/%m/%d %H:%M:%S.%3N')" '{print t ", " $0}' >> "$OUT"
  sleep "$INTERVAL"
done
