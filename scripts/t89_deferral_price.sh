#!/bin/bash
# T89 — THE PRICE OF A DEFERRAL: a dose-response curve for the externality a policy imposes (2026-09-11).
#
# WHY. Both live learners lost on requests they never decided. T68 (deferral 51% -> 97%) paid -2,322 ms on each of
# 2,221 undecided requests; T80 (53% -> 73%) paid -1,063 ms on each of 2,181. Per EXCESS deferral those are -4.35 s
# and -4.48 s -- two policies built on opposite principles, the same price. An extra deferral is an extra prefill in
# the GPU queue that every later request waits behind, and no per-request reward can see it.
#
# The two points that price it both sit at LARGE excess (44 and 20 points of deferral share). A learner that is
# worth building operates a few points above the rule, and NOTHING is known there: if the curve is linear the price
# stays -4.4 s and only the very best inversions can pay for themselves; if it is convex (queueing usually is) the
# price near the rule's own operating point is far lower and a priced learner has room. One session decides it.
#
# HOW. RLKV_WAIT_FORCE_DEFER_FRAC defers a seeded share of the decisions the rule wanted to FETCH. It only ever ADDS
# deferrals, never removes one, and rule_defer keeps the rule's own answer, so the excess is exactly the dose and
# every arm is the SAME rule with a known extra load. Four arms, one session:
#
#   t89_x00_<sfx>   the wait rule as shipped (dose 0)          -- control, first
#   t89_x05_<sfx>   + 11% of its fetches deferred              -> about +5 points of deferral share
#   t89_x10_<sfx>   + 21%                                      -> about +10 points
#   t89_x20_<sfx>   + 43%                                      -> about +20 points, where T80 sat
#
# PRE-REGISTERED (data/task_queue.json T89). This is a MEASUREMENT, not a contest:
#   VALID iff all four arms bank with verdict PASS, every effect gate passes, and the realised deferral shares are
#         monotone and at least 2 points apart -- otherwise the doses did not separate and nothing is measurable.
#   The estimand per arm: DELTA_all = mean TTFT(arm) - mean TTFT(control), paired on common indices, and
#         DELTA_und over the requests with NO priced decision -- the ones that only ever pay the externality.
#   PRICE(arm) = DELTA_und x n_und / (extra deferrals), in seconds per excess deferral.
#   REGISTERED READING, decided before the run:
#     LINEAR if PRICE(+5) is within +/- 40% of PRICE(+20) -- the externality is a constant per deferral, T68 and
#            T80's -4.4 s is the marginal price too, and a learner must clear it on every inversion.
#     CONVEX if PRICE(+5) < 60% of PRICE(+20) -- the price near the rule's operating point is cheaper than the
#            average measured at large excess, and a learner that stays close to the rule has room.
#   T90 GATE: OPEN iff PRICE(+5) < 3.0 s per excess deferral (T80's best stratum estimate is 5.08 s, so a price
#            under 3 s leaves a real margin on more than one quintile). Written to results/sim/t89_price.json.
#   The prediction, written before the run: I expect LINEAR and the gate CLOSED -- the two banked points already
#   agree to 3% across a 2.2x range of excess, which is what a straight line through the origin looks like.
#
#   VERIFY-BY-EFFECT: the dose banner in the three dosed arms and NOT in the control; wait_forced_defer > 0 in each
#   dosed arm and 0 in the control; the realised shares monotone. THE PREFLIGHT proves the dose is reachable under
#   each dosed env and unreachable under the control's.
#
#   Machinery is scripts/t89_deferral_price.sh's VERBATIM (itself T79's, itself T37b's); what differs is the arm
#   list, the envs, the verify and the analysis.
MODEL=${1:-llama}; SUFFIX=${2:-d1}
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_${MODEL}_${SUFFIX}"
LOCK=logs/.t89_deferral_price${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t89_deferral_price${SFX}, exiting" >> logs/t89_deferral_price${SFX}_chain.log; exit 0; }
LOG=logs/t89_deferral_price${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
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
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
A0=t89_x00_${SUFFIX}${M}; A5=t89_x05_${SUFFIX}${M}; A10=t89_x10_${SUFFIX}${M}; A20=t89_x20_${SUFFIX}${M}
L0=$PWD/logs/wait_decisions_${A0}.jsonl; L5=$PWD/logs/wait_decisions_${A5}.jsonl
L10=$PWD/logs/wait_decisions_${A10}.jsonl; L20=$PWD/logs/wait_decisions_${A20}.jsonl
# Every arm is the SAME rule; the only variable is the dose. The doses are fractions of the rule's FETCH decisions,
# chosen so the excess lands near +5, +10 and +20 points given the ~47% fetch share T80 measured on this workload.
BASE="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"
# RLKV_TTFT_FEED on EVERY arm (09-12 21:20, found the hard way): the client sends the X-Request-Id header (rlkvNNNNNN)
# ONLY when the feed is on, and vLLM otherwise names the request cmpl-<random hex>. Without the id the decision log
# cannot be joined to the request index, the priced/undecided split -- THE ESTIMAND -- is not computable, and the
# analysis would silently price every request as undecided. The first d1 session ran the control without the feed
# (its TTFTs are valid and kept; the feed is never read by the wait rule -- only _ttft_defers/_cost_defers use it)
# and lost an hour of the +5 arm to this. The feed is inert for the rule; it is here for the request ids.
E0="$BASE RLKV_WAIT_DECISION_LOG=$L0 RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$A0.jsonl"
E5="$BASE RLKV_WAIT_DECISION_LOG=$L5 RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$A5.jsonl RLKV_WAIT_FORCE_DEFER_FRAC=0.11 RLKV_WAIT_FORCE_DEFER_SEED=89"
E10="$BASE RLKV_WAIT_DECISION_LOG=$L10 RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$A10.jsonl RLKV_WAIT_FORCE_DEFER_FRAC=0.21 RLKV_WAIT_FORCE_DEFER_SEED=89"
E20="$BASE RLKV_WAIT_DECISION_LOG=$L20 RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$A20.jsonl RLKV_WAIT_FORCE_DEFER_FRAC=0.43 RLKV_WAIT_FORCE_DEFER_SEED=89"
# TREATMENT PREFLIGHT: the dose must be reachable in each dosed arm and unreachable in the control. A dose that
# cannot fire makes that arm a second control wearing a dose's name, which is the whole failure this checks for.
PRE_OK=1
# Unrolled rather than looped: tests/test_preflight_after_env.py reads each env variable the preflight is handed and
# checks it is assigned above that line, which a loop variable is not.
.venv/bin/python3 tools/treatment_preflight.py --env "$E5" \
  --expect wait_forced_defer --expect wait_defer --expect wait_fetch --name "t89 dose +5" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --env "$E10" \
  --expect wait_forced_defer --expect wait_defer --expect wait_fetch --name "t89 dose +10" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --env "$E20" \
  --expect wait_forced_defer --expect wait_defer --expect wait_fetch --name "t89 dose +20" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --env "$E0" \
  --expect wait_forced_defer --name "t89 control (must NOT dose)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- a dose is unreachable in an arm that needs it, or the control doses too."
  echo "=== T89 NOT RUN: the doses are not distinct ===" >> $LOG
  exit 1
fi
say "treatment preflight: each dose fires and decides both ways; the control does not dose"
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

if [ "$MODEL" = qwen ]; then
  PORT=8070; REF_WAIT=4.0; ABS_LIMIT=10
  TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
  WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
else
  # T34a's Llama-2 config VERBATIM (belady_rec_v4's, the Crucial's guard)
  PORT=8071; REF_WAIT=12.5; ABS_LIMIT=20
  TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
  WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
fi
REL_LIMIT=1.4
MILESTONES="600 1200 1800 2400 3000 3600 4200"
say "T89 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$A0,$A5,$A10,$A20 port=$PORT abs_limit=$ABS_LIMIT"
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
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
}
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}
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
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
LMB=1   # no LMCache phase in T89

