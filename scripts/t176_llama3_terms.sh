#!/bin/bash
# T176 PARTS B AND C -- LLAMA-3's CPU LOAD AND GPU HIT AT EVERY COLUMN (2026-10-18; the user: "i still want that" -- the full
# five-term table for Llama-3, slide 4.2). The two terms as slide 4 reads them on Llama-2, with the disk OFF (no drive writes):
#   cpu  <sfx>tc_<state>  T164's CPU-load cell: every twin an exact CPU-resident hit (hiloc4800T3G), the prefix cache off, the coin
#                         at 0.5; LMCache's per-request load timed on our copy (RLKV_FUSED_COPY_FIX=1)
#   gpu  <sfx>tg_<state>  T158 / T159 / T160's GPU-hit cell: never-load, the prefix cache on, the twins' hit share 0.5
#                         (hiloc4800T3Gh50), the admit log, read after each request's wait
# at idle (light_p15), light (light_p8), busy (stoch_a), overloaded (stoch_a_w32) at B = 4 and a batch of 8 (stoch_a_w32, B = 8).
#
# Machinery is scripts/t164_cpu_row_fixed.sh's VERBATIM except the named lines (tests/test_t176_llama3_terms.py diffs it): the phase
# (llama3 only, its arm letter t), both terms, Llama-3's twin workloads, the fix in the gpu arms' env too (the end-of-arm check reads
# its banner on every arm; a never-load arm loads nothing through it), the cells per term, the names, the reading.
# PRE-REGISTERED in docs/notes/t176_llama3_five_terms_2026-10-18.md.
#
#   usage: scripts/t176_llama3_terms.sh llama3 <cpu|gpu> <suffix> <seed> [forward|reverse]
PHASE=${1:?llama3}; TERM=${2:?gpu|cpu}; SUFFIX=${3:?suffix, e.g. e9}; SEED=${4:?coin seed, e.g. 661}; ORDER=${5:-forward}
case "$PHASE" in llama3) ;; *) echo "phase must be llama3"; exit 2;; esac
case "$TERM" in cpu|gpu) ;; *) echo "the term is cpu or gpu"; exit 2;; esac
P=t; T=${TERM:0:1}   # T176: Llama-3's arm letter
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t176_terms_${SUFFIX}${P}${T}_chain.log; LOCK=logs/.t176_terms_${SUFFIX}${P}${T}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t176 chain holds $LOCK"; exit 1; }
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

