#!/bin/bash
# T58 — MTDS AT ITS BEST: THEIR FORM, OUR MEASUREMENT (09-08 08:15; the user: "T58 is required. Let's close the gap").
# T41 ran their Eq. 9 at a NOMINAL bandwidth and it deferred 0 of 2,785 decisions, losing by 2,233 +/- 95 ms. A reviewer
# answers that in one line -- you beat a badly chosen constant, not a bad design -- and fairly so: Eq. 9's B_w is *the
# PCIe transfer bandwidth* and no SSD bandwidth, read time or hit enters their cost model anywhere in the paper, so
# applying it to our tier is OUR extension of it (docs/analysis/mtds_eq9_fidelity.md, the registered fidelity gate).
#
# Three arms decompose the gap so the objection has nowhere to stand:
#   MTDSN = mode=mtds, B_w = 3,500,000,000 (the drive's spec sequential read; T41's arm, re-run as THIS session's control)
#   MTDSM = mode=mtds, B_w = MEASURED -- their functional form divided by the same per-load service rate our rule computes
#   WAIT  = mode=wait -- our rule
#     MTDSN -> MTDSM  the cost of the wrong CONSTANT
#     MTDSM -> WAIT   the cost of the wrong FORM: Eq. 9 has no queue term and never prices the wait
#
# PRE-REGISTERED 2026-09-08 08:15, before any arm ran:
#   passes if: ours beats MTDSM by > 500 ms at t > 3 -- the gap is the FORM, and T41's headline stands at full strength;
#   fails if:  MTDSM comes within 500 ms of ours -- then the contribution is the MEASUREMENT, not our rule's shape, and
#              both the paper and T41's sentence are rewritten to say exactly that;
#   between = INCONCLUSIVE.
#   WATCH: if MTDSM defers > 95% of decisions it has collapsed to never-fetch and is a constant, not a rule -- reported
#   whatever its TTFT, because a constant beating us is a different claim from their form beating us.
#   Verify: each arm carries its OWN banner and neither of the others; mtds_decisions > 0 in both MTDS arms (deferrals may
#   be 0 in the nominal arm -- that is T41's finding); the measured arm must print MTDS BANDWIDTH = MEASURED and report a
#   non-zero mtds_bw_mbps, or its B_w never reached the engine and the arm is INVALID.
SUFFIX=${1:-x1}; MODEL=llama
LOCK=logs/.t58_mtds_measured_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t58_mtds_measured_${SUFFIX}, exiting" >> logs/t58_mtds_measured_${SUFFIX}_chain.log; exit 0; }
LOG=logs/t58_mtds_measured_${SUFFIX}_chain.log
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

# T34a's Llama-2 config VERBATIM
PORT=8073; REF_WAIT=12.5; ABS_LIMIT=20
TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
MTDSN=${T58_NOMINAL_ARM:-mtdsn_$SUFFIX}; MTDSM=mtdsm_$SUFFIX; WAIT=wait_$SUFFIX
MTDSN_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_BPS=3500000000"                          # their Eq. 9 at the drive's NOMINAL bandwidth (T41's arm)
MTDSM_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_MODE=measured"                            # their FORM, our measured per-load service rate
WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"                              # ours (T30)
say "T41 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$MTDS/$WAIT port=$PORT abs_limit=$ABS_LIMIT"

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
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=$TP \
    RLKV_MODEL=$RLKV_MODEL_PATH \
    SSD_BYTES=$SSD_B DRAM_BYTES=$DRAM_B KV_CACHE_BYTES=$KV_B \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$WORKLOAD" \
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
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; .venv/bin/python3 tools/arm_verdict.py "$ARM" >> $LOG 2>&1 || say "  ARM VERDICT VOID for $ARM -- the analysis will refuse the set"; return 0; }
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

run_watched() {  # the BYPASS arm (09-04 03:00): a never-fetch arm's per-lookup delay is not comparable to a fetching arm's (its lookups queue behind stores); watch, never abort
  local ARM=$1 ROLE=$2 REFTAG=$3 EXTRA=${4:-} RC
  # RESUME (08-28 14:50): a relaunched runner must not re-run an arm that already banked.
  tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for TRY in 1 2 3; do
    local G=0
    run_arm "$ARM" "$ROLE" "$REFTAG" "$G" "$EXTRA"; RC=$?
    [ -f "logs/.effect_fail_${ARM}" ] && { say "$ARM EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_${ARM}"; return 1; }
    [ "$RC" = 0 ] && return 0
        say "$ARM attempt $TRY failed (rc=$RC); teardown then retry"; sleep 60
  done
  say "$ARM GAVE UP after 3 attempts"; return 1
}


