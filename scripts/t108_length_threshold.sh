#!/bin/bash
# T108 -- THE TOKEN-SIZE RULE, RUN LIVE: LMCache's own `min_retrieve_tokens` beside LMCache as shipped and our measured rule,
# on both models, with ONE threshold (2026-09-20).
#
# WHY THIS EXISTS. On 09-14 the professors proposed the novelty as "a fetch-or-recompute condition on token size". The 09-20
# sweep found that condition SHIPPED: LMCache's `min_retrieve_tokens` (v0.3.14+, in our 0.5.4, default 0 = off) skips the
# retrieve below K hit tokens and lets the engine recompute; py-kvcache (arXiv 2609.11744) calibrates the same K offline. We
# have argued against a length rule twice -- the tokens cancel (mtds_eq9_binding), and a fit on 15,000 loads moves the win
# share only 50% -> 56% with length (T104) -- and never RUN one. A reviewer's first question is "did you try loading only the
# long hits?". This is that arm, with LMCache's own knob and no code of ours in it.
#
# WHY K = 4,096. On this workload a hit is one document (3,328 tokens) or two (6,656). Any K <= 3,328 is always-fetch (LMCache
# as shipped, banked); any K > 6,656 is never-fetch. K = 4,096 is the one threshold that is a policy of its own: recompute
# one-document hits, load two-document hits.
#
#   Llama-2-7B TP2, 2 x 200 GB:   lm_<sfx>l_cpuonly   LMCache cpu-only                       -- the anchor
#                                 lm_<sfx>l_disk      + disk, as shipped (always fetch)      -- the tier's cost
#                                 lm_<sfx>l_minret    + disk, LMCACHE_MIN_RETRIEVE_TOKENS=K  -- the professors' rule, LMCache's knob
#                                 lm_<sfx>l_wait      + disk, our measured rule (T76's env)  -- novelty 1
#   Qwen2.5-7B TP1, 1 x 400 GB:   lm_<sfx>q_disk      + disk, as shipped                     -- the reference where reads win
#                                 lm_<sfx>q_minret    + disk, the SAME K                     -- does one threshold serve both models?
#   Our rule on Qwen is NOT re-run: it is banked three times as silent and free (T53 -23 +/- 13, T96 +19 +/- 11, T102 +14 +/- 11).
#
# PRE-REGISTERED (data/task_queue.json T108; tools/t108_analysis.py prints it before any number):
#   CLAIM A -- no single token threshold is right on both models: PASSES if llama disk -> K <= -500 ms (t <= -3) AND qwen
#     disk -> K >= +300 ms (t >= +3). FAILS if |qwen disk -> K| <= 100 ms (one static K is harmless where reads win).
#   CLAIM B -- llama K -> our rule is REPORTED with a stated band of +/-300 ms, NOT a pass bar: under saturation any rule that
#     declines most hits recovers most of the tier's cost (T82: MTDS's form at the measured rate tied ours). If the static
#     threshold beats ours here, that is reported as it is.
#   VALIDITY -- each K arm must skip 5-95% of its hits, else it is another arm under a new name.
#
# VERIFY-BY-EFFECT: the K arms carry 'min_retrieve_tokens': K in LMCache's own config line and NONE of our treatment banners;
# they log both "skip retrieve" and ordinary load lines (tools/effect_gate.py fails the arm at 300 requests otherwise). The
# controls carry 'min_retrieve_tokens': 0. The wait arm carries the wait banner and wait_decisions > 0.
#
# User 09-20: "yes, build piece A and run it tonight after T107" / "let's run all the experiments until we understand we
# can't run anymore". ~8-9 TB of writes (three store-all Llama arms); the brake is the drive gate and the drive keeper.
#
# Machinery (lm_arm / lm_run / hard_teardown / ENOSPC guard / effect gate / arm verdict) is scripts/t102_gated_admission.sh's
# VERBATIM (tests/test_t108_runner.py diffs it); only the env lines, the preflight, the arm list and the wrap-up differ.
SUFFIX=${1:-k1}; SFX=""; [ "$SUFFIX" = k1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t108_length_threshold${SFX}_chain.log; LOCK=logs/.t108_length_threshold${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t108 chain holds $LOCK"; exit 1; }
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
K_TOKENS=4096              # the one threshold that splits this workload's hits: 3,328 (one document) < K < 6,656 (two)
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl; }
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl; }
phase_llama   # check_mem_budget and the free-space arithmetic below need a phase's constants from the first line on

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms (tests/test_preflight_after_env.py).
# The gated env is the SAME string on both models apart from the measured prefill constant.
CTRL_ENV=""                                                    # cpu-only and plain disk set no variable of ours, and no threshold
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"             # LMCache's OWN setting; no hook of ours decides anything in this arm
WAIT_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L"   # T76's WAIT_ENV, byte for byte
say "T108 llama: tp=2 kv=17179869184 prefill=${PREFILL_US_L}us disk=200G x 2 | qwen: tp=1 kv=3758096384 disk=400G x 1 | K=$K_TOKENS on both | reqs=$LM_REQS per arm"

