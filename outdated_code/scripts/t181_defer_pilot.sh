#!/bin/bash
# T181 -- THE MEASURED DEFER, THE PILOT (2026-10-19; the user: "yes, queue the pilot after T180"). T170's design as proposed in
# docs/notes/t170_measured_defer_2026-10-17.md, now registered (docs/notes/t181_defer_pilot_2026-10-19.md): Llama-2 at the busy
# load, five arms, the rule deciding (no coin), disk on, the page cache evicted, our copy, 1,000 requests per arm:
#
#     <sfx>ln_s8b4   never-load (LMCache's own threshold at the context): the best fixed policy on Llama-2, the bar
#     <sfx>lp_s8b4   the rule + T150's preload at arrival, read 2 chunks at a time, no stop
#     <sfx>lb_s8b4   the same + stop at admission (SGLang's best_effort)
#     <sfx>lt_s8b4   the same + stop + SGLang's fixed timeout (min(30, 2.0 + 0.1 x tokens / 1024) s since arrival)
#     <sfx>ld_s8b4   the same + stop + the measured defer (ours)
#
# Machinery is scripts/t170_defer_smoke.sh's VERBATIM except the named lines (tests/test_t181_defer_pilot.py diffs it): the arm kinds
# and their env, the timeout mode's banner in the preflight, the per-arm checks, the names, the reading.
#
#   usage: scripts/t181_defer_pilot.sh llama <suffix> [forward|reverse]
PHASE=${1:?llama}; SUFFIX=${2:?suffix, e.g. p1}; ORDER=${3:-forward}
case "$PHASE" in llama) ;; *) echo "phase must be llama (the pilot is registered on Llama-2 only)"; exit 2;; esac
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t181_defer_pilot_${SUFFIX}${PHASE:0:1}_chain.log; LOCK=logs/.t181_defer_pilot_${SUFFIX}${PHASE:0:1}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t181 chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
EV_PID=""
trap 'restore_profile; [ -n "$EV_PID" ] && kill "$EV_PID" 2>/dev/null; rmdir "$LOCK" 2>/dev/null' EXIT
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
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); the tier's files are EVICTED from the page cache per arm (tools/pagecache_evictor.py) -- device_reads records block-layer bytes per arm"
# THE TREATMENT (T145): every tier file is kept out of the page cache, so a "disk" load reads the device. Checked here on the
# tier's own directory before any arm: files of its own, evicted the evictor's way, read back from the device.
mkdir -p "$LM_DISK_DIR"
SELF=$(.venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --selftest 2>&1 | tail -1)
case "$SELF" in "PAGECACHE SELFTEST OK"*) say "$SELF";; *) say "ABORT: the evictor cannot get a file out of the page cache on $LM_DISK_DIR -- every load would be a memory copy: $SELF"; exit 1;; esac
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
PORT=8070
LM_CPU_GB=24; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve     # 24 GB per rank in ALL arms (T146: 16); see the header
PREFILL_US_L=300           # Llama-2: the rule's fallback before its first sample, as in T118
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; }
K_TOKENS=8192              # NEVER LOAD: the context (--max-model-len 8192); no hit reaches it (T146's never-load arm)

TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only, as in every T118 arm
MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T117: the decision, in the scheduler; ties load less
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"       # LMCache's OWN knob above every hit; nothing of ours decides in that arm
PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"   # T150: the pilot
LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165 RLKV_FUSED_COPY_FIX=1"   # T165: every hit loaded at admission, on the fixed copy
DEFER_ENV="RLKV_PREFETCH_READ_BATCH=2 RLKV_PREFETCH_STOP_AT_ADMISSION=1 RLKV_PREFETCH_DEFER=measured RLKV_FUSED_COPY_FIX=1"   # T170: the treatment (arm d)
BATCH_ENV="RLKV_PREFETCH_READ_BATCH=2 RLKV_FUSED_COPY_FIX=1"                                                               # T181: arm p (preload alone, read in batches)
STOP_ENV="RLKV_PREFETCH_READ_BATCH=2 RLKV_PREFETCH_STOP_AT_ADMISSION=1 RLKV_FUSED_COPY_FIX=1"                                 # T181: arm b (SGLang's best_effort)
TIMEOUT_ENV="RLKV_PREFETCH_READ_BATCH=2 RLKV_PREFETCH_STOP_AT_ADMISSION=1 RLKV_PREFETCH_DEFER=timeout RLKV_FUSED_COPY_FIX=1"   # T181: arm t (SGLang's default timeout)
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w32; do
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing"; exit 1; }
done
[ -s "data/workload/hiloc4800L/requests.jsonl" ] || { say "ABORT: data/workload/hiloc4800L/requests.jsonl is missing"; exit 1; }
# TREATMENT PREFLIGHT (no engine, no writes). The worker env must measure finished loads and must NOT decide (measure mode); the
# scheduler side must install the rule, and the prefetch must install under the rule AND refuse without it; the never-load arm's
# threshold must be read by LMCache; the rule alone must not prefetch.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_fin_samples --name "${LMP} worker (measure mode must sample finished loads)" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_decisions --name "${LMP} worker (measure mode must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
BANNERS=$(env $RULE_ENV $PREFETCH_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); PF_BANNER=$(echo "$BANNERS" | grep -c "PREFETCH AT ARRIVAL ACTIVE")
NOPF=$(env $RULE_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL")
INERT=$(env $PREFETCH_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH AT ARRIVAL INERT")
kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }
KSEEN=$(kread "$MINRET_ENV")
say "  rule banner $SCHED_BANNER (want >= 1), prefetch banner under the rule $PF_BANNER (want >= 1), prefetch lines under the rule alone $NOPF (want 0), INERT banner without the rule $INERT (want >= 1), min_retrieve_tokens under the K env $KSEEN (want $K_TOKENS)"
[ "${SCHED_BANNER:-0}" -ge 1 ] || PRE_OK=0
[ "${PF_BANNER:-0}" -ge 1 ] || PRE_OK=0
[ "${NOPF:-0}" = 0 ] || PRE_OK=0
[ "${INERT:-0}" -ge 1 ] || PRE_OK=0
[ "$KSEEN" = "$K_TOKENS" ] || PRE_OK=0
DFB=$(env $RULE_ENV $PREFETCH_ENV $DEFER_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
DF_BANNER=$(echo "$DFB" | grep -c "PREFETCH DEFER ACTIVE mode=measured"); RB_BANNER=$(echo "$DFB" | grep -c "PREFETCH READ BATCHES ACTIVE k=2 stop_at_admission=1")
DF_INERT=$(env $RULE_ENV $DEFER_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH DEFER INERT")
say "  T170: defer banner $DF_BANNER (want 1), read-batch banner $RB_BANNER (want 1), INERT banner without the preload $DF_INERT (want >= 1)"
[ "${DF_BANNER:-0}" = 1 ] || PRE_OK=0
[ "${RB_BANNER:-0}" = 1 ] || PRE_OK=0
[ "${DF_INERT:-0}" -ge 1 ] || PRE_OK=0
TO_BANNER=$(env $RULE_ENV $PREFETCH_ENV $TIMEOUT_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH DEFER ACTIVE mode=timeout")
say "  T181: timeout-mode banner $TO_BANNER (want 1)"
[ "${TO_BANNER:-0}" = 1 ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
say "treatment preflight PASSED"
say "T181 the measured defer, the pilot | phase=$PHASE order=$ORDER | never-load / preload / + stop / + fixed timeout / + measured defer; the rule decides; the busy load, B=4; disk ON, timers ON, the fixed copy, every load read from the device (the evictor); CPU tier $LM_CPU_GB GB per rank in every arm"
say "  disk=1 (LM_DISK_GB per phase); requests per arm: 400; --concurrency is a CAP of $CONC_CAP, the schedule is the load"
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
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "logs/pagecache_evictor_${ARM}.log"
  # T145: the evictor runs for the whole arm -- started after the tier is cleared and before the engine, killed on every way out
  nice -n 10 .venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --period 1 --settle 1.5 --log "logs/pagecache_evictor_${ARM}.log" > /dev/null 2>&1 &
  EV_PID=$!
  local SL=logs/serve_lmcache_${ARM}.log; local TH0; TH0=$(thermal)
  say "=== $ARM START (lmcache $LMV, disk=$DISK, tier=$LM_DISK_DIR nvme=$(temps) thermal_before: $TH0 cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo)) ==="
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=$ARM $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t170-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
  grep -q "Application startup complete" "$SL" || { tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1; kill "$EV_PID" 2>/dev/null; EV_PID=""; return 7; }
  say "$ARM engine up"
  ( LAST=-1; ST=0
    EDONE=0; for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      NEXT=$(( (N / 300) * 300 ))
      if [ "${N:-0}" -ge 300 ] && [ "$NEXT" -gt "$EDONE" ]; then EDONE=$NEXT
        .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$EDONE" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        # T145, verify by effect: by 300 requests the tier has files and the evictor must have dropped some of them
        grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null || { say "  EVICTOR NOT EVICTING on $ARM at $EDONE requests -- ending the arm (no retry)"; touch "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; }
        # T165, verify by effect: the fused-copy fix (T163) must be installed in this engine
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
  say "  page cache: $(.venv/bin/python3 tools/pagecache_evictor.py "$LM_DISK_DIR" --verify 2>&1 | tail -1); evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null)"
  kill "$EV_PID" 2>/dev/null; EV_PID=""
  curl -s --max-time 30 "http://localhost:$LM_PORT/metrics" > "logs/metrics_${ARM}.prom" 2>/dev/null; say "  metrics snapshot: $(grep -c "^vllm:" "logs/metrics_${ARM}.prom" 2>/dev/null) vllm series -> logs/metrics_${ARM}.prom"
  kill $WD 2>/dev/null; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown
  # T132 (09-30): the last check runs on the FINISHED arm. T131's Qwen rule arm passed at 300, its estimate left the band at request 752, the
  # client ended before the in-run check at 900, and the check that then failed was ignored -- the arm was banked. Now it is not.  # T132
  N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); [ "${N:-0}" -ge 300 ] && { .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$N" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at the end ($N requests) -- not banked"; touch "logs/.effect_fail_${ARM}"; }; }  # T132
  grep -q "PAGECACHE EVICTOR ACTIVE" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null && grep -qE "total_files=[1-9]" "logs/pagecache_evictor_${ARM}.log" 2>/dev/null \
    || { say "  $ARM: the page-cache evictor did not evict -- its loads may be memory copies; not banked"; touch "logs/.effect_fail_${ARM}"; }
  grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  $ARM: the fused-copy fix was not active -- not banked"; touch "logs/.effect_fail_${ARM}"; }  # T165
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
# RLKV_T165_CELLS names the cells to run (a smoke: one cell alone); unset = every cell
run_cell() { MNS=$2; SCHED=$3; WORKLOAD=$PWD/data/workload/$4/requests.jsonl; LM_REQS=$6
  if [ -n "${RLKV_T165_CELLS:-}" ]; then case " $RLKV_T165_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T165_CELLS=$RLKV_T165_CELLS)"; return 0;; esac; fi
  say "cell $1: B=$2 load=$3 workload=$4 requests=$6 kind=$7"
  lm_run "$1" 1 "$5"; }
ENV_N="$TIMERS_ENV $MINRET_ENV RLKV_FUSED_COPY_FIX=1"; ENV_P="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PREFETCH_ENV $BATCH_ENV"
ENV_B="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PREFETCH_ENV $STOP_ENV"; ENV_T="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PREFETCH_ENV $TIMEOUT_ENV"
ENV_D="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PREFETCH_ENV $DEFER_ENV"
LIST="${LMP}ln_s8b4|4|stoch_a|hiloc4800L|1000|N ${LMP}lp_s8b4|4|stoch_a|hiloc4800L|1000|P ${LMP}lb_s8b4|4|stoch_a|hiloc4800L|1000|B ${LMP}lt_s8b4|4|stoch_a|hiloc4800L|1000|T ${LMP}ld_s8b4|4|stoch_a|hiloc4800L|1000|D"
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM MB LD WL NREQ KIND <<< "$C"
  case "$KIND" in N) E="$ENV_N";; P) E="$ENV_P";; B) E="$ENV_B";; T) E="$ENV_T";; D) E="$ENV_D";; esac
  run_cell "$ARM" "$MB" "$LD" "$WL" "$E" "$NREQ" "$KIND"; ARMS="$ARMS $ARM"
