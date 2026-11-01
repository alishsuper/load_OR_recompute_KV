#!/bin/bash
# BYTE-DOSE SWEEP — turns claim 1's crossover from an inference into a measurement.
#
# THE PROBLEM. Claim 1 currently rests on two points from two MODELS:
#   Llama-2-7B (MHA)  8.39 MB/block -> SSD tier COSTS 4,238 ms (t=21.2)
#   Qwen2.5-7B (GQA)  0.92 MB/block -> SSD tier PAYS  1,434 ms (t=-48.3)
# A reviewer can fairly say: you changed the MODEL, not the byte rate. The two
# differ in prefill FLOPs, attention structure and reuse pattern as well as bytes.
#
# THE INSTRUMENT. RLKV_TIER_PAD_FACTOR=N writes each block followed by (N-1)
# blocks of distinct filler and reads the whole object back, handing the engine
# only the real block. KV is byte-identical (tests/test_pad_instrument.py), so
# outputs are unchanged and the run stays lossless; only the TRANSFER term moves.
#
# THE SWEEP. One model (Qwen, where the tier pays), one variable:
#   q_pad1  = q_none (already banked, factor 1)   0.92 MB/block
#   q_pad2                                        1.84 MB/block
#   q_pad4                                        3.67 MB/block
#   q_pad8                                        7.34 MB/block  (~Llama's 8.39)
# Tier capacity is held in BLOCKS, so the hit rate is unchanged by construction
# and only bytes-in-flight differ. SSD_BYTES is scaled by N because the padded
# objects are N x larger on disk (capacity in blocks stays 51,200).
#
# PRE-REGISTERED (2026-08-24 15:20, before any arm runs):
#   * the tier's benefit shrinks monotonically as N rises;
#   * it crosses zero between N=4 and N=8, i.e. at 3.7-7.3 MB/block;
#   * at N=8 the sign matches Llama's (tier costs), reproducing the cross-model
#     result WITHIN one model.
# FALSIFIER: if the benefit is flat in N, bytes are NOT the causal term and
# claim 1 must be restated as a per-model empirical finding, not a byte-rate law.
# That outcome is publishable too, and we report it either way.
#
# Runs after the LMCache probe. Wall ~100 min/arm (Qwen pace 48 req/min) + pad I/O.
set -u
cd "$(dirname "$0")/.."
LOG=logs/byte_dose_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
# 08-24 23:40: promoted ahead of the LMCache probe. That arm failed four separate ways
# tonight (2x box wedge from a per-worker memory error, 1x self-inflicted cgroup OOM,
# 1x flashinfer JIT needing nvcc) and must not hold the GPU while it is debugged.
# This sweep runs on the vLLM 0.26 stack that has been stable all day, Qwen at TP=1,
# so it cannot hit the TP=2 shared-memory wedge at all.
say "starting byte-dose sweep"

