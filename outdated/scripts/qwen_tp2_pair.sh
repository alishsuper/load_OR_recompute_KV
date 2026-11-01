#!/bin/bash
# QWEN TP=2 PAIR — isolates the RECOMPUTE side of the fetch-vs-recompute decision.
#
# WHY. The byte-dose sweep falsified the byte-rate explanation: quadrupling bytes moved cost
# the tier only 73 ms of its 1,434 ms value (1x +1434 -> 2x +1377 -> 4x +1361, decelerating).
# The arithmetic says why: Llama fetches ~1.08 GB/request = ~360 ms of I/O at NVMe speed,
# yet its tier penalty is 4,238 ms -- ~92% of the penalty is NOT I/O time. Bytes are a minor
# term; something else dominates.
#
# The remaining structural difference between the two models is TENSOR PARALLELISM:
#   Llama-2-7B  TP=2  -> prefill across two GPUs, recompute ~2x cheaper
#   Qwen2.5-7B  TP=1  -> prefill on one GPU
# Every Qwen arm in the project so far is TP=1, so "MHA vs GQA" has been confounded with
# "TP=2 vs TP=1" from the beginning. Padding cannot reach this: it only moves the fetch side.
#
# THE TEST. Same model, same workload, same schedule, same tier geometry in BLOCKS, same
# byte rate -- only prefill throughput changes.
#   q_tp2      : Qwen, TP=2, tier on
#   q_tp2_byp  : Qwen, TP=2, SSD reads off
# Tier value = (q_tp2_byp - q_tp2), directly comparable to the TP=1 value of +1,434 ms.
#
# PRE-REGISTERED (2026-08-25 22:20, before the arms run):
#   * If recompute throughput is the discriminator, the tier's value SHRINKS SHARPLY at TP=2
#     -- cheaper recompute makes fetching less attractive. A drop below ~+700 ms (half) would
#     implicate TP as a first-order term.
#   * If the value stays near +1,400 ms, TP is NOT the explanation either, and the remaining
#     candidate is something about the Llama deployment we have not isolated -- report that
#     openly rather than inventing a third story.
# Either way the measurement stands on its own: it tells a practitioner whether GPU count
# changes the tiering decision, which is actionable regardless of which way it lands.
#
# Runs after the byte-dose sweep. Qwen fits on one GPU at TP=1; at TP=2 the KV budget per
# GPU halves, so KV_CACHE_BYTES is kept at the SAME TOTAL (4,096 blocks) for comparability.
set -u
cd "$(dirname "$0")/.."
LOG=logs/qwen_tp2_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the byte-dose sweep"
for i in $(seq 1 400); do
  grep -q "BYTE DOSE ANALYSIS COMPLETE" logs/byte_dose_chain.log 2>/dev/null && break
  sleep 120
done
say "byte-dose done; starting Qwen TP=2 pair"

BLOCK=917504
run() { # tag extra
  ARM=$1; EXTRA=${2:-}
  tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE -- skipping"; return 0; }
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) (Qwen TP=2) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 300); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct \
    SSD_BYTES=$((51200*BLOCK)) DRAM_BYTES=$((8320*BLOCK)) KV_CACHE_BYTES=$((4096*BLOCK)) \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  kill $WD 2>/dev/null
  # VERIFY BY EFFECT (trap #7): TP must really be 2, and capacity must match the TP=1 arms.
  say "  TP workers seen: $(grep -ohE 'Worker_TP[0-9]' logs/serve_standard_lru_${ARM}.log 2>/dev/null | sort -u | tr '\n' ' ')"
  CAP=$(grep -ohE 'capacity=[0-9]+ blocks' logs/serve_standard_lru_${ARM}.log 2>/dev/null | grep -oE '[0-9]+' | sort -rn | head -1)
  say "  tier block capacity: ${CAP:-unknown} (MUST be 51200, same as the TP=1 arms)"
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

run q_tp2      ""
run q_tp2_byp  "RLKV_TIER_READ_BYPASS=1"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error") and r.get("ttft") is not None}
def tier_value(base,byp):
    b,t=load(base),load(byp); c=sorted(set(b)&set(t)); dl=[t[i]-b[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c), st.mean(b[i] for i in c), st.mean(t[i] for i in c)
print("QWEN TP=1 vs TP=2 — does prefill throughput change the tiering decision?")
for lab,base,byp in [("TP=1","q_none","q_bypass"),("TP=2","q_tp2","q_tp2_byp")]:
    try:
        m,se,t,n,bm,tm = tier_value(base,byp)
        print(f"  {lab}: keep {bm:.2f}s  bypass {tm:.2f}s  tier value {m:+.0f}±{se:.0f} t={t:.1f} n={n}  {'PAYS' if m>0 else 'COSTS'}")
    except FileNotFoundError:
        print(f"  {lab}: (not run)")
print()
print("  pre-registered: value drops sharply (below ~+700) if recompute throughput is the")
print("  discriminator; stays near +1,400 if TP is not the explanation either.")
print("  Llama reference (TP=2, MHA): tier COSTS 4,238 ms")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/q_tp2.json results/prefetch_ceiling/q_tp2_byp.json >> $LOG 2>&1
echo "=== QWEN TP2 ANALYSIS COMPLETE ===" >> $LOG
