#!/bin/bash
# CLOSED-LOOP QWEN GATE PAIR — the GQA side of the gate claim, in one session.
#
# WHY. q_gated (08-24 18:30) vs q_none (08-24 00:36) is 18 h apart and the audit FAILs it on
# age. This is always-fetch vs gated on Qwen2.5-7B (GQA), conc 8, 4,800 each, back to back.
# On GQA fetches are cheap (0.92 MB blocks), so the gate should rarely trip.
#
# CONFIG. Verbatim from the Qwen arms in scripts/pcie_dose.sh: TP=1, tier geometry by blocks
# (BLOCK = 917,504 B: GPU 4,096 / DRAM 8,320 / SSD 51,200), Qwen-sized workload hiloc4800.
# The gated arm adds ONE variable, RLKV_FETCH_GATE_BYTES.
#
# PRE-REGISTERED 2026-08-27 20:25, before any arm ran:
#   * gate value (always-fetch minus gated, mean TTFT) NEAR ZERO on GQA: -150..+150 ms; the
#     gate fires rarely (deferrals << 1% of loads).
#   * the gate must be ACTIVE (banner) -- deferrals may legitimately be ~0 on GQA, so the
#     banner alone verifies the arm; the deferral count is reported, not required.
#   * FALSIFIER: gate value < -300 ms at t < -2 => the gate HURTS the model it was not built
#     for, and the paper's operating rule must gate on architecture too.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.gate_pair_qwen.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate gate_pair_qwen, exiting" >> logs/gate_pair_qwen_chain.log; exit 0; }
LOG=logs/gate_pair_qwen_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

BLOCK=917504
temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }

run_arm() {  # $1 = arm tag, $2 = extra env
  local ARM=$1 EXTRA=${2:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  say "=== $ARM START (nvme=$(temps)) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( LAST=-1; ST=0
    for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "$ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=1 \
    RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct \
    SSD_BYTES=$((51200*BLOCK)) DRAM_BYTES=$((8320*BLOCK)) KV_CACHE_BYTES=$((4096*BLOCK)) \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" $EXTRA \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (nvme=$(temps))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

run_arm q_none_v2
run_arm q_gated_v2 "RLKV_FETCH_GATE_BYTES=268435456"
GB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' logs/serve_standard_lru_q_gated_v2.log 2>/dev/null)
GD=$(grep -oE 'gate_deferred=[0-9]+' logs/serve_standard_lru_q_gated_v2.log 2>/dev/null | tail -1 | cut -d= -f2)
say "  gate banner=$GB (MUST be > 0) deferred=${GD:-0} (reported; may be ~0 on GQA)"

if [ -s results/prefetch_ceiling/q_none_v2.json ] && [ -s results/prefetch_ceiling/q_gated_v2.json ] && [ "${GB:-0}" -gt 0 ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A,G=rows("q_none_v2"),rows("q_gated_v2"); c=sorted(set(A)&set(G)); d=[A[i]-G[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); sa,sg=s("q_none_v2"),s("q_gated_v2")
ta,tg=sa['n_ok']/sa['duration_s'], sg['n_ok']/sg['duration_s']
print(f"CLOSED-LOOP GATE VALUE (Qwen GQA, conc 8, same session): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  always fetch: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}")
print(f"  gated:        ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}   (throughput {100*(tg/ta-1):+.1f}%)")
print("  pre-registered -150..+150 ms.", "FALSIFIER TRIPPED: gate HURTS GQA" if (m*1000 < -300 and m/se < -2) else "consistent" if abs(m*1000) <= 150 else "outside the band -- report as measured")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/q_none_v2.json results/prefetch_ceiling/q_gated_v2.json >> $LOG 2>&1
  echo "=== GATE PAIR QWEN COMPLETE ===" >> $LOG
else
  echo "=== GATE PAIR QWEN FAILED: an arm did not bank or the gate was inert ===" >> $LOG
  echo "ARM_FAILED gate_pair_qwen $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