# ---------------------------------------------------------------- the four arms: the rule, then three doses
rm -f "$L0" "$L5" "$L10" "$L20"
run_guarded "$A0"  first  none  "$E0"
run_guarded "$A5"  second "$A0" "$E5"
run_guarded "$A10" second "$A0" "$E10"
run_guarded "$A20" second "$A0" "$E20"

# ---------------------------------------------------------------- verify-by-effect
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_doses() {
  local WOK_L=1 A B F D FE D0 F0
  B=$(grep -c 'FORCED DEFERRAL DOSE ACTIVE' "logs/serve_standard_lru_${A0}.log" 2>/dev/null)
  [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: the dose banner appears in the control $A0"; WOK_L=0; }
  for A in "$A5" "$A10" "$A20"; do
    B=$(grep -c 'FORCED DEFERRAL DOSE ACTIVE' "logs/serve_standard_lru_${A}.log" 2>/dev/null)
    [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: $A has no dose banner"; WOK_L=0; }
    F=$(wstat wait_forced_defer "logs/serve_standard_lru_${A}.log")
    D=$(wstat wait_defer "logs/serve_standard_lru_${A}.log"); FE=$(wstat wait_fetch "logs/serve_standard_lru_${A}.log")
    [ "${F:-0}" -gt 0 ] || { say "  VERIFY FAIL: $A never forced a deferral"; WOK_L=0; }
    say "  $A: forced ${F:-0}; deferral share $(awk -v d="${D:-0}" -v f="${FE:-0}" 'BEGIN{printf "%.1f%%", (d+f>0 ? 100*d/(d+f) : 0)}')"
  done
  D0=$(wstat wait_defer "logs/serve_standard_lru_${A0}.log"); F0=$(wstat wait_fetch "logs/serve_standard_lru_${A0}.log")
  say "  $A0 (control): deferral share $(awk -v d="${D0:-0}" -v f="${F0:-0}" 'BEGIN{printf "%.1f%%", (d+f>0 ? 100*d/(d+f) : 0)}')"
  WOK=$WOK_L
}
verify_doses
ARMS="$A0 $A5 $A10 $A20"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python3 tools/t89_price.py "$A0" "$A5" "$A10" "$A20" >> $LOG 2>&1
  for P in "$A0 $A5" "$A0 $A10" "$A0 $A20"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python3 tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T89 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T89 FAILED: an arm did not bank, a dose never fired, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t89_deferral_price $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
