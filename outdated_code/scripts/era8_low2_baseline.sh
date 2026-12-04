#!/bin/bash
# ERA-8 LOW-LOAD BASELINE — makes the congestion test answerable.
#
# WHY THIS EXISTS. The congestion test compares a conc=2 tier-ON arm against its bypass
# twin. Its tier-ON arm, none_low2, was banked 08-23 05:06 -- THREE HOURS BEFORE the 08:16
# power outage that brought the box back on kernel 7.0.0-30 and resized /dev/shm to 150 GB.
# Our own comparability rule (ledger, Era 8) says no new arm may be paired with a pre-outage
# arm, and none_low2 is the ONLY conc=2 arm ever banked. So bypass_low2 (Era 8) had no valid
# partner and the test could not answer its question.
#
# WHY IT MATTERS HERE SPECIFICALLY. The era effect is measurable: none_v4 (Era 7) and
# belady_rec_v4 (Era 8) are the same config -- tier ON, policy=standard_lru, loads 683,186
# vs 681,519 -- and differ by +169 ms TTFT (+1.5%) and -3.3% throughput. That is 4% of the
# 4,238 ms conc=8 effect (tolerable) but 169% of the ~100 ms effect PREDICTED at conc=2
# (fatal). Cross-era contamination is the same size as the signal we are testing for.
#
# Config copied verbatim from lowload_pair.sh -- identical to none_low2 in every respect
# except the era, which is the whole point.
set -u
cd "$(dirname "$0")/.."
LOG=logs/era8_low2_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for the congestion test (bypass_low2) to finish"
for i in $(seq 1 400); do
  grep -q "CONGESTION TEST COMPLETE" logs/congestion_chain.log 2>/dev/null && break
  sleep 120
done
say "congestion test done; starting the Era-8 low-load baseline"

ARM=none_low2_v8
V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
# Reap orphaned /dev/shm regions BEFORE the preflight: a leak from a pkill -9
  # teardown is 65 GB of a 150 GB tmpfs, and three of them wedged the chain on
  # 2026-08-26 13:45 (OSError: Bad address in SharedOffloadRegion).
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
echo "=== $ARM START $(date +%H:%M) (Llama conc=2, tier ON, Era 8) ===" >> $LOG

( LAST=-1; ST=0; B='bench_cl'
  for i in $(seq 1 400); do sleep 300
    S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
    else ST=0; fi; LAST=$N
  done ) & WD=$!

env CONCURRENCY=2 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
say "$ARM exit $?"
kill $WD 2>/dev/null

# VERIFY BY EFFECT (trap #7): a tier-ON arm must actually load. A bypassed arm reads loads=0.
say "  loads: $(grep -ohE 'loads=[0-9]+' logs/serve_standard_lru_${ARM}.log 2>/dev/null | tail -1) (MUST be >0 -- tier ON)"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math, os
def load(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]: r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def tv(base, byp):
    b, t = load(base), load(byp)
    if b is None or t is None: return None
    c=sorted(set(b)&set(t)); dl=[t[i]-b[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c), st.mean(b[i] for i in c), st.mean(t[i] for i in c)
print("CONGESTION TEST — ERA-8 CLEAN PAIR")
print("Llama-2-7B, same 8.39 MB blocks, same TP=2, same geometry, same schedule; only LOAD varies.")
print(f"{'load':>22}{'keep':>9}{'bypass':>9}{'tier value':>16}{'t':>7}{'n':>6}")
for lab, b, y in [("conc=8 (saturation)","belady_rec_v4","bypass_v4c"),
                  ("conc=2 (slack)","none_low2_v8","bypass_low2")]:
    r=tv(b,y)
    if r is None: print(f"{lab:>22}   (not run)"); continue
    m,se,t,n,bm,tm = r
    print(f"{lab:>22}{bm:>8.2f}s{tm:>8.2f}s{m:>+11.0f}±{se:<4.0f}{t:>7.1f}{n:>6}  {'PAYS' if m>0 else 'COSTS'}")
r_old = tv("none_low2","bypass_low2")
if r_old:
    print(f"\n  (cross-era, NOT to be used: none_low2 is 08-23 05:06, pre-outage) "
          f"{r_old[0]:+.0f} ms t={r_old[2]:.1f}")
print()
print("  PRE-REGISTERED 2026-08-26 09:58, while bypass_low2 stood at 0 requests:")
print("    transfer work per request is CONSTANT across load (1,326 MB / 108 ms per request at")
print("    conc=2 vs 1,311 MB / 99 ms at conc=8), so only the queueing amplifier should move.")
print("    * predict the tier's cost collapses from -4,238 ms to roughly -100 ms (~40x).")
print("    * predict the two arms differ by <5% in throughput.")
print("    * FALSIFIER: bypass_low2 beating the keep arm by MORE than 1 s kills the amplifier")
print("      account -- something other than queueing scales with load.")
print()
print("  Standing eliminations: recompute throughput (4%, TP=1->TP=2).")
print("  RETRACTED 2026-08-26: the 8x padding sweep did NOT eliminate bytes -- it moved the")
print("  PCIe leg by 1.04x (0.641 -> 0.664 TB), dosing disk->host only. It DID prove disk I/O")
print("  is not the bottleneck (0.8% throughput at 8x). Bytes remain live, on the PCIe leg.")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
  results/prefetch_ceiling/none_low2_v8.json \
  results/prefetch_ceiling/bypass_low2.json >> $LOG 2>&1
# A runner must NOT announce COMPLETE when its arm never banked. On 2026-08-26 13:45
# none_low2_v8 died 90 s in (shm exhausted) and this line fired anyway, releasing the next
# script onto a broken box and parking the two behind it on markers that never came. The
# marker now reports what actually happened; downstream waits accept either word, so a
# failure surfaces instead of deadlocking, and its own preflight still guards the restart.
if [ -s "results/prefetch_ceiling/none_low2_v8.json" ]; then
  echo "=== ERA8 LOW2 COMPLETE ===" >> $LOG
else
  echo "=== ERA8 LOW2 FAILED: none_low2_v8 did not bank ===" >> $LOG
  echo "ARM_FAILED none_low2_v8 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi

# The stock-tier control is re-chained by scripts/pcie_dose.sh, which runs next.
# It is NOT relaunched here: two waiting scripts would both see a free GPU at the
# same moment and race to start an engine.
