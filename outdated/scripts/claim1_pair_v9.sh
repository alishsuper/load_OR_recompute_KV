#!/bin/bash
# CLAIM 1, THE LAST TIME: one same-session Llama pair on a CONTROLLED substrate.
#
# WHY. "Llama with SSD reads off" has been measured seven times (readbypass 08-18 ... bypass_v8b
# 08-27), every re-run forced by a comparability rule learned afterwards. The 08-27 audit found
# the tier value is -4,008 ms on substrate 7/8a and -375 ms on 8b with the SAME code and config,
# the whole difference sitting in the SSD-lookup wait (14.3 -> 8.6 s/lookup), and the drive
# throttling at 76/79 C composite. Tonight's drift A/B (scripts/drift_ab.sh) names the variable
# under pre-registered thresholds; THIS runner reads that verdict and runs the pair on the
# substrate it implies (tools/claim1_substrate.py), back to back, carrying disk temperature and
# the drive's own throttle clock -- the two readouts no banked arm had.
#
# PRE-REGISTERED 2026-08-27 16:30, before any arm ran:
#   * tier value (bypass minus keep, mean TTFT) is NEGATIVE: the tier costs mean TTFT on
#     Llama, as on every one of the 7 prior pairs in every era. FALSIFIER: positive at t > 2
#     => the tier PAYS on MHA and claim 3's Llama leg leaves the paper.
#   * magnitude lands in the 8b band (-300..-1,500 ms) if the substrate is in its fast state,
#     in the 7/8a band (-3,500..-4,500) if slow. Which band is itself the drift's final word.
#   * throttle clock: if T1/T2 advance during the keep arm but not the bypass arm, the drive
#     throttles under tier load specifically -- reported alongside the number.
#   * traversal WARN is expected (the bypass arm is faster and pulls ahead); >30 min FAILs.
#
# QUEUE: waits for "DRIFT AB COMPLETE" (12 h cap), then 5 continuous quiet minutes; lockfile.
# stock_tier_control.sh has been taught to wait for this runner's marker, so the optional
# stock arm runs AFTER the pair, not between the A/B and it.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.claim1_pair.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate claim1_pair, exiting" >> logs/claim1_pair_chain.log; exit 0; }
LOG=logs/claim1_pair_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
say "waiting for DRIFT AB COMPLETE"
for i in $(seq 1 720); do grep -q "DRIFT AB COMPLETE" logs/drift_ab_chain.log 2>/dev/null && break; sleep 60; done
grep -q "DRIFT AB COMPLETE" logs/drift_ab_chain.log 2>/dev/null || say "A/B marker never appeared after 12 h; running on defaults"

eval "$(.venv/bin/python tools/claim1_substrate.py logs/drift_ab_chain.log | grep -E '^(TIER_DIR|TRIM|PROFILE)=')"
say "substrate from the A/B verdict: TIER_DIR='${TIER_DIR}' TRIM=${TRIM} PROFILE='${PROFILE}'"
if [ -n "$TIER_DIR" ] && ! mountpoint -q /mnt/tier; then say "verdict named the other drive but /mnt/tier is not mounted; falling back to the OS drive"; TIER_DIR=""; fi
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi

say "waiting for 5 quiet minutes (no engine)"
V='vllm '; Q=0
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

epp() { cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null; }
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

run_arm() {  # $1 = arm tag, $2 = extra env (e.g. RLKV_TIER_READ_BYPASS=1)
  local ARM=$1 EXTRA=${2:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local TH0; TH0=$(thermal)
  say "=== $ARM START (tier=${TIER_DIR:-data/ssd_tier} epp=$(epp) nvme=$(temps) thermal_before: $TH0) ==="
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
  # belady_rec_v4's config VERBATIM (scripts/belady_v4_pair.sh); the bypass arm adds ONE variable.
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
  say "  $ARM exit $RC (epp=$(epp) nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

run_arm belady_rec_v9
run_arm bypass_v9 "RLKV_TIER_READ_BYPASS=1"
# VERIFY BY EFFECT (trap #7): the bypass arm must show loads=0 in its serve log.
say "  bypass loads: $(grep -ohE 'loads=[0-9]+' logs/serve_standard_lru_bypass_v9.log 2>/dev/null | tail -1) (MUST be loads=0)"

if [ -s results/prefetch_ceiling/belady_rec_v9.json ] && [ -s results/prefetch_ceiling/bypass_v9.json ]; then
  say "analysis"
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import json, math, statistics as st
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A,B=rows("belady_rec_v9"),rows("bypass_v9"); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]
m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); sk,sb=s("belady_rec_v9"),s("bypass_v9")
print(f"CLAIM 1 (v9, same session): tier value {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  keep   ttft {sk['ttft_mean']:.3f}  p99 {sk['ttft_p99']:.2f}  thr {sk['n_ok']/sk['duration_s']:.3f}")
print(f"  bypass ttft {sb['ttft_mean']:.3f}  p99 {sb['ttft_p99']:.2f}  thr {sb['n_ok']/sb['duration_s']:.3f}")
band = "8b band (fast substrate)" if -1500 <= m*1000 <= -300 else "7/8a band (slow substrate)" if -4500 <= m*1000 <= -3500 else "OUTSIDE both pre-registered bands"
print(f"  band: {band}")
if m > 0 and m/se > 2: print("  FALSIFIER TRIPPED: tier PAYS on Llama; claim 3's Llama leg leaves the paper")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py results/prefetch_ceiling/belady_rec_v9.json results/prefetch_ceiling/bypass_v9.json >> $LOG 2>&1
  echo "=== CLAIM1 PAIR COMPLETE ===" >> $LOG
else
  echo "=== CLAIM1 PAIR FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED claim1_pair_v9 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