done
# ---------------------------------------------------------------- verify-by-effect per arm, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), CPU reads=$(wstat term_cpu_reads "$SL"), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000), evictor: $(tail -1 "logs/pagecache_evictor_${ARM}.log" 2>/dev/null | cut -c1-80)"
  case "$ARM" in
    *ln_*) say "    NEVER-LOAD: min_retrieve_tokens=$(grep -oE \"'min_retrieve_tokens': [0-9]+\" "$SL" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1) (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), prefetch lines=$(grep -c 'PREFETCH AT ARRIVAL' "$SL" 2>/dev/null) (MUST be 0), fix banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1)";;
    *lp_*|*lb_*) say "    PRELOAD (${ARM#*l}): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) read-batch banner=$(grep -c 'PREFETCH READ BATCHES ACTIVE k=2' "$SL" 2>/dev/null) (MUST be >= 1) defer banners=$(grep -c 'PREFETCH DEFER ACTIVE' "$SL" 2>/dev/null) (MUST be 0) stopped=$(wstat pf_stopped "$SL") fix banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1)";;
    *lt_*|*ld_*) say "    THE DEFER (${ARM#*l}): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) defer banner=$(grep -oE 'PREFETCH DEFER ACTIVE mode=[a-z]+' "$SL" 2>/dev/null | sort -u | tr '\n' ' ') (MUST be one, timeout for t / measured for d) fix banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) deferred=$(wstat df_deferred_reqs "$SL") stopped=$(wstat pf_stopped "$SL") deferred decisions=$(grep -c 'RLKV-DEC .* defers=[1-9]' "$SL" 2>/dev/null)";;
  esac
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/analyze_measured_defer_pilot.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/analyze_measured_defer_pilot.py"
echo "=== T181 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG
