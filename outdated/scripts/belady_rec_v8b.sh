#!/bin/bash
# CONTROL for the claim-2 falsification — and for claim 1's keep arm.
#
# WHY THIS JUMPS THE QUEUE. trough_v8 tripped its pre-registered falsifier: warming PAYS
# 1,263 ms (t=-6.1) on Era 8 where Era 7 measured it COSTING 853 ms. By the terms written
# before the arm ran, claim 2 leaves the paper. But the comparison is belady_rec_v4
# (08-23 22:35) against trough_v8 (08-26 23:32) -- same era by the kernel rule, THREE DAYS
# and real code churn apart. trough_v8 at 9.834 s is faster than EVERY banked Llama arm
# including the Era-7 NO-WARMING one at 10.919 s, which admits a drift reading.
#
# WHY IT OUTRANKS EVERYTHING QUEUED: belady_rec_v4 is the keep arm under CLAIM 1's headline
# (-4,238 ms), not only claim 2. Every other queued item can ADD a result; this one can
# INVALIDATE a banked one.
#
# DESIGN. Identical to trough_v8 in every respect EXCEPT warming, sampler included, so that
# is not a second difference. One arm answers two questions:
#     control vs trough_v8      = the warming effect, same day, same conditions  (CLEAN)
#     control vs belady_rec_v4  = substrate drift since 08-23                    (the risk)
#
# RETRY, ADDED AFTER THE 23:50 FAILURE. The first attempt died 11 minutes in: Worker_TP0
# exited with code None (an external kill, not a crash -- no OOM, no mem_guard, clean
# preflight at 173 GB), then bench_client hung for 8 more minutes with no engine to talk to.
# That is the known TP=2 multiproc fragility (~25% of starts) manifesting mid-run. An
# unattended overnight control cannot lose 3 h to it, so this runner now:
#   * watches for the engine disappearing while the client lives, and kills the client
#     immediately so run_baseline returns in ~60 s instead of hanging;
#   * retries the whole arm up to MAX_TRY times, reaping between attempts;
#   * records every attempt, so a result that needed a retry is never silently presented
#     as a clean first run.
#
# PRE-REGISTERED 2026-08-26 23:40, before the first attempt ran, UNCHANGED by the retry:
#   * warming genuinely pays  => control lands near belady_rec_v4's 11.088 s (10.6-11.5),
#     drift is small, claim 2's falsification STANDS.
#   * substrate drifted       => control lands near trough_v8's 9.834 s (9.5-10.3), the
#     warming delta collapses, and EVERY Era-8 comparison against belady_rec_v4 must be
#     re-examined -- claim 1's -4,238 ms first.
#   * The predictions are ~1.3 s apart against a paired SE of ~0.2 s, so this discriminates.
set -u
cd "$(dirname "$0")/.."
LOG=logs/belady_v8b_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG

ARM=belady_rec_v8b
MAX_TRY=3

for TRY in $(seq 1 $MAX_TRY); do
  say "=== attempt $TRY of $MAX_TRY ==="
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  echo "=== $ARM START $(date +%H:%M) attempt $TRY (Llama conc=8, tier ON, NO warming) ===" >> $LOG

  # Watchdog 1: the classic stall — client alive, engine alive, no progress.
  # Watchdog 2 (new): ORPHANED CLIENT — engine gone, client hanging. Kill the client so
  # run_baseline returns instead of waiting on a corpse.
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 400); do
      sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        echo "$(date +%H:%M:%S) ORPHANED CLIENT — engine gone, killing client to end attempt $TRY" >> $LOG
        pkill -TERM -f "${B}ient.py"; sleep 5; pkill -9 -f "${B}ient.py"
        break
      fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 5 ] && { echo "$(date +%H:%M:%S) $ARM STALLED" >> $LOG; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi
      LAST=$N
    done ) & WD=$!
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &

  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "  attempt $TRY exit $?"
  kill $WD 2>/dev/null
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null

  if [ -s "results/prefetch_ceiling/${ARM}.json" ]; then
    say "  BANKED on attempt $TRY"
    break
  fi
  say "  attempt $TRY did NOT bank; reaping before retry"
  pkill -9 -f 'VLLM::Worke[r]'   2>/dev/null
  pkill -9 -f 'VLLM::EngineCor[e]' 2>/dev/null
  pkill -9 -f "${V}serve"      2>/dev/null
  sleep 20
