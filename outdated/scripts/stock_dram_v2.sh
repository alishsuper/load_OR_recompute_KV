#!/bin/bash
# T11 v2 — STOCK vLLM TIER CONTROL, chain-ready (08-29 17:35). The 08-26 runner waited on markers of a
# dead chain and, on 08-28, handed vLLM's unbounded fs tier to the arm (stopped at 42 GB/min). Since the
# run_baseline.sh fix, STOCK_TIER=1 means vLLM's own TieringOffloadingSpec with a DRAM tier only and no
# fs tier at all. This arm answers the reviewer's question -- "is the degradation multi-tier caching's
# or YOUR tier's?" -- on a clean box (T22 v3's stock_dram_replay is the same config under disk
# contention and is reported beside it, not instead of it).
# PRE-REGISTERED 2026-08-26 08:20 (unchanged): stock_dram within a few hundred ms of gpuonly_v4 (6.67 s)
# and bypass_v4c (6.85 s) => the effect belongs to multi-tier KV caching; much slower => vLLM's shipped
# async lookup and unbounded store queue are worse than our fixes; faster than gpuonly => the DRAM-tier
# cost is our artifact and we say so. Verify by effect: STOCK banner, no RLKV hook banner, tier dir empty.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.stock_dram_v2.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate stock_dram_v2, exiting" >> logs/stock_dram_v2_chain.log; exit 0; }
LOG=logs/stock_dram_v2_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
ARM=stock_dram; V='vllm '; B='bench_cl'; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done
tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; echo "=== STOCK DRAM COMPLETE (already banked) ===" >> $LOG; exit 0; }
tools/reap_shm.sh >> $LOG 2>&1
rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
say "=== $ARM START (vLLM's own TieringOffloadingSpec, GPU+DRAM, no fs tier; nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ==="
nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
( LAST=-1; ST=0
  for i in $(seq 1 400); do sleep 60
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
      say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
    S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "$ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi; LAST=$N
  done ) & WD=$!
# stock_tier_control.sh's config verbatim; preflight inside run_baseline.sh; no SSD_BYTES + STOCK_TIER=1 => no secondary tier.
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 STOCK_TIER=1 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
say "$ARM exit $?"
kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
say "  STOCK_TIER banner: $(grep -c 'STOCK_TIER' logs/${ARM}.out 2>/dev/null); RLKV hooks present (MUST be 0): $(grep -c 'SYNC LOOKUP ACTIVE\|RLKV-SSD tier\|CONGESTION-GATED' logs/serve_standard_lru_${ARM}.log 2>/dev/null); tier dir: $(du -sh data/ssd_tier 2>/dev/null | cut -f1) (expect 0)"
if [ -s "results/prefetch_ceiling/${ARM}.json" ]; then
  say "  BANKED $ARM"; say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math, os
def load(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]:r["ttft"] for r in json.load(open(p))["results"] if not r.get("error") and r.get("ttft") is not None}
g=load("gpuonly_v4")
def vs(arm, label):
    t=load(arm)
    if t is None: print(f"  {label:<48} (not run)"); return
    c=sorted(set(g)&set(t)); dl=[t[i]-g[i] for i in c]; m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    print(f"  {label:<48}{st.mean(t[i] for i in c):>7.2f}s   costs {m*1000:>+7.0f}±{se*1000:<4.0f} t={m/se:>5.1f}  n={len(c)}")
print("STOCK vLLM TIER CONTROL — is the DRAM-tier cost ours, or the architecture's?")
print(f"  {'gpuonly_v4 (native vLLM, no tiers)':<48}{st.mean(g.values()):>7.2f}s   reference")
vs("bypass_v4c", "bypass_v4c (OUR tier, reads bypassed)")
vs("stock_dram", "stock_dram (vLLM'S OWN, GPU+DRAM, clean box)")
vs("stock_dram_replay", "stock_dram_replay (same, under T22 v3 disk load)")
print("  pre-registered: similar cost => multi-tier caching's; much larger => vLLM's shipped stack is worse; stock PAYS => our artifact.")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/gpuonly_v4.json results/prefetch_ceiling/stock_dram.json >> $LOG 2>&1
  echo "=== STOCK DRAM COMPLETE ===" >> $LOG
else
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true
  echo "=== STOCK DRAM FAILED: arm did not bank ===" >> $LOG
  echo "ARM_FAILED stock_dram_v2 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
