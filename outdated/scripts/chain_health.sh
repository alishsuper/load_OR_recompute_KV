#!/bin/bash
cd "$(dirname "$0")/.."
OUT=logs/chain_health.log
while true; do
  ARM=$(ls -t logs/serve_*_{s2_none_fx,s2_trough_fx,belady_rec,belady_live}.log 2>/dev/null | head -1)
  { echo "--- $(date '+%a %H:%M') ---"
    if [ -n "$ARM" ]; then
      TAG=$(basename "$ARM" .log | sed 's/serve_[a-z_]*lru_//;s/serve_belady_oracle_//')
      echo "  $(basename $ARM): $(grep -c '200 OK' $ARM 2>/dev/null) reqs, assertions=$(grep -c AssertionError $ARM 2>/dev/null)"
    else echo "  no chain arm running"; fi
  } >> $OUT
  sleep 900
done
