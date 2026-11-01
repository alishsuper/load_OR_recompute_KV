#!/bin/bash
# COMBINED ARM: R1 (recompute-aware read bypass) + R2 (idle-gated prefetch).
#
# R1 confirmed 2026-08-18 20:50: loads=0, +1,618ms +/- 206 (t=7.9) vs 4a_none.
# R2 confirmed 2026-08-17: trough +2,889ms (t=12.7), replicated on a held-out
# schedule (+1,595ms, t=11.0).
#
# If additive: 8.336 - 1.618 - 2.889 = 3.83s (~54% cut). They may overlap --
# and HOW they overlap is itself the finding. Trough warms by issuing a real
# prefill, which populates the GPU prefix cache as well as the tiers. If R2's
# benefit survives with tier reads OFF, then warming was never about the tier
# at all; it was about the GPU prefix cache. Either answer is publishable.
#
# Baseline for the pair: banked 4a_none (8.336s), same schedule, same code.
set -u
cd "$(dirname "$0")/.."
LOG=logs/combined_chain.log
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
sleep 90
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 200); do
    sleep 300
    S=logs/serve_standard_lru_combined.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); say "  watchdog strike $ST at n=$N"
      [ "$ST" -ge 3 ] && { say "  WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi
    LAST=$N
  done ) & WD=$!
trap 'kill $WD 2>/dev/null' EXIT
say "starting combined R1+R2 arm"
echo "=== COMBINED START $(date +%H:%M) ===" >> $LOG
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RLKV_TIER_READ_BYPASS=1 \
  RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
  RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY=trough \
  RLKV_WARM_SIDECAR=$PWD/logs/warm_combined.json RUN_TAG=combined \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/combined.json" >> logs/combined.out 2>&1
say "combined exit $?"
if [ ! -s results/prefetch_ceiling/combined.json ] \
   && [ -s results/prefetch_ceiling/combined.json.partial.json ]; then
  say "wedged -- salvaging"
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/combined.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/combined.json','w'))
print('salvaged:',len(rows))" >> $LOG 2>&1
fi
echo "=== COMBINED DONE $(date +%H:%M) ===" >> $LOG
grep -oE "loads=[0-9]+|read_bypass_suppressed=[0-9]+" logs/serve_standard_lru_combined.log 2>/dev/null | tail -2 >> $LOG
.venv/bin/python - <<'PY' >> $LOG 2>&1
import json, math, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
arms={n: load(f"results/prefetch_ceiling/{n}.json") for n in
      ["4a_none","readbypass","4a_trough","combined"]}
base=arms["4a_none"]
print(f"{'arm':>14} {'n':>6} {'mean':>8} {'vs base':>10} {'se':>6} {'t':>6} {'cut':>7}")
for n,a in arms.items():
    c=sorted(set(base)&set(a)); d=[base[i]-a[i] for i in c]
    m=st.mean(d); se=(st.stdev(d)/math.sqrt(len(d))) if len(d)>1 else 0
    bm=st.mean([base[i] for i in c])
    print(f"{n:>14} {len(c):>6} {st.mean([a[i] for i in c]):>8.3f} {m*1000:>9.0f}ms "
          f"{se*1000:>6.0f} {m/se if se else 0:>6.1f} {100*m/bm:>6.1f}%")
r1=st.mean([base[i]-arms['readbypass'][i] for i in sorted(set(base)&set(arms['readbypass']))])
r2=st.mean([base[i]-arms['4a_trough'][i] for i in sorted(set(base)&set(arms['4a_trough']))])
cb=st.mean([base[i]-arms['combined'][i] for i in sorted(set(base)&set(arms['combined']))])
print(f"\n  R1 alone {r1*1000:+.0f}ms | R2 alone {r2*1000:+.0f}ms | additive would be {(r1+r2)*1000:+.0f}ms")
print(f"  COMBINED measured {cb*1000:+.0f}ms  ->  {100*cb/(r1+r2):.0f}% of additive")
PY
echo "=== COMBINED ANALYSIS COMPLETE ===" >> $LOG
