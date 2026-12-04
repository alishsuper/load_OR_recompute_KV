#!/bin/bash
# GATE LOAD SWEEP — finds the utilisation threshold where the gate starts paying.
#
# WHY. Claim 3's gate wins at closed-loop saturation (+667 ms over the best static config,
# t=9.5) and LOSES at 74% utilisation in open loop (-164 ms, t=-7.3) and on Qwen (-128 ms).
# Three scattered points support "it is load-dependent" but NOT "here is when to switch it
# on". A reviewer's fair objection today is: "so your method only helps when the system is
# already overloaded, and you cannot tell me where that starts."
#
# THE MEASUREMENT. Same gate, same model, same arrivals, only the offered RATE moves. The
# existing ol_full/ol_gated pair sits at RATE=0.35 (about 75% of the tier-on arm's measured
# closed-loop capacity, 0.467 req/s). This adds two points between there and saturation:
#     0.40 req/s  ~= 86% of capacity
#     0.44 req/s  ~= 94% of capacity
# With the banked 0.35 point and closed-loop saturation, that is four points on the curve --
# enough to state a threshold rather than a direction.
#
# OPEN LOOP ON PURPOSE. Closed loop at fixed concurrency makes TTFT largely a restatement of
# throughput (measured 08-26: a 12-14% throughput effect appears as 59-64% TTFT, ~5x). Open
# loop holds arrivals fixed, so both arms see the SAME offered load and the comparison is a
# latency comparison rather than a capacity one. This is also the regime a reviewer will
# reproduce in.
#
# PRE-REGISTERED 2026-08-26 14:0x, before any arm runs:
#   * the gate's value rises monotonically with offered rate, crossing zero somewhere
#     between 0.35 and 0.467 req/s (75-100% of capacity);
#   * at 0.44 (94%) the gate PAYS -- i.e. the crossing is nearer the top of the range;
#   * FALSIFIER: if the gate still LOSES at 0.44 req/s, then its closed-loop win is an
#     artefact of fixed-concurrency queueing rather than a latency benefit, and claim 3
#     must be restated as a THROUGHPUT result -- "the gate raises sustainable capacity" --
#     not a TTFT one. That would be a substantial rewrite and we would report it.
#
# VLLM_HTTP_TIMEOUT_KEEP_ALIVE=120 on every arm: at these rates the schedule idles past
# vLLM's 5 s default and pooled sockets go stale (see ledger 08-26 13:25). Both arms of
# every pair carry it, so config identity holds inside each pair.
set -u
cd "$(dirname "$0")/.."
LOG=logs/gate_sweep_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

say "waiting for bypass_v8b (claim 1 headline re-derivation)"
for i in $(seq 1 500); do
  grep -qE "BYPASS V8B (COMPLETE|FAILED)" logs/bypass_v8b_chain.log 2>/dev/null && break
  sleep 120
done
say "starting the gate load sweep"

GATE="RLKV_FETCH_GATE_BYTES=268435456"
run() { # tag rate extra_env
  ARM=$1; RATE=$2; EXTRA=${3:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  # Reap orphaned /dev/shm regions BEFORE the preflight: a leak from a pkill -9
  # teardown is 65 GB of a 150 GB tmpfs, and three of them wedged the chain on
  # 2026-08-26 13:45 (OSError: Bad address in SharedOffloadRegion).
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) (open loop, RATE=$RATE) ===" >> $LOG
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
  # Stall profiler: is the host BUSY or WAITING while the GPU idles? These arms are
  # Llama tier-ON, the configuration where the tier adds 27 pp of stall, so they are
  # the right place to look. Reads /proc only — the engine is never paused.
  nohup setsid bash tools/stall_profiler.sh "$ARM" 1 > /dev/null 2>&1 &
  env VLLM_HTTP_TIMEOUT_KEEP_ALIVE=120 \
    CONCURRENCY=0 RATE=$RATE BURST=1 RLKV_LIMIT=2400 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority \
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"; kill $WD 2>/dev/null
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  pkill -f "stall_profiler.sh $ARM" 2>/dev/null
  # VERIFY BY EFFECT: the keep-alive fix must show as ZERO disconnects, not a set env var.
  say "  disconnects: $(grep -c 'ServerDisconnected' logs/${ARM}.out 2>/dev/null)"
  # VERIFY BY EFFECT: the client must have KEPT UP, else the offered load was not RATE.
  say "  $(.venv/bin/python -c "
import json
s=json.load(open('results/prefetch_ceiling/${ARM}.json'))['summary']
print(f\"achieved {s.get('achieved_rate',0):.3f} vs nominal ${RATE}, max lag {s.get('max_arrival_lag_s',0):.1f}s\")" 2>/dev/null)"
}

