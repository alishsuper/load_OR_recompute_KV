#!/bin/bash
# T136 -- THE LENGTH x BATCH SWEEP IN COIN MODE (2026-09-30, the user's go at 22:00): proposition 1's direct test. In every arm the
# scheduler-side rule prices each hit and a coin keyed on the request CHOOSES -- load the whole hit or recompute it -- so both
# paths are measured under the SAME engine state in one arm, and the break-even length n* is read from their difference.
#
#     cells (llama, 16)   cached length {xs ~1,700 / s 3,400 / l 6,800 / l8 ~8,000} x load {stoch_a (anchor), stoch_a_w32 (deep)}
#                         x B {4, 8} (--max-num-seqs); arm <sfx><len>_s<8|32>b<4|8>, e.g. lm_c1l8_s32b8
#     cell (qwen, 1)      the negative control: hiloc4800 (6,800), deep waiting, B=4; arm <sfx>q_s32b4
#
# Why each part (docs/notes/t136_sweep_design_2026-09-30.md): the coin removes the always-load arm's own SSD flood (T68's
# footprint) and the drift between two arms; the seed is per SESSION (session 2 re-randomises) and the cell order is reversed in
# session 2 so a drift cannot line up with a cell variable. ~8,000 replaces the registered 10,200: Llama-2's window is 8,192 tokens
# and 8 x 10.2k exceeds the 65,536-token GPU KV at B=8. Every other part is T118's: RLKV_SCHED_RULE=1 + the workers' measure mode
# (the finished-load wait prices the load) + the timers + a per-arm side-channel key on engine AND client.
#
# PRE-REGISTERED (the design note, before any run). Per cell and hit-length group, d = TTFT(heads) - TTFT(tails), median with a
# bootstrap 95 % interval; n* per (B, load) where d changes sign. CONFIRMS proposition 1 if, in BOTH sessions, n* moves with B at a
# fixed load AND with the load at a fixed B in the predicted directions (larger batch -> lower n*, deeper waiting -> higher n*),
# each move larger than one hit-length step; REFUTES it if one hit length separates the paths in every cell of both sessions;
# INCONCLUSIVE if no cell changes sign or the sessions disagree. VALID per arm as T118's rule arm (decisions, fresh split, p in
# 150-700, measure mode) AND the coin flipping both ways at its share (the effect gate, at 300 and at the end).
#
# Machinery is scripts/t118_sched_rule.sh's VERBATIM except the unit name (tests/test_t136_coin_sweep.py diffs it).
#
#   usage: scripts/t136_coin_sweep.sh <llama|qwen> <suffix> <seed> [forward|reverse]
PHASE=${1:?llama|qwen}; SUFFIX=${2:?suffix, e.g. c1}; SEED=${3:?coin seed, e.g. 136}; ORDER=${4:-forward}
case "$PHASE" in llama|qwen) ;; *) echo "phase must be llama or qwen"; exit 2;; esac
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t136_coin_sweep_${SUFFIX}${PHASE:0:1}_chain.log; LOCK=logs/.t136_coin_sweep_${SUFFIX}${PHASE:0:1}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t136 chain holds $LOCK"; exit 1; }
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
PREFILL_US_L=300           # Llama-2: the rule's fallback before its first sample, as in T118
PREFILL_US_Q=240           # Qwen2.5: T53's measured constant, as in T118
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; }
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; }

TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only, as in every T118 arm
MEASURE_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_WAIT_FINISHED=1"
MEASURE_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_WAIT_FINISHED=1"
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T117: prices every hit; the coin chooses
COIN_ENV="RLKV_SCHED_COIN=0.5 RLKV_SCHED_COIN_SEED=$SEED"                       # T136: P(load) = 0.5 per hit, keyed on the request
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w32; do
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing"; exit 1; }
done
for W in hiloc4800XS hiloc4800S hiloc4800L hiloc4800L8 hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || { say "ABORT: data/workload/$W/requests.jsonl is missing (tools/ctx_workloads.py derives XS / L8)"; exit 1; }
done
# TREATMENT PREFLIGHT (no engine, no writes). The worker env must measure finished loads and must NOT decide (measure mode); the
# scheduler side must install under the rule env AND name the coin with this session's seed.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_fin_samples --name "${LMP} worker (measure mode must sample finished loads)" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MEASURE_ENV_L $TIMERS_ENV" \
  --expect wait_decisions --name "${LMP} worker (measure mode must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
