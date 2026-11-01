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
# SAME-STATE GUARD (08-29 09:10, ported from adaptive_pair.sh at the user's ask). The slow substrate
# state (risk 1) can start mid-arm; an arm in it must never bank. Each arm's mean SSD lookup wait is
# read from /metrics at 600 / 1,200 / 1,800 of its 2,400 requests and judged from 1,200 (600 is
# fill-phase noise) against a PER-ARM absolute limit taken from the sweep's 0.40 bracket: a normal-
# state 0.375 arm cannot wait longer than the 0.40 arm of the same treatment, and every slow-state
# arm sat >= 1.6x above its fast twin. full: 1.5 x 5.34 = 8.0 s/lookup; gated: 1.5 x 2.14 = 3.2.
# No relative guard between the arms: in open loop the gate itself shortens the queue and the wait
# (5.3 vs 2.1 at 0.40), so full-vs-gated ratios measure the treatment, not the state (check 9
# reports that ratio as a NOTE for open-loop pairs for the same reason). An aborted arm's partial
# is deleted, the engine reaped, 10 idle minutes, then a retry (twice guarded, third unguarded so a
# persistent state still yields data); a relaunch skips arms already banked.
#
# LAUNCH: `touch logs/OL375_GO` when the box is free (Sunday). 5 quiet minutes, lockfile, never
# while an engine is up.
set -u
cd "$(dirname "$0")/.."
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
PORT=8055
MILESTONES="600 1200 1800"   # of RLKV_LIMIT=2400 requests; judged from 1,200
FULL_LIMIT=8.0               # 1.5 x ol40_full's 5.34 s/lookup
GATED_LIMIT=3.2              # 1.5 x ol40_gated's 2.14 s/lookup
# Mean secondary-tier lookup wait so far, from the live engine (outer counter, not tiering_).
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}
# run TAG LIMIT GUARD [extra_env] -> 0 banked, 1 failed, 2 aborted by the guard
run() {
  local ARM=$1 LIMIT=$2 GUARD=$3 EXTRA=${4:-} B='bench_cl'
  local WAITS=logs/ol375_waits_${ARM}.txt ABORT=logs/.ol375_abort_${ARM}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "$ABORT"; : > "$WAITS"
  echo "=== $ARM START $(date +%H:%M) (open loop, RATE=$RATE, guard=$GUARD limit=$LIMIT s/lookup, nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ===" >> $LOG
  ( LAST=-1; ST=0; DONE_M=""
    for i in $(seq 1 400); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
      # SAME-STATE GUARD: record the wait at each milestone, judge it from 1,200.
      for M in $MILESTONES; do
        case " $DONE_M " in *" $M "*) continue;; esac
        [ "$N" -ge "$M" ] || break
        DONE_M="$DONE_M $M"; W=$(wait_now); [ -n "$W" ] || continue
        echo "$M $W" >> "$WAITS"; say "  $ARM wait at $M requests: $W s/lookup (limit $LIMIT)"
        [ "$GUARD" = "1" ] || continue
        [ "$M" -ge 1200 ] && awk -v w="$W" -v l="$LIMIT" 'BEGIN{exit !(w > l)}' && {
          say "  SLOW STATE on $ARM: $W s/lookup > $LIMIT at $M requests — aborting the arm"
          touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
      done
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
  say "$ARM exit $? waits: $(tr '\n' ' ' < "$WAITS")"; kill $WD 2>/dev/null
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null; pkill -f "stall_profiler.sh $ARM" 2>/dev/null
  if [ -f "$ABORT" ]; then
    # An aborted arm must never bank: remove anything the client wrote for it.
    rm -f "results/prefetch_ceiling/${ARM}.json" "results/prefetch_ceiling/${ARM}.json.partial.json"
    say "  $ARM ABORTED by the same-state guard; nothing banked; reaping engine"
    tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 2
  fi
  say "  disconnects: $(grep -c 'ServerDisconnected' logs/${ARM}.out 2>/dev/null)"
  # VERIFY BY EFFECT: the client must have kept up, else the offered load was not RATE.
  say "  $(.venv/bin/python -c "
import json
s=json.load(open('results/prefetch_ceiling/${ARM}.json'))['summary']
print(f\"achieved {s.get('achieved_rate',0):.3f} vs nominal ${RATE}, max lag {s.get('max_arrival_lag_s',0):.1f}s\")" 2>/dev/null)"
  [ -s "results/prefetch_ceiling/${ARM}.json" ] || { say "  $ARM did NOT bank"; tools/reap_engine.sh >> $LOG 2>&1 || true; return 1; }
}

# run_guarded TAG LIMIT [extra_env]: up to two guarded attempts (10 idle minutes after an abort), then one unguarded.
run_guarded() {
  local ARM=$1 LIMIT=$2 EXTRA=${3:-} RC
  tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for TRY in 1 2 3; do
    local G=1; [ "$TRY" = 3 ] && { G=0; say "$ARM attempt 3 runs UNGUARDED — a persistent state still yields data for check 9"; }
    run "$ARM" "$LIMIT" "$G" "$EXTRA"; RC=$?
    [ "$RC" = 0 ] && return 0
    [ "$RC" = 2 ] && { say "$ARM attempt $TRY aborted by the guard; 10 idle minutes, then retry"; sleep 600; continue; }
    say "$ARM attempt $TRY failed (rc=$RC); teardown then retry"; sleep 60
  done
  say "$ARM GAVE UP after 3 attempts"; return 1
}

run_guarded ol375_full "$FULL_LIMIT"
run_guarded ol375_gated "$GATED_LIMIT" "$GATE"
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
import sys; sys.path.insert(0, "tools"); import check_pairing as cp
wf, wg = cp.lookup_wait("results/prefetch_ceiling/ol375_full.json"), cp.lookup_wait("results/prefetch_ceiling/ol375_gated.json")
print(f"GATE VALUE at 0.375: {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}  (0.35: -164, 0.40: +1,753)")
print(f"  lookup wait: full {wf if wf is None else round(wf, 2)} s/lookup (limit 8.0), gated {wg if wg is None else round(wg, 2)} (limit 3.2) -- per-arm state check; the ratio is the treatment in open loop")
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
