#!/bin/bash
# T115 -- THE SSD TERM UNDER THE SAME LOADS: disk on, timers on (2026-09-23, chained behind T114's FINISHED marker).
#
# WHY THIS EXISTS. T114 leaves "time from SSD" blank by design (CPU tier only, so R and Q cannot confound the GPU side). This fills
# the last column of the five-term table: the SSD term, measured in-run, under the two loads that bracket the banked configuration,
# with the level split T113 makes possible (a load typed as disk / cpu-only / mixed, and its wall time). Three families, all with the
# disk ON and the timers ON:
#
#     arm                 model   treatment                          what it isolates
#     <sfx>q_s8b4         qwen    LMCache as shipped                 the SSD term where the tier pays (T53): the anchor load
#     <sfx>q_s32b4        qwen    LMCache as shipped                 the same, under the deep-waiting load
#     <sfx>lk_s8b4        llama   LMCACHE_MIN_RETRIEVE_TOKENS=4096   LMCache's own threshold, T108's winner: the bar our rule ties
#     <sfx>lk_s32b4       llama   the same                           ... under the deep-waiting load
#     <sfx>lr_s8b4        llama   the corrected rule (T110's fin)    our rule with the finished-load wait + probe, beside the bar
#     <sfx>lr_s32b4       llama   the same                           ... under the deep-waiting load
#
# THE LOAD AXIS, corrected 09-23 before this was built. The registration said "concurrency 8 and 16"; the T123 pilot showed that
# axis is dead on this harness (--concurrency 16 duplicated 8 to within 15 ms: the schedule caps in-flight per request index). So
# the two loads are the SCHEDULE'S: stoch_a (mean 6.9 offered, peak 8 -- every banked LMCache arm's load) and stoch_a_w32 (27.6,
# peak 32 -- where T114 measured the waiting term at its largest), both at B=4 so every arm here is comparable to T110's banked
# arms and to T114's s8b4 / s32b4 cells. B is not swept again: T114 already characterised it on the CPU tier.
#
# PRE-REGISTERED (data/task_queue.json T115). VALID iff every arm banks with verdict PASS and hit tokens > 0; the timer counters move
# on every arm; the ttft feed joins 1:1; the treatment preflight passes (the corrected rule decides, probes and samples finished
# loads under its env; the K arms and the controls do NOT decide; LMCache reads min_retrieve_tokens from the variable we set); no
# drive-keeper ABORT and no Errno 28 in any serve log. Every wait arm is read with tools/wait_arm_trace.py BEFORE its TTFT (T108).
# DELIVERABLE: the SSD column of the table -- per load family, the level-typed count and the wall split (disk read / queued inside
# LMCache / copy to GPU) -- and the K-vs-rule pair under both loads. PREDICTIONS, registered before the run:
#   (a) the SSD term is the one term whose TAIL moves with load: p90 of a typed disk load grows from s8b4 to s32b4 while its
#       median does not (T110 measured median 0.39 s against p90 5.84 s under one load);
#   (b) t_dec stays under 10 ms in every arm with the disk on -- the decision must not get slower because the backend is slower;
#   (c) the corrected rule ties or beats K=4096 under BOTH loads (T110: a tie at the anchor load, -90 +/- 91), and the gap, if any,
#       is in the tail (P95), not the median.
#
# STAMPING. Every treatment variable reaches the CLIENT's env as well as the engine's, because the client writes provenance: this
# is the defect T114 carried (RLKV_TERM_TIMERS reached the engine only, so a timed arm and its timers-off control stamped
# identically) and the one T110 carried before it (LMCACHE_MIN_RETRIEVE_TOKENS reached the engine only). Here $EXTRA is on both.
#
# Machinery is scripts/t114_gpu_load_sweep.sh's VERBATIM except the unit name, the disk flag, the treatment env on the client and
# the arm set (tests/test_t115_ssd_term.py diffs it).
#
#   usage: scripts/t115_ssd_term.sh <llama|qwen> [suffix]
PHASE=${1:?llama|qwen}; SUFFIX=${2:-s1}    # arms carry the phase letter themselves (q_ / lk_ / lr_); the LOG carries it too
case "$PHASE" in llama|qwen) ;; *) echo "phase must be llama or qwen"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t115_ssd_term_${SUFFIX}${PHASE:0:1}_chain.log; LOCK=logs/.t115_ssd_term_${SUFFIX}${PHASE:0:1}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t115 chain holds $LOCK"; exit 1; }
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

CTRL_ENV=""                       # LMCache as shipped; the timers are added per arm below
TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only: no cap, no rule, no admission (T113); ON in every T115 arm
PROBE_S=60                         # T109's staleness window, unchanged since T110
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"       # LMCache's OWN knob (T108's winner); no hook of ours decides in this arm
WAIT_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L"
FIN_ENV_L="$WAIT_ENV_L RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S RLKV_LMCACHE_WAIT_FINISHED=1"   # T110's corrected rule, byte for byte
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w32; do
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing -- T113's merge carries the higher levels"; exit 1; }
done
.venv/bin/python3 -c "import sys; sys.path.insert(0,'lmcache_hook'); import rlkv_lmcache_gate as G; sys.exit(0 if hasattr(G,'install_term_timers') else 1)" \
  || { say "ABORT: the term timers are not on this tree -- T113 has not merged yet"; exit 1; }
