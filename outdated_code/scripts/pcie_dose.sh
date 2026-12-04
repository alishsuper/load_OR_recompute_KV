#!/bin/bash
# PCIe-LEG BYTE DOSE — the decisive test of claim 1's mechanism.
#
# WHY. The disk-leg sweep was built to make bytes-per-block a knob on ONE model and
# settle whether the Llama/Qwen sign flip is caused by transfer volume. It did not do
# that. Measured 2026-08-26 from the engine's own counters:
#     q_none (pad 1x)  CPU->GPU 0.641 TB in 56 s
#     q_pad8 (pad 8x)  CPU->GPU 0.664 TB in 58 s     <-- 1.04x, not 8x
# All of the dose landed on disk->host; the engine is handed only the real block, so
# host->GPU was unchanged BY CONSTRUCTION. That sweep proved disk I/O is not the
# bottleneck (0.8% throughput at 8x) -- a real result we keep -- but the byte
# hypothesis was never tested, and was wrongly recorded as falsified for a day.
#
# WHERE THE CANDIDATE LIVES. Loads are on the critical path, stores are not. Llama
# moves 1,311 MB/request over CPU->GPU, Qwen 133 MB/request: 9.9x, matching the
# 8.39/0.92 MB MHA-vs-GQA block ratio, at near-identical fetch counts (143 vs 130
# blocks/request). This dose puts Qwen's PCIe traffic on Llama's scale, in one model,
# changing nothing else.
#
# HOW. pcie_dose.py appends (N-1) x real_bytes of filler descriptors to the SAME
# swap_blocks_batch call: pinned host -> GPU scratch, same stream, same instant, same
# link. Real descriptors are untouched, so KV is bit-identical and the run is lossless.
# The hook reaches the TP workers via RLKV_PYTHONPATH_PREPEND (the transfer path runs
# in the worker; a patch anywhere else is inert -- trap #7).
#
# PRE-REGISTERED 2026-08-26 12:0x, before either arm runs:
#   * If critical-path PCIe bytes are causal, the tier's value FALLS SHARPLY from its
#     +1,434 ms at 1x, and plausibly crosses zero at 8x -- reproducing Llama's SIGN
#     inside one model, which is what the disk sweep was supposed to do and could not.
#   * FALSIFIER: if the tier still pays roughly +1,434 ms (say > +1,100 ms) at an 8x
#     verified dose, then PCIe bytes are NOT causal either. Bytes would then be dead on
#     BOTH legs, and claim 1 must be reported as a robust empirical finding whose
#     mechanism we have not identified -- honest, and weaker.
#   * DOSE VERIFICATION (trap #7, by EFFECT not banner): vLLM's own byte counter tallies
#     the REAL descriptors only, so it will NOT show the dose -- exactly as with the disk
#     instrument. CPU->GPU TIME must instead scale with N: 56 s at 1x, so expect ~350-450 s
#     at 8x. A flat time means the dose was inert and BOTH arms are VOID.
set -u
cd "$(dirname "$0")/.."
LOG=logs/pcie_dose_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the Era-8 low-load baseline"
for i in $(seq 1 400); do
  grep -qE "ERA8 LOW2 (COMPLETE|FAILED)" logs/era8_low2_chain.log 2>/dev/null && break
  sleep 120
done
say "starting the PCIe dose sweep"

BLOCK=917504
PAD=${RLKV_PCIE_N:-8}
run() { # tag extra_env
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  # Reap orphaned /dev/shm regions BEFORE the preflight: a leak from a pkill -9
  # teardown is 65 GB of a 150 GB tmpfs, and three of them wedged the chain on
  # 2026-08-26 13:45 (OSError: Bad address in SharedOffloadRegion).
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  # Capacity is in BLOCKS and must NOT move with the dose -- the disk sweep's q_pad2
  # scaled SSD_BYTES by PAD, doubled the cache, and made the keep arm FASTER. This dose
  # never touches disk, so the geometry is simply held at the 1x values.
  SSD=$((51200 * BLOCK)); DRAM=$((8320 * BLOCK)); KV=$((4096 * BLOCK))
  echo "=== $ARM START $(date +%H:%M) (Qwen, PCIe dose ${PAD}x) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 400); do sleep 300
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
    RLKV_PCIE_PAD_FACTOR=$PAD \
    RLKV_PYTHONPATH_PREPEND="$PWD/pcie_hook" \
    RLKV_REPO="$PWD" $EXTRA \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  kill $WD 2>/dev/null
  say "  banner: $(grep -c 'PCIe BYTE-DOSE ACTIVE' logs/serve_standard_lru_${ARM}.log 2>/dev/null) (informational only)"
}