# ---------------------------------------------------------------- teardown (shared)
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
LMB=1   # no LMCache phase in T41

# ------------------------------------------- three arms: their constant, their form with our measurement, then ours
# T58_NOMINAL_ARM (09-09): reuse an already-banked nominal arm and run only the PAIR this session. The nominal arm is
# unaffected by the 09-09 measured-timing fix (it divides by a constant and never consults the measured rate), and
# mtdsn_x2 is banked from this morning, so re-running it costs ~7 TB of a drive already at 37% wear for a number we
# have.
#
# The ORDER changes when we do this, and it has to. ROLE=first takes the ABSOLUTE guard and becomes the reference
# whose milestone lookup-waits every later arm is judged against; ROLE=second is aborted if its wait exceeds
# REL_LIMIT x the reference's. Making MTDSM the reference would be the 09-04 Qwen mistake again: it is predicted to
# defer ~100%, so it barely fetches, its lookup delay is near zero, and OUR arm -- which fetches about half the time
# -- would be aborted for being slower than a bypass arm. So ours goes first under the absolute guard, and MTDSM
# follows as second, where deferring more can only make its delay LOWER, which never trips the relative guard.
if [ -z "${T58_NOMINAL_ARM:-}" ]; then
  run_guarded "$MTDSN" first none "$MTDSN_ENV"        # nominal: behaves as always-fetch, the absolute guard's reference arm
  run_guarded "$MTDSM" second "$MTDSN" "$MTDSM_ENV"   # their form with a real rate: may defer, so its lookup delay is LOWER, never higher
  run_guarded "$WAIT"  second "$MTDSN" "$WAIT_ENV"    # our rule, against the same reference
else
  say "PAIR-ONLY session: reusing banked nominal arm '$MTDSN'; running $WAIT (first, absolute guard) then $MTDSM"
  say "  the MTDSN-vs-WAIT comparison is therefore CROSS-SESSION -- check_pairing judges it and tools/verdict_guard.py"
  say "  withholds any verdict it fails; the registered MTDSM-vs-WAIT comparison is in-session and unaffected"
  run_guarded "$WAIT"  first none "$WAIT_ENV"         # ours is the fetching reference here
  run_guarded "$MTDSM" second "$WAIT" "$MTDSM_ENV"    # defers more => lower delay => cannot trip the relative guard
fi

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$LAST" | tail -1 | cut -d= -f2; }
verify_arms() {
  local NB NM NW MB MM MW WB WM MDN MDM WD PUT SVC BW SHARE
  NB=$(grep -c 'MTDS NOMINAL-BANDWIDTH RULE ACTIVE' "logs/serve_standard_lru_$MTDSN.log" 2>/dev/null)
  NM=$(grep -c 'MTDS BANDWIDTH = MEASURED' "logs/serve_standard_lru_$MTDSN.log" 2>/dev/null)
  NW=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$MTDSN.log" 2>/dev/null)
  MB=$(grep -c 'MTDS NOMINAL-BANDWIDTH RULE ACTIVE' "logs/serve_standard_lru_$MTDSM.log" 2>/dev/null)
  MM=$(grep -c 'MTDS BANDWIDTH = MEASURED' "logs/serve_standard_lru_$MTDSM.log" 2>/dev/null)
  MW=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$MTDSM.log" 2>/dev/null)
  WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null)
  WM=$(grep -c 'MTDS NOMINAL-BANDWIDTH RULE ACTIVE' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$MTDSN.log" 2>/dev/null | tail -1); MDN=$(wstat mtds_decisions)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$MTDSM.log" 2>/dev/null | tail -1); MDM=$(wstat mtds_decisions); BW=$(wstat mtds_bw_mbps)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null | tail -1); WD=$(wstat wait_decisions); PUT=$(wstat wait_prefill_us_per_token); SVC=$(wstat wait_svc_mbps)
  say "  MTDSN (nominal):  mtds banner=${NB:-0} (>0) measured=${NM:-0} (0) wait=${NW:-0} (0); decisions=${MDN:-0} (deferrals may be 0 -- T41's finding)"
  say "  MTDSM (measured): mtds banner=${MB:-0} (>0) measured=${MM:-0} (>0) wait=${MW:-0} (0); decisions=${MDM:-0} B_w=${BW:-MISSING} MB/s (0 or missing = their rate never reached the engine)"
  say "  WAIT  (ours):     wait banner=${WB:-0} (>0) mtds=${WM:-0} (0); decisions=${WD:-0} prefill ${PUT:-MISSING} us/token service ${SVC:-MISSING} MB/s"
  POK=0
  [ "${NB:-0}" -gt 0 ] && [ "${NM:-0}" = 0 ] && [ "${NW:-0}" = 0 ] && [ "${MDN:-0}" -gt 0 ] \
    && [ "${MB:-0}" -gt 0 ] && [ "${MM:-0}" -gt 0 ] && [ "${MW:-0}" = 0 ] && [ "${MDM:-0}" -gt 0 ] && [ -n "$BW" ] && [ "${BW:-0}" -gt 0 ] \
    && [ "${WB:-0}" -gt 0 ] && [ "${WM:-0}" = 0 ] && [ "${WD:-0}" -gt 0 ] && [ -n "$PUT" ] && [ -n "$SVC" ] && POK=1
}
verify_arms
ALL=1; for A in "$MTDSN" "$MTDSM" "$WAIT"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$MTDSN" "$MTDSM" "$WAIT"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$POK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$MTDSN" "$MTDSM" "$WAIT" >> $LOG 2>&1 <<'PY'
import json, math, re, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def share(a, pre):
    """Deferral share, aggregated as a MAX across processes -- a per-process tail line reads zero (09-08)."""
    best = {}
    try:
        for l in open(f"logs/serve_standard_lru_{a}.log", errors="ignore"):
            if "RLKV-SSD tier=" not in l: continue
            for k, v in re.findall(r"(\w+)=(\d+)", l): best[k] = max(best.get(k, 0), int(v))
    except OSError: return None
    d, f = best.get(f"{pre}_defer", 0), best.get(f"{pre}_fetch", 0)
    return d / max(d + f, 1)
