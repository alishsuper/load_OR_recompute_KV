#!/bin/bash
# T110 -- THE CORRECTED RULE AGAINST THE FIXED THRESHOLD, ON BOTH MODELS (2026-09-21): the wait measured from FINISHED loads.
#
# WHY THIS EXISTS. T108 (09-20 night) ran LMCache's own `min_retrieve_tokens=4096` beside our measured rule. Claim A passed (one
# token count helps Llama-2 by 2,561 ms and costs Qwen 1,625 ms), and the fixed threshold BEAT our rule on Llama-2 by 2,248 +/- 122
# ms: the rule priced "bytes in flight", loaded 561 of 569 priced hits, and LMCache's own per-load timing says those one-document
# loads took 2.0 s against 1.0 s to recompute. The wait a load suffers -- behind writes, behind the other rank, inside LMCache --
# is not in bytes in flight. RLKV_LMCACHE_WAIT_FINISHED=1 times every whole load, keeps an EMA of (wall time - own disk bytes /
# service rate) and prices a hit with it; T109's bounded probe keeps it measured once the rule declines.
#
#   MODE A (default)  Llama-2-7B TP2, 2 x 200 GB:  lm_<sfx>l_minret  + disk, LMCACHE_MIN_RETRIEVE_TOKENS=4096 -- the bar (T108's winner), control first
#                                                  lm_<sfx>l_fin     + disk, our rule + finished-load wait + probe
#                     Qwen2.5-7B TP1, 1 x 400 GB:  lm_<sfx>q_disk    + disk, as shipped                        -- the reference where reads win
#                                                  lm_<sfx>q_fin     + disk, the SAME rule                      -- must stay silent
#   MODE B (fallback, T110_MODE=B; no code of ours decides anything)
#                     Llama-2-7B TP2, 2 x 200 GB:  lm_<sfx>l_minret  K=4096
#                                                  lm_<sfx>l_never   K=8192 = the context: NEVER-LOAD, what a per-model calibrated
#                                                                    threshold (py-kvcache's design) gives on Llama-2
#
# PRE-REGISTERED (data/task_queue.json T110; tools/t110_analysis.py prints it before any number):
#   A: PASSES if llama K -> ours is within +/-300 ms or better (<= +300) AND |qwen disk -> ours| <= 100 ms: one rule, right on both
#      models, where T108 showed the fixed K right on one. FAILS if llama K -> ours > +300 ms at t >= +3 (the fixed threshold still
#      beats the corrected rule) or qwen disk -> ours > +100 ms at t >= +3 (the correction costs where reads win).
#   B: REPORTED, no pass bar: llama K=4096 -> never-load, the value of the best static choice on Llama-2.
#
# VERIFY-BY-EFFECT: the fin arms carry the FINISHED-LOAD WAIT ACTIVE banner and wait_fin_samples > 0 by 300 requests
# (tools/effect_gate.py ends the arm otherwise; an INERT banner fails it); the K arms carry LMCache's own config line and none of
# our treatment banners; the never-load arm skips every hit and loads none.
#
# User 09-21 01:10: "go A" (after: "I think we can run something after t109. any candidates?"). ~5 TB of writes; the brake is the
# drive gate and the drive keeper.
#
# Machinery (lm_arm / lm_run / hard_teardown / ENOSPC guard / effect gate / arm verdict) is scripts/t108_length_threshold.sh's
# VERBATIM (tests/test_t110_finished_wait.py diffs it); only the env lines, the preflight, the arm list and the wrap-up differ.
SUFFIX=${1:-f1}; SFX=""; [ "$SUFFIX" = f1 ] || SFX="_$SUFFIX"
T110_MODE=${T110_MODE:-A}
case "$T110_MODE" in A|B) ;; *) echo "T110_MODE must be A or B"; exit 1;; esac
LMP=lm_$SUFFIX
LOG=logs/t110_finished_wait${SFX}_chain.log; LOCK=logs/.t110_finished_wait${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t110 chain holds $LOCK"; exit 1; }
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
NEVER_TOKENS=8192          # = --max-model-len: no hit can reach it, so LMCache skips every retrieve (mode B)
PROBE_S=60                 # T109's staleness window, unchanged
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl; }
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl; }
phase_llama   # check_mem_budget and the free-space arithmetic below need a phase's constants from the first line on

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms (tests/test_preflight_after_env.py).
CTRL_ENV=""                                                    # plain disk sets no variable of ours, and no threshold
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"             # LMCache's OWN setting; no hook of ours decides anything in this arm
NEVER_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$NEVER_TOKENS"          # the same knob at the context length: never load
WAIT_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L"   # T108's rule arm, byte for byte
WAIT_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q"   # T53's Qwen rule arm
FIN_ENV_L="$WAIT_ENV_L RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S RLKV_LMCACHE_WAIT_FINISHED=1"
FIN_ENV_Q="$WAIT_ENV_Q RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S RLKV_LMCACHE_WAIT_FINISHED=1"
say "T110 mode $T110_MODE | llama: tp=2 kv=17179869184 prefill=${PREFILL_US_L}us disk=200G x 2 | qwen: tp=1 kv=3758096384 prefill=${PREFILL_US_Q}us disk=400G x 1 | K=$K_TOKENS never=$NEVER_TOKENS probe=${PROBE_S}s | reqs=$LM_REQS per arm"