# TREATMENT PREFLIGHT (no engine, no writes). Our rule must be reachable under its env and absent under the controls'; and
# LMCache must actually READ the threshold from the variable we set -- a misspelt variable is always-fetch under a new name.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV_L" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --name "${LMP}l_wait" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "controls (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MINRET_ENV" \
  --expect wait_decisions --name "K arms (LMCache's knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
KSEEN=$(env $MINRET_ENV LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1)
KDEF=$(env LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1)
say "  LMCache reads min_retrieve_tokens=$KSEEN under the K env (want $K_TOKENS) and $KDEF without it (want 0)"
[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- our rule is not reachable (or a control carries it), or LMCache does not read the threshold."
  echo "=== T108 NOT RUN: a treatment is not reachable, or a control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: our rule decides under its env and nowhere else; LMCache reads K=$K_TOKENS from the K env and 0 otherwise"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t108-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
lm_run ${LMP}l_disk      1 "$CTRL_ENV"
lm_run ${LMP}l_minret    1 "$MINRET_ENV"
lm_run ${LMP}l_wait      1 "$WAIT_ENV_L"
phase_qwen
lm_run ${LMP}q_disk      1 "$CTRL_ENV"
lm_run ${LMP}q_minret    1 "$MINRET_ENV"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
WOK=1
for A in ${LMP}l_cpuonly ${LMP}l_disk ${LMP}q_disk; do
  L="logs/serve_lmcache_${A}.log"
  NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION) ACTIVE' "$L" 2>/dev/null)
  say "  control $A: treatment banners=${NB:-0} (MUST be 0), min_retrieve_tokens=$(kconf "$L") (MUST be 0), skip lines=$(grep -c 'skip retrieve' "$L" 2>/dev/null)"
  [ "${NB:-0}" = 0 ] && [ "$(kconf "$L")" = 0 ] || WOK=0
done
for A in ${LMP}l_minret ${LMP}q_minret; do
  L="logs/serve_lmcache_${A}.log"
  NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION) ACTIVE' "$L" 2>/dev/null); SK=$(grep -c 'skip retrieve' "$L" 2>/dev/null)
  say "  K arm $A: min_retrieve_tokens=$(kconf "$L") (MUST be $K_TOKENS), skip lines=${SK:-0} (MUST be > 0), our banners=${NB:-0} (MUST be 0)"
  [ "$(kconf "$L")" = "$K_TOKENS" ] && [ "${SK:-0}" -gt 0 ] && [ "${NB:-0}" = 0 ] || WOK=0
done
L="logs/serve_lmcache_${LMP}l_wait.log"; WB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "$L" 2>/dev/null)
say "  our rule ${LMP}l_wait: wait banner=${WB:-0} decisions=$(wstat wait_decisions "$L") defer=$(wstat wait_defer "$L") fetch=$(wstat wait_fetch "$L") min_retrieve_tokens=$(kconf "$L") (MUST be 0)"
[ "${WB:-0}" -gt 0 ] && [ "$(wstat wait_decisions "$L")" -gt 0 ] 2>/dev/null && [ "$(kconf "$L")" = 0 ] || WOK=0
ARMS="${LMP}l_cpuonly ${LMP}l_disk ${LMP}l_minret ${LMP}l_wait ${LMP}q_disk ${LMP}q_minret"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python tools/t108_analysis.py "$LMP" --k "$K_TOKENS" >> $LOG 2>&1
  for P in "${LMP}l_cpuonly ${LMP}l_disk" "${LMP}l_disk ${LMP}l_minret" "${LMP}l_disk ${LMP}l_wait" "${LMP}l_minret ${LMP}l_wait" "${LMP}q_disk ${LMP}q_minret"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T108 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T108 FAILED: an arm did not bank, a K arm never skipped (or a control carried a treatment), or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t108_length_threshold $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