CTRL_ENV=""                       # LMCache as shipped; the timers are added per arm below
TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only: no cap, no rule, no admission (T113); ON in every T115 arm
PROBE_S=60                         # T109's staleness window, unchanged since T110
MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"       # LMCache's OWN knob (T108's winner); no hook of ours decides in this arm
MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"   # no probe knob: a probe re-measures a DECLINING rule, and measure mode declines nothing (09-24 smoke: PROBE INERT)
MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_WAIT_FINISHED=1"   # no probe knob: a probe re-measures a DECLINING rule, and measure mode declines nothing (09-24 smoke: PROBE INERT)
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T117: prices every hit; the coin chooses (cpu arms)
COIN_ENV="RLKV_SCHED_COIN_SEED=$SEED"                                            # T136/T148: P(load) per hit is set PER CELL (run_cell adds RLKV_SCHED_COIN)
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a light_p8 light_p15 stoch_a_w32; do
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing"; exit 1; }
done
WLG=hiloc4800T3G; WLH50=hiloc4800T3Gh50; WLH10=hiloc4800T3Gh10   # T176: Llama-3's twins (tools/ctx_workloads.py --gpu-twins 500 --base hiloc4800T3L)
for W in $WLG $WLH50 $WLH10; do
  [ -s "data/workload/$W/requests.jsonl" ] || { say "ABORT: data/workload/$W/requests.jsonl is missing (tools/ctx_workloads.py $W --gpu-twins 500 --base ... --hit-share ... derives it)"; exit 1; }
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
COIN_BANNER=$(env $RULE_ENV RLKV_SCHED_COIN=0.5 $COIN_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "SCHED COIN")
say "  coin banner with seed $SEED count ${COIN_BANNER:-0} (want >= 1)"
[ "${COIN_BANNER:-0}" -ge 1 ] || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "controls with the timers (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MINRET_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "K arms (LMCache's knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
KSEEN=$(kread "$MINRET_ENV"); KDEF=$(kread "LMCACHE_CHUNK_SIZE=256")
say "  LMCache reads min_retrieve_tokens=$KSEEN under the K env (want $K_TOKENS) and $KDEF without it (want 0); scheduler-side banner count $SCHED_BANNER (want >= 1)"
[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
say "treatment preflight PASSED"
say "T176 parts B and C, Llama-3's CPU load and GPU hit at every column | phase=$PHASE term=$TERM order=$ORDER seed=$SEED | idle (light_p15), light (light_p8), busy (stoch_a), overloaded (stoch_a_w32) at B = 4, a batch of 8 (stoch_a_w32, B = 8); disk OFF, timers ON; cpu: CPU-resident twins, the coin at 0.5, our copy; gpu: never-load, twins at hit share 0.5, the admit log"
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t176-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
      .venv_lmcache/bin/vllm $SERVE_CMD "$MODEL" --port $LM_PORT --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs $MNS --kv-cache-memory-bytes $KV_BYTES --tensor-parallel-size $TP --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}' $VLLM_EXTRA > "$SL" 2>&1 &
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
        # T164, verify by effect: the fused-copy fix must be installed in this engine (its banner in the serve log)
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
  N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0); [ "${N:-0}" -ge 100 ] && { .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$N" >> $LOG 2>&1 || { say "  EFFECT GATE FAILED on $ARM at the end ($N requests) -- not banked"; touch "logs/.effect_fail_${ARM}"; }; }  # T132; T164: from 100 (idle and light run 150)
  grep -q "RLKV FUSED COPY FIX ACTIVE" "$SL" 2>/dev/null || { say "  $ARM: the fused-copy fix was not active -- not banked"; touch "logs/.effect_fail_${ARM}"; }  # T164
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
run_cell() { MNS=$2; SCHED=$3; VLLM_EXTRA=$5; LM_REQS=$6; WORKLOAD=$PWD/data/workload/$7/requests.jsonl; SHARE=$8
  # RLKV_T164_CELLS names the cells to run (a smoke: one cell alone); unset = every cell
  if [ -n "${RLKV_T164_CELLS:-}" ]; then case " $RLKV_T164_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T164_CELLS=$RLKV_T164_CELLS)"; return 0;; esac; fi
  say "cell $1: B=$2 load=$3 vllm '$5' requests=$6 workload=$7 share=$8"
  local E="$4"; [ "$TERM" = cpu ] && E="$E RLKV_SCHED_COIN=$SHARE"
  lm_run "$1" 0 "$E"; }
if [ "$PHASE" = qwen ]; then MEASURE_ENV_P="$MEASURE_ENV_Q"; else MEASURE_ENV_P="$MEASURE_ENV_L"; fi
if [ "$TERM" = gpu ]; then ENV_ARMS="$TIMERS_ENV $MINRET_ENV RLKV_ADMIT_LOG=1 RLKV_FUSED_COPY_FIX=1"; PCF=--enable-prefix-caching; WA=$WLH50; WB=$WLH10
else ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_P $RULE_ENV $COIN_ENV RLKV_FUSED_COPY_FIX=1"; PCF=--no-enable-prefix-caching; WA=$WLG; WB=$WLG; fi
#     arm                    B  schedule     vLLM  requests  workload  share (cpu: the coin's P(load); gpu: the twins' hit share, in the workload)
if [ "$TERM" = cpu ]; then N1=150; N2=500; else N1=400; N2=1000; fi   # T176: T164's counts (cpu); T149 / T158-T160's (gpu)
LIST="${LMP}${P}${T}_s0b4|4|light_p15|$PCF|$N1|$WA|0.5 ${LMP}${P}${T}_s1b4|4|light_p8|$PCF|$N1|$WA|0.5 ${LMP}${P}${T}_s8b4|4|stoch_a|$PCF|$N2|$WA|0.5 ${LMP}${P}${T}_s32b4|4|stoch_a_w32|$PCF|$N2|$WA|0.5 ${LMP}${P}${T}_s32b8|8|stoch_a_w32|$PCF|$N2|$WA|0.5"
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""; RULE_ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM MB LD PC NREQ WL SH <<< "$C"
  run_cell "$ARM" "$MB" "$LD" "$ENV_ARMS" "$PC" "$NREQ" "$WL" "$SH"; ARMS="$ARMS $ARM"
done

# ---------------------------------------------------------------- verify-by-effect per family, then the table
kconf() { grep -oE "'min_retrieve_tokens': [0-9]+" "$1" 2>/dev/null | grep -oE '[0-9]+$' | sort -n | tail -1; }
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), lookups timed=$(wstat term_lookup_calls "$SL"), CPU reads=$(wstat term_cpu_reads "$SL") (MUST be > 0 now), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000)"
  if [ "$TERM" = gpu ]; then
    say "    NEVER-LOAD (gpu arms): min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0)"
    say "    PREFIX CACHE (gpu arms): vllm says $(grep -oE 'enable_prefix_caching=[A-Za-z]+' "$SL" 2>/dev/null | head -1) (MUST be True); last hit rate $(grep -oE 'Prefix cache hit rate: [0-9.]+%' "$SL" 2>/dev/null | tail -1) (MUST be > 0: the hit twins)"
  else
    say "    COIN (cpu arms): banners=$(grep -c 'SCHED COIN MODE ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), loaded=$(wstat sched_coin_load "$SL") recomputed=$(wstat sched_coin_rec "$SL") (both MUST be > 0)"
    say "    PREFIX CACHE (cpu arms): vllm says $(grep -oE 'enable_prefix_caching=[A-Za-z]+' "$SL" 2>/dev/null | head -1) (MUST be False); last hit rate $(grep -oE 'Prefix cache hit rate: [0-9.]+%' "$SL" 2>/dev/null | tail -1) (MUST be 0.0%)"
  fi
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t176_analysis.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/t176_analysis.py"
echo "=== T176 TERMS COMPLETE $PHASE $TERM $SUFFIX seed=$SEED ($ARMS) ===" >> $LOG
