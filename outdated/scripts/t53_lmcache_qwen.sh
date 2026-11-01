#!/bin/bash
# T53 — LMCACHE ON QWEN2.5: the regime where a disk hit actually pays (2026-09-10).
#
# WHY THIS EXISTS. Every LMCache number we have is Llama-2. There the disk tier COSTS +4,710 ms (T44 l7) because a
# Llama KV block is 0.5 MB/token: reading it back takes 524 us/token against ~250 to recompute, so a disk hit is
# slower than not having one, and T46's best outcome was that our rule RECOVERS 78% of a cost it did not create.
# On Qwen2.5 the arithmetic inverts -- 56 KB/token (GQA, 4 KV heads), a read at 57 us/token against a MEASURED
# ~240 to recompute -- and on our own stack the tier SAVES 1.4 s (T34b). If it saves on LMCache too, then our rule
# can take the hits that pay and decline the rest, and the headline becomes "extracts value" rather than
# "neutralises harm". That is C5's second model and the only LMCache evidence we would have on the substrate where
# LMCache's own design assumptions are closest to true.
#
# THE FOOTPRINT IS THE POINT, AND IT IS DIFFERENT FROM T46'S. 1,000 Qwen requests at ~6,000 tokens is ~336 GB of
# KV against a 400 GB disk -- the disk holds essentially the whole working set. The same 1,000 requests on Llama-2
# are ~3 TB against the same 400 GB, so T46's disk thrashed. Same configuration, opposite regime, and the regime is
# what the task is named for. LM_DISK_GB stays at T46's 400 so the two runs differ in the model and nothing else.
#
#   lm_<sfx>_cpuonly     LMCache 0.5.4, CPU tier only (16 GB)          -- fresh same-session reference
#   lm_<sfx>_disk        + local disk tier on the Crucial (400 GB)     -- the tier, which on Qwen should HELP
#   lm_<sfx>_disk_wait   + the wait rule in the hook                   -- the arm under test
#
# PRE-REGISTERED (data/task_queue.json T53). Second minus first; NEGATIVE = second faster:
#   t1 = cpuonly -> disk        REPORTED, and it is the interesting one: on Llama it was +4,710 ms. A NEGATIVE t1
#        here is the finding that the tier's harm is a KV-size property, not an LMCache property.
#   t2 = disk    -> disk_wait   REPORTED. If the tier already helps, the rule has little to recover and may
#        legitimately do nothing; that is not a failure, it is what "the rule declines only what does not pay" means.
#   t3 = cpuonly -> disk_wait   THE REGISTERED HEADLINE: PASSES if t3 < 0 at t < -2 (LMCache's three-tier
#        configuration with our rule beats its no-disk configuration on Qwen). FAILS if t3 > +500 ms -- the rule
#        cannot find paying hits even where the tier helps.
#
#   THE PREFILL CONSTANT IS MEASURED, NOT CHOSEN. The hook runs inside LMCache's worker and cannot see vLLM's
#   scheduler, so it needs a prefill cost as a number. 240 us/token is the median of what OUR engine measured on
#   this GPU for this model across two banked Qwen arms (wait_g7q 228-257, flip_w7q 198-247). T46 used 300 for
#   Llama-2 on the same basis. It is a measured constant, and the runner logs where it came from.
#
#   VERIFY-BY-EFFECT: the wait banner in disk_wait and NOT in the other two; wait_decisions > 0 with a measured
#   service rate. Declines MAY be 0 -- on a substrate where every hit pays, a rule that declines nothing is
#   correct, and t2 will say so.
#
# Machinery (lm_arm / lm_run / hard_teardown / ENOSPC guard / effect gate / arm verdict / analysis) is
# scripts/t46_lmcache_wait.sh's VERBATIM. What differs: the model, TP=1 and therefore the per-rank disk arithmetic,
# the KV bytes, the workload, and the measured prefill constant.
SUFFIX=${1:-q1}; SFX=""; [ "$SUFFIX" = q1 ] || SFX="_$SUFFIX"
LMP=lm_$SUFFIX
LOG=logs/t53_lmcache_qwen${SFX}_chain.log; LOCK=logs/.t53_lmcache_qwen${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "another t53 chain holds $LOCK"; exit 1; }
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
LM_CPU_GB=16; LM_DISK_GB=400; LM_REQS=1000; LM_MEM_MAX=120G; LM_PORT=8056; SERVE_CMD=serve
WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
say "T53 model=$MODEL tp=$TP kv=$KV_BYTES prefill=${PREFILL_US}us/token (measured) disk=${LM_DISK_GB}G x ${TP} rank(s) reqs=$LM_REQS"

