#!/bin/bash
# Final arm of the clean set: R1 (tier read bypass) + R2 (idle-gated warming),
# on the clamped engine. The first attempt was aborted 2026-08-20 07:51 by the
# preflight when the NVIDIA driver upgraded underneath the run (kernel module
# 595.71.05 vs userspace 595.84). Resumed after reboot to 595.84/595.84.
# Config byte-identical to the other four _fx arms.
set -u
cd "$(dirname "$0")/.."
LOG=logs/combined_fx_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
V='vllm '
while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
sleep 30
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 250); do
    sleep 300
    S=logs/serve_standard_lru_combined_fx.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT
say "starting combined_fx"
echo "=== combined_fx START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RLKV_TIER_READ_BYPASS=1 \
  RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
  RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY=trough \
  RLKV_WARM_SIDECAR=$PWD/logs/warm_combined_fx.json RUN_TAG=combined_fx \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/combined_fx.json" >> logs/combined_fx.out 2>&1
say "combined_fx exit $?"
if [ ! -s results/prefetch_ceiling/combined_fx.json ] \
   && [ -s results/prefetch_ceiling/combined_fx.json.partial.json ]; then
  say "wedged -- salvaging"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/combined_fx.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/combined_fx.json','w'))" >> $LOG 2>&1
fi
S=logs/serve_standard_lru_combined_fx.log
say "assertions=$(grep -c AssertionError $S 2>/dev/null) clamps=$(grep -c 'storable_chunks clamped' $S 2>/dev/null)"
echo "=== combined_fx DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, os, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/none_fx.json")
print("FULL CLEAN SET -- five arms, one engine build, paired vs none_fx")
print(f"{'arm':>13} {'n':>6} {'mean':>8} {'delta':>10} {'se':>5} {'t':>6} {'cut':>7}")
for n in ["bypass_fx","clairv2_fx","trough_fx","combined_fx"]:
    f=f"results/prefetch_ceiling/{n}.json"
    if not os.path.exists(f): continue
    a=load(f); c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
    m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d)); bm=st.mean([b[i] for i in c])
    print(f"{n:>13} {len(c):>6} {st.mean([a[i] for i in c]):>8.3f} {m*1000:>9.0f}ms {se*1000:>5.0f} {m/se:>6.1f} {100*m/bm:>6.1f}%")
try:
    R1=load("results/prefetch_ceiling/bypass_fx.json"); R2=load("results/prefetch_ceiling/trough_fx.json")
    C=load("results/prefetch_ceiling/combined_fx.json")
    c=sorted(set(b)&set(R1)); r1=st.mean([b[i]-R1[i] for i in c])
    c=sorted(set(b)&set(R2)); r2=st.mean([b[i]-R2[i] for i in c])
    c=sorted(set(b)&set(C));  cb=st.mean([b[i]-C[i] for i in c])
    print(f"\n  R1 {r1*1000:+.0f}ms + R2 {r2*1000:+.0f}ms = {(r1+r2)*1000:+.0f}ms if additive")
    print(f"  combined measured {cb*1000:+.0f}ms -> {100*cb/(r1+r2):.0f}% of additive")
except Exception as e: print("  (composition pending)", e)
PYX
echo "=== CLEAN SET ANALYSIS COMPLETE ===" >> $LOG
