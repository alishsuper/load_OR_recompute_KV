#!/bin/bash
# T114b -- HOST-CPU LOAD, ONE PAIR: T114's anchor cell (stoch_a, B=4, CPU tier only, timers on) run twice in one session -- under
# `performance` (the pin every banked arm since 08-28 carries) and under `power-saver`, the knob the 08-27 drift A/B named as the
# variable behind a 3,710 ms drift (it moved the SSD-lookup wait 1.58x, 9.3 -> 14.7 s). Chained behind T115 tonight on the user's
# word (09-23 16:00: "pull t114b forward to tonight, chain it behind t115"); the box would otherwise idle until Thursday night.
#
# WHAT IT ANSWERS. The professors (09-21) want every term measured against load; the user (09-21): "how about cpu load? is it
# important too?" Our own record says yes. This shows WHICH of the five terms stretch when the host CPU slows, with the timers
# on: the terms the host serves (t_dec, the lookup round trip answered by a thread in a worker; T_CPU, a copy from DRAM into the
# GPU; W, everything upstream of the step) against the one it does not (p, the prefill per token, which is the GPU's).
#
# PRE-REGISTERED (data/task_queue.json T114b). VALID iff both arms bank with verdict PASS and hit tokens > 0; the timers are
# ACTIVE on both (the effect gate fails an INERT banner); the ttft feed joins 1:1; the PROFILE IS VERIFIED BY EFFECT for each
# arm -- every logs/host_state.csv row inside the arm reads the profile the arm declared (the effect gate FAILS the arm the
# moment a row reads otherwise: on 08-28 21:24:51 the profile keeper re-pinned `performance` in the same second the runner set
# power-saver, and the treatment arm ran as a second control); cpu_mhz_mean under power-saver is below the control's; the
# control is the same cell in the same session, run FIRST. The profile keeper is HELD by logs/PROFILE_HOLD for the power-saver
# arm only (guards honour hold markers, 08-28), and the hold is released -- and `performance` re-set -- after it, in the EXIT
# trap too. Another user's job on the box INVALIDATES the session: the knob is machine-wide (hw_etiquette runs before each arm).
# PREDICTIONS, registered before the run, a failed one being a finding and not a failed task:
#   (a) t_dec grows under power-saver: the round trip is answered by a host thread, so it slows with the host;
#   (b) the whole-load time of a CPU-tier hit (LMCache's own `Retrieved` lines, tools/load_time_profile.py) grows under
#       power-saver: it is a host-side copy;
#   (c) p, the prefill per token, moves by less than 10 %: it is the GPU's term and does not read the host's profile.
#   deliverable: one two-row table (performance / power-saver) of the five terms, tools/t114b_analysis.py, (a)-(c) judged.
#
# Machinery is scripts/t114_gpu_load_sweep.sh's VERBATIM except the unit name (tests/test_t114b_host_cpu.py diffs it); the
# profile is set AROUND lm_run, never inside it, so the machinery stays T114's. The treatment env reaches the CLIENT
# (RLKV_HOST_PROFILE on the client line through $EXTRA, a stamped key), so the two arms never read as an A/A (T59).
#
#   usage: scripts/t114b_host_cpu.sh <llama|qwen> [suffix]
PHASE=${1:?llama|qwen}; SUFFIX=${2:-h1${PHASE:0:1}}
case "$PHASE" in llama|qwen) ;; *) echo "phase must be llama or qwen"; exit 2;; esac
LMP=lm_$SUFFIX
LOG=logs/t114b_host_cpu_${SUFFIX}_chain.log; LOCK=logs/.t114b_host_cpu_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t114b chain holds $LOCK"; exit 1; }
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
# the keeper's pin, not `balanced` (T114 restores balanced and lets the keeper re-pin; here the keeper is HELD, so we do it)
restore_profile() { sudo -n powerprofilesctl set performance 2>/dev/null; rm -f logs/PROFILE_HOLD; }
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
pgrep -f "^bash tools/profile_keeper\.sh" >/dev/null || { say "ABORT: the profile keeper is not running -- a guard that is not running is a guard that passes (the control arm's pin would be unverified)"; exit 1; }
[ -f logs/PROFILE_HOLD ] && { say "ABORT: logs/PROFILE_HOLD already present -- another experiment holds the profile"; exit 1; }
say "T114b host-CPU pair | phase=$PHASE | the anchor cell (stoch_a, B=4) twice: performance, then power-saver with the keeper held"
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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t114b-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
#        arm                       profile
run_profiled() { # tag profile -- set AROUND lm_run so the machinery stays T114's; the keeper is held for any profile but its pin
  local ARM=$1 PROF=$2
  if [ "$PROF" != performance ]; then touch logs/PROFILE_HOLD; say "profile keeper HELD (logs/PROFILE_HOLD) for $ARM"; fi
  if ! sudo -n powerprofilesctl set "$PROF" 2>>$LOG; then say "ABORT $ARM: cannot set profile $PROF"; rm -f logs/PROFILE_HOLD; return 1; fi
  [ "$(powerprofilesctl get)" = "$PROF" ] || { say "ABORT $ARM: asked for $PROF, the host reads $(powerprofilesctl get)"; rm -f logs/PROFILE_HOLD; return 1; }
  # the effect gate keys on THIS file (a property of the arm), never on the arm's name; rows from start+60 s must read $PROF
  printf 'profile=%s start=%s\n' "$PROF" "$(date +%s)" > "logs/.host_profile_${ARM}"
  say "profile set for $ARM: $(powerprofilesctl get) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null)"
  MNS=4; SCHED=stoch_a; lm_run "$ARM" 0 "$TIMERS_ENV RLKV_HOST_PROFILE=$PROF"; local RC=$?
  printf 'end=%s\n' "$(date +%s)" >> "logs/.host_profile_${ARM}"
  sudo -n powerprofilesctl set performance 2>>$LOG; rm -f logs/PROFILE_HOLD
  say "profile restored after $ARM: $(powerprofilesctl get); hold released"
  return $RC
}
run_profiled ${LMP}_s8b4        performance
run_profiled ${LMP}_s8b4_saver  power-saver

# ---------------------------------------------------------------- verify-by-effect, then the table
for ARM in ${LMP}_s8b4 ${LMP}_s8b4_saver; do
  SL=logs/serve_lmcache_${ARM}.log
  say "  $ARM: TERM TIMERS banner=$(grep -c 'TERM TIMERS ACTIVE' "$SL" 2>/dev/null) (MUST be > 0), INERT=$(grep -c 'TERM TIMERS INERT' "$SL" 2>/dev/null) (MUST be 0), lookups timed=$(grep -oE 'term_lookup_calls=[0-9]+' "$SL" 2>/dev/null | tail -1), ttft feed rows=$(wc -l < logs/ttft_feed_${ARM}.jsonl 2>/dev/null || echo 0) (MUST be ~1000), ENOSPC lines=$(grep -c 'Errno 28' "$SL" 2>/dev/null) (MUST be 0)"
  say "  $ARM: host profile by effect: $(.venv/bin/python3 tools/effect_gate.py "$ARM" --at 1000 2>/dev/null | grep -E 'host profile|cpu_mhz' | tr '\n' ';')"
done
say "analysis (the registration is printed before any number)"
.venv/bin/python3 tools/t114b_analysis.py "$LMP" --phase "$PHASE" >> $LOG 2>&1 || say "analysis failed -- read the arms by hand (tools/t114_analysis.py's reader + logs/host_state.csv)"
echo "=== T114B COMPLETE $PHASE (${LMP}_s8b4 ${LMP}_s8b4_saver) ===" >> $LOG
