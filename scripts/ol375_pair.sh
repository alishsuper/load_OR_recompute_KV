#!/bin/bash
# GATE VALUE AT 0.375 req/s — locate the crossing (queued Sunday 08-30, manual GO).
#
# WHY. The open-loop sweep put the gate's zero crossing between 0.35 req/s (loses 164 ms,
# t=-7.3) and 0.40 (pays +1,753 ms, t=+7.5). The 0.44 point sits at/above the tier-on arm's
# open-loop ceiling (~0.40), so it measures capacity as much as tail removal. For the paper's
# operating rule -- "enable the gate above X% utilisation" -- X needs the crossing pinned, and
# 0.375 is the midpoint of the interval that contains it. Both arms below saturation, so this
# is an equal-load comparison like 0.40, not a capacity one like 0.44.
#
# CONFIG. Verbatim from scripts/gate_load_sweep.sh (same env, same workload, same gate cap),
# only RATE differs. full first, then gated, back to back, same session.
#
# PRE-REGISTERED 2026-08-27 19:45, before the arms ran:
#   * gate value at 0.375 lies between the 0.35 and 0.40 values: -164 < v < +1,753 ms.
#   * if v > 0 the crossing is in (0.35, 0.375]; if v < 0 it is in (0.375, 0.40). Either way
#     the operating threshold is stated as a utilisation band, not a point.
#   * both arms must achieve within 3% of 0.375 (verified by effect below); if the full arm
#     falls short the point is a capacity point and is reported as such, not as a crossing.
#
# LAUNCH: `touch logs/OL375_GO` when the box is free (Sunday). 5 quiet minutes, lockfile, never
# while an engine is up.
set -u
cd /home/alisher/RL_KV
LOCK=logs/.ol375_pair.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate ol375_pair, exiting" >> logs/ol375_pair_chain.log; exit 0; }
LOG=logs/ol375_pair_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
say "waiting for logs/OL375_GO"
while [ ! -f logs/OL375_GO ]; do sleep 60; done
say "GO seen; waiting for 5 quiet minutes (no engine)"
V='vllm '; Q=0
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

GATE="RLKV_FETCH_GATE_BYTES=268435456"
RATE=0.375
run() { # tag extra_env
  local ARM=$1 EXTRA=${2:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/reap_shm.sh >> $LOG 2>&1
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; return 1; }
  echo "=== $ARM START $(date +%H:%M) (open loop, RATE=$RATE, nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ===" >> $LOG
  ( LAST=-1; ST=0
    for i in $(seq 1 400); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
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
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null; pkill -f "stall_profiler.sh $ARM" 2>/dev/null
  say "  disconnects: $(grep -c 'ServerDisconnected' logs/${ARM}.out 2>/dev/null)"
  # VERIFY BY EFFECT: the client must have kept up, else the offered load was not RATE.
  say "  $(.venv/bin/python -c "
import json
s=json.load(open('results/prefetch_ceiling/${ARM}.json'))['summary']
print(f\"achieved {s.get('achieved_rate',0):.3f} vs nominal ${RATE}, max lag {s.get('max_arrival_lag_s',0):.1f}s\")" 2>/dev/null)"
  [ -s "results/prefetch_ceiling/${ARM}.json" ] || { say "  $ARM did NOT bank"; tools/reap_engine.sh >> $LOG 2>&1 || true; return 1; }
}

run ol375_full
run ol375_gated "$GATE"
# VERIFY BY EFFECT: the gated arm must show the gate banner and deferrals.
say "  gate active: $(grep -c 'CONGESTION-GATED FETCH ACTIVE' logs/serve_standard_lru_ol375_gated.log 2>/dev/null)  deferred: $(grep -oE 'gate_deferred=[0-9]+' logs/serve_standard_lru_ol375_gated.log 2>/dev/null | tail -1)"

if [ -s results/prefetch_ceiling/ol375_full.json ] && [ -s results/prefetch_ceiling/ol375_gated.json ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
F,G=rows("ol375_full"),rows("ol375_gated"); c=sorted(set(F)&set(G)); d=[F[i]-G[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); sf,sg=s("ol375_full"),s("ol375_gated")
print(f"GATE VALUE at 0.375: {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}  (0.35: -164, 0.40: +1,753)")
for tag,x in (("full",sf),("gated",sg)):
    print(f"  {tag:<6} ttft {x['ttft_mean']:.3f}  p50 {x['ttft_p50']:.2f}  p95 {x['ttft_p95']:.2f}  p99 {x['ttft_p99']:.2f}  achieved {x.get('achieved_rate',0):.3f}")
cap = abs(sf.get('achieved_rate',0)-0.375) > 0.375*0.03
print("  CAPACITY POINT (full arm did not reach 0.375): report as such, not as a crossing" if cap else
      ("  crossing in (0.35, 0.375]" if m>0 else "  crossing in (0.375, 0.40)"))
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/ol375_full.json results/prefetch_ceiling/ol375_gated.json >> $LOG 2>&1
  echo "=== OL375 PAIR COMPLETE ===" >> $LOG
else
  echo "=== OL375 PAIR FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED ol375_pair $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