# THE ARMS' ENVIRONMENTS, defined ONCE and shared by the preflight and the arms. A preflight that checks a string
# the arm does not receive proves nothing about the arm; on 09-10 T68 proved something about an EMPTY string,
# because its envs were assigned forty lines below the preflight that read them. tests/test_preflight_after_env.py
# now enforces the order, and defining them here keeps this runner on the right side of it.
CTRL_ENV=""                                                    # cpu-only and plain disk set no RLKV variable at all
WAIT_ENV="RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US"
# 09-11: THE TWO RUNGS T76 GAINED, for the same reason. T53 was built as T46's three-rung twin before the 09-10
# finding that on LMCache the two mechanisms may SUBSTITUTE rather than stack (T54: the wait rule's decline share
# fell from 90% to 1% once admission ran). On Qwen the tier already HELPS on our own stack (T34b, +1,430 ms), so
# whether admission makes the fetch rule unnecessary is if anything more interesting here. Admission needs the
# hook installed, and sitecustomize installs it only when GATE_BYTES is set -- so admission ALONE runs under a
# 1 TB cap that installs the hook and cannot bind on a 916 GB tier (T62's method; verified inert at runtime).
INERT_GATE="RLKV_LMCACHE_GATE_BYTES=1000000000000"
ADMIT_ENV="$INERT_GATE RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"          # the write mechanism, fetch path untouched
BOTH_ENV="$WAIT_ENV RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"            # the same rule, plus the write mechanism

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
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$ADMIT_ENV" \
  --expect admit_declined --expect admit_stored --name "${LMP}_admit" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$ADMIT_ENV" \
  --expect wait_decisions --name "${LMP}_admit (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$BOTH_ENV" \
  --expect wait_decisions --expect wait_defer --expect wait_fetch \
  --expect admit_declined --expect admit_stored --name "${LMP}_both" >> $LOG 2>&1 || PRE_OK=0
# and the CONTROLS must NOT reach either: a counter that moves for every arm identifies nothing.
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect wait_decisions --name "${LMP}_disk (must NOT decide)" >> $LOG 2>&1 && PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --lmcache --env "$CTRL_ENV" \
  --expect admit_declined --name "${LMP}_disk (must NOT admit)" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- either the wait rule is unreachable under WAIT_ENV, or the plain-disk"
  say "       control reaches it too, which would make t2 an A/A. See the preflight lines above."
  echo "=== T53 NOT RUN: the treatment is not reachable, or a control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: each rung carries exactly its own mechanisms -- the rule in disk_wait and both, admission in admit and both, neither in cpuonly/disk"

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
    nohup systemd-run --user --scope --quiet --unit=rlkv-t53-${ARM} -p MemoryMax=${LM_MEM_MAX} -p MemorySwapMax=0 \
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

lm_run ${LMP}_cpuonly       0 "$CTRL_ENV"
lm_run ${LMP}_disk          1 "$CTRL_ENV"
lm_run ${LMP}_disk_wait     1 "$WAIT_ENV"
lm_run ${LMP}_admit         1 "$ADMIT_ENV"
lm_run ${LMP}_both          1 "$BOTH_ENV"

