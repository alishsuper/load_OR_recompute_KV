#!/bin/bash
# LLAMA PCIe DOSE — the direct answer to "does this hold on hardware I own?"
#
# WHY. Risk 5 is that everything we measured comes from one box: two consumer RTX 3090s on
# a PCIe gen4 x8 link, while HCache reports tiers WINNING on A100 + enterprise NVMe. The
# plan for that risk was the dose curve; the 8x Qwen dose killed it, because an 8% response
# gives a curve nothing to trace.
#
# BUT THAT NULL IS ITSELF A HARDWARE RESULT, and it was under-read. Stated as hardware:
# WE MADE THE PCIe LINK 7x SLOWER AND THE TIER'S VALUE MOVED 8%. Link bandwidth is close to
# irrelevant to whether the tier pays -- on Qwen. The model our headline lives on has NEVER
# been dosed. This runner fixes that, and it is the sharpest test of risk 5 we can run
# without borrowing a machine.
#
# WHY 2x AND NOT 8x. The two hypotheses predict a 20x different outcome at 2x, and 8x would
# be unusable if the Llama-like one is right:
#     dose 2x  -> +114 ms/req of transfer  =>  TTFT +4.9 s (Llama-like, amp 42.8x)
#                                          or  TTFT +0.25 s (Qwen-like, amp 2.2x)
#     dose 8x  -> +798 ms/req              =>  TTFT +34 s (Llama-like) on an 11.09 s baseline
# A 2x dose is diagnostic AND survivable. If it comes back ambiguous, 4x follows.
#
# GPU HEADROOM. A Llama TP=2 engine leaves ~790-880 MiB free per card. The scratch buffer is
# RLKV_PCIE_SLOTS x 1 MiB per WORKER, so it is set to 16 here rather than the default 32 --
# 16 MiB per card against ~790 MiB free. Qwen at TP=1 had room for the default; Llama does not
# have that luxury, and an OOM during cudagraph capture is the 09:35 wedge all over again.
#
# PRE-REGISTERED 2026-08-26 22:1x, before either arm runs:
#   * If Llama's result is BANDWIDTH-SENSITIVE (its measured 42.8x amplification), a 2x dose
#     costs the keep arm roughly +4.9 s of TTFT and the tier's value degrades sharply from
#     -4,238 ms. Our headline would then be a property of this link, and better hardware
#     would genuinely change it -- which we would have to say plainly.
#   * If Llama behaves like Qwen (amplification ~2.2x), a 2x dose costs about +250 ms and the
#     tier value barely moves. Then the crossover is NOT a property of our link speed, and
#     that is the sentence risk 5 needs.
#   * FALSIFIER for the insensitivity reading: a keep-arm TTFT rise above +1.5 s. That is 6x
#     the Qwen-like prediction and well clear of run-to-run noise.
#   * Either outcome is reportable and both are useful. Sensitivity is bad news for
#     generalisation but is exactly what we would need to know before Monday.
#
# VERIFY BY EFFECT (trap #7): CPU->GPU time must scale ~2x (114 -> ~228 ms/req). Flat means
# the hook never reached the TP=2 workers and BOTH ARMS ARE VOID. The Qwen TP=2 interaction
# test runs before this and is the feasibility check for exactly that.
set -u
cd "$(dirname "$0")/.."
LOG=logs/llama_dose_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the TP x bytes interaction test"
for i in $(seq 1 500); do
  grep -qE "TP INTERACTION (COMPLETE|FAILED)" logs/tp_interaction_chain.log 2>/dev/null && break
  sleep 120
done
say "starting the Llama PCIe dose"

