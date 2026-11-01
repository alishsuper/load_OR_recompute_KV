#!/bin/bash
# Repair arm: re-run the Belady LRU baseline on the guard#4 substrate.
# Guard #4 landed BETWEEN the pair's two passes (rec 05:15 pre-guard, live
# 08:55 post-guard), making rec-vs-live cross-substrate. The replay arm and
# the recorded trace are fine; only the baseline needs re-measuring.
# Runs AFTER the v3 core chain; final pairing = belady_live vs THIS arm.
set -u
cd "$(dirname "$0")/.."
LOG=logs/belady_rec_v4_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the low-load pair"
for i in $(seq 1 700); do
  grep -q "LOWLOAD ANALYSIS COMPLETE" logs/lowload_chain.log 2>/dev/null && break
  sleep 180
done
say "low-load pair done; starting belady_rec_v4"
V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
sleep 120
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 250); do
    sleep 300
    S=logs/serve_standard_lru_belady_rec_v4.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT
echo "=== belady_rec_v4 START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG=belady_rec_v4 \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/belady_rec_v4.json" >> logs/belady_rec_v4.out 2>&1
say "exit $?"
if [ ! -s results/prefetch_ceiling/belady_rec_v4.json ] \
   && [ -s results/prefetch_ceiling/belady_rec_v4.json.partial.json ]; then
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/belady_rec_v4.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/belady_rec_v4.json','w'))" >> $LOG 2>&1
fi
echo "=== belady_rec_v4 DONE ===" >> $LOG

# --- pass 2 on the SAME substrate: oracle replay of the recorded trace -----
kill $WD 2>/dev/null   # the record-pass watchdog must NOT outlive its arm (it killed the live pass on 08-23: stale-log trap)
V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
sleep 120
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED (live_v3)"; exit 1; }
echo "=== belady_live_v4 START $(date +%H:%M) ===" >> $LOG
( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 250); do sleep 300
    S=logs/serve_belady_oracle_belady_live_v4.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  live watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi; LAST=$N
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
print("LIVE LLAMA EVICTION CEILING — matched substrate v4 (both passes)")
print(f"  n={len(c)}  LRU={st.mean([b[i] for i in c]):.3f}s  Belady={st.mean([a[i] for i in c]):.3f}s")
print(f"  oracle headroom: {m*1000:+.0f}ms +/- {se*1000:.0f}  t={m/se:.1f}")
print(f"  sim bound 570-730ms | Qwen live <=270ms (7% recovered)")
PYX
echo "=== BELADY V3 PAIR COMPLETE ===" >> $LOG
