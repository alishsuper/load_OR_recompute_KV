#!/bin/bash
# TP x BYTES INTERACTION — the only cell of the 2x2 nobody has run.
#
# WHY. Four mechanisms have now been eliminated, each on its correct leg:
#     disk I/O               8x disk dose            0.8% of throughput
#     recompute throughput   Qwen TP=1 -> TP=2       4% of tier value
#     queueing amplification conc=8 -> conc=2        5x of a 42.8x effect
#     critical-path bytes    8x PCIe dose (7.08x verified)   8% of tier value
# EVERY ONE IS SINGLE-FACTOR. TP was varied on small blocks; bytes were varied at TP=1.
# If the effect is an INTERACTION, all four come back null exactly as they did.
#
# THE HYPOTHESIS. Under TP=2 both workers must have their KV shards before the batch can
# proceed — a synchronisation barrier that does not exist at TP=1, and which would defeat
# transfer/compute overlap. That overlap is measurable: 08-26 the 8x PCIe dose added 70
# ms/request of VERIFIED critical-path transfer to Qwen (TP=1) and cost only 151 ms of TTFT,
# an amplification of 2.2x — while the same ~99 ms/request on Llama (TP=2) produces 4,238 ms,
# an amplification of 42.8x. Same code, same tier, same instrument. Transfer is overlapped on
# one and not the other.
#
# THE DESIGN. The 2x2 on ONE model, with three cells already banked:
#     TP=1, 1x   q_none / q_bypass       tier PAYS +1,434
#     TP=1, 8x   q_pcie8 / q_pcie8_byp   tier PAYS +1,316
#     TP=2, 1x   q_tp2 / q_tp2_byp       tier PAYS (+30% throughput)
#     TP=2, 8x   <- THIS RUNNER
#
# WHY QWEN AND NOT LLAMA AT TP=1. Llama at TP=1 cannot hold a 16 GiB KV cache beside 13.5 GB
# of weights on a 24 GB card, so it would need the GPU cache shrunk — varying TWO things at
# once, which is exactly the capacity confound that voided the first disk sweep. It would
# also cost ~5 h/arm and need a matched TP=2 control at the reduced size: 4 arms, ~16 h.
# This runner tests the SAME hypothesis in 2 arms and ~4 h, within one model, with no
# geometry change at all — the config is q_tp2's verbatim plus the dose.
#
# PRE-REGISTERED 2026-08-26 21:0x, before either arm runs:
#   * If the mechanism is TP x bytes, the tier's value at TP=2 + 8x FALLS SHARPLY from the
#     +1,434 baseline and plausibly turns NEGATIVE — reproducing Llama's sign inside one
#     model, which is what four single-factor tests each failed to do.
#   * FALSIFIER: if the tier still pays roughly what it pays in the other three cells
#     (> +1,000 ms), the interaction is rejected too. Claim 1 then has FIVE eliminated
#     candidates and no identified mechanism, and we report it that way and stop looking.
#   * Quantitatively: the three banked cells all sit at +1,300 to +1,450 ms. A fourth cell
#     inside that band is a null; outside it is the interaction.
#
# VERIFY BY EFFECT (trap #7): CPU->GPU time must scale ~7x as it did at TP=1 (12 -> 82
# ms/req). A flat time means the dose did not reach the workers and both arms are VOID.
set -u
cd "$(dirname "$0")/.."
LOG=logs/tp_interaction_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the PCIe curve stage"
for i in $(seq 1 500); do
  grep -qE "PCIE CURVE (COMPLETE|ABORTED|FAILED)" logs/pcie_curve_chain.log 2>/dev/null && break
  sleep 120
done
say "starting the TP x bytes interaction test"

BLOCK=917504
PAD=8
run() { # tag extra_env
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) (Qwen TP=2, PCIe dose ${PAD}x) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 400); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  # Idle sampler: records the GPU duty cycle beside the arm so a tier-ON arm can be
  # compared against its bypass twin. 250 ms deliberately -- faster polling takes a driver
  # lock often enough to add latency to CUDA calls, i.e. to CREATE the stall it measures.
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  # Config copied verbatim from qwen_tp2_pair.sh; the ONLY addition is the dose.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct \
    SSD_BYTES=$((51200*BLOCK)) DRAM_BYTES=$((8320*BLOCK)) KV_CACHE_BYTES=$((4096*BLOCK)) \
    RLKV_PCIE_PAD_FACTOR=$PAD \
    RLKV_PYTHONPATH_PREPEND="$PWD/pcie_hook" RLKV_REPO="$PWD" $EXTRA \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"; kill $WD 2>/dev/null
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null
}

run q_tp2_pcie8      ""
run q_tp2_pcie8_byp  "RLKV_TIER_READ_BYPASS=1"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
def s(a):
    p=f"results/prefetch_ceiling/{a}.json"
    return json.load(open(p))["summary"] if os.path.exists(p) else None
def leg(a):
    x=s(a)
    if not x: return None
    B=T=None
    for k,v in x.get("kv_offload",{}).items():
        if "total_bytes" in k and "CPU_to_GPU" in k: B=v
        if "total_time"  in k and "CPU_to_GPU" in k: T=v
    return B,T,x
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]:r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def tv(keep,byp):
    A,B=rows(keep),rows(byp)
    if A is None or B is None: return None
    c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]
    m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    return m*1000, se*1000, m/se, len(c)

print("DOSE VERIFICATION (trap #7 -- by EFFECT; the byte counter shows real descriptors only)")
b=leg("q_tp2"); d=leg("q_tp2_pcie8")
if b and d:
    print(f"  q_tp2       {b[1]/b[2]['n_ok']*1000:>6.0f} ms/req")
    print(f"  q_tp2_pcie8 {d[1]/d[2]['n_ok']*1000:>6.0f} ms/req   "
          f"{(d[1]/d[2]['n_ok'])/(b[1]/b[2]['n_ok']):.2f}x   (TP=1 reference: 7.08x)")
    print("  flat => the dose never reached the workers => BOTH ARMS VOID\n")

print("THE 2x2 ON ONE MODEL (tier value = bypass - keep; + = the tier pays)")
print(f"{'cell':<22}{'tier value':>16}{'t':>8}{'n':>7}")
cells=[("TP=1, 1x bytes","q_none","q_bypass"),
       ("TP=1, 8x bytes","q_pcie8","q_pcie8_byp"),
       ("TP=2, 1x bytes","q_tp2","q_tp2_byp"),
       ("TP=2, 8x bytes","q_tp2_pcie8","q_tp2_pcie8_byp")]
vals=[]
for lab,k,y in cells:
    r=tv(k,y)
    if r is None: print(f"{lab:<22}{'(not run)':>16}"); continue
    m,se,t,n=r; vals.append((lab,m))
    print(f"{lab:<22}{m:>11.0f}±{se:<4.0f}{t:>8.1f}{n:>7}  tier {'PAYS' if m>0 else 'COSTS'}")
print("\n  Llama reference (MHA, TP=2, 1,311 MB/req): tier COSTS 4,238 ms")
print("  PRE-REGISTERED: if the mechanism is TP x bytes, the fourth cell falls sharply from")
print("  the +1,300..+1,450 band the other three occupy, and plausibly turns NEGATIVE.")
print("  FALSIFIER: a fourth cell still paying > +1,000 ms rejects the interaction too --")
print("  FIVE eliminated candidates, no identified mechanism, and we stop looking.")
if len(vals)==4:
    others=[m for l,m in vals[:3]]; last=vals[3][1]
    print(f"\n  three banked cells: {min(others):.0f} .. {max(others):.0f} ms")
    print(f"  fourth cell: {last:.0f} ms -> "
          f"{'*** OUTSIDE the band: INTERACTION ***' if last < 1000 else 'inside the band: NULL'}")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
  results/prefetch_ceiling/q_tp2_pcie8.json \
  results/prefetch_ceiling/q_tp2_pcie8_byp.json >> $LOG 2>&1
if [ -s "results/prefetch_ceiling/q_tp2_pcie8_byp.json" ]; then
  echo "=== TP INTERACTION COMPLETE ===" >> $LOG
else
  echo "=== TP INTERACTION FAILED: q_tp2_pcie8_byp did not bank ===" >> $LOG
  echo "ARM_FAILED q_tp2_pcie8_byp $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
say "launching the Llama PCIe dose"
nohup setsid bash scripts/llama_pcie_dose.sh > logs/llama_dose_launch.out 2>&1 < /dev/null &
