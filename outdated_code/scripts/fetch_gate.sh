#!/bin/bash
# CONGESTION-GATED FETCH — the method arm (claim 1's deployable form).
#
# Per-tier accounting (08-24, Llama MHA) measured the externality: serving every tier hit
# buys p50 -1.77 s and sells p95 +33.9 s, so mean TTFT is 40% WORSE than not fetching at
# all. Neither static extreme is right: always-fetch has the best median (6.33 s), never-
# fetch the best tail (9.4 s p95). The gate decides per hit, at serving time, on one local
# signal — in-flight load bytes — fetching while the transfer path is quiet and recomputing
# while it is backed up.
#
# Comparison arms are ALREADY BANKED IN-ERA (Era 8, v4.1), so this needs one arm per model:
#   Llama: belady_rec_v4 (always fetch) | bypass_v4c (never fetch) | gpuonly_v4 (no tiers)
#   Qwen : q_none        (always fetch) | q_bypass   (never fetch) | q_gpuonly (no tiers)
# Pre-registered (08-24 13:10): gated_v4 beats BOTH extremes on mean TTFT — p50 near the
# always-fetch arm (6.3-7.0 s) and p95 near the never-fetch arm (10-14 s). On Qwen the gate
# should be ~neutral vs q_none (GQA fetches are cheap; the gate rarely trips).
# Cap = 256 MB in-flight load bytes (~30 Llama blocks, ~one burst of concurrent loads).
set -u
cd "$(dirname "$0")/.."
LOG=logs/fetch_gate_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the tier-accounting set"
for i in $(seq 1 400); do
  grep -q "TIER ACCOUNTING COMPLETE" logs/tier_accounting_chain.log 2>/dev/null && break
  sleep 120
done
say "starting fetch-gate arms"

run() { # tag workload extra
  ARM=$1; WL=$2; EXTRA=$3
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 300); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  env CONCURRENCY=8 MAX_NUM_SEQS=4 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RLKV_FETCH_GATE_BYTES=268435456 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/${WL}/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  kill $WD 2>/dev/null
  if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
    .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
  fi
}

LLAMA="TENSOR_PARALLEL=2 RLKV_MODEL=$PWD/models/llama-2-7b-hf SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184"
BLOCK=917504
QWEN="TENSOR_PARALLEL=1 RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct SSD_BYTES=$((51200*BLOCK)) DRAM_BYTES=$((8320*BLOCK)) KV_CACHE_BYTES=$((4096*BLOCK))"

run gated_v4 hiloc4800L "$LLAMA"
run q_gated  hiloc4800  "$QWEN"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math, os
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
def pct(v,q):
    v=sorted(v); return v[min(int(q*len(v)), len(v)-1)]
def row(lab,a):
    v=list(load(a).values())
    print(f"  {lab:<26}{st.mean(v):>7.2f}s{pct(v,.5):>8.2f}s{pct(v,.95):>8.1f}s{pct(v,.99):>8.1f}s")
def pair(base,arm):
    b,t=load(base),load(arm); c=sorted(set(b)&set(t)); dl=[b[i]-t[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    print(f"    {arm} vs {base}: {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} ({100*m/st.mean(b[i] for i in c):+.1f}%)")
print("FETCH-GATE RESULTS  (config, mean, p50, p95, p99)")
print("LLAMA (MHA):")
for lab,a in [("always fetch","belady_rec_v4"),("never fetch (SSD off)","bypass_v4c"),
              ("no tiers","gpuonly_v4"),("CONGESTION-GATED","gated_v4")]:
    if os.path.exists(f"results/prefetch_ceiling/{a}.json"): row(lab,a)
for b in ["belady_rec_v4","bypass_v4c","gpuonly_v4"]: pair(b,"gated_v4")
if os.path.exists("results/prefetch_ceiling/q_gated.json"):
    print("QWEN (GQA):")
    for lab,a in [("always fetch","q_none"),("never fetch (SSD off)","q_bypass"),
                  ("no tiers","q_gpuonly"),("CONGESTION-GATED","q_gated")]:
        if os.path.exists(f"results/prefetch_ceiling/{a}.json"): row(lab,a)
    for b in ["q_none","q_bypass"]: pair(b,"q_gated")
PY
for p in belady_rec_v4:gated_v4 bypass_v4c:gated_v4 q_none:q_gated; do A=${p%%:*}; B=${p##*:}
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/$A.json results/prefetch_ceiling/$B.json >> $LOG 2>&1
done
echo "=== FETCH GATE ANALYSIS COMPLETE ===" >> $LOG
