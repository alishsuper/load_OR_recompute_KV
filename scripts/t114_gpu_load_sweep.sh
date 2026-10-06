#!/bin/bash
# T114 -- THE GPU-LOAD SWEEP: the table the professors asked for (2026-09-22, to run 09-23).
#
# WHY THIS EXISTS. 09-21, on slide 3: why does the comparison name only the SSD's time; is the load time a worst case or an
# average; DOES THE RECOMPUTE TIME CONSIDER GPU LOAD; what does deciding cost; where and when exactly. The user's rule: no term is
# dropped for being small, because "under some gpu load the value of some of those times might be huge". This measures the five
# terms against load, with NO SSD in the path so that R and Q cannot confound the GPU side.
#
# THE TWO AXES, and why both (learned from the T123 pilot, 09-22):
#   * OFFERED LOAD is set by the SCHEDULE, not by --concurrency. The client's in-flight count is capped per request index by the
#     schedule's per-regime worker allowance; at --concurrency 16 the measured mean in flight was 6.77 against 6.76 at 8, so that
#     arm duplicated its neighbour. stoch_a offers a mean of 6.9 (peak 8); stoch_a_w32 offers 27.6 (peak 32), same pattern.
#   * B (--max-num-seqs) is how many of those run at once. Offered load alone stops biting once B is full: in the pilot, prefill
#     per token rose 31 % from 1 to ~4 in flight and then FLATTENED while the queue took everything else (0 -> 5,096 ms).
#   Varying one without the other cannot separate "waiting for a slot" (W) from "sharing a step" (p). So: a 2x2 per model.
#
#   BOTH AXES ARE STAMPED IN THE ARM. tools/provenance.py has always looked for MAX_NUM_SEQS and TENSOR_PARALLEL, and the pre-
#   LMCache runners exported them; the LMCache-era runners stopped, because B goes straight to vLLM as --max-num-seqs and the
#   client never hears it. The cost showed up in the T123 pilot: lm_p1lm4_* and lm_p1lm8_* differ ONLY in B, and NEITHER file
#   records it -- the sessions are told apart by their filename, which T32 and T59 both say is a convention, not a guarantee.
#   A 2x2 whose rows are distinguishable only by their tag is not a stamped experiment, so the client's env carries them here.
#   09-23: the SAME defect one level up -- RLKV_TERM_TIMERS reached the engine ($EXTRA) and never the client, so the timed
#   anchor and its timers-off control stamped IDENTICALLY and check_pairing would read prediction (d)'s pair as A/A. Found at
#   06:25 while this file was executing, and a running .sh is never edited (09-07), so it landed after the sweep: $EXTRA is now
#   on the client's line too, exactly as T115 and T118 were written from the start. The sweep's own nine arms carry the old
#   stamp; their timers-on/off difference is recoverable only from the serve logs' banners, and the analysis says so.
#
#     arm                    schedule      B     what it isolates
#     <sfx>_s8b4   (anchor)  stoch_a       4     the banked configuration of every LMCache arm since T44; 8 offered, 4 running
#     <sfx>_s8b8             stoch_a       8     same offered load, nothing waits -> what B alone does to p
#     <sfx>_s32b4            stoch_a_w32   4     32 offered, 4 running -> a deep queue at the same B
#     <sfx>_s32b8            stoch_a_w32   8     32 offered, 8 running -> deep queue AND more sharing
#     <sfx>_s8b4_notimers    stoch_a       4     the anchor again with RLKV_TERM_TIMERS unset: the timers' own cost, measured
#                                                (llama only; on Qwen the pair is T115's job, where the SSD is in the path)
#
# PRE-REGISTERED (data/task_queue.json T114). VALID iff every arm banks with verdict PASS and hit tokens > 0; the timer counters
# move on every timed arm (the effect gate fails an INERT banner); the ttft feed joins 1:1 to the client's rows (without
# RLKV_TTFT_FEED the per-request join silently degenerates -- T89); and the anchor lands within +/- 300 ms of the banked cpu-only
# arm. PREDICTIONS, registered before the run, a failed one being a finding and not a failed task:
#   (a) p rises with B at FIXED offered load (s8b4 -> s8b8), because more requests share each step;
#   (b) p does NOT rise further from s8b4 -> s32b4 (B is full either way): the extra load becomes W, not slower prefill;
#   (c) t_dec as the scheduler sees it (the lookup round trip) grows with load -- it is answered by a thread inside a busy
#       worker -- and stays under 10 ms at every level, which is the bar the method needs to be worth anything;
#   (d) the timers cost less than the pairing band: |s8b4 - s8b4_notimers| <= 300 ms.
#
# Machinery is scripts/t123_gpu_load_pilot.sh's VERBATIM except the unit name, the schedule as a variable, and the ttft feed
# (tests/test_t114_gpu_load_sweep.py diffs it). No RLKV gate variable is set anywhere: nothing of ours decides anything here, the
# timers are accounting only, and a control arm may carry them -- which is what makes the levels comparable at all (T112).
#
#   usage: scripts/t114_gpu_load_sweep.sh <llama|qwen> [suffix]
PHASE=${1:?llama|qwen}; SUFFIX=${2:-g1${PHASE:0:1}}
case "$PHASE" in llama|qwen) ;; *) echo "phase must be llama or qwen"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t114_gpu_load_sweep_${SUFFIX}_chain.log; LOCK=logs/.t114_gpu_load_sweep_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t114 chain holds $LOCK"; exit 1; }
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
TIMERS_ENV="RLKV_TERM_TIMERS=1"   # accounting only: no cap, no rule, no admission (T113)
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a stoch_a_w32; do
  [ -f "data/sched/$S.json" ] || { say "ABORT: data/sched/$S.json is missing -- T113's merge carries the higher levels"; exit 1; }
