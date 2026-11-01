#!/bin/bash
cd "$(dirname "$0")/.."
OUT=logs/v3_health.log
while true; do
  ARM=$(ls -t logs/serve_standard_lru_*_v3*.log logs/serve_belady_oracle_belady_live_v3.log 2>/dev/null | head -1)
  { echo "--- $(date '+%a %H:%M') ---"
    if [ -n "$ARM" ]; then
      TAG=$(basename "$ARM" .log | sed 's/serve_[a-z_]*lru_//;s/serve_belady_oracle_//')
      N=$(grep -c "200 OK" "$ARM" 2>/dev/null)
      A=$(grep -c "AssertionError" "$ARM" 2>/dev/null)
      G=$(grep -cE "transfer-stuck|chunk-load-stuck" "$ARM" 2>/dev/null)
      echo "  arm=$TAG reqs=$N assertions=$A stuck-releases=$G"
      [ "$A" -gt 0 ] && echo "  !! ASSERTIONS PRESENT"
      P="results/prefetch_ceiling/${TAG}.json.partial.json"
      [ -f "$P" ] && /home/alisher/RL_KV/.venv/bin/python -c "
import json
d=json.load(open('$P'))['results']
s=sorted(r['started_at'] for r in d if r.get('started_at'))
if len(s)>10:
    g=max(s[k+1]-s[k] for k in range(len(s)-1))
    e=len([r for r in d if r.get('error')])
    print(f'  rows={len(d)} errors={e} worst-gap={g:.0f}s' + ('   !! STALL>300s' if g>300 else ''))" 2>/dev/null
    else echo "  no v3 arm log yet"; fi
  } >> $OUT
  sleep 900
done
