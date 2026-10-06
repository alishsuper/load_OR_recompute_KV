#!/bin/bash
# T76 — THE LMCACHE LADDER AGAINST CPU-ONLY: is their disk tier worth having once BOTH our mechanisms run? (09-10)
#
# WHY THIS EXISTS. The user asked why T54 and T62 had no cpu-only arm. They were registered as WRITE-side
# experiments -- "what does admission change" -- so their control is the same configuration minus admission, one
# variable. cpu-only differs by two. The consequence is that we cannot say whether admission closes the gap T46
# left open, and the numbers hint that it does:
#
#     cpu-only, three separate sessions   7,664 / 7,605 / 7,587 ms   spread 77 ms (1.0%)
#     lm_s1_rule_admit  (rule+admission)  7,596 ms
#     lm_a2_admit       (admission alone) 7,509 ms
#
# Both admission arms land AT or BELOW the cpu-only mean. If that held it would mean our two mechanisms take
# LMCache's disk tier from +4,946 ms of harm to parity with having no disk at all -- the "extracts value"
# headline T46 registered and failed to reach. IT CANNOT BE CLAIMED FROM THOSE ARMS: the comparison is
# cross-session, and while cpu-only is stable to 1% (it never touches the device), the admission arms DO touch it
# -- 796 and 783 GB read -- and device-touching configurations drift 9-12.5% between sessions here. That is
# +/-700-1,500 ms against a margin of about 110 ms. The drift is ten times the effect.
#
# So this runs the whole ladder in ONE session, every arm paired against the same cpu-only control.
#
#   lm_<sfx>_cpuonly     LMCache 0.5.4, CPU tier only (16 GB)              -- THE CONTROL for every comparison
#   lm_<sfx>_disk        + local disk tier on the Crucial (2 x 200 GB)     -- the tier as they ship it
#   lm_<sfx>_disk_wait   + our WAIT RULE  (the fetch mechanism alone)
#   lm_<sfx>_admit       + our STORE ADMISSION alone, fetch path untouched (1 TB cap: installs the hook, cannot bind)
#   lm_<sfx>_both        + BOTH mechanisms
#
# THE FIFTH RUNG EXISTS BECAUSE THE FOUR-RUNG VERSION COULD NOT ANSWER THE QUESTION THAT MATTERS. Without an
# admission-only arm the ladder measures the PAIR and cannot say which mechanism carries it -- and T54 suggests
# they do not stack at all: there the wait rule's decline share fell from 90% to 1% once admission ran, i.e.
# admission shrinks the footprint until declining stops paying and the fetch rule goes quiet. t8 (+ADMISSION ->
# +BOTH) is the test: if adding the rule to admission moves nothing, admission alone is the LMCache result.
#
# 2 x 200 GB, NOT 2 x 400. That is the capacity matched to our own tier's budget (risk 15), it is the setting
# T49c11 already measured the first three arms in, and it is the fair comparison a reviewer will ask for. This
# run therefore REPLICATES T49c11's three arms and adds the fourth, so a disagreement with it is itself a result.
#
# PRE-REGISTERED (data/task_queue.json T76), written before any arm ran. Second minus first; NEGATIVE = faster:
#   t1 = cpuonly -> disk        REPORTED (T49c11 measured +3,245 +/- 106)
#   t2 = disk    -> disk_wait   REPORTED (the fetch rule's recovery)
#   t3 = cpuonly -> disk_wait   REPORTED (T49c11 measured +534 +/- 34)
#   t4 = cpuonly -> BOTH        THE HEADLINE.
#        PASSES  if t4 < 0 at t < -2  -- with both mechanisms LMCache's disk tier BEATS having no disk, and C5/C10
#                stop being "we repaired their tier" and become "we made their tier worth having".
#        PARITY  if |t4| <= 300 ms -- the tier becomes FREE. A distinct, reportable outcome, and still a large
#                improvement on the +1,095 (T46) and +534 (T49c11) the fetch rule reaches alone.
#        FAILS   if t4 > +500 ms -- the cross-session hint was drift, and the tier still costs even with both.
#   t5 = disk_wait -> BOTH      REPORTED (T54 measured -350 +/- 79 at 2 x 400 GB)
#   WRITE SIDE, reported for every arm: device bytes written. T54 saw admission cut them 79%.
#
#   VERIFY-BY-EFFECT: the wait banner in disk_wait and both, and NOT in cpuonly/disk; the admission banner in
#   both ONLY; each mechanism deciding both ways. tools/treatment_preflight.py --lmcache checks all of it before
#   the first engine, in a child carrying each arm's own env.
#
# Machinery is scripts/t53_lmcache_qwen.sh's VERBATIM (itself T46's); what differs is the model, the four arms
# and the analysis.
SUFFIX=${1:-s1}; SFX=""; [ "$SUFFIX" = s1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t76_lmcache_ladder${SFX}_chain.log; LOCK=logs/.t76_lmcache_ladder${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t53 chain holds $LOCK"; exit 1; }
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
say "T76 model=$(basename $MODEL) tp=$TP kv=$KV_BYTES prefill=${PREFILL_US}us/token disk=${LM_DISK_GB}G x ${TP} rank(s) = $((TP*LM_DISK_GB))G total, capacity-matched to our own tier; reqs=$LM_REQS"

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms. A preflight that checks a string
# the arm does not receive proves nothing about the arm; on 09-10 T68 proved something about an EMPTY string,
# because its envs were assigned forty lines below the preflight that read them. tests/test_preflight_after_env.py
# now enforces the order, and defining them here keeps this runner on the right side of it.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
WAIT_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"
BOTH_ENV="$WAIT_ENV RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"            # the same rule, plus the write-side mechanism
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
# the RULE arm: the fetch mechanism, deciding both ways, and NO admission
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --name "${LMP}_disk_wait" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV" \
  --expect admit_declined --name "${LMP}_disk_wait (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
# the BOTH arm: fetch AND write mechanisms, each deciding both ways
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$BOTH_ENV" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch \
  --expect admit_declined --expect admit_stored --name "${LMP}_both" >> $LOG 2>&1 || PRE_OK=0
# the ADMISSION-ONLY arm: the write mechanism reachable, the fetch rule NOT
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$ADMIT_ENV" \
  --expect admit_declined --expect admit_stored --name "${LMP}_admit" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$ADMIT_ENV" \
  --expect wait_decisions --name "${LMP}_admit (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
# the CONTROLS: neither mechanism may be reachable, or the ladder has no bottom rung
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "${LMP}_disk (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect admit_declined --name "${LMP}_disk (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- a mechanism is unreachable in the arm that needs it, or reachable in"
  say "       an arm that must not have it. A ladder whose rungs are not distinct measures nothing."
  echo "=== T76 NOT RUN: the ladder's rungs are not distinct ===" >> $LOG
  exit 1
fi
say "treatment preflight: each rung carries exactly its own mechanisms -- the rule in disk_wait and both, admission in admit and both, neither in cpuonly/disk"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t76-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
lm_run ${LMP}_disk_wait     1 "$WAIT_ENV"
lm_run ${LMP}_admit         1 "$ADMIT_ENV"
lm_run ${LMP}_both          1 "$BOTH_ENV"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_ladder() {
  local WOK_L=1 A B
  for A in cpuonly disk; do
    B=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: the wait rule banner appears in ${LMP}_${A}, which must be a control"; WOK_L=0; }
    B=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: the admission banner appears in ${LMP}_${A}, which must be a control"; WOK_L=0; }
  done
  B=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_disk_wait.log" 2>/dev/null)
  [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: ${LMP}_disk_wait carries ADMISSION; then t3 is not the fetch rule alone"; WOK_L=0; }
  for A in disk_wait both; do
    B=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: ${LMP}_${A} has no wait rule banner"; WOK_L=0; }
    local D F
    D=$(wstat wait_defer "logs/serve_lmcache_${LMP}_${A}.log"); F=$(wstat wait_fetch "logs/serve_lmcache_${LMP}_${A}.log")
    say "  ${LMP}_${A}: wait rule declined ${D:-0} of $(( ${D:-0} + ${F:-0} )) disk hits"
  done
  B=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null)
  [ "${B:-0}" = 0 ] || { say "  VERIFY FAIL: the admission-only arm carries the WAIT RULE; then it is not admission alone"; WOK_L=0; }
  # the inert cap must be MEASURED inert, not assumed: if it ever binds, this arm has a fetch gate in it too
  GD=$(wstat gate_deferred "logs/serve_lmcache_${LMP}_admit.log"); GC=$(wstat gate_calls "logs/serve_lmcache_${LMP}_admit.log")
  say "  ${LMP}_admit: inert-cap check gate_calls=${GC:-0} (>0: the hook installed) gate_deferred=${GD:-0} (MUST be 0)"
  [ "${GC:-0}" -gt 0 ] && [ "${GD:-0}" = 0 ] || { say "  VERIFY FAIL: the 1 TB cap was not inert (or the hook never installed)"; WOK_L=0; }
  for A in admit both; do
    B=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_${A}.log" 2>/dev/null)
    [ "${B:-0}" -gt 0 ] || { say "  VERIFY FAIL: ${LMP}_${A} has no admission banner"; WOK_L=0; }
  done
  local AO AD
  AO=$(wstat admit_offers "logs/serve_lmcache_${LMP}_both.log"); AD=$(wstat admit_declined "logs/serve_lmcache_${LMP}_both.log")
  say "  SUBSTITUTION WATCH: the wait rule declined $(wstat wait_defer "logs/serve_lmcache_${LMP}_disk_wait.log") of its decisions alone, and $(wstat wait_defer "logs/serve_lmcache_${LMP}_both.log") beside admission (T54: 90% -> 1%)"
  say "  ${LMP}_both: admission declined ${AD:-0} of ${AO:-0} store offers"
  [ "${AD:-0}" -gt 0 ] || { say "  VERIFY FAIL: admission never declined a store -- it is not a policy"; WOK_L=0; }
  WOK=$WOK_L
}
verify_ladder
ARMS="${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_wait ${LMP}_admit ${LMP}_both"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY2'
import json, math, statistics as st, sys
LMP = sys.argv[1]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try:
        d = json.load(open(f"logs/device_reads_{a}.json")); return d["bytes_read"]/1e9, d["bytes_written"]/1e9
    except Exception: return None, None
def pair(a, b, lab):
    A, B = rows(a), rows(b); c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<54}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+6.1f} n={len(c)}"); return m*1000, m/se
C, D, W, A, BO = (f"{LMP}_cpuonly", f"{LMP}_disk", f"{LMP}_disk_wait", f"{LMP}_admit", f"{LMP}_both")
print("(T76) THE LMCACHE LADDER AGAINST CPU-ONLY (Crucial, LMCache 0.5.4, Llama-2 TP2, 2 x 200 GB, 1,000 req/arm, ONE session)")
print("  registered: t4 = cpuonly -> BOTH is the headline. PASSES if < 0 at t < -2 (their tier BEATS no disk once")
print("  both our mechanisms run); PARITY if |t4| <= 300 ms (the tier becomes FREE); FAILS if > +500 ms.")
print("  The ADMISSION-ONLY rung decides whether the two mechanisms STACK or whether one substitutes for the")
print("  other -- in T54 the wait rule's decline share fell from 90% to 1% once admission ran.")
for a, lab in ((C, "cpu-only"), (D, "+disk"), (W, "+disk +RULE"), (A, "+disk +ADMISSION"), (BO, "+disk +BOTH")):
    r = rows(a); rd, wr = dev(a)
    print(f"  {a:<22}({lab:<18}) mean {st.mean(r.values())*1000:>7.0f} ms  n={len(r):<5} "
          f"read {'?' if rd is None else f'{rd:7.1f}'} GB  wrote {'?' if wr is None else f'{wr:7.1f}'} GB")
t1, z1 = pair(C, D,  "t1 cpu-only -> +disk            (their tier's cost)")
t2, z2 = pair(D, W,  "t2 disk -> +RULE                (fetch mechanism on the tier)")
t3, z3 = pair(C, W,  "t3 cpu-only -> +RULE            (NOVELTY 1 ALONE vs no disk)")
t6, z6 = pair(D, A,  "t6 disk -> +ADMISSION           (write mechanism on the tier)")
t7, z7 = pair(C, A,  "t7 cpu-only -> +ADMISSION       (NOVELTY 2 ALONE vs no disk)")
t5, z5 = pair(W, BO, "t5 +RULE -> +BOTH               (does admission ADD to the rule?)")
t8, z8 = pair(A, BO, "t8 +ADMISSION -> +BOTH          (does the rule ADD to admission?)")
t4, z4 = pair(C, BO, "t4 cpu-only -> BOTH             (THE HEADLINE)")
_, wd = dev(D); _, ww = dev(W); _, wa = dev(A); _, wb = dev(BO)
if wd:
    print(f"  device writes: plain {wd:.0f} GB | rule {ww:.0f} | admission {wa:.0f} | both {wb:.0f} GB")
print()
print("  THE 2x2 (mean TTFT, ms):")
print(f"                        no admission      + admission")
print(f"      no fetch rule   {st.mean(rows(D).values())*1000:>12.0f} {st.mean(rows(A).values())*1000:>16.0f}")
print(f"      + fetch rule    {st.mean(rows(W).values())*1000:>12.0f} {st.mean(rows(BO).values())*1000:>16.0f}")
print()
if t4 < 0 and z4 < -2:
    v = ("PASS -- HEADLINE: with BOTH mechanisms LMCache's disk tier BEATS having no disk at all. C5/C10 stop being "
         "'we repaired their tier' and become 'we made their tier worth having'.")
elif abs(t4) <= 300:
    v = ("PARITY -- the tier becomes FREE: with both mechanisms it costs nothing against no-disk, against +4,946 "
         "(T46) and +534 for the fetch rule alone (T49c11). A reportable outcome, and the honest one to present.")
elif t4 > 500:
    v = ("FAIL CONDITION MET -- the tier still costs more than no disk even with both mechanisms. The cross-session "
         "hint (admission arms at/below cpu-only) was drift, and must not be repeated.")
else:
    v = "INCONCLUSIVE -- t4 sits between the parity band and the fail bar; report the interval, claim nothing."
print(f"  VERDICT: {v}")
# STACK OR SUBSTITUTE, decided in-session rather than across three of them
import re as _re
def declines(arm):
    try:
        txt = open(f"logs/serve_lmcache_{arm}.log", errors="replace").read()
        d = max(int(x) for x in _re.findall(r"wait_defer=(\d+)", txt) or [0])
        f = max(int(x) for x in _re.findall(r"wait_fetch=(\d+)", txt) or [0])
        return 100.0 * d / (d + f) if d + f else None
    except Exception:
        return None
sw, sb = declines(W), declines(BO)
if sw is not None and sb is not None:
    print(f"  SUBSTITUTION: the wait rule declined {sw:.0f}% of disk hits alone and {sb:.0f}% beside admission "
          f"(T54 saw 90% -> 1%)")
    if sw - sb > 30:
        print("      -> the mechanisms SUBSTITUTE: admission shrinks the footprint until declining stops paying,")
        print("         so the fetch rule goes quiet. The pair is not two effects adding up.")
    else:
        print("      -> the mechanisms STACK: the rule keeps declining at a similar rate beside admission.")
if abs(t8) <= 200:
    print(f"  AND: adding the rule to admission moves TTFT {t8:+.0f} ms -- on this configuration admission alone is")
    print("      as good as the pair, so the fetch rule is not what carries the LMCache result.")
print(f"  NOVELTY 1 ON ITS OWN (t3): {t3:+.0f} ms vs no disk -- the fetch rule's standalone result on their stack.")
PY2
  for P in "${LMP}_cpuonly ${LMP}_disk" "${LMP}_disk ${LMP}_disk_wait" "${LMP}_disk ${LMP}_admit" "${LMP}_admit ${LMP}_both" "${LMP}_cpuonly ${LMP}_both"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T76 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T76 FAILED: an arm did not bank, a rung carries the wrong mechanism, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t76_lmcache_ladder $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
