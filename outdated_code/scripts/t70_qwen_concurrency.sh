#!/bin/bash
# T70 — C10's QWEN BOUNDARY: the load at which the wait rule starts paying (2026-09-10).
#
# WHY THIS EXISTS. C10 is the rank-1 contribution and its headline (+2,818 +/- 96 ms) is LLAMA-ONLY. On Qwen the
# same final rule ties always-fetch at -23 +/- 11 ms (T47qwen, banked). The paper currently writes that as "it does
# no harm on the light load", which is a hedge, not a result -- and it leaves RISK 4 at "caveat stands". A hedge
# becomes a boundary condition the moment we can say WHERE the rule starts paying, or state honestly that it does
# not on this substrate at any load the engine can reach.
#
# THE ONE VARIABLE IS OFFERED LOAD, and load here is a PAIR of knobs dialled together:
#
#     level L1 = (client concurrency 8,  engine batch cap 4)   <- T47qwen's operating point, replicated in-session
#     level L2 = (client concurrency 32, engine batch cap 8)   <- the engine at its OWN reported KV ceiling
#
# The batch cap moves with the client because Qwen's GPU KV budget is the binding constraint, and vLLM says so in
# its own words: "GPU KV cache size: 65,536 tokens / Maximum concurrency for 8,192 tokens per request: 8.00x".
# Saturation is therefore a MEASURED fact of this configuration rather than a number I chose: at batch 8 the engine
# is at its KV ceiling, and client concurrency past that adds QUEUE depth without adding tier concurrency -- which
# is why L2 carries 32 clients against 8 slots. Holding the cap at 4 and raising only the client would have added
# queueing and NOT added concurrent tier reads, i.e. it would have tested the wrong thing while looking like a
# load sweep.
#
# WHY BOTH LEVELS RUN FRESH, IN ONE SESSION. T47qwen's banked pair is a perfectly good L1 measurement, and reusing
# it would have halved the machine time. It is not used as the L1 point because the wait path has been touched
# since 09-06 (T68's restricted policy, T55's admission), so a banked L1 and a fresh L2 would differ in code sha
# as well as in load, and the sweep's whole content is the DIFFERENCE between levels. It runs instead as an
# out-of-session corroboration in the analysis.
#
# THE ARM LENGTH IS NOT NEGOTIABLE. The truncation check on T47qwen's banked pair (09-10) shows V = keep - wait
# changing SIGN with n: +48 ms at 600, +19 at 1,800, -7 at 2,400, -23 at 4,800. A short arm here does not lose
# power, it reports the wrong sign. Every arm runs the full 4,800-request workload.
#
# PRE-REGISTERED (data/task_queue.json T70):
#   V_L = mean TTFT(always-fetch) - mean TTFT(wait rule) at level L, paired on the common request indices.
#   PASSES if V_L > +100 ms with t > 3 at SOME level -- C10 can then state "the rule pays above load X and is
#           free below it", a boundary rather than a hedge, and risk 4 closes.
#   FAILS  if the rule ties or loses at EVERY level up to saturation -- C10's scope is then Llama-class KV sizes
#           and the paper must SAY so instead of implying generality from one model.
#   MANIPULATION CHECK (registered, and it gates the reading): L2 must actually be a heavier load than L1 --
#           mean TTFT(L2) > mean TTFT(L1) on the control arms AND the mean tier lookup delay must rise. A tie at
#           L2 means nothing if L2 was not heavier; that outcome is INCONCLUSIVE, not a FAIL.
#   REPORTED, not gated: the deferral share per level. The mechanism claim is that load raises the share; the
#           share is descriptive evidence for it, and Qwen's effect gate deliberately does not band it.
#
#   VERIFY-BY-EFFECT: the wait banner, wait_decisions > 0, a measured prefill cost and service rate on the treatment
#   arms; loads > 0 and NO wait banner on the controls. tools/effect_gate.py checks each arm at 300 and then every
#   600 requests, so a control that silently carries the rule costs five minutes rather than two hours.
#
#   Machinery (run_arm / run_guarded / hard_teardown / guards / ENOSPC guard / effect gate / arm verdict) is
#   scripts/t55_priced_admission.sh's VERBATIM; only the arms, the level loop, the verify and the analysis differ.
MODEL=${1:-qwen}; SUFFIX=${2:-s1}
case "$MODEL" in qwen) M=q;; *) echo "T70 is Qwen's boundary; Llama already has the headline (usage: t70_qwen_concurrency.sh qwen [SUFFIX])" >&2; exit 2;; esac
SFX="_${MODEL}_${SUFFIX}"
LOCK=logs/.t70_qwen_concurrency${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t70_qwen_concurrency${SFX}, exiting" >> logs/t70_qwen_concurrency${SFX}_chain.log; exit 0; }
LOG=logs/t70_qwen_concurrency${SFX}_chain.log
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
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi

# T34b's Qwen config VERBATIM (the banked Qwen arms' provenance); only CONCURRENCY and MAX_NUM_SEQS move.
PORT=8070; TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct
SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
REL_LIMIT=1.4
MILESTONES="600 1200 1800 2400 3000 3600 4200"
# LEVELS are "clientconcurrency:enginebatchcap", lightest FIRST: the light level is the anchor. If the session is
# truncated, what survives is the replication of the banked point plus however much of L2 ran -- and without an
# in-session light point, "the rule pays ABOVE load X" has nothing to be above.
LEVELS="8:4 32:8"
KEEP_ENV=""                                                             # always fetch: the control at every level
WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"    # the final zero-constant rule (T30/T47)

# TREATMENT PREFLIGHT (09-09, T58's lesson): prove the rule's own branch is reachable under WAIT_ENV and NOT
# under the control's env, before any engine starts and before a byte is written.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --env "$WAIT_ENV" \
  --expect wait_decisions --expect wait_svc_mbps --name "t70_wait" >> $LOG 2>&1 || PRE_OK=0
.venv/bin/python3 tools/treatment_preflight.py --env "$KEEP_ENV" \
  --expect wait_decisions --name "t70_keep" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- the wait rule is unreachable under WAIT_ENV, or the always-fetch"
  say "       control reaches it too, which would make every level an A/A."
  echo "=== T70 NOT RUN: the treatment is not reachable, or the control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: the wait rule runs under WAIT_ENV and NOT under the always-fetch control"

say "T70 model=$MODEL workload=$(basename "$(dirname "$WORKLOAD")") levels='$LEVELS' port=$PORT"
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
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}
run_arm() {
  local ARM=$1 ROLE=$2 REFTAG=$3 GUARD=$4 EXTRA=${5:-} B='bench_cl'
  local WAITS=logs/gate_v2_waits_${ARM}.txt ABORT=logs/.gate_v2_abort_${ARM}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  tools/cool_down.sh auto 1200 "$LOG"   # T32: the drive's own floor (Crucial 48 C); equal idle floor for every arm
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  case "$LM_DISK_DIR" in /mnt/tier/*) find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  [ "${FREE_NOW:-0}" -ge 500 ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= 500G)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "$ABORT" "logs/.effect_fail_${ARM}"; : > "$WAITS"
  export RLKV_TEMP_STAMP_EPOCH=$(date +%s)
  local TH0; TH0=$(thermal)
  say "=== $ARM START role=$ROLE guard=$GUARD ref=$REFTAG conc=$LV_CONC seqs=$LV_SEQS abs_limit=$LV_ABS (tier=${TIER_DIR:-data/ssd_tier} nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( LAST=-1; ST=0; DONE_M=""; DONE_E=""
    for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "$ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
      for E in 300 1500 $(seq 2100 600 4800); do
        case " $DONE_E " in *" $E "*) continue;; esac
        [ "$N" -ge "$E" ] || break
        DONE_E="$DONE_E $E"
        if ! .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$E" >> $LOG 2>&1; then
          say "  EFFECT GATE FAILED on $ARM at $E requests -- aborting the arm (no retry)"
          touch "$ABORT" "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; break 2; fi
      done
      for MS in $MILESTONES; do
        case " $DONE_M " in *" $MS "*) continue;; esac
        [ "$N" -ge "$MS" ] || break
        DONE_M="$DONE_M $MS"; W=$(wait_now); [ -n "$W" ] || continue
        echo "$MS $W" >> "$WAITS"; say "  $ARM wait at $MS requests: $W s/lookup"
        [ "$GUARD" = "1" ] || continue
        if [ "$ROLE" = "first" ]; then
          # THE ABSOLUTE LIMIT SCALES WITH THE LEVEL. 10 s/lookup is calibrated at batch 4; the async lookup
          # delay is queueing at the tier and the tier's concurrent-read count IS the engine's batch cap, so a
          # fixed 10 would abort a perfectly healthy L2 arm for being the load it was asked to be. This is the
          # 09-04 bypass-guard mistake in a new place: a guard calibrated at one operating point, applied at
          # another. LV_ABS is derived from the level and printed on the arm's START line.
          [ "$MS" -ge 1200 ] && awk -v w="$W" -v l="$LV_ABS" 'BEGIN{exit !(w > l)}' && {
            say "  SLOW STATE on $ARM: $W s/lookup > $LV_ABS at $MS requests — aborting the arm"
            touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
        elif [ "$MS" -ge 1200 ]; then
          R=$(awk -v m="$MS" '$1==m {print $2}' "logs/gate_v2_waits_${REFTAG}.txt" 2>/dev/null)
          [ -n "$R" ] && awk -v w="$W" -v r="$R" -v l="$REL_LIMIT" 'BEGIN{exit !(w > l*r)}' && {
            say "  STATE MISMATCH on $ARM: $W s/lookup vs $REFTAG $R at $MS requests (> ${REL_LIMIT}x) — aborting the arm"
            touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
        fi
      done
    done ) & local WD=$!
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env CONCURRENCY=$LV_CONC MAX_NUM_SEQS=$LV_SEQS TENSOR_PARALLEL=$TP \
    RLKV_MODEL=$RLKV_MODEL_PATH \
    SSD_BYTES=$SSD_B DRAM_BYTES=$DRAM_B KV_CACHE_BYTES=$KV_B \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$WORKLOAD" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal)) waits: $(tr '\n' ' ' < "$WAITS")"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  if [ -f "$ABORT" ]; then
    rm -f "results/prefetch_ceiling/${ARM}.json" "results/prefetch_ceiling/${ARM}.json.partial.json"
    say "  $ARM ABORTED by the same-state guard; nothing banked; reaping engine"
    tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 2
  fi
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; .venv/bin/python3 tools/arm_verdict.py "$ARM" >> $LOG 2>&1 || say "  ARM VERDICT VOID for $ARM -- the analysis will refuse the set"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}
run_guarded() {
  local ARM=$1 ROLE=$2 REFTAG=$3 EXTRA=${4:-} RC
  tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for TRY in 1 2 3; do
    local G=1; [ "$TRY" = 3 ] && { G=0; say "$ARM attempt 3 runs UNGUARDED — a persistent state still yields data for check 9"; }
    run_arm "$ARM" "$ROLE" "$REFTAG" "$G" "$EXTRA"; RC=$?
    [ -f "logs/.effect_fail_${ARM}" ] && { say "$ARM EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_${ARM}"; return 1; }
    [ "$RC" = 0 ] && return 0
    [ "$RC" = 2 ] && { say "$ARM attempt $TRY aborted by the guard; 10 idle minutes, then retry"; sleep 600; continue; }
    say "$ARM attempt $TRY failed (rc=$RC); teardown then retry"; sleep 60
  done
  say "$ARM GAVE UP after 3 attempts"; return 1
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
LMB=1   # no LMCache phase in T70

# ---------------------------------------------------------------- the sweep: one pair per load level
ARMS=""
for LV in $LEVELS; do
  LV_CONC=${LV%%:*}; LV_SEQS=${LV##*:}
  # the tier's concurrent-read count is the engine's batch cap, so the absolute wait guard scales with it
  LV_ABS=$(awk -v s="$LV_SEQS" 'BEGIN{printf "%d", (10 * s / 4)}')
  KEEP=t70_keep_${SUFFIX}c${LV_CONC}${M}; WAIT=t70_wait_${SUFFIX}c${LV_CONC}${M}
  say "--- LEVEL conc=$LV_CONC seqs=$LV_SEQS: control $KEEP, then treatment $WAIT (abs guard $LV_ABS s/lookup) ---"
  run_guarded "$KEEP" first none    "$KEEP_ENV"
  run_guarded "$WAIT" second "$KEEP" "$WAIT_ENV"
  ARMS="$ARMS $KEEP $WAIT"
done

# ---------------------------------------------------------------- verify-by-effect
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
WOK=1
for LV in $LEVELS; do
  LV_CONC=${LV%%:*}
  KEEP=t70_keep_${SUFFIX}c${LV_CONC}${M}; WAIT=t70_wait_${SUFFIX}c${LV_CONC}${M}
  SW=logs/serve_standard_lru_${WAIT}.log; SK=logs/serve_standard_lru_${KEEP}.log
  WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "$SW" 2>/dev/null); KB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "$SK" 2>/dev/null)
  WD=$(wstat wait_decisions "$SW"); DF=$(wstat wait_defer "$SW"); FT=$(wstat wait_fetch "$SW"); SV=$(wstat wait_svc_mbps "$SW")
  TOT=$(( ${DF:-0} + ${FT:-0} ))
  # PARENTHESES ARE LOAD-BEARING: in awk `printf FMT, expr > x` is a REDIRECTION, not a comparison.
  SHARE=$(awk -v d="${DF:-0}" -v t="$TOT" 'BEGIN{printf "%.1f", (t>0 ? 100*d/t : 0)}')
  say "  level conc=$LV_CONC: wait banner treatment=${WB:-0} (>0), control=${KB:-0} (MUST be 0)"
  say "  level conc=$LV_CONC: wait_decisions=${WD:-0} svc_mbps=${SV:-0} deferral share=${SHARE}% of ${TOT} (reported, not gated)"
  [ "${WB:-0}" -gt 0 ] && [ "${KB:-0}" = 0 ] && [ "${WD:-0}" -gt 0 ] && [ "${SV:-0}" -gt 0 ] || WOK=0
done

ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python3 tools/t70_boundary.py --suffix "$SUFFIX" --model "$M" --levels "$LEVELS" >> $LOG 2>&1
  for LV in $LEVELS; do
    LV_CONC=${LV%%:*}
    PYTHONPATH=.:tools .venv/bin/python3 tools/check_pairing.py \
      "results/prefetch_ceiling/t70_keep_${SUFFIX}c${LV_CONC}${M}.json" \
      "results/prefetch_ceiling/t70_wait_${SUFFIX}c${LV_CONC}${M}.json" >> $LOG 2>&1
  done
  echo "=== T70 COMPLETE (qwen concurrency boundary: $ARMS) ===" >> $LOG
else
  echo "=== T70 FAILED (qwen): an arm did not bank, a control carried the rule, or the rule never decided ===" >> $LOG
  echo "ARM_FAILED t70_qwen_concurrency $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