run ol40_full  0.40
run ol40_gated 0.40 "$GATE"
run ol44_full  0.44
run ol44_gated 0.44 "$GATE"

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
CAP = 0.467   # tier-on closed-loop capacity, belady_rec_v4
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]:r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def gv(full, gated):
    """Gate value = full - gated. POSITIVE = the gate helps."""
    f,g = rows(full), rows(gated)
    if f is None or g is None: return None
    c=sorted(set(f)&set(g)); dl=[f[i]-g[i] for i in c]
    m=st.mean(dl); se=st.stdev(dl)/math.sqrt(len(dl))
    return m*1000, se*1000, m/se, len(c)
print("GATE LOAD SWEEP — same gate, same arrivals, only offered RATE moves\n")
print(f"{'rate':>6}{'% capacity':>12}{'gate value (ms)':>20}{'t':>8}{'n':>7}")
for rate, full, gated in [(0.35,"ol_full","ol_gated"), (0.40,"ol40_full","ol40_gated"),
                          (0.44,"ol44_full","ol44_gated")]:
    r=gv(full,gated)
    if r is None: print(f"{rate:>6.2f}{rate/CAP*100:>11.0f}%{'(not run)':>20}"); continue
    m,se,t,n=r
    print(f"{rate:>6.2f}{rate/CAP*100:>11.0f}%{m:>14.0f} +/-{se:<4.0f}{t:>8.1f}{n:>7}"
          f"  gate {'HELPS' if m>0 else 'HURTS'}")
print("\n  closed-loop saturation (conc=8): gate HELPS +667 ms vs best static, t=9.5")
print("  PRE-REGISTERED: value rises monotonically with rate, crossing zero between 0.35")
print("  and 0.467 req/s; at 0.44 (94% of capacity) the gate PAYS.")
print("  FALSIFIER: still losing at 0.44 => the closed-loop win is a fixed-concurrency")
print("  queueing artefact, and claim 3 must be restated as a THROUGHPUT result")
print("  ('the gate raises sustainable capacity'), not a TTFT one.")
PY
for p in ol40_full:ol40_gated ol44_full:ol44_gated; do A=${p%%:*}; B=${p##*:}
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
    results/prefetch_ceiling/$A.json results/prefetch_ceiling/$B.json >> $LOG 2>&1
done
# A runner must NOT announce COMPLETE when its arm never banked. On 2026-08-26 13:45
# none_low2_v8 died 90 s in (shm exhausted) and this line fired anyway, releasing the next
# script onto a broken box and parking the two behind it on markers that never came. The
# marker now reports what actually happened; downstream waits accept either word, so a
# failure surfaces instead of deadlocking, and its own preflight still guards the restart.
if [ -s "results/prefetch_ceiling/ol44_gated.json" ]; then
  echo "=== GATE SWEEP COMPLETE ===" >> $LOG
else
  echo "=== GATE SWEEP FAILED: ol44_gated did not bank ===" >> $LOG
  echo "ARM_FAILED ol44_gated $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi

say "re-launching stock_tier_control (last in the queue)"
nohup setsid bash scripts/stock_tier_control.sh > logs/stock_relaunch.out 2>&1 < /dev/null &