BANNERS=$(env $RULE_ENV $COIN_ENV RLKV_SCHED_KEY=preflight PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1)
SCHED_BANNER=$(echo "$BANNERS" | grep -c "SCHED RULE ACTIVE"); COIN_BANNER=$(echo "$BANNERS" | grep -c "SCHED COIN MODE ACTIVE p_load=0.50 seed=$SEED ")
say "  scheduler-side banner count $SCHED_BANNER (want >= 1), coin banner with seed $SEED count $COIN_BANNER (want >= 1)"
[ "${SCHED_BANNER:-0}" -ge 1 ] || PRE_OK=0
[ "${COIN_BANNER:-0}" -ge 1 ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
say "treatment preflight PASSED"
say "T136 coin sweep | phase=$PHASE | seed=$SEED order=$ORDER | cells: length x load x B (llama 16) / the qwen control (1); disk ON, timers ON, the rule prices and the coin chooses"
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t136-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
# RLKV_T136_CELLS names the cells to run (a smoke: one cell alone); unset = every cell of the phase
run_cell() { MNS=$2; SCHED=$3; WORKLOAD=$PWD/data/workload/$4/requests.jsonl
  if [ -n "${RLKV_T136_CELLS:-}" ]; then case " $RLKV_T136_CELLS " in *" ${1#$LMP} "*) ;; *) say "cell $1 skipped (RLKV_T136_CELLS=$RLKV_T136_CELLS)"; return 0;; esac; fi
  say "cell $1: B=$2 load=$3 workload=$4"
  lm_run "$1" 1 "$5"; }
if [ "$PHASE" = qwen ]; then
  LIST="${LMP}q_s32b4|4|stoch_a_w32|hiloc4800"; ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $COIN_ENV"
else
  LIST=""
  for LEN in xs:hiloc4800XS s:hiloc4800S l:hiloc4800L l8:hiloc4800L8; do
    for LD in 8:stoch_a 32:stoch_a_w32; do
      for B in 4 8; do LIST="$LIST ${LMP}${LEN%%:*}_s${LD%%:*}b$B|$B|${LD#*:}|${LEN#*:}"; done
    done
  done
  ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV"
fi
[ "$ORDER" = reverse ] && LIST=$(echo $LIST | tr ' ' '\n' | tac | tr '\n' ' ')
say "cell order ($ORDER): $(echo $LIST | tr ' ' '\n' | cut -d'|' -f1 | tr '\n' ' ')"
ARMS=""
for C in $LIST; do
  IFS='|' read -r ARM MB LD WL <<< "$C"
  run_cell "$ARM" "$MB" "$LD" "$WL" "$ENV_ARMS"; ARMS="$ARMS $ARM"
done

# ---------------------------------------------------------------- verify-by-effect per arm, then the table
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | tail -1 | cut -d= -f2; }
for ARM in $ARMS; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), CPU reads=$(wstat term_cpu_reads "$SL"), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000)"
  say "    COIN: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) coin banner=$(grep -c "SCHED COIN MODE ACTIVE p_load=0.50 seed=$SEED " "$SL" 2>/dev/null) (MUST be 1) measure banner=$(grep -c 'MEASURE MODE ACTIVE' "$SL" 2>/dev/null) (MUST be > 0) decisions=$(wstat sched_decisions "$SL") heads=$(wstat sched_coin_load "$SL") tails=$(wstat sched_coin_rec "$SL") (both MUST be > 0) split_missing=$(wstat sched_split_missing "$SL") p_us=$(wstat sched_p_us "$SL") worker_decisions=$(wstat wait_decisions "$SL") (MUST be 0) per-lookup lines=$(grep -c 'RLKV-DEC ' "$SL" 2>/dev/null) preemptions=$(grep -oE '^vllm:num_preemptions_total\{[^}]*\} [0-9.]+' "logs/metrics_${ARM}.prom" 2>/dev/null | awk '{s+=$2} END{print s+0}')"
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t136_analysis.py "$LMP" --phase "$PHASE" >> $LOG 2>&1 || say "analysis PENDING -- tools/t136_analysis.py reads the RLKV-DEC lines joined to the TTFT feed by request id"
echo "=== T136 COMPLETE $PHASE $SUFFIX seed=$SEED ($ARMS) ===" >> $LOG
