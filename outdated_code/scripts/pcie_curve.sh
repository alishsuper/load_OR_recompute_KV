#!/bin/bash
# PCIe DOSE CURVE — turns one dose point into a bandwidth law.
#
# WHY. q_pcie8 tests whether critical-path PCIe bytes CAUSE the Llama/Qwen crossover. A
# single point answers yes/no. It does not answer the question a reviewer actually asks:
# "does this hold on hardware I own?" We run on two consumer RTX 3090s at PCIe gen4 x8 --
# HALF width -- while HCache reports tiers WINNING on A100 + enterprise NVMe. One box
# cannot settle that by itself.
#
# THE IDEA. Dosing host->GPU bytes by N is equivalent to DIVIDING the link bandwidth by N.
# We cannot borrow an A100, but we can make our own link effectively 2x, 4x and 8x slower
# and show the crossover moves where the rule predicts. A curve generalizes in a way a
# second machine would not: it gives the analytical model (bytes/token / bandwidth vs
# prefill rate) something to be FITTED to, instead of a single point to be asserted from.
#
# ADAPTIVE, so it does not burn arms. The bypass arm fetches almost nothing (q_bypass moves
# 0.077 TB vs q_none's 0.641 TB), so its dose response should be negligible. This script
# MEASURES that on the banked 8x pair rather than assuming it: if q_pcie8_byp is within 10%
# of q_bypass on CPU->GPU time, the bypass reference is dose-invariant and the 2x and 4x
# points need KEEP arms only (2 arms, ~3.5 h). If it is not, we run both (4 arms, ~7.7 h).
#
# PRE-REGISTERED 2026-08-26 14:0x, before any arm runs:
#   * tier value declines MONOTONICALLY in N from +1,434 ms at 1x;
#   * the decline is roughly linear in bytes moved, i.e. consistent with a fixed cost per
#     critical-path byte, which is what the constant-per-request transfer work measured on
#     08-26 (1,326 MB/req at conc=2 vs 1,311 at conc=8) already implies;
#   * FALSIFIER: a NON-monotone or flat curve means the 8x result (whatever it was) is not
#     a bandwidth effect, and no analytical model can be fitted. Claim 1 would then be
#     reported as a per-deployment empirical finding with no transferable rule.
#
# ABORTS if the 8x dose did not verify -- a curve through an inert point is meaningless.
set -u
cd "$(dirname "$0")/.."
LOG=logs/pcie_curve_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the Era-8 warming arm"
for i in $(seq 1 500); do
  grep -qE "ERA8 TROUGH (COMPLETE|FAILED)" logs/era8_trough_chain.log 2>/dev/null && break
  sleep 120
done

# --- GATE 1: did the 8x dose actually land? (trap #7, by EFFECT) --------------
VERDICT=$(.venv/bin/python - <<'PY'
import json, os
def leg(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    s=json.load(open(p))["summary"]; B=T=None
    for k,v in s.get("kv_offload",{}).items():
        if "total_bytes" in k and "CPU_to_GPU" in k: B=v
        if "total_time"  in k and "CPU_to_GPU" in k: T=v
    return (B,T)
base, dosed = leg("q_none"), leg("q_pcie8")
byp,  bypd  = leg("q_bypass"), leg("q_pcie8_byp")
if not base or not dosed: print("ABORT no_8x_arm"); raise SystemExit
ratio = dosed[1]/base[1]
if ratio < 3.0:
    print(f"ABORT dose_inert ratio={ratio:.2f}"); raise SystemExit
# is the bypass reference dose-invariant?
if byp and bypd and byp[1] > 0:
    br = bypd[1]/byp[1]
    print(f"OK ratio={ratio:.2f} bypass_ratio={br:.2f} "
          f"{'KEEPONLY' if br < 1.10 else 'FULLPAIRS'}")
else:
    print(f"OK ratio={ratio:.2f} bypass_ratio=unknown FULLPAIRS")
PY
)
say "8x dose check: $VERDICT"
case "$VERDICT" in
  ABORT*) say "*** ABORTING: the 8x dose did not verify. A curve through an inert point is meaningless. ***"
          echo "=== PCIE CURVE ABORTED ===" >> $LOG
          nohup setsid bash scripts/gate_load_sweep.sh > logs/gate_sweep_launch.out 2>&1 < /dev/null &
          exit 1 ;;
