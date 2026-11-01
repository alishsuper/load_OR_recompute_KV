#!/bin/bash
# RE-DERIVE CLAIM 1's HEADLINE on two same-day arms.
#
# WHY. The banked headline is belady_rec_v4 (11.088 s, 08-23 22:35) vs bypass_v4c (6.854 s,
# 08-24 12:09) = tier costs 4,238 ms. On 08-27 02:18 the control belady_rec_v8b re-ran
# belady_rec_v4's EXACT config and got 7.392 s -- a 3,710 ms drift (t=-17.7, +30.1%
# throughput) with NO serving-path commits in between. Timing points at the 08-23 power
# outage: belady_rec_v4 is +8 h from recovery, bypass_v4c +22 h, and an unclean power loss
# degrades SSD and filesystem I/O for days.
#
# So the headline's two arms are 14 h apart, both inside the contaminated window, and banked
# data cannot tell whether they drifted together (headline survives) or apart (headline
# inflated). This arm supplies the same-day partner for belady_rec_v8b and settles it.
#
# PRE-REGISTERED 2026-08-27 09:50, before the arm runs:
#   * BOTH arms drifted together  => bypass_v8b lands near 4.6 s, tier value stays near
#     -4,238 ms, and the banked headline STANDS.
#   * ONLY the keep arm drifted   => bypass_v8b lands near bypass_v4c's 6.854 s, tier value
#     collapses to roughly -540 ms, and the headline was inflated ~8x and must be restated.
#   * The two predictions are ~2.3 s apart against a paired SE of ~0.2 s, so this discriminates.
#   * DECISION RULE: if the new tier value differs from -4,238 ms by more than 1 s, the paper
#     quotes the NEW number and the old one is retracted in the ledger. No re-interpretation
#     after the fact.
#   * Either outcome is reportable. A drifted headline caught now is cheap; caught in review
#     it is not.
#
# LOCKFILE. Two duplicate runners had to be killed by hand on 08-27 (03:23 and 07:10), and one
# of those duplicates raced this very stage: both instances started l_pcie2 at 07:02, one died
# with "EngineCore failed to start", and its cleanup pkill killed the SURVIVOR's idle sampler.
# Each runner launches its successor unconditionally without checking for a parked instance.
# Fixing that everywhere means editing scripts that are mid-flight, which is its own hazard --
# so this runner at least refuses to be its own duplicate.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.bypass_v8b.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "$(date +%H:%M:%S) another bypass_v8b instance holds $LOCK — exiting" >> logs/bypass_v8b_chain.log
  exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

LOG=logs/bypass_v8b_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "waiting for the Llama PCIe dose"
for i in $(seq 1 500); do
  grep -qE "LLAMA DOSE (COMPLETE|FAILED)" logs/llama_dose_chain.log 2>/dev/null && break
  sleep 120
done
say "starting bypass_v8b"

ARM=bypass_v8b
MAX_TRY=3
for TRY in $(seq 1 $MAX_TRY); do
  say "=== attempt $TRY of $MAX_TRY ==="
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 60
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  echo "=== $ARM START $(date +%H:%M) attempt $TRY (Llama conc=8, SSD reads OFF) ===" >> $LOG

  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 400); do
      sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        echo "$(date +%H:%M:%S) ORPHANED CLIENT — engine gone, ending attempt $TRY" >> $LOG
        pkill -TERM -f "${B}ient.py"; sleep 5; pkill -9 -f "${B}ient.py"; break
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

  # bypass_v4c's config verbatim: the arm this reproduces. RLKV_TIER_READ_BYPASS=1 is the
  # only difference from belady_rec_v8b, which is the point of the pair.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_TIER_READ_BYPASS=1 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "  attempt $TRY exit $?"
  kill $WD 2>/dev/null
  pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED on attempt $TRY"; break; }
  say "  attempt $TRY did NOT bank; reaping before retry"
  pkill -9 -f 'VLLM::Worke[r]' 2>/dev/null; pkill -9 -f 'VLLM::EngineCor[e]' 2>/dev/null
  pkill -9 -f "${V}serve" 2>/dev/null; sleep 20
done

# VERIFY BY EFFECT (trap #7): a bypassed arm must show loads=0. bypass_v4 was an inert
# control for a whole day because the flag was set but the sync path ignored it.
say "  loads: $(grep -ohE 'loads=[0-9]+' logs/serve_standard_lru_${ARM}.log 2>/dev/null | tail -1) (MUST be loads=0)"

if [ ! -s "results/prefetch_ceiling/${ARM}.json" ]; then
  say "*** $ARM FAILED after $MAX_TRY attempts ***"
  echo "ARM_FAILED $ARM $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
  echo "=== BYPASS V8B FAILED ===" >> $LOG
else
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
def tv(keep, byp, lab):
    A, B = rows(keep), rows(byp)
    if A is None or B is None:
        print(f"  {lab:<40} MISSING"); return None
    c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c))
    sk, sb = s(keep), s(byp)
    print(f"  {lab:<40}{m*1000:>+8.0f} +/-{se*1000:<4.0f} t={m/se:>+6.1f} n={len(c):<5}"
          f" thr {sk['n_ok']/sk['duration_s']:.3f} vs {sb['n_ok']/sb['duration_s']:.3f}")
    return m * 1000

print("CLAIM 1's HEADLINE, RE-DERIVED ON TWO SAME-DAY ARMS\n")
for a in ["belady_rec_v4", "bypass_v4c", "belady_rec_v8b", "bypass_v8b"]:
    x = s(a)
    if x:
        print(f"  {a:<16} ttft {x['ttft_mean']:>7.3f}  thr {x['n_ok']/x['duration_s']:.3f}"
              f"  p99 {x['ttft_p99']:>6.2f}")
print()
old = tv("belady_rec_v4", "bypass_v4c", "BANKED (14 h apart, post-outage)")
new = tv("belady_rec_v8b", "bypass_v8b", "RE-DERIVED (same-day)")
print()
if old is not None and new is not None:
    print("  pre-registered: near -4,238 => both arms drifted together, headline STANDS")
    print("                  near   -540 => only the keep arm drifted, headline INFLATED ~8x")
    print(f"  OBSERVED {new:+.0f} ms; shift from banked {new-old:+.0f} ms")
    if abs(new - old) > 1000:
        print("  => DECISION RULE TRIPPED: the paper quotes the NEW number and the banked")
        print("     -4,238 ms is retracted in the ledger.")
    else:
        print("  => within 1 s of the banked value: the headline STANDS as measured.")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py \
    results/prefetch_ceiling/belady_rec_v8b.json \
    results/prefetch_ceiling/bypass_v8b.json >> $LOG 2>&1
  echo "=== BYPASS V8B COMPLETE ===" >> $LOG
fi
