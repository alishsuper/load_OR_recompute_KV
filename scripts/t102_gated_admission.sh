#!/bin/bash
# T102 -- ONE CONFIGURATION FOR BOTH MODELS: gated store admission on LMCache (2026-09-19).
#
# WHY THIS EXISTS. C11 is stated as "admit by the counter only where a read loses to recompute", and until tonight that
# gate was a sentence, not code: on Llama-2 the counter reaches parity with LMCache's own cpu-only configuration at -73%
# writes (T76 +20, T85, T88 -44), and on Qwen2.5 it COSTS +1,033 ms (T53) / +625 (T87), because there every read already
# wins and a filtered write is a lost hit. Two per-model configurations and a table of when to use each is not a system.
# The hook now carries the gate (lmcache_hook/rlkv_lmcache_gate.py, RLKV_LMCACHE_ADMIT_GATED=1): store everything, as
# LMCache ships, while the wait rule's own priced hits say reads win; once at least 30 have been seen and half or more of
# the last 60 LOSE, LATCH the counter on for the rest of the run. One-way, because admission itself makes the reads win
# again (T76: the rule declined 84% alone, 1% beside admission) and a gate that followed the current sign would
# oscillate -- the policy footprint (T68/T89) in miniature.
#
#   Llama-2-7B TP2, 2 x 200 GB:   lm_<sfx>l_cpuonly   LMCache cpu-only                      -- the parity reference
#                                 lm_<sfx>l_gated     disk + wait rule + GATED admission    -- must LATCH, and keep parity
#   Qwen2.5-7B TP1, 1 x 400 GB:   lm_<sfx>q_disk      plain disk (LMCache as shipped)       -- the reference where reads win
#                                 lm_<sfx>q_gated     disk + wait rule + GATED admission    -- must stay OPEN, and cost nothing
#   THE SAME ENV ON BOTH MODELS except the measured prefill constant each hook needs (300 / 240 us per token, T46/T53).
#   No store-all Llama arm: the tier's cost as shipped is banked three times (T76 +3,373, T85, T88) and the drive is at
#   562 of 600 TBW (the minimal-write week, risk 16); the write reduction is therefore stated against T76's disk arm
#   (2,232 GB), cross-session, and says so.
#
# PRE-REGISTERED (data/task_queue.json T102). Second minus first; NEGATIVE = second faster:
#   tQ = q_disk -> q_gated      PASSES if |tQ| <= 100 ms AND the gate never latched: one config costs nothing where reads
#        win (the ungated counter cost +1,033 here). FAILS if tQ > +300 ms or the gate latched on Qwen.
#   tL = l_cpuonly -> l_gated   PASSES if |tL| <= 300 ms (T85's parity bar) AND the gate latched AND device writes are
#        <= 30% of T76's store-all disk arm (2,232 GB -> <= 670 GB). The warm-up is store-all by design, so the write
#        bar is the one most at risk; it is reported as registered, not re-drawn after the fact.
#   T102 PASSES iff both do. Either half is a finding on its own and both are reported.
#
# VERIFY-BY-EFFECT: the GATED banner and the wait banner in both gated arms and in neither control; admit_offers > 0 and
# admit_gate_shadow > 0 in both (a gate that never sees a priced hit cannot decide). Whether it latched is the RESULT.
#
# Machinery (lm_arm / lm_run / hard_teardown / ENOSPC guard / effect gate / arm verdict) is scripts/t53_lmcache_qwen.sh's
# VERBATIM (T76's Llama ladder uses the identical arm function); each phase only sets the model's constants.
SUFFIX=${1:-g1}; SFX=""; [ "$SUFFIX" = g1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t102_gated_admission${SFX}_chain.log; LOCK=logs/.t102_gated_admission${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t102 chain holds $LOCK"; exit 1; }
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
PORT=8070
LM_CPU_GB=16; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve
PREFILL_US_L=300           # Llama-2: T46/T49c11/T54/T76's measured constant, kept so the Llama half REPLICATES them
PREFILL_US_Q=240           # Qwen2.5: MEASURED (wait_g7q 228-257, flip_w7q 198-247), T53's constant
T76_DISK_WRITE_GB=2232     # lm_s1_disk (T76): the store-all reference the write bar is stated against, cross-session
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl; }
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl; }
phase_llama   # check_mem_budget and the free-space arithmetic below need a phase's constants from the first line on

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms (tests/test_preflight_after_env.py).
# The gated env is the SAME string on both models apart from the measured prefill constant.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
GATED_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_ADMIT_MIN_TOUCH=2 RLKV_LMCACHE_ADMIT_GATED=1"
GATED_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_ADMIT_MIN_TOUCH=2 RLKV_LMCACHE_ADMIT_GATED=1"
say "T102 llama: tp=2 kv=17179869184 prefill=${PREFILL_US_L}us disk=200G x 2 | qwen: tp=1 kv=3758096384 prefill=${PREFILL_US_Q}us disk=400G x 1 | reqs=$LM_REQS per arm"

