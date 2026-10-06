#!/bin/bash
# T96 -- QWEN BEYOND THE PAGE CACHE (2026-09-19): does the tier still help on Qwen once its reads hit the DEVICE?
#
# WHY THIS EXISTS. Every Qwen number we have (T53, T84, T87) carries one caveat: "the device saw 0 GB of reads". The
# runners cap the engine's systemd scope at 120 GB, and the host page cache grew from ~46 GB to ~166 GB inside each
# disk arm (cached_kB in the T53/T87 chain logs) -- so every hit was served from RAM and the "SSD tier" was host
# memory. The two-model story (the tier's SIGN is the model's KV bytes per token: +3,373 ms on Llama, -2,388 on Qwen)
# is therefore confounded with "Qwen's hot set fits in RAM". This is the first question a professor asks about that
# figure, and one ladder answers it: the SAME three rungs as T53, with the engine scope held to a ceiling that leaves
# the page cache ~12-16 GB, so a hit on anything but the last few minutes of writes is a device read.
#
#   lm_<sfx>_cpuonly     LMCache 0.5.4, CPU tier only (16 GB)          -- same-session reference, same ceiling
#   lm_<sfx>_disk        + local disk tier on the Crucial (400 GB)     -- the tier, reads now from the device
#   lm_<sfx>_disk_wait   + the wait rule in the hook                   -- does the rule start declining?
#
# THE BOUND. systemd-run --user --scope -p MemoryHigh=44G -p MemoryMax=56G (T53: MemoryMax=120G, no MemoryHigh). Page
# cache is charged to the cgroup that touched it, and LMCache's disk backend does buffered I/O inside the engine, so the
# scope's file cache is what its reads are served from. MemoryHigh reclaims that cache instead of killing the engine;
# MemoryMax is the hard stop. The engine's own footprint (16 GB pinned CPU pool, shown as shmem, plus ~10 GB anon) is
# CHECKED at startup from the scope's memory.stat: if anon+shmem leaves less than 8 GB under MemoryHigh the arm ends
# at minute five (no retry) instead of running throttled for two hours. The cgroup's anon/shmem/file and its `high`
# event count are logged at every effect-gate mark, so the banked arm carries the measured size of its cache.
#   STATED LIMIT: the bound also throttles WRITEBACK (dirty pages count against the ceiling), so it changes the store
#   path, not only the read path -- which is what a host with less RAM would see. Device bytes both ways are recorded.
#
# PRE-REGISTERED (data/task_queue.json T96). Second minus first; NEGATIVE = second faster:
#   VALID iff the disk arm's device reads are >= 50% of the hit bytes it served (hit tokens x 57,344 B). Below that the
#        cache still held the hot set and the run says nothing new.
#   t1 = cpuonly -> disk       THE FINDING: t1 < 0 -- the tier still helps with its reads on the device: the sign is the
#        model's KV size, and the two-model figure stands. t1 > 0 -- the tier's help on Qwen was the page cache: the
#        story becomes a working-set story, and the paper says so.
#   t2 = disk -> disk_wait     REPORTED with the rule's decline share. 0% declines with t1 < 0 is CORRECT (every hit
#        pays); declines > 0 with t2 < 0 is the rule finding its regime on the second model.
#   Reference (cross-session, unbounded cache): T53 cpu-only 6,068 / disk 3,677 / disk+rule 3,657 ms.
#
# Machinery (lm_arm / lm_run / hard_teardown / ENOSPC guard / effect gate / arm verdict) is scripts/t53_lmcache_qwen.sh's
# VERBATIM; what differs is the ceiling, its startup check and logging, the three-rung ladder, and the validity line.
SUFFIX=${1:-pc1}; SFX=""; [ "$SUFFIX" = pc1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t96_qwen_pagecache${SFX}_chain.log; LOCK=logs/.t96_qwen_pagecache${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t96 chain holds $LOCK"; exit 1; }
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
MODEL=Qwen/Qwen2.5-7B-Instruct
TP=1                       # Qwen is TP=1, and the per-rank disk arithmetic below depends on it
KV_BYTES=3758096384        # T34b's Qwen KV budget verbatim
PREFILL_US=240             # MEASURED (wait_g7q 228-257, flip_w7q 198-247); T46 used 300 for Llama-2 on the same basis
LM_CPU_GB=16; LM_DISK_GB=400; LM_REQS=1000; LM_MEM_HIGH=44G; LM_MEM_MAX=56G; LM_MEM_HIGH_GB=44; LM_PORT=8056; SERVE_CMD=serve
QWEN_BPT=57344            # KV bytes per token (28 layers x 4 kv heads x 128 x 2 x 2 B), for the validity line
WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
say "T96 model=$MODEL tp=$TP kv=$KV_BYTES prefill=${PREFILL_US}us/token (measured) disk=${LM_DISK_GB}G x ${TP} rank(s) reqs=$LM_REQS scope MemoryHigh=$LM_MEM_HIGH MemoryMax=$LM_MEM_MAX (T53: 120G, no MemoryHigh)"

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms. A preflight that checks a string
# the arm does not receive proves nothing about the arm; on 09-10 T68 proved something about an EMPTY string,
# because its envs were assigned forty lines below the preflight that read them. tests/test_preflight_after_env.py
# now enforces the order, and defining them here keeps this runner on the right side of it.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
WAIT_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"

# TREATMENT PREFLIGHT for the LMCACHE HOOK (09-10). Until now tools/treatment_preflight.py knew only our own tier,
# so an LMCache arm's treatment was verified for the first time by the effect gate -- ten minutes of engine time
# and hundreds of GB of writes into a 3.3 hour run. That is the same blind spot that let the hook run on the wrong
# code path TWICE (see tools/effect_gate.py's header). --lmcache imports the hook in a child carrying this arm's
# env and drives the real decision function, which costs no writes and no engine.
#
# It requires the rule to decide BOTH WAYS -- wait_defer AND wait_fetch -- not merely to run. A rule that can only
# decline, or only fetch, is a constant, and that is exactly what T55's priced admitter turned out to be today
# when half its decisions took a default branch.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch --name "${LMP}_disk_wait" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$WAIT_ENV" \
  --expect admit_declined --name "${LMP}_disk_wait (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
# and the CONTROLS must NOT reach either: a counter that moves for every arm identifies nothing.
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "${LMP}_disk (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect admit_declined --name "${LMP}_disk (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- either the wait rule is unreachable under WAIT_ENV, or the plain-disk"
  say "       control reaches it too, which would make t2 an A/A. See the preflight lines above."
  echo "=== T96 NOT RUN: the treatment is not reachable, or a control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: the rule is reachable in disk_wait and ONLY there -- neither mechanism in cpuonly/disk, no admission anywhere"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t96-${ARM} -p MemoryHigh=${LM_MEM_HIGH} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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
  # THE BOUND, VERIFIED BY EFFECT. The ceiling only bounds the page cache if the engine's own footprint fits under it
  # with room to spare; otherwise MemoryHigh throttles the engine itself and the arm measures the throttle. Read the
  # scope's own memory.stat: anon + shmem is the footprint (LMCache's 16 GB pinned CPU pool shows as shmem), file minus
  # shmem is the cache this run exists to bound.
  local CG; CG=$(systemctl --user show -p ControlGroup --value "rlkv-t96-${ARM}.scope" 2>/dev/null)
  cgstat() { awk -v k="$1" '$1==k {printf("%.1f", $2/1073741824)}' "/sys/fs/cgroup${CG}/memory.stat" 2>/dev/null; }
  end_early() { say "  $1 -- ending $ARM (no retry)"; touch "logs/.effect_fail_${ARM}"; tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1; kill -TERM $SRV 2>/dev/null; sleep 20; hard_teardown; }
  local AN SH FI; AN=$(cgstat anon); SH=$(cgstat shmem); FI=$(cgstat file)
  say "  $ARM scope ${CG:-UNRESOLVED}: anon ${AN:-?} GB, shmem ${SH:-?} GB, file ${FI:-?} GB under MemoryHigh $LM_MEM_HIGH / MemoryMax $LM_MEM_MAX"
  if [ -z "$CG" ] || [ -z "$AN" ] || [ -z "$SH" ]; then end_early "the scope's memory.stat is unreadable, so the bound cannot be verified"; return 1; fi
  if awk -v a="$AN" -v s="$SH" -v h="$LM_MEM_HIGH_GB" 'BEGIN{exit !((a + s) > (h - 8))}'; then
    end_early "the engine's footprint (anon $AN + shmem $SH GB) leaves under 8 GB of cache below MemoryHigh ${LM_MEM_HIGH}: the ceiling would throttle the engine, not bound the cache"; return 1; fi
  ( LAST=-1; ST=0
    EDONE=0; for i in $(seq 1 300); do sleep 300
      N=$(grep -c "200 OK" "$SL" 2>/dev/null || echo 0)
      say "  $ARM cgroup at ${N} requests: anon $(cgstat anon) shmem $(cgstat shmem) file $(cgstat file) GB; high events $(awk '$1=="high"{print $2}' "/sys/fs/cgroup${CG}/memory.events" 2>/dev/null)"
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

lm_run ${LMP}_cpuonly       0 "$CTRL_ENV"
lm_run ${LMP}_disk          1 "$CTRL_ENV"
lm_run ${LMP}_disk_wait     1 "$WAIT_ENV"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_wait() {
  local CB DB WB WDEC WDEF WFET WCOLD WSVC WW WR
  CB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_cpuonly.log" 2>/dev/null); DB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk.log" 2>/dev/null)
  WB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk_wait.log" 2>/dev/null)
  local L="logs/serve_lmcache_${LMP}_disk_wait.log"
  WDEC=$(wstat wait_decisions "$L"); WDEF=$(wstat wait_defer "$L"); WFET=$(wstat wait_fetch "$L"); WCOLD=$(wstat wait_cold_fetch "$L"); WSVC=$(wstat wait_svc_mbps "$L"); WW=$(wstat wait_last_wait_ms "$L"); WR=$(wstat wait_last_recompute_ms "$L")
  say "  wait verify: banner in cpuonly=${CB:-0} disk=${DB:-0} (both MUST be 0); disk_wait banner=${WB:-0} (>0) decisions=${WDEC:-0} declined=${WDEF:-0} fetched=${WFET:-0} cold=${WCOLD:-0} service ${WSVC:-MISSING} MB/s per read; last: wait ${WW:-?} ms vs recompute ${WR:-?} ms"
  say "  NOTE: declines MAY be 0 and that is CORRECT if reads still win from the device -- t1 and the validity line say which world this is."
  WOK=0; [ "${CB:-0}" = 0 ] && [ "${DB:-0}" = 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${WDEC:-0}" -gt 0 ] && [ "${WSVC:-0}" -gt 0 ] && WOK=1
}
verify_wait
ARMS="${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_wait"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python tools/t96_analysis.py "$LMP" --bpt "$QWEN_BPT" --mem-high "$LM_MEM_HIGH" >> $LOG 2>&1
  for P in "${LMP}_cpuonly ${LMP}_disk" "${LMP}_disk ${LMP}_disk_wait" "${LMP}_cpuonly ${LMP}_disk_wait"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T96 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T96 FAILED: an arm did not bank, the wait rule never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t96_qwen_pagecache $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
