#!/bin/bash
# T217 -- A: MIXED HIT LENGTHS IN ONE RUN, LLAMA-3 AT UP TO 8 (2026-11-03; slide 30's direction 1, the user's night run). Every cell of
# slide 14 has hits of one size, so one fixed policy per model is near-optimal and the rule can only tie it. With documents cut to their
# own budgets (hiloc4800T3M: 132-3,232 tokens a document, hits of 264-6,464 tokens) the break-even hit length (~1,000 tokens on Llama-3:
# the drive's 0.2 s wait against a 60 ms prefill) falls inside the run: a small hit loads slower than it prefills, a large one faster;
# the rule recomputes the small and loads the large, and each fixed policy loses one side. T215's runner verbatim except the named
# lines: the workload, three arms a session, the names, the reading:
#
#     <sfx>tn_s8b4     never-load (LMCache's own threshold above the context; no hook decides)
#     <sfx>tz_s8b4     the rule alone (every term measured at the hit)
#     <sfx>ta_s8b4     LMCache as shipped (loads every hit at admission; our copy fix)
#     <sfx>te_s8b4     the offline-estimate rule, after Mooncake's Algorithm 1 (T215's mode; Llama-3's constants at up to 8) -- added
#                      11-03 before any arm ran (the user: new slides include LMCache's two fixed policies and Mooncake)
#
# PRE-REGISTERED in docs/notes/t217_mixed_hits_2026-11-03.md.
#
#   usage: scripts/t217_mixed_hits.sh llama3m <suffix> [forward|reverse] 8
PHASE=${1:?llama3m}; SUFFIX=${2:?suffix, e.g. i8}; ORDER=${3:-forward}; LOAD=${4:-8}    # T217: Llama-3 on the mixed-length workload
case "$PHASE" in llama3m) ;; *) echo "phase must be llama3m (T217: Llama-3 on hiloc4800T3M, the mixed hit lengths)"; exit 2;; esac
case "$LOAD" in 8) ;; *) echo "load must be 8 (T217: the busy load)"; exit 2;; esac
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t217_mixed_hits_${SUFFIX}${PHASE}${LOAD}_chain.log; LOCK=logs/.t217_mixed_hits_${SUFFIX}${PHASE}${LOAD}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t217 chain holds $LOCK"; exit 1; }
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
K_TOKENS=8192              # NEVER LOAD: the context (--max-model-len 8192); no hit reaches it (T110's never-load bound)
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl; }
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl; }
phase_llama3() { MODEL=$PWD/models/llama-3-8b-hf; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800T3L/requests.jsonl; }   # T142's
phase_llama3m() { phase_llama3; WORKLOAD=$PWD/data/workload/hiloc4800T3M/requests.jsonl; }   # T217: the mixed-length cut of the same requests (tools/ctx_workloads.py --mixed 128:3328)

