#!/bin/bash
# SUBSTRATE v3 CORE RE-RUN: the five warm-relevant arms on the engine with
# clamp + guard#4 (transfer-stuck release). Every pre-v3 warm-arm magnitude is
# traversal-contaminated by 600s deferral stalls; these arms replace them.
# Order: stoch_a trio (claim 2 + inversion), then the shift pair (replication).
set -u
cd "$(dirname "$0")/.."
LOG=logs/v3_core_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the belady pair to finish"
for i in $(seq 1 500); do
  grep -q "BELADY ANALYSIS COMPLETE" logs/belady_live_chain.log 2>/dev/null && break
  sleep 120
done
say "belady done; starting v3 core"

A_COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority RLKV_CHECKPOINT_EVERY=200"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"
WARM_A="RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"
WARM_S="RLKV_WARM_INDICES=$PWD/logs/warm_sel_shift.json RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"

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

run_arm() {   # $1 tag  $2 sched-file  $3 extra env
  ARM=$1; SCHED=$2; EXTRA=${3:-}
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
  env $A_COMMON RLKV_SCHED_FILE=$PWD/data/sched/${SCHED}.json $EXTRA RUN_TAG="$ARM" \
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
  say "  $ARM: assertions=$(grep -c AssertionError $S 2>/dev/null) stuck-releases=$(grep -c 'transfer-stuck guard' $S 2>/dev/null)"
}

run_arm none_v3     stoch_a     ""
run_arm trough_v3   stoch_a     "$WARM_A RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_trough_v3.json"
run_arm clairv2_v3  stoch_a     "$WARM_A RLKV_WARM_POLICY=clairv2:$PWD/data/sched/stoch_a.json:12 RLKV_WARM_SIDECAR=$PWD/logs/warm_clairv2_v3.json"
run_arm s2_none_v3b stoch_shift ""
run_arm s2_trough_v3 stoch_shift "$WARM_S RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_s2_trough_v3.json"

echo "=== V3 CORE DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, os, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
def wall(p):
    d=json.load(open(p))["results"]; s=[r["started_at"] for r in d if r.get("started_at")]
    return (max(s)-min(s))/60
print("SUBSTRATE v3 VERDICT (guard#4: stalls capped at ~60s, traversal comparable)")
for base, arms in [("none_v3",["trough_v3","clairv2_v3"]), ("s2_none_v3b",["s2_trough_v3"])]:
    bf=f"results/prefetch_ceiling/{base}.json"
    if not os.path.exists(bf): continue
    b=load(bf); print(f"\n  baseline {base}: mean={st.mean(b.values()):.3f}s wall={wall(bf):.0f}min")
    for n in arms:
        f=f"results/prefetch_ceiling/{n}.json"
        if not os.path.exists(f): continue
        a=load(f); c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
        m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d)); bm=st.mean([b[i] for i in c])
        print(f"    {n}: {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} cut {100*m/bm:.1f}%  wall={wall(f):.0f}min")
try:
    T=load("results/prefetch_ceiling/trough_v3.json"); C=load("results/prefetch_ceiling/clairv2_v3.json")
    c=sorted(set(T)&set(C)); d=[T[i]-C[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
    print(f"\n  INVERSION on v3: foresight marginal {m*1000:+.0f}ms +/- {se*1000:.0f} (t={m/se:.1f})")
except Exception as e: print("  (inversion pending)", e)
PYX
echo "=== V3 CORE ANALYSIS COMPLETE ===" >> $LOG