# ---------------------------------------------------------------- verify-by-effect + analysis
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_wait() {
  local CB DB WB WDEC WDEF WFET WCOLD WSVC WW WR
  CB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_cpuonly.log" 2>/dev/null); DB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk.log" 2>/dev/null)
  WB=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_disk_wait.log" 2>/dev/null)
  local L="logs/serve_lmcache_${LMP}_disk_wait.log"
  WDEC=$(wstat wait_decisions "$L"); WDEF=$(wstat wait_defer "$L"); WFET=$(wstat wait_fetch "$L"); WCOLD=$(wstat wait_cold_fetch "$L"); WSVC=$(wstat wait_svc_mbps "$L"); WW=$(wstat wait_last_wait_ms "$L"); WR=$(wstat wait_last_recompute_ms "$L")
  say "  wait verify: banner in cpuonly=${CB:-0} disk=${DB:-0} (both MUST be 0); disk_wait banner=${WB:-0} (>0) decisions=${WDEC:-0} declined=${WDEF:-0} fetched=${WFET:-0} cold=${WCOLD:-0} service ${WSVC:-MISSING} MB/s per read; last: wait ${WW:-?} ms vs recompute ${WR:-?} ms"
  say "  NOTE on Qwen: declines MAY be 0 and that is CORRECT here -- if every hit pays, a rule that declines nothing is the right rule, and t2 will show it as a disk replica."
  local AB AB2 WB2 GD GC
  AB=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null)
  AB2=$(grep -c 'LMCACHE STORE ADMISSION ACTIVE' "logs/serve_lmcache_${LMP}_both.log" 2>/dev/null)
  WB2=$(grep -c 'LMCACHE WAIT RULE ACTIVE' "logs/serve_lmcache_${LMP}_admit.log" 2>/dev/null)
  GD=$(wstat gate_deferred "logs/serve_lmcache_${LMP}_admit.log"); GC=$(wstat gate_calls "logs/serve_lmcache_${LMP}_admit.log")
  say "  admission verify: banner admit=${AB:-0} both=${AB2:-0} (>0); wait banner in admit=${WB2:-0} (MUST be 0)"
  say "  inert-cap check on ${LMP}_admit: gate_calls=${GC:-0} (>0: hook installed) gate_deferred=${GD:-0} (MUST be 0)"
  say "  SUBSTITUTION WATCH: the wait rule declined $(wstat wait_defer "logs/serve_lmcache_${LMP}_disk_wait.log") alone and $(wstat wait_defer "logs/serve_lmcache_${LMP}_both.log") beside admission (T54 on Llama: 90% -> 1%)"
  WOK=0; [ "${CB:-0}" = 0 ] && [ "${DB:-0}" = 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${WDEC:-0}" -gt 0 ] && [ "${WSVC:-0}" -gt 0 ] \
    && [ "${AB:-0}" -gt 0 ] && [ "${AB2:-0}" -gt 0 ] && [ "${WB2:-0}" = 0 ] && [ "${GC:-0}" -gt 0 ] && [ "${GD:-0}" = 0 ] && WOK=1
}
verify_wait
ARMS="${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_wait ${LMP}_admit ${LMP}_both"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" --lmcache > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python - "$LMP" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
LMP = sys.argv[1]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d = json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def pair(a, b, lab):
    A, B = rows(a), rows(b); c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c))
    print(f"  {lab:<52}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}"); return m, m / se
C, D, W, A, BO = f"{LMP}_cpuonly", f"{LMP}_disk", f"{LMP}_disk_wait", f"{LMP}_admit", f"{LMP}_both"
print("(T53) LMCACHE ON QWEN2.5 (Crucial, LMCache 0.5.4, 1,000 requests each, same session). second minus first; NEGATIVE = second faster")
print("  registered: t3 = cpuonly -> disk_wait PASSES if < 0 at t < -2; FAILS if > +500 ms. t1 and t2 are REPORTED:")
print("  on Llama-2 t1 was +4,710 ms (the tier HARMS); a negative t1 here says that harm is a KV-SIZE property.")
print("  09-11: two rungs added (admission alone under an inert cap; both), so t6/t7/t8 and the 2x2 are REPORTED too.")
for a, lab in ((C, "cpu-only"), (D, "+disk"), (W, "+disk +RULE"), (A, "+disk +ADMISSION"), (BO, "+disk +BOTH")):
    print(f"  {a:<20}({lab:<18}) {dev(a)}  mean ttft {st.mean(rows(a).values())*1000:.0f} ms")