PAD=${RLKV_LLAMA_DOSE:-2}
run() { # tag extra_env
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) (Llama TP=2, PCIe dose ${PAD}x) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 500); do sleep 300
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
  # Config copied verbatim from belady_v4_pair.sh so the comparison against belady_rec_v4
  # and bypass_v4c is exact; the ONLY additions are the dose and its hook.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_PCIE_PAD_FACTOR=$PAD RLKV_PCIE_SLOTS=16 \
    RLKV_PYTHONPATH_PREPEND="$PWD/pcie_hook" RLKV_REPO="$PWD" $EXTRA \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"; kill $WD 2>/dev/null
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null
}

run l_pcie${PAD}      ""
run l_pcie${PAD}_byp  "RLKV_TIER_READ_BYPASS=1"

say "analysis"
PAD=$PAD .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
PAD=int(os.environ.get("PAD","2"))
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

print("LLAMA PCIe DOSE — is our headline a property of THIS LINK?\n")
print("DOSE VERIFICATION (trap #7 -- by EFFECT; the byte counter shows real descriptors only)")
b, d = leg("belady_rec_v4"), leg(f"l_pcie{PAD}")
if b and d:
    bm, dm = b[1]/b[2]['n_ok']*1000, d[1]/d[2]['n_ok']*1000
    print(f"  belady_rec_v4 {bm:>7.0f} ms/req")
    print(f"  l_pcie{PAD}      {dm:>7.0f} ms/req   {dm/bm:.2f}x   (nominal {PAD}x; Qwen reached 7.08x at 8x)")
    print("  flat => the hook never reached the TP=2 workers => BOTH ARMS VOID\n")

print("KEEP-ARM RESPONSE — the discriminating number")
if b and d:
    bs, ds = s("belady_rec_v4"), s(f"l_pcie{PAD}")
    rise = (ds["ttft_mean"] - bs["ttft_mean"])
    print(f"  belady_rec_v4 ttft {bs['ttft_mean']:.3f}  thr {bs['n_ok']/bs['duration_s']:.3f}")
    print(f"  l_pcie{PAD}      ttft {ds['ttft_mean']:.3f}  thr {ds['n_ok']/ds['duration_s']:.3f}")
    print(f"  TTFT rise: {rise:+.2f} s")
    print(f"    Llama-like (amp 42.8x) predicted +4.9 s")
    print(f"    Qwen-like  (amp  2.2x) predicted +0.25 s")
    print(f"    => {'BANDWIDTH-SENSITIVE' if rise > 1.5 else 'INSENSITIVE -- the crossover is not a property of our link'}")

print("\nTIER VALUE (bypass - keep; + = the tier pays)")
for lab, k, y in [("1x (banked)","belady_rec_v4","bypass_v4c"),
                  (f"{PAD}x (NEW)",f"l_pcie{PAD}",f"l_pcie{PAD}_byp")]:
    r=tv(k,y)
    if r is None: print(f"  {lab:<14} (not run)"); continue
    m,se,t,n=r
    print(f"  {lab:<14}{m:>+9.0f} +/-{se:<4.0f} t={t:>6.1f} n={n:<5} tier {'PAYS' if m>0 else 'COSTS'}")
print("\n  FALSIFIER for the insensitivity reading: keep-arm TTFT rise above +1.5 s.")
print("  Sensitivity would mean our headline IS a property of this link and better")
print("  hardware would change it -- bad news for generalisation, and we would say so.")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
  results/prefetch_ceiling/l_pcie${PAD}.json \
  results/prefetch_ceiling/l_pcie${PAD}_byp.json >> $LOG 2>&1
if [ -s "results/prefetch_ceiling/l_pcie${PAD}_byp.json" ]; then
  echo "=== LLAMA DOSE COMPLETE ===" >> $LOG
else
  echo "=== LLAMA DOSE FAILED: l_pcie${PAD}_byp did not bank ===" >> $LOG
  echo "ARM_FAILED l_pcie${PAD}_byp $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
say "launching the gate load sweep"
nohup setsid bash scripts/gate_load_sweep.sh > logs/gate_sweep_launch.out 2>&1 < /dev/null &
