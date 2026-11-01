#!/bin/bash
# Full-length stoch_shift baseline, attempt 2. Attempt 1 (s2_none_v2) was
# killed at 400 rows by a stale watchdog that was still keyed to the FINISHED
# trough leg's log: once that log froze, the watchdog read "no progress" and
# shot the healthy v2 client. The watchdog here is a child of this script,
# keyed to THIS run's log, and dies with it via trap.
set -u
cd "$(dirname "$0")/.."
LOG=logs/s2_none_v3_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
for i in $(seq 1 60); do
  M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
  M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
  [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
  sleep 10
done
sleep 120
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }

(
  LAST=-1; STRIKES=0; B='bench_cl'
  for i in $(seq 1 250); do
    sleep 300
    S=logs/serve_standard_lru_s2_none_v3.log
    [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      STRIKES=$((STRIKES+1)); say "watchdog strike $STRIKES at n=$N"
      if [ "$STRIKES" -ge 3 ]; then
        say "WEDGED at $N -- killing client, checkpoint preserved"
        pkill -TERM -f "${B}ient.py" 2>/dev/null; STRIKES=0
      fi
    else STRIKES=0; fi
    LAST=$N
  done
) &
WD=$!
trap 'kill $WD 2>/dev/null' EXIT

say "starting s2_none_v3"
echo "=== S2_NONE_V3 START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_CHECKPOINT_EVERY=200 \
  RLKV_SCHED_FILE=$PWD/data/sched/stoch_shift.json RUN_TAG=s2_none_v3 \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/s2_none_v3.json" >> logs/s2_none_v3.out 2>&1
say "s2_none_v3 exit $?"

if [ ! -s results/prefetch_ceiling/s2_none_v3.json ] \
   && [ -s results/prefetch_ceiling/s2_none_v3.json.partial.json ]; then
  say "wedged -- salvaging checkpoint"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/s2_none_v3.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/s2_none_v3.json','w'))
print('salvaged v3:',len(rows),'rows',len(ok),'ok')" >> $LOG 2>&1
fi
echo "=== S2_NONE_V3 DONE $(date +%H:%M) ===" >> $LOG
PYTHONPATH=. .venv/bin/python tools/analyze_4a.py results/prefetch_ceiling/s2_none_v3.json \
  results/prefetch_ceiling/s2_trough.json \
  --truth data/sched/stoch_shift_truth.json >> $LOG 2>&1
echo "=== V3 ANALYSIS COMPLETE ===" >> $LOG