done

if [ ! -s "results/prefetch_ceiling/${ARM}.json" ]; then
  say "*** $ARM FAILED after $MAX_TRY attempts — NOT banked ***"
  echo "ARM_FAILED $ARM after $MAX_TRY attempts $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
  echo "=== BELADY V8B FAILED ===" >> $LOG
  say "re-chaining the TP x bytes interaction test anyway"
  nohup setsid bash scripts/tp_interaction.sh > logs/tp_relaunch.out 2>&1 < /dev/null &
  exit 1
fi

# VERIFY BY EFFECT: a no-warming arm must produce NO warm sidecar.
if [ -s "logs/warm_${ARM}.json" ]; then
  say "  *** WARM SIDECAR PRESENT on a no-warming arm -- config leak, arm is VOID ***"
else
  say "  warm sidecar absent — correct for a no-warming arm"
fi

say "analysis"
.venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, os, math, statistics as st
def s(a):
    p=f"results/prefetch_ceiling/{a}.json"
    return json.load(open(p))["summary"] if os.path.exists(p) else None
def rows(a):
    p=f"results/prefetch_ceiling/{a}.json"
    if not os.path.exists(p): return None
    return {r["index"]: r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}
def d(a, b, lab):
    A, B = rows(a), rows(b)
    if A is None or B is None:
        print(f"  {lab:<44} MISSING"); return None
    c = sorted(set(A) & set(B)); dl = [B[i] - A[i] for i in c]
    m = st.mean(dl); se = st.stdev(dl) / math.sqrt(len(c))
    print(f"  {lab:<44}{m*1000:>+8.0f} +/-{se*1000:<4.0f} t={m/se:>6.1f} n={len(c)}")
    return m * 1000

print("BELADY_REC_V8B CONTROL — two questions, one arm\n")
for a in ["belady_rec_v4", "trough_v8", "belady_rec_v8b"]:
    x = s(a)
    if x:
        print(f"  {a:<16} ttft {x['ttft_mean']:>7.3f}  thr {x['n_ok']/x['duration_s']:.3f}"
              f"  p99 {x['ttft_p99']:>6.2f}  n_ok {x['n_ok']}")
print()
w  = d("belady_rec_v8b", "trough_v8",      "WARMING effect (clean, same day)")
dr = d("belady_rec_v4",  "belady_rec_v8b", "SUBSTRATE DRIFT since 08-23")
print()
c = s("belady_rec_v8b")
if c and w is not None and dr is not None:
    t = c["ttft_mean"]
    print("  pre-registered: control near 11.088 => warming real, falsification STANDS")
    print("                  control near  9.834 => drift, claim 1's keep arm compromised")
    if t >= 10.6:
        print(f"  OBSERVED {t:.3f} s => WARMING IS REAL. Claim 2's falsification stands.")
    elif t <= 10.3:
        print(f"  OBSERVED {t:.3f} s => *** SUBSTRATE DRIFTED {dr:+.0f} ms. Re-examine every")
        print("  Era-8 comparison against belady_rec_v4, starting with claim 1's -4,238 ms. ***")
    else:
        print(f"  OBSERVED {t:.3f} s => between the two predictions; both terms are live.")
PY
PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
  results/prefetch_ceiling/belady_rec_v8b.json \
  results/prefetch_ceiling/trough_v8.json >> $LOG 2>&1
echo "=== BELADY V8B COMPLETE ===" >> $LOG
say "re-chaining the TP x bytes interaction test"
nohup setsid bash scripts/tp_interaction.sh > logs/tp_relaunch.out 2>&1 < /dev/null &
