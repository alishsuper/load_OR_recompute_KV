#!/bin/bash
# STOCK vLLM TIER CONTROL — separates "multi-tier KV caching does this" from "YOUR tier does this".
#
# WHY. Every "tiers cost 40%" number in this project is measured on OUR tier: our synchronous
# lookup, our store backpressure, our bounded FS tier, our eviction. The obvious reviewer
# question is whether the degradation is a property of multi-tier KV caching or an artifact
# of our implementation. gpuonly_v4 is the right NO-TIER reference (native vLLM, no connector
# at all, already banked in Era 8), but we have never run vLLM's OWN tiering stack.
#
# STOCK_TIER=1 swaps spec_name RLKVTieringSpec -> TieringOffloadingSpec, vLLM's shipped spec,
# with NONE of our hooks: its async lookup protocol, its unbounded store queue, its built-in
# LRU. RLKVTieringSpec subclasses it, so only the spec changes.
#
# SCOPED TO GPU + DRAM, DELIBERATELY. vLLM's FileSystemTierManager has NO capacity and NO
# eviction -- that is precisely why bounded_fs_tier.py exists ("grep capacity|max_bytes|evict
# returns nothing"). This workload touches 440,979 unique blocks; at Llama's 8.39 MB/block
# that is ~3.5 TB if they all reach disk, against ~1.1 TB free. Filling the root filesystem of
# a SHARED machine that has already needed two manual reboots this week is not an acceptable
# cost for a control. The DRAM tier is bounded by cpu_bytes_to_use, so it is safe -- and it
# maps exactly onto a reference we already hold.
#
# THE COMPARISON (all Era 8, same kernel/driver, same workload/schedule/geometry):
#   gpuonly_v4  native vLLM, no connector        6.67 s   [banked]
#   bypass_v4c  OUR tier, GPU+DRAM               6.85 s   [banked]  -> our DRAM tier costs 187 ms
#   stock_dram  vLLM's OWN spec, GPU+DRAM        ?        [this arm]
#
# PRE-REGISTERED (2026-08-26 08:20, before the arm runs):
#   * stock_dram costs roughly the same as bypass_v4c (within a few hundred ms of gpuonly)
#     => the effect belongs to multi-tier KV caching, not to our implementation. Strongest
#     outcome for the paper, and the one the reviewer question needs.
#   * stock_dram costs MUCH more => vLLM's shipped async lookup + unbounded store queue are
#     worse than our v4.1 fixes, which we already measured losing by 9.1 s at fixed offered
#     load. Also supports the finding, but the headline must then be stated on OUR substrate.
#   * stock_dram PAYS (faster than gpuonly) => the DRAM-tier cost is OUR artifact. That would
#     be a serious blow to the DRAM half of the per-tier accounting and we would say so
#     plainly; note the SSD-tier result (+4,238 ms) is a separate, larger measurement.
set -u
cd "$(dirname "$0")/.."
LOG=logs/stock_tier_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the congestion test"
for i in $(seq 1 400); do
  grep -q "CONGESTION TEST COMPLETE" logs/congestion_chain.log 2>/dev/null && break
  sleep 120
done
say "congestion test done; starting the stock-vLLM tier control"

# 08-27 16:30: this optional arm yields to two runners queued after the gate sweep -- the
# drift A/B (names the substrate variable) and the same-session claim-1 pair (the paper's
# number). Both matter for Monday; this one answers a reviewer question and can go last.
# Each is waited on only if it is actually queued (its lock dir exists), 14 h cap each.
for R in drift_ab:"DRIFT AB COMPLETE" claim1_pair:"CLAIM1 PAIR (COMPLETE|FAILED)"; do
  NAME=${R%%:*}; MARK=${R#*:}
  if [ -d "logs/.${NAME}.lock" ]; then
    say "yielding to queued ${NAME}"
    for i in $(seq 1 840); do grep -qE "$MARK" "logs/${NAME}_chain.log" 2>/dev/null && break; sleep 60; done
  fi
done

ARM=stock_dram
V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
rm -rf data/ssd_tier; mkdir -p data/ssd_tier
echo "=== $ARM START $(date +%H:%M) (vLLM's own TieringOffloadingSpec, GPU+DRAM only) ===" >> $LOG
( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 300); do sleep 300
    S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi; LAST=$N
  done ) & WD=$!
# No SSD_BYTES => no secondary tier at all in the stock config (see STOCK_TIER in run_baseline.sh).
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 STOCK_TIER=1 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
say "$ARM exit $?"
kill $WD 2>/dev/null
# VERIFY BY EFFECT (trap #7): it must really be vLLM's spec, with none of our hooks loaded.
say "  STOCK_TIER banner: $(grep -c 'STOCK_TIER' logs/${ARM}.out 2>/dev/null)"
say "  RLKV hooks present (MUST be 0): $(grep -c 'SYNC LOOKUP ACTIVE\|RLKV-SSD tier' logs/serve_standard_lru_${ARM}.log 2>/dev/null)"
say "  disk written by the stock tier: $(du -sh data/ssd_tier 2>/dev/null | cut -f1) (expect ~0 -- DRAM only)"
if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
fi

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math, os
def load(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    d=json.load(open(p))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error") and r.get("ttft") is not None}
def vs_gpuonly(arm, label):
    g,t = load("gpuonly_v4"), load(arm)
    if t is None: print(f"  {label:<34} (not run)"); return
    c=sorted(set(g)&set(t)); dl=[t[i]-g[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    print(f"  {label:<34}{st.mean(t[i] for i in c):>7.2f}s   tier costs {m*1000:>+7.0f}±{se*1000:<4.0f} t={m/se:>5.1f}  n={len(c)}")
print("STOCK vLLM TIER CONTROL — is the DRAM-tier cost ours, or the architecture's?")
print(f"  {'gpuonly_v4 (native vLLM, no tiers)':<34}{st.mean(load('gpuonly_v4').values()):>7.2f}s   reference")
vs_gpuonly("bypass_v4c", "bypass_v4c (OUR tier, GPU+DRAM)")
vs_gpuonly("stock_dram", "stock_dram (vLLM'S OWN, GPU+DRAM)")
print()
print("  pre-registered: similar cost => the effect is multi-tier KV caching's, not ours.")
print("  much larger => vLLM's async lookup + unbounded store queue are worse than our v4.1.")
print("  stock PAYS => the DRAM-tier cost is our artifact; say so (SSD result is separate).")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/gpuonly_v4.json results/prefetch_ceiling/stock_dram.json >> $LOG 2>&1
echo "=== STOCK TIER CONTROL COMPLETE ===" >> $LOG
