#!/bin/bash
# LOAD SWEEP -- the missing regime.
# rlkv_engine_ext.py:437 states our own validity criterion: "a queue-aware
# comparison where q_busy is ~0 is invalid regardless of what the latency
# numbers say". Every banked arm ran at q_busy=0.002 (unconstrained) or 0.021
# (capacity pressure): the scheduler queue was empty 98-99.8% of the time,
# because we offered 8 workers to a 2-GPU server that keeps up. This sweep
# raises OFFERED LOAD (the variable we never moved) and finds where a real
# queue forms. Config is otherwise byte-identical to the banked 4a arms so
# q_busy is directly comparable to 4a_none's 0.002.
set -u
cd "$(dirname "$0")/.."
LOG=logs/load_sweep.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

COMMON="MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_LIMIT=800 RLKV_CHECKPOINT_EVERY=200"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"

settle() {
  V='vllm '
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done
  for i in $(seq 1 60); do
    M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
    M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
    [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
    sleep 10
  done
  sleep 90
}

run_load() {  # $1 = concurrency
  N=$1; ARM="load${N}"
  settle
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED ($ARM)"; exit 1; }
  say "ARM $ARM (concurrency=$N) start"
  ( # watchdog: child of this script, keyed to THIS arm's log
    LAST=-1; ST=0; B='bench_cl'; V='vllm '
    for i in $(seq 1 100); do
      sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      M=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$M" -gt 0 ] && [ "$M" = "$LAST" ]; then
        ST=$((ST+1)); say "  $ARM watchdog strike $ST at n=$M"
        [ "$ST" -ge 3 ] && { say "  $ARM WEDGED -- killing client"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi
      LAST=$M
    done
  ) & WD=$!
  env $COMMON CONCURRENCY=$N RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 "$WL" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" > "logs/${ARM}.out" 2>&1
  say "ARM $ARM exit $?"
  kill $WD 2>/dev/null
}

for N in 8 24 48; do run_load $N; done

echo "=== LOAD SWEEP DONE $(date +%H:%M) ===" >> $LOG
.venv/bin/python - <<'PY' >> $LOG 2>&1
import json, re, statistics as st
print(f"{'conc':>5} {'n_ok':>5} {'ttft_mean':>10} {'ttft_p95':>9} {'q_busy':>8} {'q_mean':>7} {'q_max':>6} {'loads':>8}")
for n in (8, 24, 48):
    try:
        r = json.load(open(f"results/prefetch_ceiling/load{n}.json"))["results"]
        ok = sorted(x["ttft"] for x in r if x.get("error") is None and x.get("ttft") is not None)
        txt = open(f"logs/serve_standard_lru_load{n}.log").read()
        stats = re.findall(r"q_busy=([\d.]+) q_mean=([\d.]+) q_max=(\d+)", txt)
        ssd = re.findall(r"loads=(\d+)", txt)
        qb, qm, qx = stats[-1] if stats else ("?", "?", "?")
        print(f"{n:>5} {len(ok):>5} {st.mean(ok):>10.3f} {ok[int(.95*len(ok))]:>9.3f} "
              f"{qb:>8} {qm:>7} {qx:>6} {ssd[-1] if ssd else '?':>8}")
    except Exception as e:
        print(f"{n:>5}  FAILED: {e.__class__.__name__}: {e}")
print("\n4a_none reference (concurrency 8, schedule-driven): q_busy=0.002 q_mean=0.00 q_max=7")
print("A queue-informed comparison needs q_busy well above ~0.1 to be valid.")
PY
echo "=== LOAD SWEEP ANALYSIS COMPLETE ===" >> $LOG