N, M, W = sys.argv[1:4]
R = {a: rows(a) for a in (N, M, W)}
c = sorted(set(R[N]) & set(R[M]) & set(R[W]))
mean = {a: st.mean([R[a][i] for i in c]) for a in (N, M, W)}
def V(x, y):
    d = [R[x][i] - R[y][i] for i in c]; m = st.mean(d); se = st.stdev(d) / math.sqrt(len(d)); return m, se, m / se
print("(T58) MTDS AT ITS BEST: their form with our measurement (Llama-2, Crucial, conc 8, same session, same-state guarded)")
print("  Eq. 9's B_w is the PCIe bandwidth and their paper models no SSD at all; applying it to our tier is OUR extension")
print("  (docs/analysis/mtds_eq9_fidelity.md). These three arms separate the constant from the form.")
for a, lab in ((N, "MTDS nominal 3.5 GB/s"), (M, "MTDS measured B_w"), (W, "our wait rule")):
    sh = share(a, "wait" if a == W else "mtds")
    print(f"  {lab:<24}{mean[a]*1000:>7.0f} ms   defer {'n/a' if sh is None else f'{sh:6.1%}'}   {dev(a)}   wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
vc, sec, tc = V(N, M); vf, sef, tf = V(M, W)
print(f"  COST OF THE CONSTANT (nominal minus measured; + = the measured rate helps THEM): {vc*1000:+.0f} +/- {sec*1000:.0f} ms, t={tc:+.1f}")
print(f"  COST OF THE FORM     (measured minus ours;   + = ours faster):                    {vf*1000:+.0f} +/- {sef*1000:.0f} ms, t={tf:+.1f}, n={len(c)}")
print("  pre-registered: passes if ours beats MTDS-measured by > 500 ms at t > 3 (the gap is the FORM); fails if MTDS-measured")
print("  comes within 500 ms of ours (the contribution is the MEASUREMENT, and the paper says so); between = INCONCLUSIVE")
shm = share(M, "mtds")
if shm is not None and shm > 0.95:
    print(f"  WATCH: MTDS-measured deferred {shm:.1%} -- it has collapsed to never-fetch and is a CONSTANT, not their rule;")
    print("  a constant beating us is a different claim from their form beating us, and must be reported as one.")
verdict = "PASS" if (vf > 0.500 and tf > 3) else ("FAIL CONDITION MET -- their form with a real rate matches ours; the contribution is the measurement" if vf < 0.500 else "INCONCLUSIVE")
print(f"  VERDICT: {verdict}")
PY
  for A in "$MTDSM" "$WAIT"; do PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$MTDSN.json" "results/prefetch_ceiling/$A.json" >> $LOG 2>&1; done
  echo "=== T58 COMPLETE (nominal/measured/ours: $MTDSN/$MTDSM/$WAIT) ===" >> $LOG
else
  echo "=== T58 FAILED: an arm did not bank, a rule never decided, the measured B_w never reached the engine, or a verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t58_mtds_measured $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