CTRL_ENV=""                       # LMCache as shipped; the timers are added per arm below
TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only: no cap, no rule, no admission (T113); ON in every T115 arm
PROBE_S=60                         # T109's staleness window, unchanged since T110
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"       # LMCache's OWN knob (T108's winner); no hook of ours decides in this arm
MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"   # no probe knob: a probe re-measures a DECLINING rule, and measure mode declines nothing (09-24 smoke: PROBE INERT)
MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_WAIT_FINISHED=1"   # no probe knob: a probe re-measures a DECLINING rule, and measure mode declines nothing (09-24 smoke: PROBE INERT)
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T117: the decision, in the scheduler; ties load less
FIX_ENV="RLKV_FUSED_COPY_FIX=1"                                                  # T167: T163's copy, in EVERY arm
PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"   # T185: T150's preload at arrival, as T179's tf arm ran it
F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.25 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=full RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1"   # T187: T186's v3 env with the FULL promotion rate and whole hits only
O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8 RLKV_PREFETCH_OUTCOME_N=20 RLKV_PREFETCH_OUTCOME_EXPLORE=8"   # T193: T187's timing choice + the outcome gate
W_ENV="${O_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"   # T199: T193's timing choice with the plain preload's pin
case "$W_ENV" in *RLKV_PREFETCH_PIN_FRAC=0.5*) ;; *) echo "T199: the wide pin did not land in W_ENV"; exit 2;; esac   # T193: T187's timing choice + the outcome gate
case "$PHASE-$LOAD" in   # T215: fitted BEFORE the run from the banked rule runs of the same cell (slides/11092026/data/breakdown14.json, two-run means of p and R_S)
  llama-8)   OFF_C="RLKV_SCHED_OFFLINE_P_US=282 RLKV_SCHED_OFFLINE_RS_MBPS=2530";;
  llama-32)  OFF_C="RLKV_SCHED_OFFLINE_P_US=277 RLKV_SCHED_OFFLINE_RS_MBPS=3307";;
  qwen-8)    OFF_C="RLKV_SCHED_OFFLINE_P_US=268 RLKV_SCHED_OFFLINE_RS_MBPS=11786";;
  qwen-32)   OFF_C="RLKV_SCHED_OFFLINE_P_US=271 RLKV_SCHED_OFFLINE_RS_MBPS=9458";;
  llama3-8)  OFF_C="RLKV_SCHED_OFFLINE_P_US=251 RLKV_SCHED_OFFLINE_RS_MBPS=3503";;
  llama3-32) OFF_C="RLKV_SCHED_OFFLINE_P_US=238 RLKV_SCHED_OFFLINE_RS_MBPS=3461";;
  llama3m-8) OFF_C="RLKV_SCHED_OFFLINE_P_US=251 RLKV_SCHED_OFFLINE_RS_MBPS=3503";;   # T217: Llama-3 at up to 8, fitted on the uniform workload (the estimate knows nothing of the mix)
esac
OFF_ENV="RLKV_SCHED_OFFLINE=1 $OFF_C RLKV_SCHED_OFFLINE_WS_MS=0 RLKV_SCHED_OFFLINE_T0_MS=60 RLKV_SCHED_OFFLINE_RC_MBPS=0"   # T215: no queue term (Mooncake's transfer estimate has none); T195's quiet fixed cost 60 ms; the CPU part at the host link
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w32; do   # T215: up to 8 and up to 32 offered (slide 14's two rows)
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing -- T113's merge carries the higher levels"; exit 1; }
done
.venv/bin/python3 -c "import sys; sys.path.insert(0,'lmcache_hook'); import rlkv_lmcache_gate as G; sys.exit(0 if hasattr(G,'install_term_timers') else 1)" \
  || { say "ABORT: the term timers are not on this tree -- T113 has not merged yet"; exit 1; }
