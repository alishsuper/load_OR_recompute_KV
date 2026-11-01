#!/bin/bash
# QWEN v4.1 SET (Era 8, post-outage kernel 7.0.0-30): goal 3 ("both models") and the
# byte-rate test of claim 1.
#
# Design: IDENTICAL BLOCK GEOMETRY to the Llama set -- GPU 4,096 / DRAM 8,320 / SSD 51,200
# blocks -- with Qwen2.5-7B's GQA block (16 tok x 57,344 B = 917,504 B; Llama's is
# 8,388,608 B, 9.14x). Same request sequence (hiloc4800 is hiloc4800L re-tokenised; same
# corpus/seed/reuse 0.783), same stoch_a schedule, same warm-index selection, same
# substrate (v4.1), conc 8 on 4 slots. So the block-level access pattern is the same and
# only bytes-per-block differ: if the fetch-vs-recompute verdict flips, byte rate is the
# only explanation left.
#   q_none   : baseline
#   q_bypass : SSD read bypass (claim 1 on GQA)   -- pre-registered (08-23 20:00): bypass
#              HURTS or ~0 on Qwen (fetch of 0.9 MB blocks is cheaper than recompute),
#              i.e. claim 1 inverts at GQA byte rates -> a byte-rate crossover
#   q_trough : one-bit idle-gated warming (claim 2 on GQA) -- pre-registered: ~0 to small
#              positive (on GQA a hit IS worth fetching, so the benefit channel may exist)
# TP=1 (single GPU; Qwen fits). Runs after the Belady v4 pair (waits on its marker).
set -u
cd "$(dirname "$0")/.."
LOG=logs/qwen_v4_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the Belady v4 pair"
for i in $(seq 1 400); do
  grep -q "BELADY V3 PAIR COMPLETE" logs/belady_rec_v4_chain.log 2>/dev/null && break
  sleep 120
done
say "belady done; starting Qwen v4.1 set"

BLOCK=917504
KV=$((4096*BLOCK)); DRAM=$((8320*BLOCK)); SSD=$((51200*BLOCK))

run() { # tag extra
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
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=1 \
    RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct \
    SSD_BYTES=$SSD DRAM_BYTES=$DRAM KV_CACHE_BYTES=$KV \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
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

WARM_A="RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"
run q_none   ""
run q_bypass "RLKV_TIER_READ_BYPASS=1"
run q_trough "$WARM_A RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_q_trough.json"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
b=load("q_none")
print(f"QWEN v4.1 SET (block geometry = Llama; GQA block 0.92 MB): q_none mean={st.mean(b.values()):.3f}s n={len(b)}")
for arm, llama_ref in [("q_bypass","Llama bypass_v4b +3865ms t=21 (-35.4%)"),("q_trough","Llama trough_v4 -863ms t=-3.8")]:
    t=load(arm); c=sorted(set(b)&set(t)); dl=[b[i]-t[i] for i in c]; m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    print(f"  {arm}: delta {m*1000:+.0f}ms +/-{se*1000:.0f} t={m/se:.1f} cut={100*m/st.mean(b[i] for i in c):+.1f}%  [{llama_ref}]")
PY
for a in q_bypass q_trough; do
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/q_none.json results/prefetch_ceiling/$a.json >> $LOG 2>&1
done
echo "=== QWEN V4 ANALYSIS COMPLETE ===" >> $LOG
