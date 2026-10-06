#!/bin/bash
# T56 — THE BACKLOG COEFFICIENT (09-07 21:30; the user: "go, start with the coefficient switch tonight"). One session,
# four arms, Llama-2 on the Crucial. Machinery is t30_wait_rule.sh's VERBATIM (run_arm / run_guarded / guards / ENOSPC /
# repeating effect gate / arm verdict); only the arms, the verify and the registration differ.
#
# WHY. T37b (09-07 19:47) priced lane 4 with a randomised counterfactual: a context policy has 2,548 ms of headroom over
# the wait rule on this tier, and the gain is MONOTONE in the rule's own margin, changing sign in the middle --
#   q0 +5,955  q1 +6,736  q2 +1,441 | q3 -3,766  q4 -8,998 ms   (+ = flipping the rule was faster)
# Where the rule DEFERS it is right; where it FETCHES (the three lowest quintiles) recomputing would have been 1.4-6.7 s
# faster. That is a misplaced threshold, not a missing signal, and the suspect is the GPU-queue term added 09-04 23:10:
#     defer iff  max(wait_tier - ALPHA x backlog_GPU, 0) > tokens x c
# with ALPHA implicitly 1.0, i.e. a fetch is credited with fully overlapping the GPU queue. On a saturated consumer SSD
# it does not. This task sweeps ALPHA and asks whether one constant recovers the headroom the bound found.
#
#   belady_rec_<sfx>l   always fetch (no gate env)                  -- the control, fresh in this session
#   wait_a10_<sfx>l     the rule as shipped, RLKV_WAIT_BACKLOG_ALPHA=1.0   -- the reference
#   wait_a05_<sfx>l     RLKV_WAIT_BACKLOG_ALPHA=0.5
#   wait_a00_<sfx>l     RLKV_WAIT_BACKLOG_ALPHA=0.0 (the pre-09-04 rule, which collapsed to never-fetch on w5)
#
# PRE-REGISTERED 2026-09-07 21:30, before any arm ran (V = TTFT(alpha 1.0) minus TTFT(alpha), + = the swept alpha is faster):
#   PASSES if some alpha gives V > +500 ms at t > 3 -- one coefficient recovers a fifth or more of T37b's 2,548 ms, and
#          the rule's calibration, not its form, was the gap.
#   FAILS  if no alpha beats 1.0 by more than 100 ms: the headroom is not in this coefficient and only a learned policy
#          (T57) can reach it. Reported as such, not as a defeat.
#   WATCH  alpha = 0.0 must not collapse to never-fetch: its deferral share is reported beside the others, and a share
#          above 95% means the term IS load-bearing and 0.0 is not a candidate however its TTFT reads.
#   Every arm also reports its deferral share and device reads, so the mechanism is visible, not inferred.
#   Verify-by-effect: the wait banner in all three rule arms, none in the control; the alpha banner in the two swept
#   arms with the value it was given; decisions > 0 with a measured prefill and service rate in every rule arm.
MODEL=${1:?usage: t56_backlog_alpha.sh llama [SUFFIX]}; SUFFIX=${2:-b1}
# 09-10: the Qwen configuration below is complete and everything after it is parameterised by $MODEL, so this
# is a REGISTRATION gate, not a capability one -- and its stated reason is exactly right: T56 asked whether a
# constant recovers the headroom on a SATURATED tier, and Qwen is the light load, a different question.
# T72 is that question, registered separately: stage 1 (tools/t68_stage1.py) found Qwen's headroom is
# UNIFORMLY signed across all ten buckets while Llama's splits 6/4, so the sweep that FAILED on Llama should
# SUCCEED here -- and if it does not, our own shape diagnostic is impeached. scripts/t72_launch.sh is the
# only thing that sets this, and a bare "t56_backlog_alpha.sh qwen" still exits 2.
[ "$MODEL" = llama ] || [ "${RLKV_T72:-0}" = 1 ] || { echo "T56 is registered for llama only (the saturated tier is where the term binds); the Qwen sweep is T72 -- run scripts/t72_launch.sh" >&2; exit 2; }
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_$MODEL"; [ "$SUFFIX" = b1 ] || SFX="_${MODEL}_$SUFFIX"
LOCK=logs/.t56_backlog_alpha${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t56_backlog_alpha${SFX}, exiting" >> logs/t56_backlog_alpha_${SUFFIX}_chain.log; exit 0; }
LOG=logs/t56_backlog_alpha_${SUFFIX}_chain.log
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

if [ "$MODEL" = qwen ]; then
  # T34b's Qwen config VERBATIM (the banked Kingston Qwen arms' provenance)
  PORT=8070; REF_WAIT=4.0; ABS_LIMIT=10
  TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
  WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
else
  # T34a's Llama-2 config VERBATIM (belady_rec_v4's, the Crucial's guard)
  PORT=8071; REF_WAIT=12.5; ABS_LIMIT=20
  TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
  WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
fi
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=belady_rec_${SUFFIX}${M}; A10=wait_a10_${SUFFIX}${M}; A05=wait_a05_${SUFFIX}${M}; A00=wait_a00_${SUFFIX}${M}
FIXED_ENV=""                                                               # always fetch: no gate variable at all (T31's keep arm)
RULE="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"           # the bytes value only switches the gate path on; the wait mode uses no cap
A10_ENV="$RULE RLKV_WAIT_BACKLOG_ALPHA=1.0"
A05_ENV="$RULE RLKV_WAIT_BACKLOG_ALPHA=0.5"
A00_ENV="$RULE RLKV_WAIT_BACKLOG_ALPHA=0.0"
say "T56 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$KEEP/$A10/$A05/$A00 port=$PORT abs_limit=$ABS_LIMIT"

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
LMB=1   # no LMCache phase in T56

# ---------------------------------------------------------------- the pair: fresh always-fetch control, then the wait rule
# INTERIM VALIDATION (09-07 23:15): four arms is ~10 hours, and the effect gate at request 300 of each arm can only see
# MECHANISM -- the coefficient reached the engine, the rule is deciding, the tier is not full. The NUMBER needs a pair,
# so it is priced at every arm boundary instead of at the end, and appended to logs/T56_INTERIM.md for the hourly report.
# The first call is also the SESSION CHECK: alpha 1.0 IS the shipped wait rule, which T30 banked at +2,818 ms against
# always-fetch. If this session cannot reproduce that sign, its two swept arms would be measured against a broken
# reference, so it stops after five hours rather than spending ten. The +500 floor separates "the rule works" (+1,500 and
# up) from "the rule is inert" (0 +/- 60) with room to spare; it is not a hypothesis test.
interim() {
  local A="$1" REF="$2" LAB="$3" FLOOR="${4:-}" RC=0
  local ARGS=(tools/interim_verdict.py "$A" "$REF" --label "$LAB" --out logs/T56_INTERIM.md)
  [ -n "$FLOOR" ] && ARGS+=(--expect-min "$FLOOR")
  .venv/bin/python3 "${ARGS[@]}" >> $LOG 2>&1 || RC=$?
  if [ "$RC" = 3 ]; then
    say "INTERIM SESSION CHECK FAILED ($LAB): the reference arm is not behaving as the shipped rule; stopping before the swept arms"
    echo "=== T56 FAILED: the interim session check failed ($LAB) ===" >> $LOG
    echo "ARM_FAILED t56_backlog_alpha $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
    exit 1
  fi
  [ "$RC" = 4 ] && say "  interim ($LAB): not computable yet -- an arm banked no comparable rows"
  return 0
}

run_guarded "$KEEP" first none "$FIXED_ENV"
run_guarded "$A10" second "$KEEP" "$A10_ENV"       # the rule as shipped: the reference every V is measured against
interim "$A10" "$KEEP" "the shipped rule vs always-fetch" 500
run_guarded "$A05" second "$KEEP" "$A05_ENV"
interim "$A05" "$A10" "V(alpha 0.5) vs the shipped rule"
run_guarded "$A00" second "$KEEP" "$A00_ENV"
interim "$A00" "$A10" "V(alpha 0.0) vs the shipped rule"

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$2" | tail -1 | cut -d= -f2; }
verify_alpha() {
  local KB; KB=$(grep -cE 'FETCH ACTIVE|GATE ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
  say "  alpha verify: control gate banners=${KB:-0} (must be 0)"
  WOK=1; [ "${KB:-0}" = 0 ] || WOK=0
  local A NAME WANT LAST WB AB DEC DEF FET PUT SVC
  for A in "$A10:1.00" "$A05:0.50" "$A00:0.00"; do
    NAME="${A%%:*}"; WANT="${A##*:}"
    LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$NAME.log" 2>/dev/null | tail -1)
    WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$NAME.log" 2>/dev/null)
    AB=$(grep -c "BACKLOG ALPHA = $WANT" "logs/serve_standard_lru_$NAME.log" 2>/dev/null)
    DEC=$(wstat wait_decisions "$LAST"); DEF=$(wstat wait_defer "$LAST"); FET=$(wstat wait_fetch "$LAST")
    PUT=$(wstat wait_prefill_us_per_token "$LAST"); SVC=$(wstat wait_svc_mbps "$LAST")
    say "  $NAME (alpha $WANT): wait banner=${WB:-0} (>0) alpha banner=${AB:-0} decisions=${DEC:-0} defer=${DEF:-0} fetch=${FET:-0} prefill ${PUT:-MISSING} us/token service ${SVC:-MISSING} MB/s"
    [ "${WB:-0}" -gt 0 ] && [ "${DEC:-0}" -gt 0 ] && [ -n "$PUT" ] && [ -n "$SVC" ] || WOK=0
    # alpha 1.00 prints no banner by design (it is the shipped default); the swept arms must print theirs
    case "$WANT" in 0.50|0.00) [ "${AB:-0}" -gt 0 ] || { say "  $NAME did NOT report alpha $WANT -- the switch did not reach the engine"; WOK=0; };; esac
  done
}
verify_alpha
ALL=1; for A in "$KEEP" "$A10" "$A05" "$A00"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$KEEP" "$A10" "$A05" "$A00"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$KEEP" "$A10" "$A05" "$A00" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
K, A10, A05, A00 = sys.argv[1:5]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try:
        d = json.load(open(f"logs/device_reads_{a}.json")); return d["bytes_read"] / 1e9
    except Exception: return None
def share(a):
    try:
        line = [l for l in open(f"logs/serve_standard_lru_{a}.log") if "RLKV-SSD tier=" in l][-1]
        import re
        d = int(re.search(r"wait_defer=(\d+)", line).group(1)); f = int(re.search(r"wait_fetch=(\d+)", line).group(1))
        return d / max(d + f, 1)
    except Exception: return None
print("(T56) THE BACKLOG COEFFICIENT (Llama-2, Crucial, conc 8, same session, same-state guarded). V = TTFT(alpha 1.0) minus TTFT(alpha); + = the swept alpha is faster")
for a in (K, A10, A05, A00):
    s = share(a); r = dev(a)
    print(f"  {a:<22}mean ttft {st.mean(rows(a).values())*1000:>7.0f} ms   deferral share {'n/a' if s is None else f'{s:6.1%}'}   device read {'n/a' if r is None else f'{r:,.0f} GB'}")
ref = rows(A10)
def V(a, lab):
    B = rows(a); c = sorted(set(ref) & set(B)); d = [ref[i] - B[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c))
    print(f"  {lab:<34}{m*1000:>+7.0f} +/- {se*1000:<4.0f} ms  t={m/se:>+5.1f}  n={len(c)}")
    return m * 1000, m / se
v05, t05 = V(A05, "V(alpha 0.5) vs the shipped rule")
v00, t00 = V(A00, "V(alpha 0.0) vs the shipped rule")
B = rows(K); c = sorted(set(ref) & set(B)); d = [B[i] - ref[i] for i in c]
print(f"  {'the shipped rule vs always-fetch':<34}{st.mean(d)*1000:>+7.0f} ms (T30 banked +2,818: the session's own check)")
s00 = share(A00)
print("  pre-registered: PASS if some alpha gives V > +500 ms at t > 3; FAIL if none beats 1.0 by > 100 ms; WATCH alpha 0.0 collapsing to never-fetch (share > 95%)")
best = max((v05, t05, "0.5"), (v00, t00, "0.0"), key=lambda x: x[0])
if s00 is not None and s00 > 0.95:
    print(f"  NOTE: alpha 0.0 deferred {s00:.1%} of decisions -- the term IS load-bearing; 0.0 is not a candidate whatever its TTFT")
if best[0] > 500 and best[1] > 3:
    verdict = f"PASS -- alpha {best[2]} recovers {best[0]:.0f} ms of T37b's 2,548 ms headroom: the rule's calibration was the gap"
elif max(v05, v00) <= 100:
    verdict = "FAIL CONDITION MET -- no alpha beats the shipped rule by > 100 ms: the headroom is not in this coefficient (T57 is the route)"
else:
    verdict = f"INCONCLUSIVE -- best alpha {best[2]} gains {best[0]:.0f} ms (100..500 band or t <= 3)"
print(f"  VERDICT: {verdict}")
PY
  for A in "$A05" "$A00"; do PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$A10.json" "results/prefetch_ceiling/$A.json" >> $LOG 2>&1; done
  echo "=== T56 COMPLETE (backlog alpha: $KEEP/$A10/$A05/$A00) ===" >> $LOG
else
  echo "=== T56 FAILED: an arm did not bank, an alpha never reached the engine, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t56_backlog_alpha $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
