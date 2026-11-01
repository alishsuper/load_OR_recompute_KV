#!/bin/bash
# T82 — MTDS's Eq. 9 INSIDE LMCACHE: their decline rule beside plain disk and our wait rule, one session (2026-09-11).
#
# WHY. T41/T58 beat MTDS's rule on our tier (+2,233 with their nominal bandwidth, +925 with a measured one -- 'MTDS at
# its best'). C10's related-work sentence should hold on the system people run. The hook now carries MODE=mtds: Eq. 9
# per lookup, decline a disk hit iff own bytes / B_w >= hit tokens x c -- the wait rule with its queue term and its
# backlog term REMOVED, which is the whole comparison. Two variants, as on our tier: B_w nominal (3.5 GB/s, T41's
# default) and B_w measured (the same per-read service rate the wait rule uses).
#
#   lm_<sfx>_cpuonly      LMCache 0.5.4, CPU backend only                            -- the reference
#   lm_<sfx>_disk         + disk, 2 x 200 GB, as shipped                              -- the tier's cost
#   lm_<sfx>_disk_mtdsn   + MTDS Eq. 9, nominal bandwidth
#   lm_<sfx>_disk_mtdsm   + MTDS Eq. 9, measured bandwidth ('at its best')
#   lm_<sfx>_disk_wait    + our wait rule                                             -- T76's third rung, replicated
#
# PRE-REGISTERED (data/task_queue.json T82):
#   t_reg = mean TTFT(disk + MTDS measured) - mean TTFT(disk + wait rule), paired on common request indices.
#   PASSES if t_reg > +500 ms at t > 3 AND each MTDS variant is a CONSTANT live (decline share <= 5% or >= 95%):
#          the gap is the rule's FORM, on the production system.
#   FAILS  if MTDS measured comes within 500 ms of ours (then on their stack the contribution is the measured rate,
#          not the form), or an MTDS variant is NOT a constant live (5-95%: contradicts tools/mtds_eq9_binding.py's
#          analysis and is reported as such).
#   PREDICTION, written before the run: BOTH variants fetch every hit. Because tokens cancels, Eq. 9 is a per-token
#   constant; a 64 MB chunk of 256 tokens costs 19 ms at 3.5 GB/s and ~13 ms at T76's measured ~5 GB/s against 77 ms
#   of prefill, so neither variant ever declines -- both should land on the plain-disk rung (+3,373 in T76), while
#   the wait rule, which prices the QUEUE, recovered -2,859 of it.
#
#   VERIFY-BY-EFFECT: the MTDS banner (naming its variant) in the two mtds rungs and nowhere else; the wait rule
#   banner in disk_wait and nowhere else; no admission banner anywhere; the mtds rule DECIDED (the effect gate and the
#   verdict accept a constant as its expected outcome); the LMCache-hook preflight proves each rule decides both ways
#   in its own env and that no env reaches another rung's rule.
#
#   Machinery is scripts/t82_lmcache_mtds.sh's VERBATIM; what differs is the rung list, the envs, the verify and
#   the analysis.
SUFFIX=${1:-m1}; SFX=""; [ "$SUFFIX" = m1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t82_lmcache_mtds${SFX}_chain.log; LOCK=logs/.t82_lmcache_mtds${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t82 chain holds $LOCK"; exit 1; }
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
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' LM_DISK_DIR='$LM_DISK_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
LMV=$(.venv_lmcache/bin/pip show lmcache 2>/dev/null | awk '/^Version:/{print $2}')
[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is '$LMV', the registration says 0.5.4"; exit 1; }
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); page cache NOT dropped between arms -- device_reads records block-layer bytes per arm"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
PORT=8071
MODEL=$PWD/models/llama-2-7b-hf
TP=2                       # Llama-2 is TP=2, and the per-rank disk arithmetic below depends on it
KV_BYTES=17179869184       # T34a's Llama-2 KV budget verbatim
PREFILL_US=300             # T46/T49c11/T54's Llama-2 constant, kept so this REPLICATES them rather than varying two things
LM_CPU_GB=16; LM_DISK_GB=200; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve
WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
say "T82 model=$(basename $MODEL) tp=$TP kv=$KV_BYTES prefill=${PREFILL_US}us/token disk=${LM_DISK_GB}G x ${TP} rank(s) = $((TP*LM_DISK_GB))G total, capacity-matched to our own tier; reqs=$LM_REQS"

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms. A preflight that checks a string
# the arm does not receive proves nothing about the arm; on 09-10 T68 proved something about an EMPTY string,
# because its envs were assigned forty lines below the preflight that read them. tests/test_preflight_after_env.py
# now enforces the order, and defining them here keeps this runner on the right side of it.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
WAIT_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"
BOTH_ENV="$WAIT_ENV RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"            # (T76's fifth rung; not run here, kept so the env tests resolve)
# T82: MTDS Eq. 9 in the hook, both bandwidth variants. The cap is the same 256 MB the wait rung carries and, as in wait
# mode, never declines by itself -- the per-hit rule decides.
MTDSN_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=mtds RLKV_LMCACHE_MTDS_BW_MODE=nominal RLKV_LMCACHE_MTDS_BW_BPS=3.5e9 RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"
MTDSM_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=mtds RLKV_LMCACHE_MTDS_BW_MODE=measured RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"
# THE FIFTH RUNG (added 09-10 after the user asked whether the two mechanisms STACK). Admission needs the hook
# installed, and lmcache_hook/sitecustomize.py installs it only when RLKV_LMCACHE_GATE_BYTES is set -- so running
# admission ALONE means installing the hook under a cap that cannot bind. T62 did exactly this: 1 TB on a 916 GB
# tier, verified inert (gate_calls 9,924, gate_deferred 0). Without this rung the ladder measures the pair and
# cannot say WHICH mechanism carries it, which is the question worth asking: in T54 the wait rule's decline share
# fell from 90% to 1% once admission ran, so they may SUBSTITUTE rather than stack.
INERT_GATE="RLKV_LMCACHE_GATE_BYTES=1000000000000"
ADMIT_ENV="$INERT_GATE RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"          # the write mechanism with the fetch path untouched

# TREATMENT PREFLIGHT for the LMCACHE HOOK (09-10). Until now tools/treatment_preflight.py knew only our own tier,
# so an LMCache arm's treatment was verified for the first time by the effect gate -- ten minutes of engine time
# and hundreds of GB of writes into a 3.3 hour run. That is the same blind spot that let the hook run on the wrong
# code path TWICE (see tools/effect_gate.py's header). --lmcache imports the hook in a child carrying this arm's
# env and drives the real decision function, which costs no writes and no engine.
#
# It requires the rule to decide BOTH WAYS -- wait_defer AND wait_fetch -- not merely to run. A rule that can only
# decline, or only fetch, is a constant, and that is exactly what T55's priced admitter turned out to be today
# when half its decisions took a default branch.
PRE_OK=1
# each rule decides BOTH WAYS in its own env
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MTDSN_ENV" \
  --expect mtds_decisions --expect mtds_defer --expect mtds_fetch --name "${LMP}_disk_mtdsn" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MTDSM_ENV" \
  --expect mtds_decisions --expect mtds_defer --expect mtds_fetch --name "${LMP}_disk_mtdsm" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --name "${LMP}_disk_wait" >> $LOG 2>&1 || PRE_OK=0
# and no env reaches another rung's rule, or admission
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MTDSN_ENV" \
  --expect wait_decisions --name "${LMP}_disk_mtdsn (must NOT run the wait rule)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV" \
  --expect mtds_decisions --name "${LMP}_disk_wait (must NOT run mtds)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MTDSM_ENV" \
  --expect admit_declined --name "${LMP}_disk_mtdsm (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "${LMP}_disk (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect mtds_decisions --name "${LMP}_disk (must NOT run mtds)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- a rule is unreachable in the rung that needs it, or reachable in one that"
  say "       must not have it. A ladder whose rungs are not distinct measures nothing."
  echo "=== T82 NOT RUN: the ladder's rungs are not distinct ===" >> $LOG
  exit 1
fi
say "treatment preflight: mtds decides both ways in both variants, the wait rule in its rung, and no env reaches another rung's rule"

Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done


temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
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
lm_arm() { # tag disk_on extra_env
  local ARM=$1 DISK=$2 EXTRA=${3:-} B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh auto 1200 "$LOG"
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  .venv/bin/python3 tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp "$TP" >> $LOG 2>&1 || { say "MEM BUDGET REFUSED for $ARM"; return 1; }
  rm -f "logs/.effect_fail_${ARM}"; find "${LM_DISK_DIR:?}" -mindepth 1 -delete; mkdir -p "$LM_DISK_DIR"
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  # LMCACHE_MAX_LOCAL_DISK_SIZE IS PER RANK (09-06: l6 filled the drive with 2 x 800 at TP=2). Qwen runs ONE rank,
  # so the requirement is TP x cap + margin, not the 2x T46 hard-coded -- copying that constant here would demand
  # 850 GB on a drive that has ~856 and abort the run for a footprint it does not have.
  local NEED=$((TP * LM_DISK_GB + 50))
  [ "${FREE_NOW:-0}" -ge "$NEED" ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= ${NEED}G for ${TP} x ${LM_DISK_GB}G plus margin)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (need ${NEED}G; tier + LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t82-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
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
  RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_CHECKPOINT_EVERY=200 \
  .venv/bin/python3 "${B}ient.py" --requests "$WORKLOAD" \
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
    lm_arm "$@" && { say "  BANKED $1"; .venv/bin/python3 tools/arm_verdict.py "$1" --lmcache >> $LOG 2>&1 || say "  ARM VERDICT VOID for $1 -- see the lines above; the analysis will refuse the set"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; hard_teardown; return 1; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}

lm_run ${LMP}_cpuonly       0 "$CTRL_ENV"
lm_run ${LMP}_disk          1 "$CTRL_ENV"
lm_run ${LMP}_disk_mtdsn    1 "$MTDSN_ENV"
lm_run ${LMP}_disk_mtdsm    1 "$MTDSM_ENV"
lm_run ${LMP}_disk_wait     1 "$WAIT_ENV"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_mtds() {
  local WOK_L=1 A B
  for A in cpuonly disk; do
    for P in 'LMCACHE WAIT RULE ACTIVE' 'LMCACHE MTDS RULE ACTIVE' 'LMCACHE STORE ADMISSION ACTIVE'; do
      B=$(grep -c "$P" "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
      [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: '$P' appears in ${LMP}_${A}, which must be a control"; WOK_L=0; }
    done
  done
  for A in disk_mtdsn disk_mtdsm; do
    B=$(grep -c 'LMCACHE MTDS RULE ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: ${LMP}_${A} has no MTDS banner"; WOK_L=0; }
    B=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: ${LMP}_${A} carries the WAIT RULE too"; WOK_L=0; }
    local D F
    D=$(wstat mtds_defer "logs/serve_lmcache_${LMP}_${A}.log"); F=$(wstat mtds_fetch "logs/serve_lmcache_${LMP}_${A}.log")
    say "  ${LMP}_${A}: mtds declined ${D:-0} of $(( ${D:-0} + ${F:-0} )) disk hits (a constant -- 0% or 100% -- is the registered prediction)"
  done
  B=$(grep -c 'nominal 3.50 GB/s' "logs/serve_lmcache_${LMP}_disk_mtdsn.log" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: the nominal rung's banner does not name the nominal bandwidth"; WOK_L=0; }
  B=$(grep -c 'measured per-read service rate' "logs/serve_lmcache_${LMP}_disk_mtdsm.log" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: the measured rung's banner does not name the measured rate"; WOK_L=0; }
  B=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk_wait.log" 2>/dev/null); [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: ${LMP}_disk_wait has no wait rule banner"; WOK_L=0; }
  B=$(grep -c 'LMCACHE MTDS RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk_wait.log" 2>/dev/null); [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: ${LMP}_disk_wait carries MTDS too"; WOK_L=0; }
  local D F; D=$(wstat wait_defer "logs/serve_lmcache_${LMP}_disk_wait.log"); F=$(wstat wait_fetch "logs/serve_lmcache_${LMP}_disk_wait.log")
  say "  ${LMP}_disk_wait: wait rule declined ${D:-0} of $(( ${D:-0} + ${F:-0} )) disk hits (T76: 84%)"
  for A in disk_mtdsn disk_mtdsm disk_wait; do
    B=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: admission appears in ${LMP}_${A}; this ladder is the fetch side only"; WOK_L=0; }
  done
  WOK=$WOK_L
}
verify_mtds
ARMS="${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_mtdsn ${LMP}_disk_mtdsm ${LMP}_disk_wait"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY2'
import json, math, re, statistics as st, sys
LMP = sys.argv[1]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try:
        d = json.load(open(f"logs/device_reads_{a}.json")); return d["bytes_read"]/1e9, d["bytes_written"]/1e9
    except Exception: return None, None
def pair(a, b, lab):
    A, B = rows(a), rows(b); c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<58}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+6.1f} n={len(c)}"); return m*1000, m/se
def share(arm, k):
    try:
        txt = open(f"logs/serve_lmcache_{arm}.log", errors="replace").read()
        d = max(int(x) for x in re.findall(rf"{k}_defer=(\d+)", txt) or [0]); f = max(int(x) for x in re.findall(rf"{k}_fetch=(\d+)", txt) or [0])
        return (100.0 * d / (d + f)) if d + f else None
    except Exception:
        return None
C, D, N, M, W = (f"{LMP}_cpuonly", f"{LMP}_disk", f"{LMP}_disk_mtdsn", f"{LMP}_disk_mtdsm", f"{LMP}_disk_wait")
print("(T82) MTDS's Eq. 9 INSIDE LMCACHE vs OUR WAIT RULE (Crucial, LMCache 0.5.4, Llama-2 TP2, 2 x 200 GB, 1,000 req/arm, ONE session)")
print("  registered: t_reg = MTDS measured -> wait rule. PASSES if > +500 ms at t > 3 AND each MTDS variant is a CONSTANT")
print("  live (decline share <= 5% or >= 95%); FAILS if MTDS measured is within 500 ms of ours, or a variant is not a constant.")
print("  PREDICTION (before the run): both variants fetch every hit -- Eq. 9 prices the read, which is fast here; the queue is the cost.")
for a, lab in ((C, "cpu-only"), (D, "+disk"), (N, "+disk +MTDS nominal"), (M, "+disk +MTDS measured"), (W, "+disk +WAIT RULE")):
    r = rows(a); rd, wr = dev(a)
    print(f"  {a:<24}({lab:<20}) mean {st.mean(r.values())*1000:>7.0f} ms  n={len(r):<5} read {'?' if rd is None else f'{rd:7.1f}'} GB  wrote {'?' if wr is None else f'{wr:7.1f}'} GB")
t1, z1 = pair(C, D, "t1  cpu-only -> +disk              (their tier's cost)")
tn, zn = pair(D, N, "t_n disk -> +MTDS nominal          (Eq. 9, their B_w)")
tm, zm = pair(D, M, "t_m disk -> +MTDS measured         (Eq. 9 at its best)")
tw, zw = pair(D, W, "t_w disk -> +WAIT RULE             (ours; T76: -2,859)")
tr, zr = pair(M, W, "t_reg MTDS measured -> WAIT RULE   (THE REGISTERED CONTRAST; our tier: +925)")
tnw, znw = pair(N, W, "      MTDS nominal -> WAIT RULE    (our tier: +2,233)")
sn, sm, sw = share(N, "mtds"), share(M, "mtds"), share(W, "wait")
print(f"  decline shares: MTDS nominal {sn if sn is None else f'{sn:.0f}%'}, MTDS measured {sm if sm is None else f'{sm:.0f}%'}, wait rule {sw if sw is None else f'{sw:.0f}%'}")
const = all(s is not None and (s <= 5.0 or s >= 95.0) for s in (sn, sm))
if tr < -500 and zr < -3 and const:
    v = "PASS -- on LMCache too, MTDS's rule is a constant and the wait rule beats its best form by the queue term it lacks. C10's related-work sentence holds on the production system."
elif tr < -500 and zr < -3:
    v = "PASS ON TTFT, BUT an MTDS variant was NOT a constant live -- Eq. 9's binding analysis does not transfer to this backend as written; report the shares beside the gain."
elif abs(tr) <= 500:
    v = "FAIL CONDITION MET -- MTDS measured comes within 500 ms of ours on LMCache: on their stack the contribution is the measured rate, not the rule's form. Say so."
else:
    v = "INCONCLUSIVE -- outside both bars; report the interval and the shares, claim nothing."
print(f"  VERDICT: {v}")
print(f"  PREDICTION CHECK: nominal {'fetched every hit' if sn is not None and sn <= 5 else 'did NOT always fetch'}, measured {'fetched every hit' if sm is not None and sm <= 5 else 'did NOT always fetch'} (predicted: both fetch)")
PY2
  for P in "${LMP}_cpuonly ${LMP}_disk" "${LMP}_disk ${LMP}_disk_mtdsn" "${LMP}_disk ${LMP}_disk_mtdsm" "${LMP}_disk_mtdsm ${LMP}_disk_wait" "${LMP}_disk ${LMP}_disk_wait"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T82 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T82 FAILED: an arm did not bank, a rung carries the wrong rule, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t82_lmcache_mtds $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
