#!/bin/bash
# T214 -- THE TIGHT CPU TIER ON LLAMA-3 (2026-11-02; the user: "run (a) first"). Where can decision 1 + decision 2 beat BOTH fixed
# policies in one run? Only where the preload helps and hurts within the same run. On Llama-3 with the 16 GB CPU tier the plain preload
# never hurt (slides 20, 21: 0 store-path waits); on Llama-2 it never helped (the promoted bytes). With a 4 GB CPU tier per rank the
# pinned preloads (pin 0.5: 2 GB) should starve LMCache's stores the way they did on Llama-2 (T211: 500 waits; T212's room check cut
# them to 83 / 99), while a Llama-3 hit (0.21 GB per GPU) still pays to load when there is room. T212's runner on Llama-3, up to 16,
# LM_CPU_GB=4, three arms:
#
#     <sfx>tz_s16b4     the rule alone                                      (its own control at the tight tier)
#     <sfx>tp_s16b4     the rule + the plain preload at arrival (T185's env, pin 0.5)
#     <sfx>tc_s16b4     the rule + the gated timing choice (T199's env) + the CPU-room check (T212's env)
#
# Machinery is scripts/t212_cpu_room.sh's VERBATIM except the named lines (tests/test_t214_tight_tier.py diffs it): the model, the
# tier size, the three cells, the names, the reading. PRE-REGISTERED in docs/notes/t214_tight_tier_2026-11-02.md.
#
#   usage: scripts/t214_tight_tier.sh llama3 <suffix> [forward|reverse]
PHASE=${1:?llama3}; SUFFIX=${2:?suffix, e.g. b8}; ORDER=${3:-forward}    # T214: Llama-3 only, the arm letter t
case "$PHASE" in llama3) ;; *) echo "phase must be llama3 (T214: the tight CPU tier on Llama-3)"; exit 2;; esac
case "$ORDER" in forward|reverse) ;; *) echo "order must be forward or reverse"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t214_tight_tier_${SUFFIX}t_chain.log; LOCK=logs/.t214_tight_tier_${SUFFIX}t.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t214 chain holds $LOCK"; exit 1; }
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
LM_CPU_GB=4; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve   # T214: the tight tier, 4 GB per rank (every arm before T214: 16)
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
RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"     # T117: the decision, in the scheduler; ties load less
FIX_ENV="RLKV_FUSED_COPY_FIX=1"                                                  # T167: T163's copy, in EVERY arm
PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1"   # T185: T150's preload at arrival, as T179's tf arm ran it
F_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.25 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=full RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1"   # T187: T186's v3 env with the FULL promotion rate and whole hits only
O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8 RLKV_PREFETCH_OUTCOME_N=20 RLKV_PREFETCH_OUTCOME_EXPLORE=8"   # T193: T187's timing choice + the outcome gate
W_ENV="${O_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"   # T199: T193's timing choice with the plain preload's pin
case "$W_ENV" in *RLKV_PREFETCH_PIN_FRAC=0.5*) ;; *) echo "T199: the wide pin did not land in W_ENV"; exit 2;; esac   # T193: T187's timing choice + the outcome gate
C_ENV="$W_ENV RLKV_PREFETCH_CPU_ROOM=1 RLKV_PREFETCH_CPU_ROOM_HOLD_S=30"   # T212: T199's gated choice + the CPU tier's room check (no preload within 30 s of a store-path wait)
CONC_CAP=64                       # a CAP, never the load: the schedule sets the in-flight count per request index
for S in stoch_a_w16; do   # T214: up to 16 offered (slide 21's Llama-3 row: the preload gains 1.74 s with the 16 GB tier)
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
CR_BANNER=$(env $RULE_ENV $C_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=${LM_CPU_GB:-24} PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "PREFETCH CPU ROOM ACTIVE hold_s=30")
NOCR=$(env $RULE_ENV $W_ENV RLKV_SCHED_KEY=preflight LMCACHE_MAX_LOCAL_CPU_SIZE=${LM_CPU_GB:-24} PYTHONPATH="$PWD/lmcache_hook" .venv_lmcache/bin/python3 -c "pass" 2>&1 | grep -c "CPU ROOM")   # T212: T199's env must not print it
say "  T212: cpu-room banner under its env $CR_BANNER (want >= 1), under T199's env $NOCR (want 0)"
[ "${CR_BANNER:-0}" -ge 1 ] && [ "${NOCR:-0}" = 0 ] || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "controls with the timers (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$MINRET_ENV $TIMERS_ENV" \
  --expect wait_decisions --name "K arms (LMCache's knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
