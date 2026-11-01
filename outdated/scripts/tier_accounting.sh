#!/bin/bash
# PER-TIER ACCOUNTING (Era 8, v4.1): is each tier worth fetching from?
#   GPU only            : NO_TIERING=1 (native vLLM prefix cache, no connector)
#   GPU + DRAM          : RLKV_TIER_READ_BYPASS=1 (SSD reads off)            -> bypass_v4c / q_bypass
#   GPU + DRAM + SSD    : full stack                                          -> belady_rec_v4 / q_none
# Claim 1 showed the SSD tier is net-negative on Llama (MHA, 512 KB/token). This set
# completes the table on both models so the paper can state a per-tier fetch-vs-recompute
# rule set by byte rate, not "drop tiers". All arms in-era (post-outage kernel 7.0.0-30).
# Pre-registered (08-24 00:10): Llama DRAM tier still pays (gpuonly slower than bypass);
# Qwen SSD tier pays (q_bypass slower than q_none) -> crossover between tiers by byte rate.
# Runs after the Belady live re-run.
set -u
cd "$(dirname "$0")/.."
LOG=logs/tier_accounting_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the Belady live re-run"
for i in $(seq 1 400); do
  grep -q "BELADY V4 LIVE RERUN COMPLETE" logs/belady_rec_v4_chain.log 2>/dev/null && break
  sleep 120
done
say "starting tier accounting"

run() { # tag policy-log-prefix extra
  ARM=$1; EXTRA=${2:-}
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
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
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

WL=hiloc4800L
run gpuonly_v4 "$LLAMA NO_TIERING=1"
run bypass_v4c "$LLAMA RLKV_TIER_READ_BYPASS=1"
WL=hiloc4800
run q_gpuonly  "$QWEN NO_TIERING=1"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math, os
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
def pair(base, arm):
    b=load(base); t=load(arm); c=sorted(set(b)&set(t)); dl=[b[i]-t[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return f"{arm} vs {base}: n={len(c)} base={st.mean(b[i] for i in c):.3f}s arm={st.mean(t[i] for i in c):.3f}s delta={m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} (+ = arm faster)"
print("PER-TIER ACCOUNTING, in-era (Era 8, v4.1)")
print("LLAMA (MHA, 8.4 MB/block):")
print("  ", pair("belady_rec_v4","bypass_v4c"), "   [GPU+DRAM vs all tiers]")
print("  ", pair("bypass_v4c","gpuonly_v4"), "   [GPU only vs GPU+DRAM]")
print("  ", pair("belady_rec_v4","gpuonly_v4"), "   [GPU only vs all tiers]")
if os.path.exists("results/prefetch_ceiling/q_none.json") and os.path.exists("results/prefetch_ceiling/q_bypass.json"):
    print("QWEN (GQA, 0.92 MB/block):")
    print("  ", pair("q_none","q_bypass"), "   [GPU+DRAM vs all tiers]")
    print("  ", pair("q_bypass","q_gpuonly"), "   [GPU only vs GPU+DRAM]")
    print("  ", pair("q_none","q_gpuonly"), "   [GPU only vs all tiers]")
PY
for p in "belady_rec_v4 bypass_v4c" "bypass_v4c gpuonly_v4" "q_none q_gpuonly"; do set -- $p
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/$1.json results/prefetch_ceiling/$2.json >> $LOG 2>&1
done
echo "=== TIER ACCOUNTING COMPLETE ===" >> $LOG