t1, z1 = pair(C, D, "t1 cpu-only -> +disk (the tier COSTS if >0, HELPS if <0)")
t2, z2 = pair(D, W, "t2 disk -> +WAIT RULE (rule recovers if <0)")
t3, z3 = pair(C, W, "t3 cpu-only -> disk + WAIT RULE (THE HEADLINE if <0)")
t6, z6 = pair(D, A, "t6 disk -> +ADMISSION (write mechanism on the tier)")
t7, z7 = pair(C, A, "t7 cpu-only -> +ADMISSION (NOVELTY 2 ALONE vs no disk)")
t5, z5 = pair(W, BO, "t5 +RULE -> +BOTH (does admission ADD to the rule?)")
t8, z8 = pair(A, BO, "t8 +ADMISSION -> +BOTH (does the rule ADD to admission?)")
print()
print("  THE 2x2 (mean TTFT, ms):        no admission      + admission")
print(f"      no fetch rule   {st.mean(rows(D).values())*1000:>12.0f} {st.mean(rows(A).values())*1000:>16.0f}")
print(f"      + fetch rule    {st.mean(rows(W).values())*1000:>12.0f} {st.mean(rows(BO).values())*1000:>16.0f}")
if t3 < 0 and z3 < -2:
    verdict = ("PASS -- on Qwen the three-tier configuration with our rule BEATS LMCache's no-disk configuration. "
               "C5 gains its second model and C10 stops being a Llama-only statement.")
elif t3 > 0.5:
    verdict = ("FAIL CONDITION MET -- disk + rule is still worse than cpu-only by > 500 ms, on the substrate where "
               "a read is cheapest. The rule cannot find paying hits anywhere, and C10's LMCache claim is Llama-only.")
else:
    verdict = ("INCONCLUSIVE -- t3 is within 500 ms of zero: the rule neutralises the tier without beating it. "
               "Report the direction of t1, which is the finding that does not depend on the rule.")
print(f"  VERDICT: {verdict}")
if t1 < 0:
    print("  NOTE: t1 < 0 -- LMCache's disk tier HELPS on Qwen. That is the first evidence we have that the +4,710 ms")
    print("        cost measured on Llama-2 is a property of a 0.5 MB/token KV, not of LMCache's disk path.")
import re as _re
def declines(arm):
    try:
        txt = open(f"logs/serve_lmcache_{arm}.log", errors="replace").read()
        d = max(int(x) for x in _re.findall(r"wait_defer=(\d+)", txt) or [0]); f = max(int(x) for x in _re.findall(r"wait_fetch=(\d+)", txt) or [0])
        return 100.0 * d / (d + f) if d + f else None
    except Exception:
        return None
sw, sb = declines(W), declines(BO)
if sw is not None and sb is not None:
    print(f"  SUBSTITUTION: the wait rule declined {sw:.0f}% of disk hits alone and {sb:.0f}% beside admission (T54 on Llama: 90% -> 1%)")
    print("      -> " + ("the mechanisms SUBSTITUTE on Qwen too" if sw - sb > 30 else "the mechanisms STACK on Qwen: the rule keeps declining beside admission"))
if abs(t8 * 1000) <= 200:
    print(f"  AND: adding the rule to admission moves TTFT {t8*1000:+.0f} ms -- admission alone is as good as the pair here.")
PY
  for P in "${LMP}_cpuonly ${LMP}_disk" "${LMP}_disk ${LMP}_disk_wait" "${LMP}_cpuonly ${LMP}_disk_wait" "${LMP}_disk ${LMP}_admit" "${LMP}_admit ${LMP}_both" "${LMP}_cpuonly ${LMP}_both"; do
    set -- $P
    PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" >> $LOG 2>&1
  done
  echo "=== T53 COMPLETE ($ARMS) ===" >> $LOG
else
  echo "=== T53 FAILED: an arm did not bank, the wait rule never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t53_lmcache_qwen $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
