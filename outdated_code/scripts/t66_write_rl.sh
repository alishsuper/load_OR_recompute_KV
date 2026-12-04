#!/bin/bash
# T66 STAGE B -- THE WRITE SIDE'S RANDOMISED COUNTERFACTUAL (2026-09-09).
#
# One arm on the Crucial: the shipped store-admission rule (RLKV_STORE_ADMIT_SEEN=2, what T21 and T36 actually ran)
# with RLKV_STORE_ADMIT_FLIP_FRAC=0.20 -- one admission decision in five flipped at random, seeded, AND THE REQUEST
# FOLLOWS THE FLIP. Every decision is logged with touch, reuse gap, tier fullness, the rule's action, the action
# taken and its PROPENSITY. Structure, guards, ENOSPC check, effect gate and arm verdict are T37b's verbatim; only
# the arm, its env, the verify and the analysis differ.
#
# WHY THE WRITE SIDE. The advisor report claims RL for two decisions -- fetch-or-recompute and write-or-don't -- and
# only the first has ever been tested. It is negative twice on Llama (T57 stage 1, T64 with congestion and history
# in the state) for a reason that does not carry over: a read costs 524 us/token against 250 to recompute, so the
# fetch answer collapses to a constant and T37b's oracle defers in all ten buckets. The write side has no degenerate
# answer -- something must be stored -- and stage A (banked 09-08, off-engine) found the context-dependence the
# fetch side lacked: a store-time-feasible policy captured 30.3% of the oracle-minus-rule gap on HELD-OUT data
# against a registered 25% bar, wrote 70.9% fewer blocks, and served MORE loads. There are also ~1.28M store
# decisions in the trace against 2,699 fetch decisions.
#
# WHY IT MUST BE RANDOMISED. Stage C evaluates a learned admitter OFF-POLICY, and an estimator can only price an
# action the logging policy sometimes takes. A deterministic rule replayed against itself leaves every
# counterfactual weight undefined. The flip is what makes the log evaluable; following it is what makes the flip
# real rather than a note in a file.
#
# PRE-REGISTERED 2026-09-09 21:15, before the arm ran. Stage B is a DATA-COLLECTION arm: it does not test a
# hypothesis, it produces the log stage C needs, so its bar is usability rather than an effect.
#   PASSES if the log is usable: >= 1,000 decisions, >= 200 flipped, BOTH propensities present, and the reuse gap
#          populated -- stage A's policy needs touch, gap and fullness together, and a log missing one cannot
#          evaluate it.
#   FAILS  if admission never engaged, the switch never flipped, or the log is too thin. Any of those leaves stage C
#          nothing to run on, and the arm is re-run with FLIP_FRAC=0.30 rather than reinterpreted.
#   It CANNOT pass or fail the RL question -- that is stage C off-engine, and then T65 live.
#
# REQUIRES branch t66 merged: RLKV_STORE_ADMIT_FLIP_FRAC and RLKV_STORE_ADMIT_LOG are read by bounded_fs_tier.py
# only there. Launch through scripts/t66_launch.sh, which merges first and refuses to start an engine if the merged
# tree is red -- an arm running main's code would produce a deterministic log and look entirely healthy.
MODEL=${1:?usage: t66_write_rl.sh llama [SUFFIX]}; SUFFIX=${2:-w7}
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_$MODEL"; [ "$SUFFIX" = w7 ] || SFX="_${MODEL}_$SUFFIX"
[ "$MODEL" = llama ] || { echo "T66 stage B is registered for llama only (it must match the trace stage A priced)" >&2; exit 2; }
LOCK=logs/.t66_write_rl${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t66_write_rl${SFX}, exiting" >> logs/t66_write_rl_${MODEL}_chain.log; exit 0; }
# PER-SUFFIX, unlike T37b which this is derived from: that runner logs to _${MODEL}_chain.log for every suffix, so
# a re-run overwrites the banked run's log. This registration explicitly contemplates a re-run at FLIP_FRAC=0.30
# when the log is thin, and losing the thin log would destroy the evidence for WHY it was re-run. T54 learned the
# same thing ("per-suffix log: a re-run never overwrites a banked run's log"); the LOCK here already used SFX.
LOG=logs/t66_write_rl${SFX}_chain.log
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
FLIP=wadmit_${SUFFIX}${M}; DECLOG=$PWD/logs/admit_decisions_${FLIP}.jsonl
FIXED_ENV=""                                                               # always fetch: no gate variable at all (T31's keep arm)
FLIP_ENV="RLKV_STORE_ADMIT_SEEN=2 RLKV_STORE_ADMIT_FLIP_FRAC=${FLIP_FRAC:-0.20} RLKV_STORE_ADMIT_FLIP_SEED=66 RLKV_STORE_ADMIT_LOG=$DECLOG"   # T66 stage B: the shipped touch>=2 rule, with one admission decision in five flipped and every decision logged with its propensity
# T37C_ALPHA_ENV (09-08): empty by default, so T37b runs exactly as it was banked. T37c re-prices lane 4 on the
# RECALIBRATED rule, and the only difference is the coefficient T56 chose, injected here rather than by a fork of
# this runner -- one instrument, two calibrations, so the two bounds are comparable by construction.
say "T66 stage B model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arm=$FLIP flip_frac=${FLIP_FRAC:-0.20} port=$PORT abs_limit=$ABS_LIMIT"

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
LMB=1   # no LMCache phase in T66 stage B

# ---------------------------------------------------------------- the pair: fresh always-fetch control, then the wait rule
rm -f "$DECLOG"; run_guarded "$FLIP" first none "$FLIP_ENV"     # one arm; "first" = absolute guard only (no reference arm)

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$LAST" | tail -1 | cut -d= -f2; }
# 09-07 17:13: the re-run was launched with the SAME suffix, so the resume skipped the already-banked arm and the
# analysis had no decision log (the runner clears it before the arm). One arm means a skip is never a resume -- say what
# to do instead of reporting a generic FAILED.
resume_skipped_note() {
  [ -s "results/prefetch_ceiling/$FLIP.json" ] && [ ! -s "$DECLOG" ] && \
    say "  RESUME SKIPPED the only arm ($FLIP is already banked) and its decision log is gone -- a re-run needs a NEW SUFFIX: scripts/t66_write_rl.sh $MODEL <suffix>"
}
resume_skipped_note

verify_flip() {
  # The write side's equivalents. A missing flip banner is the failure that matters: the arm would run the shipped
  # rule deterministically, the log would hold no counterfactual, and stage C would have nothing to weight.
  local AB FB; AB=$(grep -c 'STORE ADMISSION ACTIVE' "logs/serve_standard_lru_$FLIP.log" 2>/dev/null)
  FB=$(grep -c 'STORE ADMISSION RANDOMISED COUNTERFACTUAL ACTIVE' "logs/serve_standard_lru_$FLIP.log" 2>/dev/null)
  LB=$(grep -c 'STORE ADMISSION DECISION LOG' "logs/serve_standard_lru_$FLIP.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$FLIP.log" 2>/dev/null | tail -1)
  local OFF STO DEC FLP NROWS NFLIP NGAP
  OFF=$(wstat admit_offers); STO=$(wstat admit_stored); DEC=$(wstat admit_declined); FLP=$(wstat admit_flipped)
  NROWS=$(wc -l < "$DECLOG" 2>/dev/null | tr -dc 0-9); NFLIP=$(grep -c '"flipped":true' "$DECLOG" 2>/dev/null)
  NGAP=$(grep -c '"gap":-1' "$DECLOG" 2>/dev/null)
  say "  admit verify: admission banner=${AB:-0} (>0) counterfactual banner=${FB:-0} (>0) log banner=${LB:-0} (>0)"
  say "  admit counters: offers=${OFF:-0} stored=${STO:-0} declined=${DEC:-0} flipped=${FLP:-0} (all > 0: an all-store or all-decline arm is a constant, not a policy)"
  say "  decision log: rows=${NROWS:-0} flipped=${NFLIP:-0} first-store rows (gap=-1)=${NGAP:-0} ($DECLOG)"
  WOK=0
  [ "${AB:-0}" -gt 0 ] && [ "${FB:-0}" -gt 0 ] && [ "${LB:-0}" -gt 0 ] \
    && [ "${STO:-0}" -gt 0 ] && [ "${DEC:-0}" -gt 0 ] && [ "${FLP:-0}" -gt 0 ] \
    && [ "${NROWS:-0}" -ge 1000 ] && [ "${NFLIP:-0}" -ge 200 ] && WOK=1
}
verify_flip
ALL=1; [ -s "results/prefetch_ceiling/$FLIP.json" ] || ALL=0
VERD=1; .venv/bin/python3 tools/arm_verdict.py "$FLIP" > /dev/null 2>&1 || VERD=0
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis: stage B's product is the LOG. Stage C (off-engine) fits the admitter and evaluates it off-policy."
  .venv/bin/python3 - "$DECLOG" >> $LOG 2>&1 <<'PY'
import json, sys, statistics as st
# 09-10: this read EVERY row and died with KeyError: 'flipped' on the first LOAD row, which carries only
# t/key/refs. The log is store rows AND load rows -- that is the whole point of the key, since the load rows
# are the OUTCOME stage C joins to. 691,200 rows in, 11,609 of them stores. The arm was fine and its log was
# fine; the summary of it crashed and the runner printed COMPLETE anyway, because the marker does not depend
# on this block. Split the two kinds before touching a store-only field.
allrows=[json.loads(l) for l in open(sys.argv[1]) if l.strip()]
rows=[r for r in allrows if r.get("t") == "store"]
loads=[r for r in allrows if r.get("t") == "load"]
n=len(rows); fl=[r for r in rows if r["flipped"]]
print(f"  rows logged: {len(allrows):,} = {n:,} store decisions + {len(loads):,} loads (the loads are the outcome)")
print(f"  decisions logged: {n:,}   flipped: {len(fl):,} ({100*len(fl)/n:.1f}%, requested 20%)")
sk={r["key"] for r in rows if r.get("key")}; lk={r["key"] for r in loads if r.get("key")}
adm={r["key"] for r in rows if r.get("admit") and r.get("key")}
print(f"  JOIN: {len(sk & lk):,} of {len(sk):,} stored keys were later loaded; "
      f"of {len(adm):,} ADMITTED keys, {len(adm & lk):,} were ({100*len(adm & lk)/max(len(adm),1):.1f}%). "
      f"An empty join here means stage C has no reward and must not be run.")
seen=[r for r in rows if r["gap"] >= 0]
print(f"  reuse gap available on {len(seen):,} of {n:,} decisions ({100*len(seen)/n:.1f}%); the rest are first stores")
if seen:
    g=sorted(r["gap"] for r in seen)
    print(f"  gap quartiles: {g[len(g)//4]:,} / {g[len(g)//2]:,} / {g[3*len(g)//4]:,} references")
print(f"  touch distribution: " + ", ".join(f"{k}:{sum(1 for r in rows if r['touch']==k):,}" for k in sorted({r['touch'] for r in rows})[:6]))
print(f"  tier fullness at decision: min {min(r['full'] for r in rows):.2f} max {max(r['full'] for r in rows):.2f}")
adm=sum(1 for r in rows if r["admit"]); print(f"  actions: admit {adm:,} ({100*adm/n:.1f}%)  decline {n-adm:,}")
ps={round(r["p"],3) for r in rows}
print(f"  propensities present: {sorted(ps)}  (both arms of the flip must appear, or stage C cannot weight)")
print("  STAGE B PASSES if the log is usable: >= 1,000 decisions, >= 200 flipped, both propensities present,")
print("  and the reuse gap populated -- stage A's feasible policy needs touch, gap and fullness together.")
PY
  echo "=== T66 stage B COMPLETE (write-side counterfactual $MODEL: $FLIP; log $DECLOG) ===" >> $LOG
else
  echo "=== T66 stage B FAILED ($MODEL): the arm did not bank, admission never engaged, the switch never flipped, or the log is too thin for stage C ===" >> $LOG
  echo "ARM_FAILED t66_write_rl_$MODEL $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