# TREATMENT PREFLIGHT (no engine, no writes). The corrected rule must decide, probe AND sample finished loads under its env; T108's
# rule env must NOT sample them (the correction is the only difference); the controls and the K arms must not decide at all; and
# LMCache must actually READ both thresholds from the variable we set.
PRE_OK=1
kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }
if [ "$T110_MODE" = A ]; then
  .venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$FIN_ENV_L" --expect wait_decisions --expect wait_defer --expect wait_fetch \
    --expect wait_probe --expect wait_fin_samples --expect wait_fin_priced --name "${LMP}l_fin" >> $LOG 2>&1 || PRE_OK=0
  .venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$FIN_ENV_Q" --expect wait_decisions --expect wait_defer --expect wait_fetch \
    --expect wait_probe --expect wait_fin_samples --expect wait_fin_priced --name "${LMP}q_fin" >> $LOG 2>&1 || PRE_OK=0
  .venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV_L" \
    --expect wait_fin_samples --name "T108's rule env (must NOT sample finished loads: the correction is the only difference)" >> $LOG 2>&1 && PRE_OK=0
fi
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "controls (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MINRET_ENV" \
  --expect wait_decisions --name "K arms (LMCache's knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
KSEEN=$(kread "$MINRET_ENV"); KNEVER=$(kread "$NEVER_ENV"); KDEF=$(kread "LMCACHE_CHUNK_SIZE=256")
say "  LMCache reads min_retrieve_tokens=$KSEEN under the K env (want $K_TOKENS), $KNEVER under the never-load env (want $NEVER_TOKENS) and $KDEF without either (want 0)"
[ "$KSEEN" = "$K_TOKENS" ] && [ "$KNEVER" = "$NEVER_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- the corrected rule is not reachable (or a control carries it), or LMCache does not read a threshold."
  echo "=== T110 NOT RUN: a treatment is not reachable, or a control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: mode $T110_MODE envs verified; LMCache reads K=$K_TOKENS / never=$NEVER_TOKENS from the env and 0 otherwise"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t110-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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



if [ "$T110_MODE" = A ]; then
  phase_llama
  lm_run ${LMP}l_minret    1 "$MINRET_ENV"
  lm_run ${LMP}l_fin       1 "$FIN_ENV_L"
  phase_qwen
  lm_run ${LMP}q_disk      1 "$CTRL_ENV"
  lm_run ${LMP}q_fin       1 "$FIN_ENV_Q"
  ARMS="${LMP}l_minret ${LMP}l_fin ${LMP}q_disk ${LMP}q_fin"
else
  phase_llama
  lm_run ${LMP}l_minret    1 "$MINRET_ENV"
  lm_run ${LMP}l_never     1 "$NEVER_ENV"
  ARMS="${LMP}l_minret ${LMP}l_never"
fi

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
WOK=1
L="logs/serve_lmcache_${LMP}l_minret.log"
NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION) ACTIVE' "$L" 2>/dev/null); SK=$(grep -c 'skip retrieve' "$L" 2>/dev/null)
say "  K arm ${LMP}l_minret: min_retrieve_tokens=$(kconf "$L") (MUST be $K_TOKENS), skip lines=${SK:-0} (MUST be > 0), our banners=${NB:-0} (MUST be 0)"
[ "$(kconf "$L")" = "$K_TOKENS" ] && [ "${SK:-0}" -gt 0 ] && [ "${NB:-0}" = 0 ] || WOK=0
if [ "$T110_MODE" = A ]; then
  L="logs/serve_lmcache_${LMP}q_disk.log"
  NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION) ACTIVE' "$L" 2>/dev/null)
  say "  control ${LMP}q_disk: treatment banners=${NB:-0} (MUST be 0), min_retrieve_tokens=$(kconf "$L") (MUST be 0)"
  [ "${NB:-0}" = 0 ] && [ "$(kconf "$L")" = 0 ] || WOK=0
  for A in ${LMP}l_fin ${LMP}q_fin; do
    L="logs/serve_lmcache_${A}.log"; FB=$(grep -c 'FINISHED-LOAD WAIT ACTIVE' "$L" 2>/dev/null); PB=$(grep -c 'WAIT RULE PROBE ACTIVE' "$L" 2>/dev/null)
    say "  corrected rule $A: fin banner=${FB:-0} probe banner=${PB:-0} decisions=$(wstat wait_decisions "$L") defer=$(wstat wait_defer "$L") fetch=$(wstat wait_fetch "$L") probes=$(wstat wait_probe "$L") fin_samples=$(wstat wait_fin_samples "$L") fin_priced=$(wstat wait_fin_priced "$L") fin_wait_ms(max)=$(wstat wait_fin_wait_ms "$L") min_retrieve_tokens=$(kconf "$L") (MUST be 0)"
    [ "${FB:-0}" -gt 0 ] && [ "${PB:-0}" -gt 0 ] && [ "$(wstat wait_fin_samples "$L")" -gt 0 ] 2>/dev/null && [ "$(kconf "$L")" = 0 ] || WOK=0
  done
