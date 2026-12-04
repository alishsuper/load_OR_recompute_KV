#!/bin/bash
# ERA-8 WARMING ARM — puts claim 2's Llama evidence on the same system as claims 1 and 3.
#
# WHY. Claim 2 ("policy value is downstream of the fetch asymmetry") rests on five pairings.
# Every one is era-internally clean -- the era cancels inside a pair -- but ALL of its Llama
# arms are pre-outage (trough_v4, s2_trough_v4, clairv2_v4, none_v4, s2_none_v4b: 08-22;
# trough_low2/none_low2: 08-23 morning, and trough_low2 died AT the outage at 4,000/4,800).
# Only the Qwen arm (q_trough vs q_none, 08-24) is Era 8. So the sign-flip story compares an
# Era-7 Llama delta against an Era-8 Qwen delta. That is defensible -- the +169 ms era effect
# cancels within each pair -- but a reviewer asking "is this the same system as claim 1?"
# currently gets "not quite", and the fix costs one arm.
#
# WHY ONLY ONE ARM. belady_rec_v4 (08-23 22:35, Era 8) is already a tier-ON, standard_lru,
# conc=8 Llama baseline on stoch_a/hiloc4800L -- config-identical to none_v4 (loads 681,519
# vs 683,186). It IS the Era-8 no-warming baseline. This arm supplies its warming twin.
#
# CONFIG. Copied from belady_v4_pair.sh (the baseline) plus v4_core.sh's WARM_A block (the
# warming knob), so the ONLY difference from belady_rec_v4 is warming -- which is the whole
# point of the pair.
#
# PRE-REGISTERED 2026-08-26 11:4x, before the arm runs:
#   * Era 7 measured warming COSTING 863 ms +/- 224 (t=3.8) at saturation on Llama. If that
#     is a property of the system and not of the era, this arm reproduces it: warming costs
#     between roughly 400 and 1,300 ms, same sign.
#   * FALSIFIER: if warming PAYS on Era 8 (delta favouring the warm arm, t < -2), then the
#     Era-7 result was era-specific and claim 2's Llama leg does not survive the kernel
#     change. That would be a real finding and we would report it -- claim 2 would then rest
#     on Qwen alone, which is not enough, and the claim would come out of the paper.
#   * Note the amplification caveat: at conc=8 a TTFT delta is ~5x the underlying throughput
#     delta, so 863 ms of TTFT is ~1.6% of throughput. Report both.
#
# VERIFY BY EFFECT (trap #7): the warm sidecar must be non-empty. The Era-7 run fired 109
# warm records. An empty sidecar means the warming knob was inert and the arm is an A/A' --
# exactly the defect that made bypass_v4 a null on 08-24.
set -u
cd "$(dirname "$0")/.."
LOG=logs/era8_trough_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the PCIe dose sweep"
for i in $(seq 1 400); do
  grep -qE "PCIE DOSE (COMPLETE|FAILED)" logs/pcie_dose_chain.log 2>/dev/null && break
  sleep 120
done
say "PCIe dose done; starting the Era-8 warming arm"

ARM=trough_v8
V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
# Reap orphaned /dev/shm regions BEFORE the preflight: a leak from a pkill -9
  # teardown is 65 GB of a 150 GB tmpfs, and three of them wedged the chain on
  # 2026-08-26 13:45 (OSError: Bad address in SharedOffloadRegion).
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
echo "=== $ARM START $(date +%H:%M) (Llama conc=8, warming ON, Era 8) ===" >> $LOG

( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 400); do sleep 300
    S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi; LAST=$N
  done ) & WD=$!

env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
  RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY=trough \
  RLKV_WARM_SIDECAR=$PWD/logs/warm_trough_v8.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
say "$ARM exit $?"
kill $WD 2>/dev/null

# VERIFY BY EFFECT: an empty sidecar means warming never fired and this is an A/A'.
WARMS=$(.venv/bin/python -c "
import json
try:
    d=json.load(open('logs/warm_trough_v8.json')); print(len(d) if isinstance(d,list) else -1)
except Exception: print(0)" 2>/dev/null)
say "  warm records fired: ${WARMS} (Era-7 run fired 109; 0 => knob INERT, arm is an A/A' and VOID)"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]: r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def pr(base, warm, lab):
    b, w = rows(base), rows(warm)
    if b is None or w is None: return print(f"  {lab:<40} (not run)")
    c=sorted(set(b)&set(w)); dl=[w[i]-b[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    verdict = "warming COSTS" if m>0 else "warming PAYS"
    print(f"  {lab:<40}{m*1000:>+8.0f} +/-{se*1000:<5.0f} t={m/se:>6.1f} n={len(c)}  {verdict}")
    # throughput view -- a TTFT delta at conc=8 is ~5x the underlying throughput delta
    for a in (base, warm):
        s=json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
        print(f"      {a:<16} thr {s['n_ok']/s['duration_s']:.3f} req/s   ttft {s['ttft_mean']:.3f} s")
print("CLAIM 2 — ERA-8 LLAMA WARMING ARM")
pr("belady_rec_v4", "trough_v8", "trough_v8 vs belady_rec_v4 (Era 8)")
print()
print("  Era-7 reference (trough_v4 vs none_v4): warming COSTS 863 ms +/- 224, t=3.8")
print("  PRE-REGISTERED: same sign, roughly 400-1,300 ms.")
print("  FALSIFIER: warming PAYS on Era 8 (t < -2) => the Era-7 result was era-specific,")
print("  claim 2's Llama leg does not survive the kernel change, and the claim leaves the")
print("  paper (Qwen's +56 ms alone is not enough to carry it).")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
  results/prefetch_ceiling/belady_rec_v4.json \
  results/prefetch_ceiling/trough_v8.json >> $LOG 2>&1
# A runner must NOT announce COMPLETE when its arm never banked. On 2026-08-26 13:45
# none_low2_v8 died 90 s in (shm exhausted) and this line fired anyway, releasing the next
# script onto a broken box and parking the two behind it on markers that never came. The
# marker now reports what actually happened; downstream waits accept either word, so a
# failure surfaces instead of deadlocking, and its own preflight still guards the restart.
if [ -s "results/prefetch_ceiling/trough_v8.json" ]; then
  echo "=== ERA8 TROUGH COMPLETE ===" >> $LOG
else
  echo "=== ERA8 TROUGH FAILED: trough_v8 did not bank ===" >> $LOG
  echo "ARM_FAILED trough_v8 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi

# stock_tier_control is re-chained at the END of the queue by gate_load_sweep.sh.
# Not relaunched here: two waiting scripts would both see a free GPU and race.
