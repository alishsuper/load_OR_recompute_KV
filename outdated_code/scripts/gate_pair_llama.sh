#!/bin/bash
# CLOSED-LOOP LLAMA GATE PAIR — replaces the pair the audit failed.
#
# WHY. The closed-loop gate number quoted in NOVELTY.md / RL_DIRECTIONS.md (gated_v4 vs
# belady_rec_v4, "+667 ms over the best static config") rests on arms banked 18 h apart across
# the 08-24 boots; the 08-27 audit FAILs it on age and traversal. This is the same comparison
# in ONE session: always-fetch vs gated, Llama, conc 8, 4,800 requests each, substrate chosen by
# the drift A/B verdict exactly as claim1_pair_v9 does. Tonight's open-loop curve (0.35 loses,
# 0.40 pays +1,753) is the unsaturated companion; this is the saturated one.
#
# PRE-REGISTERED 2026-08-27 20:20, before any arm ran:
#   * gate value (keep minus gated, mean TTFT) POSITIVE at conc 8: +300..+1,200 ms; the
#     08-24 pair gave +667 (t=9.5) at 1.50 gate fires per request.
#   * the gate must fire (banner + gate_deferred > 0), else the arm is an A/A' and VOID.
#   * FALSIFIER: gate value < 0 at t < -2 => the closed-loop gate claim leaves the paper and
#     the gate is described only by the open-loop curve.
#   * Throughput reported beside TTFT (n_ok / duration): closed loop at conc 8 is saturated,
#     so a TTFT delta is ~5x the underlying throughput delta.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.gate_pair_llama.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate gate_pair_llama, exiting" >> logs/gate_pair_llama_chain.log; exit 0; }
LOG=logs/gate_pair_llama_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
eval "$(.venv/bin/python tools/claim1_substrate.py logs/drift_ab_chain.log | grep -E '^(TIER_DIR|TRIM|PROFILE)=')"
say "substrate from the A/B verdict: TIER_DIR='${TIER_DIR}' TRIM=${TRIM} PROFILE='${PROFILE}'"
if [ -n "$TIER_DIR" ] && ! mountpoint -q /mnt/tier; then say "falling back to the OS drive"; TIER_DIR=""; fi
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
# 09-02 (T32): thermal() read /dev/nvme0n1 unconditionally, so every Crucial arm recorded the
# KINGSTON's throttle counters. Resolve the tier's own device once, here.
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
}

run_arm() {  # $1 = arm tag, $2 = extra env
  local ARM=$1 EXTRA=${2:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local TH0; TH0=$(thermal)
  say "=== $ARM START (tier=${TIER_DIR:-data/ssd_tier} nvme=$(temps) thermal_before: $TH0) ==="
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
  # belady_rec_v4's config VERBATIM (scripts/belady_v4_pair.sh); the gated arm adds ONE variable.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

run_arm belady_rec_g9
run_arm gated_g9 "RLKV_FETCH_GATE_BYTES=268435456"
# VERIFY BY EFFECT (trap #7): the gate must have been active AND fired.
GB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' logs/serve_standard_lru_gated_g9.log 2>/dev/null)
GD=$(grep -oE 'gate_deferred=[0-9]+' logs/serve_standard_lru_gated_g9.log 2>/dev/null | tail -1 | cut -d= -f2)
say "  gate banner=$GB deferred=${GD:-0} (both MUST be > 0, else gated_g9 is an A/A' and VOID)"

if [ -s results/prefetch_ceiling/belady_rec_g9.json ] && [ -s results/prefetch_ceiling/gated_g9.json ] && [ "${GB:-0}" -gt 0 ] && [ "${GD:-0}" -gt 0 ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A,G=rows("belady_rec_g9"),rows("gated_g9"); c=sorted(set(A)&set(G)); d=[A[i]-G[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); sa,sg=s("belady_rec_g9"),s("gated_g9")
ta,tg=sa['n_ok']/sa['duration_s'], sg['n_ok']/sg['duration_s']
print(f"CLOSED-LOOP GATE VALUE (Llama, conc 8, same session): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  always fetch: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}")
print(f"  gated:        ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}   (throughput {100*(tg/ta-1):+.1f}%)")
print("  pre-registered +300..+1,200 ms.", "FALSIFIER TRIPPED: gate LOSES at t<-2" if (m<0 and m/se<-2) else "consistent" if 300<=m*1000<=1200 else "outside the pre-registered band -- report as measured")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/belady_rec_g9.json results/prefetch_ceiling/gated_g9.json >> $LOG 2>&1
  echo "=== GATE PAIR LLAMA COMPLETE ===" >> $LOG
else
  echo "=== GATE PAIR LLAMA FAILED: an arm did not bank or the gate was inert ===" >> $LOG
  echo "ARM_FAILED gate_pair_llama $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