done
.venv/bin/python3 -c "import sys; sys.path.insert(0,'lmcache_hook'); import rlkv_lmcache_gate as G; sys.exit(0 if hasattr(G,'install_term_timers') else 1)" \
  || { say "ABORT: the term timers are not on this tree -- T113 has not merged yet"; exit 1; }
say "T114 sweep | phase=$PHASE | 2x2 over schedule {stoch_a, stoch_a_w32} x B {4, 8}, plus a timers-off repeat of the anchor on llama"
say "  disk=0 (CPU tier only, LM_CPU_GB=$LM_CPU_GB); requests per arm $LM_REQS; --concurrency is a CAP of $CONC_CAP, the schedule is the load"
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t114-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
#        arm                     disk  env                        schedule       B
run_cell() { MNS=$2; SCHED=$3; lm_run "$1" 0 "$4"; }
run_cell ${LMP}_s8b4    4 stoch_a     "$TIMERS_ENV"
run_cell ${LMP}_s8b8    8 stoch_a     "$TIMERS_ENV"
run_cell ${LMP}_s32b4   4 stoch_a_w32 "$TIMERS_ENV"
run_cell ${LMP}_s32b8   8 stoch_a_w32 "$TIMERS_ENV"
if [ "$PHASE" = llama ]; then
  run_cell ${LMP}_s8b4_notimers 4 stoch_a "$CTRL_ENV"
fi

# ---------------------------------------------------------------- verify-by-effect, then the table
for ARM in ${LMP}_s8b4 ${LMP}_s8b8 ${LMP}_s32b4 ${LMP}_s32b8; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), INERT=$(grep -c 'TERM TIMERS INERT' "$SL" 2>/dev/null) (MUST be 0), lookups timed=$(grep -oE 'term_lookup_calls=[0-9]+' "$SL" 2>/dev/null | tail -1), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000)"
done
if [ "$PHASE" = llama ]; then
  say "  ${LMP}_s8b4_notimers: TERM TIMERS banner=$(grep -c 'TERM TIMERS' logs/serve_lmcache_${LMP}_s8b4_notimers.log 2>/dev/null) (MUST be 0 -- it is the timers-off half of the pair)"
fi
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t114_analysis.py "$LMP" --phase "$PHASE" >> $LOG 2>&1 || say "analysis failed -- read the arms by hand (tools/prefill_under_load.py + logs/metrics_*.prom)"
echo "=== T114 COMPLETE $PHASE ($(for c in s8b4 s8b8 s32b4 s32b8; do printf '%s ' ${LMP}_$c; done)) ===" >> $LOG
