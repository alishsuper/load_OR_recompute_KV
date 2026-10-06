#!/bin/bash
# T109 -- GATED ADMISSION ON LLAMA-2, THIRD RUN: with the BOUNDED PROBE, then with the SKIP-EXISTING PUT beside it (2026-09-20).
#
# WHY THIS EXISTS. T107 validated one-latch-per-engine (both TP ranks latched at the same priced hit) and was INCONCLUSIVE:
# +368 +/- 18 ms against cpu-only and 2,105 GB written, 94% of store-all. Not the warm-up the registration predicted (the gate was
# open for under four minutes, 2,977 offers). Two things happened instead, and each has a fix built here, default off:
#   1. THE RULE WENT BLIND. Its one cold-start fetch (13 reads against the opening write burst) measured 201 MB/s; at that rate
#      every hit loses, so it declined 215 of the next 216 priced hits and -- a declined hit is not read -- never measured again,
#      for thirty minutes.  FIX: RLKV_LMCACHE_WAIT_PROBE_STALE_S=60 -- when the rule would decline and its held rate is >= 60 s
#      old, fetch that ONE hit and let the read refresh the rate; at most one probe per 60 s wall-clock slot, so that TP ranks
#      (which see the same lookup within milliseconds and do not talk) probe the SAME hit. Cost bound: one possibly-losing load a minute.
#   2. EVERY DECLINED HIT WAS WRITTEN AGAIN. A decline reads as a MISS, so LMCache recomputes the chunks and offers them to the
#      store path again; upstream skips only a put still in flight, not a key it already holds: 15,617 of 24,949 offers stored.
#      FIX: RLKV_LMCACHE_SKIP_EXISTING_PUT=1 -- drop a put whose key is already in the disk backend's index.
#
#   Llama-2-7B TP2, 2 x 200 GB:   lm_<sfx>l_cpuonly      LMCache cpu-only                          -- the parity reference, SAME SESSION
#                                 lm_<sfx>l_probe        T107's gated env + the probe             -- fix 1 alone
#                                 lm_<sfx>l_probe_skip   the same + skip-existing put             -- fix 1 + fix 2
#   One fix is added at a time so the second arm's difference from the first is attributable.
#
# PRE-REGISTERED (data/task_queue.json T109; tools/t109_analysis.py prints it before any number): T102's Llama bars UNCHANGED, per
# treatment arm -- PASS if |t| <= 300 ms vs cpu-only AND latched on every rank AND writes <= 30% of T76's store-all arm (670 GB);
# FAIL if t > +500 ms, never latched, or the ranks disagree. STATED BEFORE THE RUN: the store-all opening (~380 GB in T107) plus
# admission's own level (621 GB in T76) imply ~1,000 GB = 45%, so the write bar may be missed by design at 1,000 requests; that is
# INCONCLUSIVE-on-writes and is reported as such. What the run is FOR: the comparison with T107's 2,105 GB, whether the probe
# fires (wait_probe > 0) and whether the rule stops declining everything after the latch (T107: 185 of 185).
#
# User 09-20: "go, build the probe and queue the third run". The brake is the drive gate and the drive keeper.
#
# Machinery below is scripts/t107_gated_llama_pair.sh's VERBATIM (tests/test_t109_runner.py diffs it).
SUFFIX=${1:-g3}; SFX=""; [ "$SUFFIX" = g3 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t109_gated_probe_llama${SFX}_chain.log; LOCK=logs/.t109_gated_probe_llama${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t109 chain holds $LOCK"; exit 1; }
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
T76_DISK_WRITE_GB=2232     # lm_s1_disk (T76): the store-all reference the write bar is stated against, cross-session
phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2; KV_BYTES=17179869184; LM_DISK_GB=200; WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl; }
phase_qwen()  { MODEL=Qwen/Qwen2.5-7B-Instruct;  TP=1; KV_BYTES=3758096384;  LM_DISK_GB=400; WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl; }
phase_llama   # check_mem_budget and the free-space arithmetic below need a phase's constants from the first line on

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms (tests/test_preflight_after_env.py).
# The gated env is the SAME string on both models apart from the measured prefill constant.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
GATED_ENV_L="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L RLKV_LMCACHE_ADMIT_MIN_TOUCH=2 RLKV_LMCACHE_ADMIT_GATED=1"
GATED_ENV_Q="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_Q RLKV_LMCACHE_ADMIT_MIN_TOUCH=2 RLKV_LMCACHE_ADMIT_GATED=1"
PROBE_S=60                                                     # the staleness window AND the probe slot, seconds (registered)
PROBE_ENV_L="$GATED_ENV_L RLKV_LMCACHE_WAIT_PROBE_STALE_S=$PROBE_S"
PROBE_SKIP_ENV_L="$PROBE_ENV_L RLKV_LMCACHE_SKIP_EXISTING_PUT=1"
say "T109 llama: tp=2 kv=17179869184 prefill=${PREFILL_US_L}us disk=200G x 2 | reqs=$LM_REQS per arm | gated + probe (${PROBE_S}s), then + skip-existing put"

# TREATMENT PREFLIGHT (no engine, no writes): each treatment env must prove the whole gated sequence AND that the probe fires once
# on an aged rate and is refused inside the same slot (wait_probe); the second also that its flag reaches the hook. The control none.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$PROBE_ENV_L" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --expect admit_gate_shadow --expect admit_gate_passthrough \
  --expect admit_gate_latched --expect admit_declined --expect admit_stored --expect admit_gate_published \
  --expect wait_probe --name "${LMP}l_probe" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$PROBE_SKIP_ENV_L" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --expect admit_gate_shadow --expect admit_gate_passthrough \
  --expect admit_gate_latched --expect admit_declined --expect admit_stored --expect admit_gate_published \
  --expect wait_probe --expect put_skip_existing_on --name "${LMP}l_probe_skip" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$GATED_ENV_L" \
  --expect wait_probe --name "T107's env (must NOT probe: the probe is the only difference)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "controls (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect admit_gate_shadow --name "controls (must NOT sample the gate)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- a treatment is not reachable (or the hook is not T109's), or an env that must not probe does."
  echo "=== T109 NOT RUN: a treatment is not reachable, or a control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: both treatment envs latch, publish and PROBE once per slot; T107's env and the control do not probe"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t109-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
lm_run ${LMP}l_cpuonly      0 "$CTRL_ENV"
lm_run ${LMP}l_probe        1 "$PROBE_ENV_L"
lm_run ${LMP}l_probe_skip   1 "$PROBE_SKIP_ENV_L"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
WOK=1
for A in ${LMP}l_cpuonly; do
  NB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE|STORE ADMISSION|SKIP-EXISTING PUT) ACTIVE|WAIT RULE PROBE ACTIVE' "logs/serve_lmcache_${A}.log" 2>/dev/null)
  say "  control $A: treatment banners=${NB:-0} (MUST be 0)"; [ "${NB:-0}" = 0 ] || WOK=0
done
for A in ${LMP}l_probe ${LMP}l_probe_skip; do
  L="logs/serve_lmcache_${A}.log"
  GB=$(grep -c 'LMCACHE GATED ADMISSION ACTIVE' "$L" 2>/dev/null); PB=$(grep -c 'LMCACHE WAIT RULE PROBE ACTIVE' "$L" 2>/dev/null)
  IB=$(grep -cE 'LMCACHE (GATED ADMISSION|WAIT RULE PROBE) INERT' "$L" 2>/dev/null); SB=$(grep -c 'LMCACHE SKIP-EXISTING PUT ACTIVE' "$L" 2>/dev/null)
  say "  treatment $A: gated banner=${GB:-0} probe banner=${PB:-0} skip banner=${SB:-0} inert=${IB:-0} offers=$(wstat admit_offers "$L") shadow=$(wstat admit_gate_shadow "$L") latched=$(wstat admit_gate_latched "$L") at=$(wstat admit_gate_latched_at "$L") probes=$(wstat wait_probe "$L") reads=$(wstat reads "$L") defer=$(wstat wait_defer "$L") fetch=$(wstat wait_fetch "$L") stored=$(wstat admit_stored "$L") skipped_existing=$(wstat put_skip_existing "$L")"
  [ "${GB:-0}" -gt 0 ] && [ "${PB:-0}" -gt 0 ] && [ "${IB:-0}" = 0 ] && [ "$(wstat admit_offers "$L")" -gt 0 ] 2>/dev/null && [ "$(wstat admit_gate_shadow "$L")" -gt 0 ] 2>/dev/null || WOK=0
done
[ "$(grep -c 'LMCACHE SKIP-EXISTING PUT ACTIVE' "logs/serve_lmcache_${LMP}l_probe.log" 2>/dev/null)" = 0 ] || { say "  the probe-only arm carries the skip banner: the two arms are not one fix apart"; WOK=0; }
[ "$(grep -c 'LMCACHE SKIP-EXISTING PUT ACTIVE' "logs/serve_lmcache_${LMP}l_probe_skip.log" 2>/dev/null)" -gt 0 ] || { say "  the skip arm lacks its banner"; WOK=0; }
ARMS="${LMP}l_cpuonly ${LMP}l_probe ${LMP}l_probe_skip"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  PYTHONPATH=tools .venv/bin/python tools/t109_analysis.py "$LMP" --store-all-gb "$T76_DISK_WRITE_GB" >> $LOG 2>&1
  for P in "${LMP}l_cpuonly ${LMP}l_probe" "${LMP}l_cpuonly ${LMP}l_probe_skip" "${LMP}l_probe ${LMP}l_probe_skip"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T109 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T109 FAILED: an arm did not bank, a treatment arm lacked its banners or never sampled the sign, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t109_gated_probe_llama $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
