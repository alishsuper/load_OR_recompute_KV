#!/bin/bash
# Re-run of the Belady LIVE pass only. The first attempt (08-23 22:37) was killed at 400 rows
# by the pair script's watchdog, which was keyed to the already-finished RECORD arm's log
# (n=4791 never moved -> 3 strikes -> WEDGED). The stale-watchdog trap, second time.
# Record pass belady_rec_v4 (4,800 rows, clean, Era 8) stands. Runs after the Qwen set.
set -u
cd "$(dirname "$0")/.."
LOG=logs/belady_rec_v4_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
say "live re-run: waiting for the Qwen set"
for i in $(seq 1 400); do
  grep -q "QWEN V4 ANALYSIS COMPLETE" logs/qwen_v4_chain.log 2>/dev/null && break
  sleep 120
done
V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
sleep 120
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED (live rerun)"; exit 1; }
echo "=== belady_live_v4 RERUN START $(date +%H:%M) ===" >> $LOG
( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 250); do
    sleep 300
    S=logs/serve_belady_oracle_belady_live_v4.log; [ -f "$S" ] || continue   # THIS arm's log
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RLKV_TRACE_IN=$PWD/data/traces/llama_belady.jsonl \
  RUN_TAG=belady_live_v4 \
  bash run_baseline.sh belady_oracle 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/belady_live_v4.json" >> logs/belady_live_v4.out 2>&1
say "belady_live_v4 exit $?"
kill $WD 2>/dev/null
if [ ! -s results/prefetch_ceiling/belady_live_v4.json ] \
   && [ -s results/prefetch_ceiling/belady_live_v4.json.partial.json ]; then
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/belady_live_v4.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'belady_oracle','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/belady_live_v4.json','w'))" >> $LOG 2>&1
fi
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/belady_rec_v4.json")
a=load("results/prefetch_ceiling/belady_live_v4.json")
c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
print("LIVE LLAMA EVICTION CEILING — matched substrate v4.1, Era 8 (both passes)")
print(f"  n={len(c)}  LRU={st.mean([b[i] for i in c]):.3f}s  Belady={st.mean([a[i] for i in c]):.3f}s")
print(f"  oracle headroom: {m*1000:+.0f}ms +/- {se*1000:.0f}  t={m/se:.1f}")
print(f"  pre-registered KVP pricing: net ~ 0.06 x ceiling = {0.06*m*1000:+.0f}ms vs +100ms bar")
PYX
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/belady_rec_v4.json results/prefetch_ceiling/belady_live_v4.json >> $LOG 2>&1
echo "=== BELADY V4 LIVE RERUN COMPLETE ===" >> $LOG