BLOCK=917504
run() { # tag pad_factor extra_env
  ARM=$1; PAD=$2; EXTRA=${3:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  # Padded objects are PAD x larger on disk; capacity in BLOCKS is unchanged so
  # the hit rate is identical across the sweep -- only bytes moved differ.
  # CAPACITY MUST NOT SCALE WITH PAD. The tier derives its block capacity as
  # capacity_bytes / block_size using the UNPADDED block size, so multiplying SSD_BYTES by
  # PAD silently doubled/quadrupled the CACHE as well as the bytes per fetch. Measured
  # 08-25 13:58: q_pad2 ran at capacity=102400 blocks vs q_none's 51200, its keep-arm got
  # FASTER (4.60 -> 3.95 s) because it cached twice as much, and the tier's apparent value
  # ROSE (+1,434 -> +2,083 ms) — the exact confound this sweep exists to avoid. Holding
  # SSD_BYTES fixed keeps capacity at 51,200 blocks at every dose; only bytes-in-flight and
  # the on-disk footprint (up to 376 GB at 8x, of 1.3 TB free) change.
  SSD=$((51200 * BLOCK)); DRAM=$((8320 * BLOCK)); KV=$((4096 * BLOCK))
  df -B1 --output=avail / | tail -1 | awk -v need=$SSD '{if ($1 < need*1.1) print "  WARNING: disk headroom tight for pad="'"$PAD"'}' >> $LOG
  echo "=== $ARM START $(date +%H:%M) (pad=${PAD}x, block $(echo "scale=2; $BLOCK*$PAD/1048576" | bc) MB) ===" >> $LOG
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
    RLKV_TIER_PAD_FACTOR=$PAD $EXTRA \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  kill $WD 2>/dev/null
  # Launch check by EVIDENCE, not banner (trap #7): a padded object on disk must
  # actually be PAD x block_size, and the engine must report the instrument.
  say "  banner=$(grep -c 'BYTE-DOSE PAD INSTRUMENT ACTIVE' logs/serve_standard_lru_${ARM}.log)"
  # VERIFY BY EFFECT: block capacity must be 51,200 at EVERY dose, else the arm varied two
  # things at once and its point on the curve is meaningless.
  CAP=$(grep -ohE 'capacity=[0-9]+ blocks' logs/serve_standard_lru_${ARM}.log 2>/dev/null | grep -oE '[0-9]+' | sort -rn | head -1)
  say "  tier block capacity: ${CAP:-unknown} (MUST be 51200)"
  [ "${CAP:-0}" = "51200" ] || say "  *** CAPACITY WRONG for $ARM -- this dose point is CONFOUNDED ***"
  SAMPLE=$(find "$PWD/data/ssd_tier" -type f -name '*' -size +1k 2>/dev/null | head -1)
  [ -n "$SAMPLE" ] && say "  sample object $(stat -c%s "$SAMPLE") bytes (expect $((BLOCK*PAD)))"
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

# Bypass arms at each dose: the tier's VALUE is (bypass - baseline) at that dose,
# exactly as measured at pad=1 by q_bypass vs q_none. Two arms per dose.
BYP="RLKV_TIER_READ_BYPASS=1"
run q_pad2      2
run q_pad2_byp  2 "$BYP"
run q_pad4      4
run q_pad4_byp  4 "$BYP"
run q_pad8      8
run q_pad8_byp  8 "$BYP"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math, os
BLOCK_MB = 917504 / 1048576
def load(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    d=json.load(open(p))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error")}
def tier_value(base_arm, byp_arm):
    """Value of the SSD tier = how much WORSE bypassing it makes TTFT.
    Positive => the tier pays (fetching is worth it); negative => it costs."""
    b, t = load(base_arm), load(byp_arm)
    if b is None or t is None: return None
    c=sorted(set(b)&set(t)); dl=[t[i]-b[i] for i in c]      # bypass - keep
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c)
print("BYTE-DOSE SWEEP (Qwen2.5-7B, one model, only bytes/block varies)")
print(f"{'pad':>4}{'MB/block':>10}{'tier value (ms)':>20}{'t':>8}{'n':>7}")
rows=[("1x","q_none","q_bypass"),("2x","q_pad2","q_pad2_byp"),
      ("4x","q_pad4","q_pad4_byp"),("8x","q_pad8","q_pad8_byp")]
for lab, base, byp in rows:
    n=int(lab[:-1]); r=tier_value(base, byp)
    if r is None:
        print(f"{lab:>4}{n*BLOCK_MB:>10.2f}{'(not run)':>20}")
        continue
    m,se,t,cnt = r
    verdict = "PAYS" if m>0 else "COSTS"
    print(f"{lab:>4}{n*BLOCK_MB:>10.2f}{m:>14.0f} +/-{se:<4.0f}{t:>8.1f}{cnt:>7}  tier {verdict}")
print()
print("Llama reference (different model, 8.39 MB/block): tier COSTS 4,238 ms (t=21.2)")
print("Pre-registered: monotone decline, zero crossing between 4x and 8x (3.7-7.3 MB).")
PY
for p in q_pad2:q_pad2_byp q_pad4:q_pad4_byp q_pad8:q_pad8_byp; do A=${p%%:*}; B=${p##*:}
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/$A.json results/prefetch_ceiling/$B.json >> $LOG 2>&1
done
echo "=== BYTE DOSE ANALYSIS COMPLETE ===" >> $LOG