# TREATMENT PREFLIGHT (no engine, no writes). The rule arm's WORKER env must measure finished loads and must NOT decide (measure
# mode); its SCHEDULER side must install and say so; the controls and the K arms must not decide; LMCache must READ the threshold.
PRE_OK=1
kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_fin_samples --name "${LMP}lz worker (measure mode must sample finished loads)" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_decisions --name "${LMP}lz worker (measure mode must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
SCHED_BANNER=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED RULE ACTIVE")
[ "${SCHED_BANNER:-0}" -ge 1 ] || { say "  scheduler-side install did not announce itself under the rule env (banner count ${SCHED_BANNER:-0})"; PRE_OK=0; }
OFF_BANNER=$(env $RULE_ENV $OFF_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED OFFLINE ESTIMATE ACTIVE")
NOOFF=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "OFFLINE ESTIMATE")
say "  T215: offline-estimate banner under its env $OFF_BANNER (want >= 1), under the rule alone $NOOFF (want 0); constants: $OFF_C"; [ "${OFF_BANNER:-0}" -ge 1 ] && [ "${NOOFF:-0}" = 0 ] || PRE_OK=0
PF_BANNER=$(env $RULE_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=${LM_CPU_GB:-24} PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL ACTIVE")
NOPF=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL")
INERT=$(env $PREFETCH_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL INERT")
say "  T185: prefetch banner under the rule $PF_BANNER (want >= 1), prefetch lines under the rule alone $NOPF (want 0), INERT banner without the rule $INERT (want >= 1)"
[ "${PF_BANNER:-0}" -ge 1 ] && [ "${NOPF:-0}" = 0 ] && [ "${INERT:-0}" -ge 1 ] || PRE_OK=0
FB=$(env $RULE_ENV $F_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=${LM_CPU_GB:-24} PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
LEV_BANNER=$(echo "$FB" | grep -c "PREFETCH LEVERS ACTIVE"); FULL_BANNER=$(echo "$FB" | grep -c "PREFETCH FULL RATE ACTIVE"); WHOLE_BANNER=$(echo "$FB" | grep -c "PREFETCH WHOLE HIT ACTIVE")
NOFULL=$(env $RULE_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=${LM_CPU_GB:-24} PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH FULL RATE ACTIVE\|PREFETCH WHOLE HIT ACTIVE")
say "  T187: levers banner under the full-rate env $LEV_BANNER (want >= 1), full-rate banner $FULL_BANNER (want >= 1), whole-hit banner $WHOLE_BANNER (want >= 1); either under the plain preload $NOFULL (want 0)"
[ "${LEV_BANNER:-0}" -ge 1 ] && [ "${FULL_BANNER:-0}" -ge 1 ] && [ "${WHOLE_BANNER:-0}" -ge 1 ] && [ "${NOFULL:-0}" = 0 ] || PRE_OK=0
OUT_BANNER=$(env $RULE_ENV $O_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=${LM_CPU_GB:-24} PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=20 explore=1/8")
NOOUT=$(echo "$FB" | grep -c "OUTCOME GATE")   # T193: T187's env must not print it
say "  T193: outcome-gate banner under its env $OUT_BANNER (want >= 1), under T187's env $NOOUT (want 0)"
[ "${OUT_BANNER:-0}" -ge 1 ] && [ "${NOOUT:-0}" = 0 ] || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "controls with the timers (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MINRET_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "K arms (LMCache's knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
KSEEN=$(kread "$MINRET_ENV"); KDEF=$(kread "LMCACHE_CHUNK_SIZE=256")
say "  LMCache reads min_retrieve_tokens=$KSEEN under the K env (want $K_TOKENS) and $KDEF without it (want 0); scheduler-side banner count $SCHED_BANNER (want >= 1)"
[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
say "treatment preflight PASSED"
say "T217 mixed hit lengths in one run | phase=$PHASE order=$ORDER load=$LOAD | up to 8 offered (stoch_a), hiloc4800T3M (documents cut to 132-3,232 tokens each), 1,000 requests, at B=4, disk ON, timers ON, RLKV_FUSED_COPY_FIX=1 in every arm; never-load (n), the rule alone (z), LMCache as shipped (a), the offline-estimate rule after Mooncake (e: $OFF_C); registered before any arm (docs/notes/t217_mixed_hits_2026-11-03.md)"
say "  disk=1 (LM_DISK_GB per phase); requests per arm $LM_REQS; --concurrency is a CAP of $CONC_CAP, the schedule is the load"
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
    PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=$ARM $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t217-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs $MNS --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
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
        # T167, verify by effect: the fused-copy fix (T163) must be installed in this engine
        grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  FUSED COPY FIX NOT ACTIVE on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
      fi
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "  $ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & local WD=$!
  # `env`, not bare assignments: a word that BECOMES an assignment by expansion ($EXTRA -> RLKV_TERM_TIMERS=1) is not an
  # env prefix to bash, it is the COMMAND NAME -- exit 127, twice, on T115's first arm (09-23 13:56). The engine line
  # always went through env; the client line did not.
  env RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=$PWD/data/sched/${SCHED}.json RLKV_CHECKPOINT_EVERY=200 \
  RLKV_TTFT_FEED=$PWD/logs/ttft_feed_${ARM}.jsonl \
  MAX_NUM_SEQS=$MNS TENSOR_PARALLEL=$TP CONCURRENCY=$CONC_CAP RLKV_SCHED_KEY=$ARM $EXTRA \
  .venv/bin/python3 "${B}ient.py" --requests "$WORKLOAD" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency $CONC_CAP --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  curl -s --max-time 30 "http://localhost:$LM_PORT/metrics" > "logs/metrics_${ARM}.prom" 2>/dev/null; say "  metrics snapshot: $(grep -c "^vllm:" "logs/metrics_${ARM}.prom" 2>/dev/null) vllm series -> logs/metrics_${ARM}.prom"
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  # T132 (09-30): the last check runs on the FINISHED arm. T131's Qwen rule arm passed at 300, its estimate left the band at request 752, the
  # client ended before the in-run check at 900, and the check that then failed was ignored -- the arm was banked. Now it is not.  # T132
  N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); [ "${N:-0}" -ge 300 ] && { .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$N" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at the end ($N requests) -- not banked"; touch "logs/.effect_fail_${ARM}"; }; }  # T132
  grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  $ARM: the fused-copy fix was not active -- not banked"; touch "logs/.effect_fail_${ARM}"; }  # T167
  [ -s "results/prefetch_ceiling/${ARM}.json" ]
}
lm_run() { # tag disk_on extra_env
  tools/arm_banked.sh "$1" "$LM_DISK_DIR" && { say "$1 already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for ATTEMPT in 1 2 3; do
    lm_arm "$@" && [ ! -f "logs/.effect_fail_$1" ] && { say "  BANKED $1"; .venv/bin/python3 tools/arm_verdict.py "$1" --lmcache >> $LOG 2>&1 || say "  ARM VERDICT VOID for $1 -- see the lines above; the analysis will refuse the set"; return 0; }
    [ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_$1"; hard_teardown; return 1; }
    say "$1 attempt $ATTEMPT failed; teardown then retry"
    hard_teardown || { say "$1 ABORTING: could not free the GPUs"; return 1; }
  done
  say "$1 GAVE UP after 3 attempts"; return 1
}


phase_$PHASE
run_cell() { MNS=$2; SCHED=$3
  # RLKV_T167_CELLS names the cells to run (a smoke: one cell alone); unset = every cell
  if [ -n "${RLKV_T167_CELLS:-}" ]; then case " $RLKV_T167_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T167_CELLS=$RLKV_T167_CELLS)"; return 0;; esac; fi
  lm_run "$1" 1 "$4"; }
P=t   # T217: Llama-3's arm letter
RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV"   # T217: Llama-3 (the Llama measure env, as T215's llama3 sessions)
#     arm            B  schedule      env
SCHED=stoch_a; [ "$LOAD" = 32 ] && SCHED=stoch_a_w32   # T215: slide 14's busy (up to 8) and overloaded (up to 32) schedules
LIST="${LMP}${P}n_s${LOAD}b4|4|${SCHED}|N ${LMP}${P}z_s${LOAD}b4|4|${SCHED}|Z ${LMP}${P}a_s${LOAD}b4|4|${SCHED}|A ${LMP}${P}e_s${LOAD}b4|4|${SCHED}|E"   # T217: never-load, the rule, as shipped, the offline estimate
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""; RULE_ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM MB LD KIND <<< "$C"
  case "$KIND" in
    N) run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV $FIX_ENV";;
    A) run_cell "$ARM" "$MB" "$LD" "$CTRL_ENV $TIMERS_ENV $FIX_ENV";;
    P) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $PREFETCH_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;
    F) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $F_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;
    O) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $O_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;
    W) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $W_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;   # T199
    E) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $OFF_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;   # T215: the offline-estimate rule
    *) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P"; RULE_ARMS="$RULE_ARMS $ARM";;
  esac
  ARMS="$ARMS $ARM"
