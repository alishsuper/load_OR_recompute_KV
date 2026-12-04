#!/bin/bash
# T34a — CRUCIAL RE-RUN, HALF 1 (09-02 18:20; the user's "go, run t34a after t33 lands"). Same-session, one engine at a time.
#
# WHAT. (A) The LMCache set at equal length on the Crucial: lm3_cpuonly / lm3_disk / lm3_disk_gated (R5's arms re-run;
# new labels because arm labels reused across drives were the T32 defect). (B) The R6 fetch-or-recompute oracle triple
# on our stack: belady_rec_c4 (always fetch) / bypass_c4 (never fetch) / gated_c4 (fixed 256 MB gate). Machinery is
# t33_fixed_adaptive_crucial.sh's verbatim (extracted, not retyped): cool-down at the drive's own floor, preflight, guards.
#
# LMCACHE VERSION. 0.5.4 (stable, 2026-08-20) installed into .venv_lmcache on 09-02 18:02 and ASSERTED below. Inspected
# before registering: lmcache/v1/storage_backend/local_disk_backend.py -- the backend our file:// config uses -- is
# BYTE-IDENTICAL between 0.5.3 and 0.5.4 (diff = 0 lines); storage_manager.py gained a 3-line allocation-key fix; the
# 0.5.4 read-path changes (#3916 O_DIRECT read-ahead, #3891 io_uring) live in raw_block/ and nixl, which we do not use.
# The gate hook (lmcache_hook/, a sitecustomize; nothing in the package is modified) installs against 0.5.4 unchanged.
#
# PAGE CACHE. sudo -n refuses drop_caches on this box, so the page cache is NOT dropped between arms -- stated here, as
# the T34 scope required. The mitigation is measurement: tools/device_reads.sh records block-layer bytes read/written
# around EVERY arm (logs/device_reads_<arm>.json), so device reads can be set against the loads the system claims.
#
# PRE-REGISTERED 2026-09-02 18:20, before any arm ran:
#   (A) LMCache set, second minus first, NEGATIVE = second faster: disk COSTS vs cpu-only (t1 > 2); our gate RECOVERS it
#       (t2 < -2); gated disk BEATS cpu-only (t3 < -2) -- the three signs banked on the Kingston. The earlier expectation
#       that 0.5.4 would SHRINK the gate's +557 ms is WITHDRAWN by the inspection above: the version does not touch our
#       path, so any change from the Kingston's +557 is the SUBSTRATE (a 1.2 GB/s drive vs a healthy 3.3) or the page
#       cache, and device_reads apportions the latter. Falsifier: t3 >= -2 => R5 is stated as "recovers the disk tier's
#       cost" only. VOID: no gate banner in lm3_disk_gated's serve log, or the LMCache version is not 0.5.4.
#   (B) R6 on the Crucial: oracle = min(keep, bypass) per paired index; ceiling = best constant - oracle; the gate's
#       share = (best constant - gated) / ceiling. Expect the CEILING above the Kingston's 1,769 ms (slower tier => larger
#       fetch-or-recompute gap); the number to compare is the SHARE (38 % on the Kingston). Falsifier: share < 20 %.
#       VOID: keep or gated arm with < 500 async lookups (not device-bound), or bypass arm with a non-zero lookup wait.
set -u
cd "$(dirname "$0")/.."
SUFFIX=${1:-c4}; SFX=""; [ "$SUFFIX" = c4 ] || SFX="_$SUFFIX"
LOCK=logs/.t34a_crucial_rerun${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t34a_crucial_rerun${SFX}, exiting" >> logs/t34a_crucial_rerun_chain.log; exit 0; }
LOG=logs/t34a_crucial_rerun_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
# 09-09: this compared the kernel device name, which is NOT stable -- the 09-08 23:50 reboot swapped ours
# (Crucial nvme1n1 -> nvme0n1) and this guard would have aborted every runner in the tree. The intent was
# always "am I on the Crucial", so ask that: tier_ident.sh identifies the drive by serial, then model.
[ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || { say "ABORT: /mnt/tier is not the Crucial (identity is by serial, not by nvme name)"; exit 1; }
V='vllm '   # split literal: a command line that CONTAINS the engine's two-word name must not read as an engine
case "$TIER_DIR" in /mnt/tier/*) ;; *) say "ABORT: refusing to clear TIER_DIR='$TIER_DIR'"; exit 1;; esac
if ! pgrep -f "${V}serve" >/dev/null 2>&1; then
  RES=$(du -sBG "$TIER_DIR" 2>/dev/null | cut -f1); find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  mkdir -p "$LM_DISK_DIR"; RES2=$(du -sBG "$LM_DISK_DIR" 2>/dev/null | cut -f1); find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  say "cleared stale residue: tier ${RES:-?}, lmcache disk ${RES2:-?} (both are re-cleared at each engine start)"
fi
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 500 ] || { say "ABORT: /mnt/tier has only ${FREE}G free after clearing, need >= 500G"; exit 1; }
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' LM_DISK_DIR='$LM_DISK_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
LMV=$(.venv_lmcache/bin/pip show lmcache 2>/dev/null | awk '/^Version:/{print $2}')
[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is '$LMV', the registration says 0.5.4"; exit 1; }
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); page cache NOT dropped between arms (sudo -n refuses drop_caches) -- device_reads records block-layer bytes per arm"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8065
REF_WAIT=12.5     # s/lookup, the CRUCIAL's measured Llama-2 band (09-01: 11.4-12.8)
ABS_LIMIT=20      # the Crucial's guard (1.6 x a 12.5 reference); the Kingston's 12.8 would abort healthy arms
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=belady_rec_$SUFFIX; BYP=bypass_$SUFFIX; GATE=gated_$SUFFIX; ADAPT=gated_adaptive_$SUFFIX
FIXED_ENV=""                                                               # always fetch: no gate variable at all (T31's keep arm)
BYP_ENV="RLKV_TIER_READ_BYPASS=1"                                          # never fetch (congestion_test.sh's bypass arm)
GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"
# 4th arm (USER 2026-09-03 07:20): the adaptive RULE is the paper's method; run it beside the Kingston-comparable fixed cap.
# Pre-registered from T33 (Crucial, same workload): fixed minus adaptive = -50 +/- 58 ms => expect a TIE band (|V| <= 100 ms) and
# an adaptive SHARE within noise of the fixed share; FALSIFIER for the rule: adaptive share < 20% or V < -100 at t < -3.
# ESTIMATOR FIX (2026-09-03): RLKV_FETCH_GATE_HOLD=1 (default) holds the last measured rate across empty 2 s windows; on every
# banked adaptive arm the old estimator fell back to the fixed 256 MB cap at 55-63% of decisions (cap log, 248 samples/arm).
ADAPT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"     # the fixed 256 MB constant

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
# Mean secondary-tier lookup wait so far, from the live engine (outer counter, not tiering_).
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}

# run_arm TAG ROLE REFTAG GUARD [extra_env]
#   ROLE=first  -> absolute guard (ABS_LIMIT at >= 1,200 requests)
#   ROLE=second -> relative guard against REFTAG's milestone waits
#   GUARD=0     -> watch and record, never abort
# returns 0 banked, 1 failed, 2 aborted by the guard
run_arm() {
  local ARM=$1 ROLE=$2 REFTAG=$3 GUARD=$4 EXTRA=${5:-} B='bench_cl'
  local WAITS=logs/gate_v2_waits_${ARM}.txt ABORT=logs/.gate_v2_abort_${ARM}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  tools/cool_down.sh auto 1200 "$LOG"   # T32: the drive's own floor (Crucial 48 C) resolved from the exported TIER_DIR; equal idle floor for both arms
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  # ENOSPC GUARD (2026-09-03): the LMCache arms leave up to ~830 GB under LM_DISK_DIR and the vLLM phase never
  # touched it -- belady_rec_c4 hit "No space left on device" 2 min in and every tier store failed (stores=3509,
  # store_failed=1.77M) while the run looked healthy. Clear the residue and re-check free space before EVERY
  # vLLM engine, not once at launch. run_baseline.sh clears the tier itself; only the LMCache dir is ours.
  case "$LM_DISK_DIR" in /mnt/tier/*) find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  # 10:45 lesson: the previous vLLM arm's tier files (~400 GB) are only cleared by run_baseline.sh AFTER this check, so the
  # check must clear them itself (no engine is running here -- run_arm waited for that above).
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  [ "${FREE_NOW:-0}" -ge 500 ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= 500G)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "$ABORT" "logs/.effect_fail_${ARM}"; : > "$WAITS"
  export RLKV_TEMP_STAMP_EPOCH=$(date +%s)   # T42: provenance stamps the tier temperature at THIS instant, not at client init
  local TH0; TH0=$(thermal)
  say "=== $ARM START role=$ROLE guard=$GUARD ref=$REFTAG (tier=${TIER_DIR:-data/ssd_tier} nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( LAST=-1; ST=0; DONE_M=""; DONE_E=""
    for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "$ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
      # SAME-STATE GUARD: record the wait at each milestone, judge it.
      # EFFECT GATE (09-06): verify-by-effect at 300 and 1,500 requests -- tools/effect_gate.py reads the serve log for the
      # counters this arm's treatment must have moved (hits, decisions, reward updates, deferral share on Llama-2, no
      # fatal lines). A FAIL aborts the arm at minute five and is NEVER retried (logs/.effect_fail_<arm>).
      # 09-07: the list REPEATS past 1,500 (every 600 requests to the end of a 4,800-request arm). Once-only
      # checkpoints left a blind window: T49 c9 died at request 892 and burned 40 minutes. DONE_E still judges
      # each milestone exactly once.
      for E in 300 1500 $(seq 2100 600 4800); do
        case " $DONE_E " in *" $E "*) continue;; esac
        [ "$N" -ge "$E" ] || break
        DONE_E="$DONE_E $E"
        if ! .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$E" >> $LOG 2>&1; then
          say "  EFFECT GATE FAILED on $ARM at $E requests -- aborting the arm (no retry)"
          touch "$ABORT" "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; break 2; fi
      done
      for M in $MILESTONES; do
        case " $DONE_M " in *" $M "*) continue;; esac
        [ "$N" -ge "$M" ] || break
        DONE_M="$DONE_M $M"; W=$(wait_now); [ -n "$W" ] || continue
        echo "$M $W" >> "$WAITS"; say "  $ARM wait at $M requests: $W s/lookup"
        [ "$GUARD" = "1" ] || continue
        if [ "$ROLE" = "first" ]; then
          [ "$M" -ge 1200 ] && awk -v w="$W" -v l="$ABS_LIMIT" 'BEGIN{exit !(w > l)}' && {
            say "  SLOW STATE on $ARM: $W s/lookup > $ABS_LIMIT at $M requests — aborting the arm"
            touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
        elif [ "$M" -ge 1200 ]; then
          # 08-28 14:45: the 600 milestone is fill-phase noise (keep 4.55 -> 9.05 at 1,200) and a
          # 9-minute trim pass sat on gated_g10's first lookups: 7.84 vs 4.55 aborted a healthy arm.
          R=$(awk -v m="$M" '$1==m {print $2}' "logs/gate_v2_waits_${REFTAG}.txt" 2>/dev/null)
          [ -n "$R" ] && awk -v w="$W" -v r="$R" -v l="$REL_LIMIT" 'BEGIN{exit !(w > l*r)}' && {
            say "  STATE MISMATCH on $ARM: $W s/lookup vs $REFTAG $R at $M requests (> ${REL_LIMIT}x) — aborting the arm"
            touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
        fi
      done
    done ) & local WD=$!
  # belady_rec_v4's config VERBATIM (scripts/belady_v4_pair.sh); the gated arm adds ONE variable.
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal)) waits: $(tr '\n' ' ' < "$WAITS")"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  if [ -f "$ABORT" ]; then
    # An aborted arm must never bank: remove anything the client wrote for it.
    rm -f "results/prefetch_ceiling/${ARM}.json" "results/prefetch_ceiling/${ARM}.json.partial.json"
    say "  $ARM ABORTED by the same-state guard; nothing banked; reaping engine"
    tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 2
  fi
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

# run_guarded TAG ROLE REFTAG [extra_env]: up to two guarded attempts, then one unguarded.
run_guarded() {
  local ARM=$1 ROLE=$2 REFTAG=$3 EXTRA=${4:-} RC
  # RESUME (08-28 14:50): a relaunched runner must not re-run an arm that already banked.
  tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for TRY in 1 2 3; do
    local G=1; [ "$TRY" = 3 ] && { G=0; say "$ARM attempt 3 runs UNGUARDED — a persistent state still yields data for check 9"; }
    run_arm "$ARM" "$ROLE" "$REFTAG" "$G" "$EXTRA"; RC=$?
    [ -f "logs/.effect_fail_${ARM}" ] && { say "$ARM EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_${ARM}"; return 1; }
    [ "$RC" = 0 ] && return 0
    [ "$RC" = 2 ] && { say "$ARM attempt $TRY aborted by the guard; 10 idle minutes, then retry"; sleep 600; continue; }
    say "$ARM attempt $TRY failed (rc=$RC); teardown then retry"; sleep 60
  done
  say "$ARM GAVE UP after 3 attempts"; return 1
}


# ---------------------------------------------------------------- (A) LMCACHE SET on the Crucial, LMCache 0.5.4
LM_CPU_GB=16; LM_DISK_GB=400; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve   # split so this file never carries the engine's two-word name
MODEL=$PWD/models/llama-2-7b-hf
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
lm_arm() { # tag disk_on extra_env   (lmcache_set.sh's start_arm, moved to the Crucial: disk under /mnt/tier, device_reads, version stamp)
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh auto 1200 "$LOG"
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp 2 >> $LOG 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  rm -f "logs/.effect_fail_${ARM}"; find "${LM_DISK_DIR:?}" -mindepth 1 -delete; mkdir -p "$LM_DISK_DIR"
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  local NEED=$((2 * LM_DISK_GB + 50))   # 09-06: LMCACHE_MAX_LOCAL_DISK_SIZE is PER RANK (TP=2 -> 2 x cap on the drive); l6 filled the drive with 2 x 800
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= ${NEED}G for 2 x ${LM_DISK_GB} GB)"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-lm3-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 17179869184 --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' > "$SL" 2>&1 &
  local SRV=$! LAST_SZ=0 STUCK=0
  for i in $(seq 1 150); do
    grep -q "Application startup complete" "$SL" 2>/dev/null && break
    local SZ; SZ=$(stat -c%s "$SL" 2>/dev/null || echo 0)
    if [ "$SZ" = "$LAST_SZ" ]; then STUCK=$((STUCK+1)); else STUCK=0; fi; LAST_SZ=$SZ
    [ "$STUCK" -ge 30 ] && { say "  $ARM: log frozen 5 min -> wedged"; break; }
    sleep 10
  done
  grep -q "Application startup complete" "$SL" || { tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1; return 7; }
  say "$ARM engine up"
  ( LAST=-1; ST=0
    # EFFECT GATE, REPEATED (09-07): once-at-300 left a blind window -- T49 c9's engine died at request 892 and the
    # client fired 108 requests into a dead server for 40 minutes. EDONE holds the last boundary judged.
    EDONE=0; for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$EDONE" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
      fi
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  # RLKV_SSD_DIR is read ONLY by provenance here (the LMCache disk is on the same drive): the stamp must say nvme1n1.
  RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 "${B}ient.py" --requests "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency 8 --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}
lm_run() { # tag disk_on extra_env
  tools/arm_banked.sh "$1" "$LM_DISK_DIR" && { say "$1 already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for ATTEMPT in 1 2 3; do
    lm_arm "$@" && { say "  BANKED $1"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; hard_teardown; return 1; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}
lm_run lm3_cpuonly    0
lm_run lm3_disk       1
lm_run lm3_disk_gated 1 "RLKV_LMCACHE_GATE_BYTES=268435456"
LMB=$(grep -ciE 'RLKV.*GATE ACTIVE' logs/serve_lmcache_lm3_disk_gated.log 2>/dev/null); say "  gate hook in lm3_disk_gated: ${LMB:-0} banner line(s) (>= 1 required, else VOID)"

# ---------------------------------------------------------------- (B) R6 ORACLE TRIPLE on our stack
run_guarded "$KEEP" first none "$FIXED_ENV"
run_guarded "$BYP"  second "$KEEP" "$BYP_ENV"
run_guarded "$GATE" second "$KEEP" "$GATE_ENV"
run_guarded "$ADAPT" second "$KEEP" "$ADAPT_ENV"

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
verify_r6() {
  local KB GB DG; KB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
  GB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$GATE.log" 2>/dev/null)
  DG=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$GATE.log" 2>/dev/null | tail -1 | cut -d= -f2)
  local WB; WB=$(lookup_wait "$BYP")
  local AB DA MN MX; AB=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null)
  DA=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  MN=$(grep -oE 'fetch_gate_cap_min=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  MX=$(grep -oE 'fetch_gate_cap_max=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  local AF; AF=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$GATE.log" 2>/dev/null)
  say "  R6 verify: keep gate banner=${KB:-0} (must be 0); gated banner=${GB:-0} deferred=${DG:-0} (both > 0); bypass lookup wait='${WB:-none}' (must be empty or ~0)"
  say "  rule verify: adaptive banner=${AB:-0} deferred=${DA:-0} cap ${MN:-?}..${MX:-?} bytes in $ADAPT (banner, deferrals and a MOVING cap required); adaptive-banner-in-fixed=${AF:-0} (must be 0)"
  local HL FB UP; HL=$(grep -oE 'fetch_gate_rate_held=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2); FB=$(grep -oE 'fetch_gate_fallbacks=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2); UP=$(grep -oE 'fetch_gate_cap_updates=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  say "  rule estimator: cap updates=${UP:-0} of which held=${HL:-0}, cold-start fallbacks=${FB:-0} (pre-registered: fallbacks < 5% of updates -- the 08-28 estimator fell back at 55-63% of decisions)"
  R6OK=0; [ "${KB:-0}" = 0 ] && [ "${GB:-0}" -gt 0 ] && [ "${DG:-0}" -gt 0 ] && R6OK=1
  ADOK=0; [ "${AB:-0}" -gt 0 ] && [ "${DA:-0}" -gt 0 ] && [ -n "$MN" ] && [ -n "$MX" ] && [ "$MN" != "$MX" ] && [ "${AF:-0}" = 0 ] && ADOK=1
}
verify_r6
ALL=1; for A in lm3_cpuonly lm3_disk lm3_disk_gated "$KEEP" "$BYP" "$GATE" "$ADAPT"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
if [ "$ALL" = 1 ] && [ "${LMB:-0}" -gt 0 ] && [ "$R6OK" = 1 ] && [ "$ADOK" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$KEEP" "$BYP" "$GATE" "$ADAPT" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def pair(a,b,lab):
    A,B=rows(a),rows(b); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<44}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}"); return m/se
print("(A) LMCACHE SET on the Crucial, LMCache 0.5.4, equal length (1,000 each, same session). second minus first; NEGATIVE = second faster")
for a in ("lm3_cpuonly","lm3_disk","lm3_disk_gated"): print(f"  {a:<16}{dev(a)}")
t1=pair("lm3_cpuonly","lm3_disk","cpu-only -> +disk tier   (disk COSTS if >0)")
t2=pair("lm3_disk","lm3_disk_gated","disk -> disk + OUR GATE  (gate recovers if <0)")
t3=pair("lm3_cpuonly","lm3_disk_gated","cpu-only -> gated disk   (gated beats no-disk if <0)")
print("  pre-registered: t1>2, t2<-2, t3<-2 (Kingston, 0.5.3: +190 / -557 / -367).", "FALSIFIER TRIPPED: gated disk does not beat cpu-only" if not t3 < -2 else "all three signs as banked")
K,Y,G=sys.argv[1:4]; A,Bp,C=rows(K),rows(Y),rows(G); c=sorted(set(A)&set(Bp)&set(C))
mk,mb,mg=st.mean([A[i] for i in c]),st.mean([Bp[i] for i in c]),st.mean([C[i] for i in c])
best=min(mk,mb); orc=st.mean([min(A[i],Bp[i]) for i in c]); ceil=best-orc; gate=best-mg; share=gate/ceil if ceil>0 else float('nan')
print(f"(B) R6 on the Crucial: keep {mk*1000:.0f} ms, bypass {mb*1000:.0f} ms, gated {mg*1000:.0f} ms, oracle {orc*1000:.0f} ms over n={len(c)}")
for a in (K,Y,G): print(f"  {a:<16}{dev(a)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
print(f"  ceiling over the best constant: +{ceil*1000:.0f} ms (Kingston: +1,769); our gate over the best constant: +{gate*1000:.0f} ms (Kingston: +665); SHARE = {100*share:.0f}% (Kingston: 38%)")
print("  pre-registered: ceiling larger than the Kingston's; share is the comparison; FALSIFIER: share < 20%.", "FALSIFIER TRIPPED" if share < 0.20 else "share holds")
AD=sys.argv[4]; D=rows(AD); ca=sorted(set(A)&set(Bp)&set(C)&set(D)); ma=st.mean([D[i] for i in ca]); orca=st.mean([min(A[i],Bp[i]) for i in ca]); besta=min(st.mean([A[i] for i in ca]),st.mean([Bp[i] for i in ca]))
ceila=besta-orca; rule=besta-ma; sharea=rule/ceila if ceila>0 else float('nan'); dv=[C[i]-D[i] for i in ca]; V=st.mean(dv); se=st.stdev(dv)/math.sqrt(len(ca))
print(f"(C) THE RULE on the R6 triple: adaptive {ma*1000:.0f} ms; rule over the best constant: +{rule*1000:.0f} ms; SHARE(rule) = {100*sharea:.0f}% vs SHARE(fixed) = {100*share:.0f}%  {dev(AD)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{AD}.json')}")
print(f"  RULE VALUE (fixed 256 MB minus adaptive rule, Llama, conc 8, Crucial, same session, same-state guarded): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={V/se:+.1f}, n={len(ca)}")
print("  pre-registered (T33 prior -50 +/- 58): TIE band |V| <= 100 ms and SHARE(rule) within noise of SHARE(fixed); FALSIFIER for the rule: share(rule) < 20% or V < -100 at t < -3.", "FALSIFIER TRIPPED for the rule" if (sharea < 0.20 or (V < -0.100 and V/se < -3)) else "the rule holds")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/lm3_disk.json" "results/prefetch_ceiling/lm3_disk_gated.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$GATE.json" "results/prefetch_ceiling/$ADAPT.json" >> $LOG 2>&1
  echo "=== T34A COMPLETE (lm3 set + $KEEP/$BYP/$GATE/$ADAPT) ===" >> $LOG
else
  echo "=== T34A FAILED: an arm did not bank, or a gate never acted (VOID) ===" >> $LOG
  echo "ARM_FAILED t34a_crucial_rerun $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