# TREATMENT PREFLIGHT (no engine, no writes), T110's, because the arms are T110's: the corrected rule must decide, probe AND
# sample finished loads under its env; the controls and the K arms must NOT decide; LMCache must READ the threshold we set.
PRE_OK=1
kread() { env $1 LMCACHE_LOCAL_CPU=True .venv_lmcache/bin/python -c "import logging; logging.disable(logging.CRITICAL); from lmcache.v1.config import LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)" 2>/dev/null | tail -1; }
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$FIN_ENV_L" --expect wait_decisions --expect wait_defer --expect wait_fetch \
  --expect wait_probe --expect wait_fin_samples --expect wait_fin_priced --name "${LMP}lr (the corrected rule)" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "controls with the timers (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MINRET_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "K arms (LMCache's knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
KSEEN=$(kread "$MINRET_ENV"); KDEF=$(kread "LMCACHE_CHUNK_SIZE=256")
say "  LMCache reads min_retrieve_tokens=$KSEEN under the K env (want $K_TOKENS) and $KDEF without it (want 0)"
[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
say "treatment preflight PASSED"
say "T115 SSD term | phase=$PHASE | two loads {stoch_a, stoch_a_w32} at B=4, disk ON, timers ON; llama: K=$K_TOKENS beside the corrected rule; qwen: as shipped"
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
    PYTHONPATH="$PWD/lmcache_hook" $EXTRA \
    $( [ "$DISK" = "1" ] && echo "LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB" ) \
    nohup systemd-run --user --scope --quiet --unit=rlkv-t115-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
  MAX_NUM_SEQS=$MNS TENSOR_PARALLEL=$TP CONCURRENCY=$CONC_CAP $EXTRA \
  .venv/bin/python3 "${B}ient.py" --requests "$WORKLOAD" \
    --base http://localhost:$LM_PORT --model "$MODEL" --rate 0.10 --burst 1 --concurrency $CONC_CAP --label lmcache --limit $LM_REQS \
    --out "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM client exit $? (cached_kB=$(awk '/^Cached:/{print $2}' /proc/meminfo) thermal_after: $(thermal))"
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  curl -s --max-time 30 "http://localhost:$LM_PORT/metrics" > "logs/metrics_${ARM}.prom" 2>/dev/null; say "  metrics snapshot: $(grep -c "^vllm:" "logs/metrics_${ARM}.prom" 2>/dev/null) vllm series -> logs/metrics_${ARM}.prom"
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


phase_$PHASE
#        arm                    disk  env                          schedule       B
run_cell() { MNS=$2; SCHED=$3; lm_run "$1" 1 "$4"; }
if [ "$PHASE" = qwen ]; then
  run_cell ${LMP}q_s8b4    4 stoch_a     "$TIMERS_ENV"
  run_cell ${LMP}q_s32b4   4 stoch_a_w32 "$TIMERS_ENV"
  ARMS="${LMP}q_s8b4 ${LMP}q_s32b4"; RULE_ARMS=""
else
  run_cell ${LMP}lk_s8b4   4 stoch_a     "$TIMERS_ENV $MINRET_ENV"
  run_cell ${LMP}lr_s8b4   4 stoch_a     "$TIMERS_ENV $FIN_ENV_L"
  run_cell ${LMP}lk_s32b4  4 stoch_a_w32 "$TIMERS_ENV $MINRET_ENV"
  run_cell ${LMP}lr_s32b4  4 stoch_a_w32 "$TIMERS_ENV $FIN_ENV_L"
  ARMS="${LMP}lk_s8b4 ${LMP}lr_s8b4 ${LMP}lk_s32b4 ${LMP}lr_s32b4"; RULE_ARMS="${LMP}lr_s8b4 ${LMP}lr_s32b4"
fi

# ---------------------------------------------------------------- verify-by-effect, the traces, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), INERT=$(grep -c 'TERM TIMERS INERT' "$SL" 2>/dev/null) (MUST be 0), lookups timed=$(wstat term_lookup_calls "$SL"), loads typed disk=$(wstat term_load_disk "$SL") cpu-only=$(wstat term_load_cpu_only "$SL") mixed=$(wstat term_load_mixed "$SL"), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000)"
  case "$ARM" in
    *lk_*) say "    K arm: min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), our banners=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)";;
    *lr_*) say "    corrected rule: fin banner=$(grep -c 'WAIT_FINISHED' "$SL" 2>/dev/null) decisions=$(wstat wait_decisions "$SL") defer=$(wstat wait_defer "$SL") fetch=$(wstat wait_fetch "$SL") probes=$(wstat wait_probe "$SL") fin_samples=$(wstat wait_fin_samples "$SL") fin_priced=$(wstat wait_fin_priced "$SL") min_retrieve_tokens=$(kconf "$SL") (MUST be 0)";;
    *)     say "    control: treatment banners=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), min_retrieve_tokens=$(kconf "$SL") (MUST be 0)";;
  esac
done
if [ -n "$RULE_ARMS" ]; then
  say "wait-arm traces (T108: a wait arm is READ before its TTFT is)"
  .venv/bin/python tools/wait_arm_trace.py $RULE_ARMS >> $LOG 2>&1 || say "  wait_arm_trace failed -- the rule arms are NOT to be read by their TTFT until it runs"
fi
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t115_analysis.py "$LMP" --phase "$PHASE" >> $LOG 2>&1 || say "analysis PENDING -- tools/t115_analysis.py is written 09-24 morning; until then the SSD column is read from the term counters above and tools/prefill_under_load.py, never from the Retrieved lines (T112: Qwen's SSD loads are a 3:1 blend with DRAM hits)"
echo "=== T115 COMPLETE $PHASE ($ARMS) ===" >> $LOG