done

# ---------------------------------------------------------------- verify-by-effect per family, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), lookups timed=$(wstat term_lookup_calls "$SL"), CPU reads=$(wstat term_cpu_reads "$SL") (MUST be > 0 now), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000)"
  case "$ARM" in
    *w_*) say "    RULE + THE GATED TIMING CHOICE, WIDE PIN (T199): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) full-rate banner=$(grep -c 'PREFETCH FULL RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL") refused=$(wstat pf_skip_outcome "$SL") explored=$(wstat pf_outcome_explore "$SL")";;
    *o_*) say "    RULE + THE GATED TIMING CHOICE (T193): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) full-rate banner=$(grep -c 'PREFETCH FULL RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL") refused=$(wstat pf_skip_outcome "$SL") explored=$(wstat pf_outcome_explore "$SL")";;
    *f_*) say "    RULE + THE TIMING CHOICE AT THE FULL RATE (T187): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) levers banner=$(grep -c 'PREFETCH LEVERS ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) full-rate banner=$(grep -c 'PREFETCH FULL RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) whole-hit banner=$(grep -c 'PREFETCH WHOLE HIT ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) weighed=$(wstat pf_fit_checked "$SL") refused=$(wstat pf_skip_no_fit "$SL") partial=$(wstat pf_skip_partial "$SL") late=$(wstat pf_skip_late "$SL") full_samples=$(wstat pf_full_samples "$SL") full_mbps=$(wstat pf_full_mbps "$SL") promoted=$(wstat pf_promoted_keys "$SL")";;
    *p_*) say "    RULE + PRELOAD: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) promoted=$(wstat pf_promoted_keys "$SL") admitted CPU-resident=$(wstat pf_admit_cpu_only "$SL") decisions=$(wstat sched_decisions "$SL")";;
    *e_*) say "    OFFLINE-ESTIMATE RULE (T215): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) offline banner=$(grep -c 'SCHED OFFLINE ESTIMATE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) decisions=$(wstat sched_decisions "$SL") offline=$(wstat sched_offline_decisions "$SL") (MUST equal decisions) recompute=$(wstat sched_recompute "$SL") cpu=$(wstat sched_cut_cpu "$SL") all=$(wstat sched_load_all "$SL") split_missing=$(wstat sched_split_missing "$SL") live p_us=$(wstat sched_p_us "$SL") (measured, unused) per-lookup lines=$(grep -c '^RLKV-DEC ' "$SL" 2>/dev/null) with the measured terms beside=$(grep -c '^RLKV-DEC .* off=1 ' "$SL" 2>/dev/null) (MUST equal the lines)";;
    *z_*) say "    RULE: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1: the scheduler process) measure banner=$(grep -c 'MEASURE MODE ACTIVE' "$SL" 2>/dev/null) (MUST be > 0: the workers) decisions=$(wstat sched_decisions "$SL") recompute=$(wstat sched_recompute "$SL") cpu=$(wstat sched_cut_cpu "$SL") all=$(wstat sched_load_all "$SL") ties=$(wstat sched_tie "$SL") split_missing=$(wstat sched_split_missing "$SL") p_us=$(wstat sched_p_us "$SL") rule_us_max=$(wstat sched_rule_us_max "$SL") worker_decisions=$(wstat wait_decisions "$SL") (MUST be 0) fin_samples=$(wstat wait_fin_samples "$SL") (MUST be > 0) per-lookup lines=$(grep -c '^RLKV-DEC ' "$SL" 2>/dev/null)";;
    *n_*) say "    NEVER-LOAD arm: min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), sched_decisions=$(wstat sched_decisions "$SL") (MUST be 0 or absent)";;
    *a_*) say "    LMCACHE AS SHIPPED: rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), sched_decisions=$(wstat sched_decisions "$SL") (MUST be 0 or absent), min_retrieve_tokens=$(kconf "$SL") (MUST be 0), fix banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1)";;
    *)     say "    control: rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), sched_decisions=$(wstat sched_decisions "$SL") (MUST be 0 or absent), min_retrieve_tokens=$(kconf "$SL") (MUST be 0)";;
  esac
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t217_analysis.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/t217_analysis.py"
echo "=== T217 COMPLETE $PHASE $SUFFIX $LOAD ($ARMS) ===" >> $LOG