BYP="RLKV_TIER_READ_BYPASS=1"
run q_pcie${PAD}      ""
run q_pcie${PAD}_byp  "$BYP"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
def summ(a):
    p=f"results/prefetch_ceiling/{a}.json"
    return json.load(open(p))["summary"] if os.path.exists(p) else None
def leg(a):
    """CPU->GPU bytes and seconds from the engine's own counters."""
    s=summ(a)
    if not s: return None
    B=T=None
    for k,v in s.get("kv_offload",{}).items():
        if "total_bytes" in k and "CPU_to_GPU" in k: B=v
        if "total_time"  in k and "CPU_to_GPU" in k: T=v
    return (B,T,s)
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]:r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def tv(base,byp):
    b,t=rows(base),rows(byp)
    if b is None or t is None: return None
    c=sorted(set(b)&set(t)); dl=[t[i]-b[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c)

PAD=int(os.environ.get("RLKV_PCIE_N","8"))
print("PCIe-LEG BYTE DOSE — Qwen2.5-7B, one model, only host->GPU bytes vary\n")
print("DOSE VERIFICATION (trap #7 -- by EFFECT; the byte counter tallies REAL descriptors only)")
base=leg("q_none")
print(f"{'arm':<14}{'CPU->GPU TB':>13}{'load s':>9}{'vs q_none':>11}")
for a in ["q_none", f"q_pcie{PAD}", "q_bypass", f"q_pcie{PAD}_byp"]:
    r=leg(a)
    if not r: print(f"{a:<14}   (not run)"); continue
    B,T,_=r
    ratio = T/base[1] if base and base[1] else float('nan')
    print(f"{a:<14}{B/1e12:>13.3f}{T:>9.0f}{ratio:>10.2f}x")
print(f"\n  the keep arm's load TIME must be ~{PAD}x q_none's 56 s. Flat => dose INERT => arms VOID.\n")

print("TIER VALUE (bypass - keep; POSITIVE = the tier pays)")
print(f"{'dose':>6}{'tier value':>16}{'t':>8}{'n':>7}")
for lab, b, y in [("1x","q_none","q_bypass"), (f"{PAD}x", f"q_pcie{PAD}", f"q_pcie{PAD}_byp")]:
    r=tv(b,y)
    if r is None: print(f"{lab:>6}{'(not run)':>16}"); continue
    m,se,t,n = r
    print(f"{lab:>6}{m:>11.0f}±{se:<4.0f}{t:>8.1f}{n:>7}  tier {'PAYS' if m>0 else 'COSTS'}")
print("\n  Llama reference (MHA, 1,311 MB/req over PCIe): tier COSTS 4,238 ms (t=-21.2)")
print("  PRE-REGISTERED: value falls sharply from +1,434 ms and plausibly crosses zero at")
print(f"  {PAD}x, reproducing Llama's SIGN within one model.")
print(f"  FALSIFIER: still paying > +1,100 ms at a VERIFIED {PAD}x dose => PCIe bytes are not")
print("  causal either; bytes are then dead on BOTH legs and claim 1 keeps no mechanism.")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
  results/prefetch_ceiling/q_pcie${PAD}.json \
  results/prefetch_ceiling/q_pcie${PAD}_byp.json >> $LOG 2>&1
# A runner must NOT announce COMPLETE when its arm never banked. On 2026-08-26 13:45
# none_low2_v8 died 90 s in (shm exhausted) and this line fired anyway, releasing the next
# script onto a broken box and parking the two behind it on markers that never came. The
# marker now reports what actually happened; downstream waits accept either word, so a
# failure surfaces instead of deadlocking, and its own preflight still guards the restart.
if [ -s "results/prefetch_ceiling/q_pcie${PAD}_byp.json" ]; then
  echo "=== PCIE DOSE COMPLETE ===" >> $LOG
else
  echo "=== PCIE DOSE FAILED: q_pcie${PAD}_byp did not bank ===" >> $LOG
  echo "ARM_FAILED q_pcie${PAD}_byp $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi

# stock_tier_control is re-chained by scripts/era8_trough.sh, which runs next.
# Not relaunched here: two waiting scripts would both see a free GPU and race.