else
  L="logs/serve_lmcache_${LMP}l_never.log"
  NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION) ACTIVE' "$L" 2>/dev/null); SK=$(grep -c 'skip retrieve' "$L" 2>/dev/null)
  say "  never-load arm ${LMP}l_never: min_retrieve_tokens=$(kconf "$L") (MUST be $NEVER_TOKENS), skip lines=${SK:-0} (MUST be > 0), our banners=${NB:-0} (MUST be 0)"
  [ "$(kconf "$L")" = "$NEVER_TOKENS" ] && [ "${SK:-0}" -gt 0 ] && [ "${NB:-0}" = 0 ] || WOK=0
fi
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python tools/t110_analysis.py "$LMP" --mode "$T110_MODE" >> $LOG 2>&1
  if [ "$T110_MODE" = A ]; then
    .venv/bin/python tools/wait_arm_trace.py ${LMP}l_minret ${LMP}l_fin ${LMP}q_disk ${LMP}q_fin >> $LOG 2>&1
    PAIRS="${LMP}l_minret:${LMP}l_fin ${LMP}q_disk:${LMP}q_fin"
  else
    PAIRS="${LMP}l_minret:${LMP}l_never"
  fi
  for P in $PAIRS; do
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/${P%%:*}.json" "results/prefetch_ceiling/${P##*:}.json" >> $LOG 2>&1
  done
  echo "=== T110 COMPLETE mode $T110_MODE ($ARMS) ===" >> $LOG
else
  echo "=== T110 FAILED: an arm did not bank, the corrected rule never sampled a finished load (or a control carried a treatment), or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t110_finished_wait $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
