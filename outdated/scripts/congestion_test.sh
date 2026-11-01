#!/bin/bash
# CONGESTION TEST — the decisive mechanism experiment.
#
# WHY. Two pre-registered explanations for the 5.6 s Llama/Qwen gap are dead:
#   bytes per block      8x padding sweep, 4 doses  -> 13% of tier value.  REJECTED
#   recompute throughput Qwen TP=1 -> TP=2          ->  4% of tier value.  REJECTED
# But congestion incidence separates the two deployments FAR better than either static
# property: with the same gate at the same cap, Llama defers 1.50 fetches/request and Qwen
# 0.03 -- a 49x separation, against 9.5x for bytes and 2x for TP. Congestion is also what the
# other evidence points at: ~92% of Llama's tier penalty is not I/O time; the SSD tier buys
# 1.77 s of p50 and sells 33.9 s of p95; and the shipped async protocol's forced-miss BUG
# wins at fixed load by accidentally fetching less.
#
# THE TEST. Vary LOAD on the model where the effect is largest, holding everything else
# fixed -- same Llama-2-7B, same 8.39 MB blocks, same TP=2, same tier geometry, same
# schedule. Only CONCURRENCY changes.
#   conc=8 (saturation): tier value = -4,238 ms  (COSTS)   [banked: belady_rec_v4 / bypass_v4c]
#   conc=2 (slack)     : tier value = ?                    [none_low2 banked; this adds its twin]
# One arm, because none_low2 (conc=2, tier ON, 4,800 rows) is already banked. This arm is
# its bypass twin under identical settings.
#
# PRE-REGISTERED (2026-08-26 07:15, before the arm runs):
#   * If congestion is causal, the tier's value RISES SHARPLY at conc=2 -- plausibly turning
#     positive (tier PAYS) -- because the same bytes no longer collide with live traffic.
#     A swing of >2 s from the conc=8 value would establish load as a first-order term and
#     make claim 1 predictive in terms of congestion rather than bytes.
#   * If the tier still costs roughly -4,238 ms at conc=2, congestion is ALSO rejected. We
#     then report a robust finding with no identified mechanism -- honest, and weaker.
# Either outcome is reportable; the falsifier is stated so it cannot be re-interpreted after
# the fact, as with the two explanations already eliminated.
#
# Runs after the open-loop gate pair. Config copied verbatim from lowload_pair.sh so the
# comparison against none_low2 is exact.
set -u
cd "$(dirname "$0")/.."
LOG=logs/congestion_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the open-loop gate pair"
for i in $(seq 1 400); do
  grep -q "OPENLOOP GATE ANALYSIS COMPLETE" logs/openloop_gate_chain.log 2>/dev/null && break
  sleep 120
done
say "open-loop done; starting the congestion test"

ARM=bypass_low2
V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
echo "=== $ARM START $(date +%H:%M) (Llama conc=2, SSD reads OFF) ===" >> $LOG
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
  RLKV_CHECKPOINT_EVERY=200 RLKV_TIER_READ_BYPASS=1 RUN_TAG="$ARM" \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
say "$ARM exit $?"
kill $WD 2>/dev/null
# VERIFY BY EFFECT (trap #7): the bypass must have acted, and the load must really be conc=2.
say "  loads=$(grep 'sync_misses' logs/serve_standard_lru_${ARM}.log 2>/dev/null | tail -1 | grep -oE 'loads=[0-9]+') (MUST be loads=0)"
say "  conc reported at launch: $(grep -oE 'conc=[0-9]+' logs/${ARM}.out 2>/dev/null | head -1) (MUST be conc=2)"
if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
  .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
fi

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, statistics as st, math
def load(a):
    d=json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]:r["ttft"] for r in d if not r.get("error") and r.get("ttft") is not None}
def tv(base,byp):
    b,t=load(base),load(byp); c=sorted(set(b)&set(t)); dl=[t[i]-b[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c), st.mean(b[i] for i in c), st.mean(t[i] for i in c)
print("CONGESTION TEST — Llama, same bytes / same TP / same geometry, only LOAD varies")
print(f"{'load':>22}{'keep':>9}{'bypass':>9}{'tier value':>16}{'t':>7}{'n':>6}")
for lab,b,y in [("conc=8 (saturation)","belady_rec_v4","bypass_v4c"),
                ("conc=2 (slack)","none_low2","bypass_low2")]:
    try:
        m,se,t,n,bm,tm = tv(b,y)
        print(f"{lab:>22}{bm:>8.2f}s{tm:>8.2f}s{m:>+11.0f}±{se:<4.0f}{t:>7.1f}{n:>6}  {'PAYS' if m>0 else 'COSTS'}")
    except FileNotFoundError:
        print(f"{lab:>22}   (not run)")
print()
print("  PRE-REGISTERED 2026-08-26 09:58, while bypass_low2 stood at 0 requests:")
print("    none_low2 moves 1,326 MB/req and 108 ms/req over CPU->GPU -- the same transfer")
print("    work as conc=8 (1,311 MB, 99 ms). So the WORK is constant and only the queueing")
print("    amplifier should move (41x on TTFT at conc=8).")
print("    * predict bypass_low2 TTFT within +/-300 ms of none_low2's 4.209 s, i.e. the")
print("      tier's cost collapses from -4,071 ms to roughly -100 ms (~40x).")
print("    * predict the two arms differ by <5% in throughput (thr ~ 0.376).")
print("    * FALSIFIER: bypass_low2 beating none_low2 by MORE than 1 s (TTFT < 3.2 s) kills")
print("      the amplifier account -- something other than queueing scales with load.")
print()
print("  Standing eliminations: recompute throughput (4%, TP=1->TP=2).")
print("  RETRACTED 2026-08-26: the 8x padding sweep did NOT eliminate bytes. It moved the")
print("  PCIe leg by 1.04x (0.641 -> 0.664 TB) because padding inflates disk->host only;")
print("  the engine receives the real block. It DID prove disk I/O is not the bottleneck")
print("  (0.8% throughput at 8x). The byte hypothesis is un-falsified, on the PCIe leg.")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/none_low2.json results/prefetch_ceiling/bypass_low2.json >> $LOG 2>&1
echo "=== CONGESTION TEST COMPLETE ===" >> $LOG
