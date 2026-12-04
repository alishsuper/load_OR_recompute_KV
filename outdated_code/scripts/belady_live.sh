#!/bin/bash
# LIVE LLAMA BELADY PAIR -- queued behind the shift pair.
#
# WHY. The "eviction is dead" verdict (0.27s ceiling, 7% recovery) was measured
# on Qwen/GQA only. The Llama membership simulation puts the DRAM-stage oracle
# gap at ~570-730 ms/request -- 2-3x bigger -- and it has never been tested
# live. This pair closes that gap: pass 1 records the engine's real block
# arrival trace under plain LRU; pass 2 replays it as a belady_oracle policy
# that reads the recorded future. Paired against each other on identical code.
set -u
cd "$(dirname "$0")/.."
LOG=logs/belady_live_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the shift pair to finish"
for i in $(seq 1 400); do
  grep -q "SHIFT PAIR ANALYSIS COMPLETE" logs/shift_fx_chain.log 2>/dev/null && break
  sleep 120
done
say "shift pair done; proceeding"

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
RLKV_CHECKPOINT_EVERY=200"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"

settle() {
  V='vllm '
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
  for i in $(seq 1 60); do
    M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
    M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
    [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
    sleep 10
  done
  sleep 90
}

run_arm() {   # $1 tag  $2 policy  $3 extra env
  ARM=$1; POL=$2; EXTRA=${3:-}
  settle
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED ($ARM)"; exit 1; }
  say "ARM $ARM start (policy=$POL)"
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'; V='vllm '
    for i in $(seq 1 250); do
      sleep 300
      S=logs/serve_${POL}_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); say "  $ARM watchdog strike $ST at n=$N"
        [ "$ST" -ge 3 ] && { say "  $ARM WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi
      LAST=$N
    done ) & WD=$!
  env $COMMON $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh "$POL" 8055 "$WL" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "ARM $ARM exit $?"
  kill $WD 2>/dev/null
  if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] \
     && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
    say "  $ARM wedged -- salvaging"
    .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'${POL}','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
  fi
}

# pass 1: plain LRU, recording the engine's true block arrival trace
run_arm belady_rec standard_lru "RLKV_TRACE_OUT=$PWD/data/traces/llama_belady.jsonl"
[ -s data/traces/llama_belady.jsonl ] || { say "NO TRACE RECORDED -- abort"; exit 1; }
say "trace recorded: $(wc -l < data/traces/llama_belady.jsonl) lines"

# pass 2: belady oracle replaying the recorded future
run_arm belady_live belady_oracle "RLKV_TRACE_IN=$PWD/data/traces/llama_belady.jsonl"

echo "=== BELADY PAIR DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/belady_rec.json")
a=load("results/prefetch_ceiling/belady_live.json")
c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d)); bm=st.mean([b[i] for i in c])
print("LIVE LLAMA EVICTION CEILING (LRU record pass vs Belady replay pass)")
print(f"  n={len(c)}  LRU={bm:.3f}s  Belady={st.mean([a[i] for i in c]):.3f}s")
print(f"  oracle headroom: {m*1000:+.0f}ms +/- {se*1000:.0f}  t={m/se:.1f}")
print(f"  membership-sim prediction: 570-730 ms/request")
print(f"  Qwen live reference: <=270 ms ceiling, ~20 ms (7%) practically recovered")
PYX
echo "=== BELADY ANALYSIS COMPLETE ===" >> $LOG