esac
MODE=FULLPAIRS
case "$VERDICT" in *KEEPONLY*) MODE=KEEPONLY ;; esac
say "mode: $MODE"

BLOCK=917504
run() { # tag pad extra_env
  ARM=$1; PAD=$2; EXTRA=${3:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  # Reap orphaned /dev/shm regions BEFORE the preflight: a leak from a pkill -9
  # teardown is 65 GB of a 150 GB tmpfs, and three of them wedged the chain on
  # 2026-08-26 13:45 (OSError: Bad address in SharedOffloadRegion).
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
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
  # Idle sampler: records the GPU duty cycle beside the arm so a tier-ON arm can be
  # compared against its bypass twin. 250 ms deliberately -- faster polling takes a driver
  # lock often enough to add latency to CUDA calls, i.e. to CREATE the stall it measures.
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=1 \
    RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct \
    SSD_BYTES=$SSD DRAM_BYTES=$DRAM KV_CACHE_BYTES=$KV \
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

BYP="RLKV_TIER_READ_BYPASS=1"
run q_pcie2 2
[ "$MODE" = "FULLPAIRS" ] && run q_pcie2_byp 2 "$BYP"
run q_pcie4 4
[ "$MODE" = "FULLPAIRS" ] && run q_pcie4_byp 4 "$BYP"

say "analysis"
MODE=$MODE .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
MODE=os.environ.get("MODE","FULLPAIRS")
def summ(a):
    p=f"results/prefetch_ceiling/{a}.json"
    return json.load(open(p))["summary"] if os.path.exists(p) else None
def leg(a):
    s=summ(a)
    if not s: return None
    B=T=None
    for k,v in s.get("kv_offload",{}).items():
        if "total_bytes" in k and "CPU_to_GPU" in k: B=v
        if "total_time"  in k and "CPU_to_GPU" in k: T=v
    return (B,T)
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]:r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def tv(keep, byp):
    b,t = rows(keep), rows(byp)
    if b is None or t is None: return None
    c=sorted(set(b)&set(t)); dl=[t[i]-b[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c)
print("PCIe DOSE CURVE — Qwen2.5-7B, one model, only host->GPU bytes vary")
print(f"(bypass reference: {'shared, measured dose-invariant' if MODE=='KEEPONLY' else 'per-dose'})\n")
print(f"{'dose':>5}{'CPU->GPU s':>12}{'x vs 1x':>9}{'tier value (ms)':>20}{'t':>8}{'n':>7}")
pairs=[("1x","q_none","q_bypass"),("2x","q_pcie2","q_pcie2_byp" if MODE=="FULLPAIRS" else "q_pcie8_byp"),
       ("4x","q_pcie4","q_pcie4_byp" if MODE=="FULLPAIRS" else "q_pcie8_byp"),
       ("8x","q_pcie8","q_pcie8_byp")]
base=leg("q_none")
curve=[]
for lab, keep, byp in pairs:
    L=leg(keep); r=tv(keep,byp)
    if L is None or r is None: print(f"{lab:>5}{'(not run)':>12}"); continue
    m,se,t,n=r; curve.append((lab,m))
    print(f"{lab:>5}{L[1]:>12.0f}{L[1]/base[1]:>8.2f}x{m:>14.0f} +/-{se:<4.0f}{t:>8.1f}{n:>7}"
          f"  tier {'PAYS' if m>0 else 'COSTS'}")
print("\n  Llama reference (MHA, 1,311 MB/req over PCIe): tier COSTS 4,238 ms")
if len(curve)>=3:
    vals=[m for _,m in curve]
    mono = all(vals[i] >= vals[i+1] for i in range(len(vals)-1))
    print(f"  monotone decline in dose: {'YES' if mono else '*** NO -- FALSIFIER TRIPPED ***'}")
    print("  PRE-REGISTERED: monotone, roughly linear in bytes moved (fixed cost per")
    print("  critical-path byte). A flat or non-monotone curve means the effect is not a")
    print("  bandwidth effect, no analytical model can be fitted, and claim 1 is reported")
    print("  as a per-deployment finding with no transferable rule.")
PY
echo "=== PCIE CURVE COMPLETE ===" >> $LOG
say "launching the TP x bytes interaction test"
nohup setsid bash scripts/tp_interaction.sh > logs/gate_sweep_launch.out 2>&1 < /dev/null &
