#!/bin/bash
# CLEAN SET on the fixed engine (storable_chunks clamp, 2026-08-19).
#
# WHY. The vLLM 0.26 _build_store_jobs assertion fired DIFFERENTIALLY by policy
# -- readbypass 7, qthresh0 34, combined 53, 4a_none 90, trough 117, clairv2 198
# -- and each firing triggered a destructive quarantine that degraded the
# connector. So engine health was correlated with the policy under test, which
# confounds every magnitude we measured. The clamp (rlkv_engine_ext.py
# _install_storable_chunks_clamp) removes the assertion at its root by storing
# only chunks whose blocks are actually present.
#
# All arms below share ONE engine build, so every comparison is internally
# valid. Names carry the _fx suffix; the old arms are kept for the before/after
# comparison of the fix itself.
#
# Order = value: claim 2 first (centrepiece, and warming provokes the defect
# hardest, so it doubles as the strongest test of the fix), then claim 1, then
# the combined headline.
set -u
cd "$(dirname "$0")/.."
LOG=logs/clean_set_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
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
  sleep 90
}

run_arm() {   # $1 tag  $2 extra env (may be empty)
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
  open('results/prefetch_ceiling/${ARM}.json','w'))
print('salvaged ${ARM}:',len(rows))" >> $LOG 2>&1
  fi
  S=logs/serve_standard_lru_${ARM}.log
  say "  $ARM: assertions=$(grep -c AssertionError $S 2>/dev/null) clamps=$(grep -c 'storable_chunks clamped' $S 2>/dev/null)"
}

# --- priority 1: claim 2, clean -------------------------------------------
run_arm none_fx    ""
run_arm trough_fx  "$WARM RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_trough_fx.json"
run_arm clairv2_fx "$WARM RLKV_WARM_POLICY=clairv2:$PWD/data/sched/stoch_a.json:12 RLKV_WARM_SIDECAR=$PWD/logs/warm_clairv2_fx.json"
echo "=== PRIORITY 1 COMPLETE (claim 2) $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, os, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/none_fx.json")
print("CLAIM 2, CLEAN ENGINE -- paired vs none_fx")
for n,lab in [("trough_fx","occupancy bit"),("clairv2_fx","occupancy + foresight")]:
    f=f"results/prefetch_ceiling/{n}.json"
    if not os.path.exists(f): continue
    a=load(f); c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
    m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
    print(f"  {n:>12} {lab:>24}  n={len(c):5d}  {m*1000:+7.0f}ms +/-{se*1000:4.0f}  t={m/se:5.1f}")
try:
    T,C=load("results/prefetch_ceiling/trough_fx.json"),load("results/prefetch_ceiling/clairv2_fx.json")
    c=sorted(set(T)&set(C)); d=[T[i]-C[i] for i in c]
    m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d))
    print(f"\n  foresight on top of occupancy: {m*1000:+.0f}ms +/- {se*1000:.0f} (t={m/se:.1f})")
    print("   ~0 or negative -> CLAIM 2 HOLDS on a clean engine")
except Exception as e: print("  (pending)", e)
PYX

# --- priority 2: claim 1, clean --------------------------------------------
run_arm bypass_fx  "RLKV_TIER_READ_BYPASS=1"
# --- priority 3: the combined headline, clean ------------------------------
run_arm combined_fx "RLKV_TIER_READ_BYPASS=1 $WARM RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_combined_fx.json"

echo "=== CLEAN SET DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PYX' >> $LOG 2>&1
import json, math, os, statistics as st
def load(p):
    d=json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None}
b=load("results/prefetch_ceiling/none_fx.json")
print("FULL CLEAN SET -- paired vs none_fx (all arms share one engine build)")
print(f"{'arm':>13} {'n':>6} {'mean':>8} {'delta':>10} {'se':>6} {'t':>6} {'cut':>7}")
for n in ["bypass_fx","trough_fx","clairv2_fx","combined_fx"]:
    f=f"results/prefetch_ceiling/{n}.json"
    if not os.path.exists(f): continue
    a=load(f); c=sorted(set(b)&set(a)); d=[b[i]-a[i] for i in c]
    m=st.mean(d); se=st.stdev(d)/math.sqrt(len(d)); bm=st.mean([b[i] for i in c])
    print(f"{n:>13} {len(c):>6} {st.mean([a[i] for i in c]):>8.3f} {m*1000:>9.0f}ms {se*1000:>6.0f} {m/se:>6.1f} {100*m/bm:>6.1f}%")
PYX
echo "=== CLEAN SET ANALYSIS COMPLETE ===" >> $LOG
