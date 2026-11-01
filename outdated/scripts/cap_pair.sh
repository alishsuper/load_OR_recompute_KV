#!/bin/bash
# Direction A: capacity-pressure pair.
# WHY: every negative result so far was measured with the GPU prefix cache
# absorbing the hot set -- external hit rate ~14.5%, engine queue busy 0.2-0.3%
# of the time (q_busy=0.002-0.003), and the warming benefit saturating by index
# ~2400. The tiers we manage only ever saw 1/7th of the traffic. This pair cuts
# GPU KV 16->8 GiB and DRAM 65->8 GiB so traffic actually reaches the tiers and
# misses become expensive (SSD reads are net-negative: +2.163s vs recompute).
# Same schedule/selection/budget as the banked stoch_a arms; only capacity moves.
set -u
cd "$(dirname "$0")/.."
LOG=logs/cap_pair_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=8589934592 KV_CACHE_BYTES=8589934592 \
RLKV_SCHED_POLICY=priority \
RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
RLKV_CHECKPOINT_EVERY=200"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"
WARM="RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"

settle() {
  V='vllm '
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
  for i in $(seq 1 60); do
    M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
    M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
    [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
    sleep 10
  done
  sleep 120
}

run_arm() {  # $1 = tag, $2 = policy ("" = no warming)
  ARM=$1; POL=$2
  settle
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED ($ARM)"; exit 1; }
  say "ARM $ARM start"
  echo "=== CAP ARM $ARM START $(date +%H:%M) ===" >> $LOG

  # watchdog: child of this script, keyed to THIS arm's log, dies with it.
  (
    LAST=-1; STRIKES=0; B='bench_cl'; V='vllm '
    for i in $(seq 1 250); do
      sleep 300
      S=logs/serve_standard_lru_${ARM}.log
      [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        STRIKES=$((STRIKES+1)); say "  $ARM watchdog strike $STRIKES at n=$N"
        if [ "$STRIKES" -ge 3 ]; then
          say "  $ARM WEDGED at $N -- killing client, checkpoint preserved"
          pkill -TERM -f "${B}ient.py" 2>/dev/null; STRIKES=0
        fi
      else STRIKES=0; fi
      LAST=$N
    done
  ) &
  WD=$!

  if [ -z "$POL" ]; then
    env $COMMON RUN_TAG="$ARM" \
      bash run_baseline.sh standard_lru 8055 "$WL" \
      "$PWD/results/prefetch_ceiling/${ARM}.json" > "logs/${ARM}.out" 2>&1
  else
    env $COMMON $WARM RUN_TAG="$ARM" RLKV_WARM_POLICY="$POL" \
      RLKV_WARM_SIDECAR="$PWD/logs/warm_${ARM}.json" \
      bash run_baseline.sh standard_lru 8055 "$WL" \
      "$PWD/results/prefetch_ceiling/${ARM}.json" > "logs/${ARM}.out" 2>&1
  fi
  say "ARM $ARM exit $?"
  kill $WD 2>/dev/null

  if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] \
     && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
    say "  $ARM wedged -- salvaging checkpoint"
    .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))
print('salvaged ${ARM}:',len(rows),'rows',len(ok),'ok')" >> $LOG 2>&1
  fi
}

run_arm cap_none   ""
run_arm cap_trough "trough"

echo "=== CAP PAIR DONE $(date +%H:%M) ===" >> $LOG
PYTHONPATH=. .venv/bin/python tools/analyze_4a.py results/prefetch_ceiling/cap_none.json \
  results/prefetch_ceiling/cap_trough.json \
  --truth data/sched/stoch_a_truth.json >> $LOG 2>&1
echo "=== CAP ANALYSIS COMPLETE ===" >> $LOG