KSEEN=$(kread "$MINRET_ENV"); KDEF=$(kread "LMCACHE_CHUNK_SIZE=256")
say "  LMCache reads min_retrieve_tokens=$KSEEN under the K env (want $K_TOKENS) and $KDEF without it (want 0); scheduler-side banner count $SCHED_BANNER (want >= 1)"
[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0
[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED -- an arm would run under an env that does not do what its name says"; exit 1; }
say "treatment preflight PASSED"
say "T214 the tight CPU tier on Llama-3 | phase=$PHASE order=$ORDER | up to 16 offered (stoch_a_w16), 1,000 requests, at B=4, disk ON, timers ON, RLKV_FUSED_COPY_FIX=1, LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB in every arm; the rule alone, + the plain preload, + the gated timing choice with the CPU-room check"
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t214-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
if [ "$PHASE" = llama3 ]; then P=t; else P=l; fi   # T187: the model's arm letter (l Llama-2, t Llama-3)
if [ "$PHASE" = qwen ]; then RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $FIX_ENV"; else RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV"; fi
#     arm            B  schedule      env
LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z ${LMP}${P}p_s16b4|4|stoch_a_w16|P ${LMP}${P}c_s16b4|4|stoch_a_w16|C"   # T214: the rule alone, + the plain preload, + the gated choice with the room check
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
    C) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $C_ENV"; RULE_ARMS="$RULE_ARMS $ARM";;   # T212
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
    *c_*) say "    RULE + THE GATED TIMING CHOICE + THE CPU ROOM (T212): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) cpu-room banner=$(grep -c 'PREFETCH CPU ROOM ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) stalls=$(wstat pf_cpu_stalls "$SL") refused_room=$(wstat pf_skip_cpu_room "$SL") lmcache_waits=$(grep -c 'No eviction candidates' "$SL" 2>/dev/null) (T211's gated arm: 500; want far fewer) done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL") refused_gate=$(wstat pf_skip_outcome "$SL")";;
    *w_*) say "    RULE + THE GATED TIMING CHOICE, WIDE PIN (T199): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) full-rate banner=$(grep -c 'PREFETCH FULL RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL") refused=$(wstat pf_skip_outcome "$SL") explored=$(wstat pf_outcome_explore "$SL")";;
    *o_*) say "    RULE + THE GATED TIMING CHOICE (T193): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) outcome banner=$(grep -c 'PREFETCH OUTCOME GATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) full-rate banner=$(grep -c 'PREFETCH FULL RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) done=$(wstat pf_outcome_done "$SL") late=$(wstat pf_outcome_late "$SL") refused=$(wstat pf_skip_outcome "$SL") explored=$(wstat pf_outcome_explore "$SL")";;
    *f_*) say "    RULE + THE TIMING CHOICE AT THE FULL RATE (T187): sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) levers banner=$(grep -c 'PREFETCH LEVERS ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) full-rate banner=$(grep -c 'PREFETCH FULL RATE ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) whole-hit banner=$(grep -c 'PREFETCH WHOLE HIT ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) weighed=$(wstat pf_fit_checked "$SL") refused=$(wstat pf_skip_no_fit "$SL") partial=$(wstat pf_skip_partial "$SL") late=$(wstat pf_skip_late "$SL") full_samples=$(wstat pf_full_samples "$SL") full_mbps=$(wstat pf_full_mbps "$SL") promoted=$(wstat pf_promoted_keys "$SL")";;
    *p_*) say "    RULE + PRELOAD: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1) prefetch banner=$(grep -c 'PREFETCH AT ARRIVAL ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1) promoted=$(wstat pf_promoted_keys "$SL") admitted CPU-resident=$(wstat pf_admit_cpu_only "$SL") decisions=$(wstat sched_decisions "$SL")";;
    *z_*) say "    RULE: sched banner=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 1: the scheduler process) measure banner=$(grep -c 'MEASURE MODE ACTIVE' "$SL" 2>/dev/null) (MUST be > 0: the workers) decisions=$(wstat sched_decisions "$SL") recompute=$(wstat sched_recompute "$SL") cpu=$(wstat sched_cut_cpu "$SL") all=$(wstat sched_load_all "$SL") ties=$(wstat sched_tie "$SL") split_missing=$(wstat sched_split_missing "$SL") p_us=$(wstat sched_p_us "$SL") rule_us_max=$(wstat sched_rule_us_max "$SL") worker_decisions=$(wstat wait_decisions "$SL") (MUST be 0) fin_samples=$(wstat wait_fin_samples "$SL") (MUST be > 0) per-lookup lines=$(grep -c '^RLKV-DEC ' "$SL" 2>/dev/null)";;
    *n_*) say "    NEVER-LOAD arm: min_retrieve_tokens=$(kconf "$SL") (MUST be $K_TOKENS), rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), sched_decisions=$(wstat sched_decisions "$SL") (MUST be 0 or absent)";;
    *a_*) say "    LMCACHE AS SHIPPED: rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), sched_decisions=$(wstat sched_decisions "$SL") (MUST be 0 or absent), min_retrieve_tokens=$(kconf "$SL") (MUST be 0), fix banner=$(grep -c 'RLKV FUSED COPY FIX ACTIVE' "$SL" 2>/dev/null) (MUST be >= 1)";;
    *)     say "    control: rule banners=$(grep -c 'SCHED RULE ACTIVE' "$SL" 2>/dev/null) (MUST be 0), sched_decisions=$(wstat sched_decisions "$SL") (MUST be 0 or absent), min_retrieve_tokens=$(kconf "$SL") (MUST be 0)";;
  esac
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t214_analysis.py "$LMP" >> $LOG 2>&1 || say "analysis PENDING -- tools/t214_analysis.py"
echo "=== T214 COMPLETE $PHASE $SUFFIX ($ARMS) ===" >> $LOG