# TREATMENT PREFLIGHT (no engine, no writes): a gated arm must prove the WHOLE sequence in a child carrying its env --
# offers stored while the gate is open, enough losing priced hits close the latch, and only then does the counter
# decline. A gate that cannot latch is store-all under another name; one that starts latched is T54's counter.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$GATED_ENV_L" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --expect admit_gate_shadow --expect admit_gate_passthrough \
  --expect admit_gate_latched --expect admit_declined --expect admit_stored --name "${LMP}l_gated" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$GATED_ENV_Q" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --expect admit_gate_shadow --expect admit_gate_passthrough \
  --expect admit_gate_latched --expect admit_declined --expect admit_stored --name "${LMP}q_gated" >> $LOG 2>&1 || PRE_OK=0
# and the CONTROLS must reach none of it: a counter that moves for every arm identifies nothing.
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "controls (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect admit_gate_shadow --name "controls (must NOT sample the gate)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- the gated sequence is not reachable under the gated env, or a control carries it."
  echo "=== T102 NOT RUN: the treatment is not reachable, or a control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: the gate opens, latches and then declines under the gated env on both models; the controls carry none of it"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t102-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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


phase_llama
lm_run ${LMP}l_cpuonly   0 "$CTRL_ENV"
lm_run ${LMP}l_gated     1 "$GATED_ENV_L"
phase_qwen
lm_run ${LMP}q_disk      1 "$CTRL_ENV"
lm_run ${LMP}q_gated     1 "$GATED_ENV_Q"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
WOK=1
for A in ${LMP}l_cpuonly ${LMP}q_disk; do
  NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION) ACTIVE' "logs/serve_lmcache_${A}.log" 2>/dev/null)
  say "  control $A: treatment banners=${NB:-0} (MUST be 0)"; [ "${NB:-0}" = 0 ] || WOK=0
done
for A in ${LMP}l_gated ${LMP}q_gated; do
  L="logs/serve_lmcache_${A}.log"
  GB=$(grep -c 'LMCACHE GATED ADMISSION ACTIVE' "$L" 2>/dev/null); WB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "$L" 2>/dev/null); IB=$(grep -c 'LMCACHE GATED ADMISSION INERT' "$L" 2>/dev/null)
  say "  gated $A: gated banner=${GB:-0} wait banner=${WB:-0} inert=${IB:-0} offers=$(wstat admit_offers "$L") shadow=$(wstat admit_gate_shadow "$L") lose=$(wstat admit_gate_lose "$L") latched=$(wstat admit_gate_latched "$L") at=$(wstat admit_gate_latched_at "$L") declined=$(wstat admit_declined "$L") passthrough=$(wstat admit_gate_passthrough "$L") after-latch lose $(wstat admit_gate_lose_after "$L") of $(wstat admit_gate_shadow_after "$L")"
  [ "${GB:-0}" -gt 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${IB:-0}" = 0 ] && [ "$(wstat admit_offers "$L")" -gt 0 ] 2>/dev/null && [ "$(wstat admit_gate_shadow "$L")" -gt 0 ] 2>/dev/null || WOK=0
done
ARMS="${LMP}l_cpuonly ${LMP}l_gated ${LMP}q_disk ${LMP}q_gated"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python tools/t102_analysis.py "$LMP" --store-all-gb "$T76_DISK_WRITE_GB" >> $LOG 2>&1
  for P in "${LMP}l_cpuonly ${LMP}l_gated" "${LMP}q_disk ${LMP}q_gated"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T102 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T102 FAILED: an arm did not bank, a gated arm never sampled the sign (or a control carried a banner), or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t102_gated_admission $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
