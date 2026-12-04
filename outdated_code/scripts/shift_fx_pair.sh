#!/bin/bash
# CLEAN SHIFT PAIR: re-run the held-out-schedule (stoch_shift) baseline and
# trough arms on the CLAMPED engine.
#
# WHY. The held-out replication of claim 2 (+1,595 ms, t=11.0) and claim 3's
# fill/steady split both rest on s2_none_v3 / s2_trough, which ran on the
# engine BEFORE the storable_chunks clamp -- the defect fired differentially
# by policy and its damage accumulated over each run. This pair repairs the
# last buggy-engine data that is still load-bearing.
# Config byte-identical to the _fx clean set except the schedule + selection.
set -u
cd "$(dirname "$0")/.."
LOG=logs/shift_fx_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_shift.json \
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

run_arm() {   # $1 tag  $2 extra env
  ARM=$1; EXTRA=${2:-}
  settle
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED ($ARM)"; exit 1; }
  say "ARM $ARM start"
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'; V='vllm '
    for i in $(seq 1 250); do
      sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); say "  $ARM watchdog strike $ST at n=$N"
        [ "$ST" -ge 3 ] && { say "  $ARM WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi
      LAST=$N
    done ) & WD=$!
  env $COMMON $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 "$WL" \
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
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
  fi
  S=logs/serve_standard_lru_${ARM}.log
  say "  $ARM: assertions=$(grep -c AssertionError $S 2>/dev/null) clamps=$(grep -c 'storable_chunks clamped' $S 2>/dev/null)"
}

run_arm s2_none_fx  ""
run_arm s2_trough_fx "RLKV_WARM_INDICES=$PWD/logs/warm_sel_shift.json \
RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY=trough \
RLKV_WARM_SIDECAR=$PWD/logs/warm_s2_trough_fx.json"

echo "=== SHIFT PAIR DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/s2_none_fx.json")
a=load("results/prefetch_ceiling/s2_trough_fx.json")
c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d)); bm=st.mean([b[i] for i in c])
print("CLAIM 2 HELD-OUT REPLICATION, CLEAN ENGINE (stoch_shift)")
print(f"  n={len(c)}  baseline={bm:.3f}s  trough={st.mean([a[i] for i in c]):.3f}s")
print(f"  delta {m*1000:+.0f}ms +/- {se*1000:.0f}  t={m/se:.1f}  cut {100*m/bm:.1f}%")
print(f"  buggy-engine reference: +1,595ms, 25.9%, t=11.0")
print("\nCLAIM 3 SPLIT (does 65/35 replicate on a second schedule?)")
for lbl,idx in [("cold  (idx<2400)",[i for i in c if i<2400]),("steady(idx>=2400)",[i for i in c if i>=2400])]:
    dd=[b[i]-a[i] for i in idx]; mm=st.mean(dd); ss=st.stdev(dd)/math.sqrt(len(dd))
    print(f"  {lbl}: {mm*1000:+7.0f}ms +/-{ss*1000:4.0f} t={mm/ss:5.1f}")
tot=sum(b[i]-a[i] for i in c); cold=sum(b[i]-a[i] for i in c if i<2400)
print(f"  share of savings from first half: {100*cold/tot:.0f}%  (stoch_a clean: 65%)")
PYX
echo "=== SHIFT PAIR ANALYSIS COMPLETE ===" >> $LOG
