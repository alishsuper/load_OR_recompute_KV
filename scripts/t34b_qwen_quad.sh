#!/bin/bash
# T34b — THE QWEN QUAD ON THE CRUCIAL (09-03 14:50; the user's "Qwen quad: belady / bypass / fixed gate / rule"). Same session,
# one engine at a time. The SECOND MODEL for the rule: on the Kingston the gate vs no gate was +2,721 ms on Llama-2 but
# -113 +/- 17 ms on Qwen (GQA, ~1/9 of Llama-2's KV bytes per token) -- Qwen is the model where the gate HURT, so it is where
# the rule must prove itself. Machinery is t34a_crucial_rerun.sh's VERBATIM (run_arm / run_guarded / guards / ENOSPC guard);
# only the model, its byte budgets, the workload, the labels and the registration differ. LMCache phase: none (T44 covers it).
#
# QWEN CONFIG = the banked Kingston Qwen arms' provenance (qwen_adaptive_n1 / qwen_nogate_n1), unchanged:
#   RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct  TENSOR_PARALLEL=1  CONCURRENCY=8  MAX_NUM_SEQS=4
#   KV_CACHE_BYTES=3758096384  DRAM_BYTES=7633633280  SSD_BYTES=46976204800  workload hiloc4800 (the Qwen one; hiloc4800L is Llama's)
#
# PRE-REGISTERED 2026-09-03 15:00, before any arm ran:
#   R6 triple on Qwen: keep (always fetch) / bypass (never fetch) / gated (fixed 256 MB) / rule (adaptive, hold ON), same session.
#   Expect a SMALLER ceiling than Llama-2's (lighter byte stream => cheaper reads) and the fixed gate near zero or NEGATIVE (Kingston
#   -113): the constant tuned on Llama-2 is the wrong constant here. The RULE's cap should rise on the lighter stream: pre-registered
#   rule share >= fixed-gate share, and the rule not worse than the best constant by > 100 ms at t > 3 (the 'both models' claim).
#   FALSIFIER: rule minus best constant < -100 ms at t < -3 (the rule loses to a constant on the second model).
#   Guards: Qwen's Crucial wait band is unmeasured; the first arm gets a generous absolute limit (ABS_LIMIT below), the rest the
#   1.4x relative guard. Verify-by-effect as T34a (banners, moving cap, fallbacks < 5%) + tools/arm_verdict.py at bank time.
SUFFIX=${1:-q4}; SFX=""; [ "$SUFFIX" = q4 ] || SFX="_$SUFFIX"
LOCK=logs/.t34b_qwen_quad${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t34b_qwen_quad${SFX}, exiting" >> logs/t34b_qwen_quad_chain.log; exit 0; }
LOG=logs/t34b_qwen_quad_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
export TIER_DIR=/mnt/tier/ssd_tier; LM_DISK_DIR=/mnt/tier/lmcache_disk; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
# 09-09: this compared the kernel device name, which is NOT stable -- the 09-08 23:50 reboot swapped ours
# (Crucial nvme1n1 -> nvme0n1) and this guard would have aborted every runner in the tree. The intent was
# always "am I on the Crucial", so ask that: tier_ident.sh identifies the drive by serial, then model.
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
say "lmcache version asserted: $LMV (vllm $(.venv_lmcache/bin/pip show vllm 2>/dev/null | awk '/^Version:/{print $2}') in .venv_lmcache); page cache NOT dropped between arms (sudo -n refuses drop_caches) -- device_reads records block-layer bytes per arm"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8067
REF_WAIT=4.0      # s/lookup: Qwen on the Crucial is UNMEASURED (Kingston Qwen band 1.5-1.8); placeholder for the log line only
ABS_LIMIT=10      # generous first-arm guard for an unmeasured band (Kingston Qwen 1.6 s/lookup; the Crucial is ~3x slower per byte)
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=belady_rec_$SUFFIX; BYP=bypass_$SUFFIX; GATE=gated_$SUFFIX; ADAPT=gated_adaptive_$SUFFIX
FIXED_ENV=""                                                               # always fetch: no gate variable at all (T31's keep arm)
BYP_ENV="RLKV_TIER_READ_BYPASS=1"                                          # never fetch (congestion_test.sh's bypass arm)
GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"
# 4th arm (USER 2026-09-03 07:20): the adaptive RULE is the paper's method; run it beside the Kingston-comparable fixed cap.
# (Llama-2 prior from T33: fixed minus adaptive = -50 +/- 58 ms. Qwen has no direct prior -- see the header registration.)
# ESTIMATOR FIX (2026-09-03): RLKV_FETCH_GATE_HOLD=1 (default) holds the last measured rate across empty 2 s windows; on every
# banked adaptive arm the old estimator fell back to the fixed 256 MB cap at 55-63% of decisions (cap log, 248 samples/arm).
ADAPT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"     # the fixed 256 MB constant

temps() { tail -1 logs/nvme_temp.csv 2>/dev/null; }
# 09-02 (T32): thermal() read /dev/nvme0n1 unconditionally, so every Crucial arm recorded the
# KINGSTON's throttle counters. Resolve the tier's own device once, here.
TIER_NVME=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p')
TIER_NVME=${TIER_NVME:-/dev/nvme0n1}
thermal() {
  sudo -n /usr/sbin/nvme smart-log "${TIER_NVME:-/dev/nvme0n1}" 2>/dev/null \
    | awk -F: '/Thermal Management T1 Total Time/{t1=$2} /Thermal Management T2 Total Time/{t2=$2}
               END{gsub(/[ \t]/,"",t1); gsub(/[ \t]/,"",t2); printf "t1=%s t2=%s", t1?t1:"?", t2?t2:"?"}'
}
# Mean secondary-tier lookup wait so far, from the live engine (outer counter, not tiering_).
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}

# run_arm TAG ROLE REFTAG GUARD [extra_env]
#   ROLE=first  -> absolute guard (ABS_LIMIT at >= 1,200 requests)
#   ROLE=second -> relative guard against REFTAG's milestone waits
#   GUARD=0     -> watch and record, never abort
# returns 0 banked, 1 failed, 2 aborted by the guard
run_arm() {
  local ARM=$1 ROLE=$2 REFTAG=$3 GUARD=$4 EXTRA=${5:-} B='bench_cl'
  local WAITS=logs/gate_v2_waits_${ARM}.txt ABORT=logs/.gate_v2_abort_${ARM}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  tools/cool_down.sh auto 1200 "$LOG"   # T32: the drive's own floor (Crucial 48 C) resolved from the exported TIER_DIR; equal idle floor for both arms
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  # ENOSPC GUARD (2026-09-03): the LMCache arms leave up to ~830 GB under LM_DISK_DIR and the vLLM phase never
  # touched it -- belady_rec_c4 hit "No space left on device" 2 min in and every tier store failed (stores=3509,
  # store_failed=1.77M) while the run looked healthy. Clear the residue and re-check free space before EVERY
  # vLLM engine, not once at launch. run_baseline.sh clears the tier itself; only the LMCache dir is ours.
  case "$LM_DISK_DIR" in /mnt/tier/*) find "${LM_DISK_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  # 10:45 lesson: the previous vLLM arm's tier files (~400 GB) are only cleared by run_baseline.sh AFTER this check, so the
  # check must clear them itself (no engine is running here -- run_arm waited for that above).
  case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true;; esac
  local FREE_NOW; FREE_NOW=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  [ "${FREE_NOW:-0}" -ge 500 ] || { say "ABORT $ARM: /mnt/tier has only ${FREE_NOW}G free before the engine (need >= 500G)"; return 1; }
  say "free space before $ARM: ${FREE_NOW}G (LMCache residue cleared)"
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "$ABORT" "logs/.effect_fail_${ARM}"; : > "$WAITS"
  export RLKV_TEMP_STAMP_EPOCH=$(date +%s)   # T42: provenance stamps the tier temperature at THIS instant, not at client init
  local TH0; TH0=$(thermal)
  say "=== $ARM START role=$ROLE guard=$GUARD ref=$REFTAG (tier=${TIER_DIR:-data/ssd_tier} nvme=$(temps) thermal_before: $TH0) ==="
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
      # SAME-STATE GUARD: record the wait at each milestone, judge it.
      # EFFECT GATE (09-06): verify-by-effect at 300 and 1,500 requests -- tools/effect_gate.py reads the serve log for the
      # counters this arm's treatment must have moved (hits, decisions, reward updates, deferral share on Llama-2, no
      # fatal lines). A FAIL aborts the arm at minute five and is NEVER retried (logs/.effect_fail_<arm>).
      # 09-07: the list REPEATS past 1,500 (every 600 requests to the end of a 4,800-request arm). Once-only
      # checkpoints left a blind window: T49 c9 died at request 892 and burned 40 minutes. DONE_E still judges
      # each milestone exactly once.
      for E in 300 1500 $(seq 2100 600 4800); do
        case " $DONE_E " in *" $E "*) continue;; esac
        [ "$N" -ge "$E" ] || break
        DONE_E="$DONE_E $E"
        if ! .venv/bin/python3 tools/effect_gate.py "$ARM" --at "$E" >> $LOG 2>&1; then
          say "  EFFECT GATE FAILED on $ARM at $E requests -- aborting the arm (no retry)"
          touch "$ABORT" "logs/.effect_fail_${ARM}"; pkill -TERM -f "${B}ient.py"; break 2; fi
      done
      for M in $MILESTONES; do
        case " $DONE_M " in *" $M "*) continue;; esac
        [ "$N" -ge "$M" ] || break
        DONE_M="$DONE_M $M"; W=$(wait_now); [ -n "$W" ] || continue
        echo "$M $W" >> "$WAITS"; say "  $ARM wait at $M requests: $W s/lookup"
        [ "$GUARD" = "1" ] || continue
        if [ "$ROLE" = "first" ]; then
          [ "$M" -ge 1200 ] && awk -v w="$W" -v l="$ABS_LIMIT" 'BEGIN{exit !(w > l)}' && {
            say "  SLOW STATE on $ARM: $W s/lookup > $ABS_LIMIT at $M requests — aborting the arm"
            touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
        elif [ "$M" -ge 1200 ]; then
          # 08-28 14:45: the 600 milestone is fill-phase noise (keep 4.55 -> 9.05 at 1,200) and a
          # 9-minute trim pass sat on gated_g10's first lookups: 7.84 vs 4.55 aborted a healthy arm.
          R=$(awk -v m="$M" '$1==m {print $2}' "logs/gate_v2_waits_${REFTAG}.txt" 2>/dev/null)
          [ -n "$R" ] && awk -v w="$W" -v r="$R" -v l="$REL_LIMIT" 'BEGIN{exit !(w > l*r)}' && {
            say "  STATE MISMATCH on $ARM: $W s/lookup vs $REFTAG $R at $M requests (> ${REL_LIMIT}x) — aborting the arm"
            touch "$ABORT"; pkill -TERM -f "${B}ient.py"; break 2; }
        fi
      done
    done ) & local WD=$!
  # belady_rec_v4's config VERBATIM (scripts/belady_v4_pair.sh); the gated arm adds ONE variable.
  tools/device_reads.sh begin "$ARM" "$TIER_NVME" >> $LOG 2>&1
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=1 \
    RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct \
    SSD_BYTES=46976204800 DRAM_BYTES=7633633280 KV_CACHE_BYTES=3758096384 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$PWD/data/workload/hiloc4800/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  tools/device_reads.sh end "$ARM" "$TIER_NVME" >> $LOG 2>&1
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal)) waits: $(tr '\n' ' ' < "$WAITS")"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  if [ -f "$ABORT" ]; then
    # An aborted arm must never bank: remove anything the client wrote for it.
    rm -f "results/prefetch_ceiling/${ARM}.json" "results/prefetch_ceiling/${ARM}.json.partial.json"
    say "  $ARM ABORTED by the same-state guard; nothing banked; reaping engine"
    tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 2
  fi
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; .venv/bin/python3 tools/arm_verdict.py "$ARM" >> $LOG 2>&1 || say "  ARM VERDICT VOID for $ARM -- the analysis will refuse the set"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}

# run_guarded TAG ROLE REFTAG [extra_env]: up to two guarded attempts, then one unguarded.
run_guarded() {
  local ARM=$1 ROLE=$2 REFTAG=$3 EXTRA=${4:-} RC
  # RESUME (08-28 14:50): a relaunched runner must not re-run an arm that already banked.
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

run_watched() {  # the BYPASS arm (09-04 03:00): a never-fetch arm's per-lookup delay is not comparable to a fetching arm's (its lookups queue behind stores); watch, never abort
  local ARM=$1 ROLE=$2 REFTAG=$3 EXTRA=${4:-} RC
  # RESUME (08-28 14:50): a relaunched runner must not re-run an arm that already banked.
  tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; return 0; }
  for TRY in 1 2 3; do
    local G=0
    run_arm "$ARM" "$ROLE" "$REFTAG" "$G" "$EXTRA"; RC=$?
    [ -f "logs/.effect_fail_${ARM}" ] && { say "$ARM EFFECT GATE FAILED -- not retried"; rm -f "logs/.effect_fail_${ARM}"; return 1; }
    [ "$RC" = 0 ] && return 0
        say "$ARM attempt $TRY failed (rc=$RC); teardown then retry"; sleep 60
  done
  say "$ARM GAVE UP after 3 attempts"; return 1
}


# ---------------------------------------------------------------- teardown (shared)
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
LMB=1   # no LMCache phase in T34b (T44 covers it)

# ---------------------------------------------------------------- (B) R6 ORACLE TRIPLE on our stack
run_guarded "$KEEP" first none "$FIXED_ENV"
run_watched "$BYP"  second "$KEEP" "$BYP_ENV"      # watched: the bypass arm's lookup delay is its own (3.70 vs belady 1.54 on Qwen tripped the guard at 03:01)
run_guarded "$GATE" second "$KEEP" "$GATE_ENV"
run_guarded "$ADAPT" second "$KEEP" "$ADAPT_ENV"

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
verify_r6() {
  local KB GB DG; KB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
  GB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$GATE.log" 2>/dev/null)
  DG=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$GATE.log" 2>/dev/null | tail -1 | cut -d= -f2)
  local WB; WB=$(lookup_wait "$BYP")
  local AB DA MN MX; AB=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null)
  DA=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  MN=$(grep -oE 'fetch_gate_cap_min=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  MX=$(grep -oE 'fetch_gate_cap_max=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  local AF; AF=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$GATE.log" 2>/dev/null)
  say "  R6 verify: keep gate banner=${KB:-0} (must be 0); gated banner=${GB:-0} deferred=${DG:-0} (both > 0); bypass lookup wait='${WB:-none}' (must be empty or ~0)"
  say "  rule verify: adaptive banner=${AB:-0} deferred=${DA:-0} cap ${MN:-?}..${MX:-?} bytes in $ADAPT (banner, deferrals and a MOVING cap required); adaptive-banner-in-fixed=${AF:-0} (must be 0)"
  local HL FB UP; HL=$(grep -oE 'fetch_gate_rate_held=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2); FB=$(grep -oE 'fetch_gate_fallbacks=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2); UP=$(grep -oE 'fetch_gate_cap_updates=[0-9]+' "logs/serve_standard_lru_$ADAPT.log" 2>/dev/null | tail -1 | cut -d= -f2)
  say "  rule estimator: cap updates=${UP:-0} of which held=${HL:-0}, cold-start fallbacks=${FB:-0} (pre-registered: fallbacks < 5% of updates -- the 08-28 estimator fell back at 55-63% of decisions)"
  R6OK=0; [ "${KB:-0}" = 0 ] && [ "${GB:-0}" -gt 0 ] && [ "${DG:-0}" -gt 0 ] && R6OK=1
  ADOK=0; [ "${AB:-0}" -gt 0 ] && [ "${DA:-0}" -gt 0 ] && [ -n "$MN" ] && [ -n "$MX" ] && [ "$MN" != "$MX" ] && [ "${AF:-0}" = 0 ] && ADOK=1
}
verify_r6
ALL=1; for A in "$KEEP" "$BYP" "$GATE" "$ADAPT"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$KEEP" "$BYP" "$GATE" "$ADAPT"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$R6OK" = 1 ] && [ "$ADOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$KEEP" "$BYP" "$GATE" "$ADAPT" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def pair(a,b,lab):
    A,B=rows(a),rows(b); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<44}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}"); return m/se
K,Y,G=sys.argv[1:4]; A,Bp,C=rows(K),rows(Y),rows(G); c=sorted(set(A)&set(Bp)&set(C))
mk,mb,mg=st.mean([A[i] for i in c]),st.mean([Bp[i] for i in c]),st.mean([C[i] for i in c])
best=min(mk,mb); orc=st.mean([min(A[i],Bp[i]) for i in c]); ceil=best-orc; gate=best-mg; share=gate/ceil if ceil>0 else float('nan')
print(f"(B) R6 on the Crucial, QWEN: keep {mk*1000:.0f} ms, bypass {mb*1000:.0f} ms, gated {mg*1000:.0f} ms, oracle {orc*1000:.0f} ms over n={len(c)}")
for a in (K,Y,G): print(f"  {a:<16}{dev(a)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
print(f"  ceiling over the best constant: +{ceil*1000:.0f} ms (Llama-2 Kingston: +1,769; Qwen expected SMALLER); fixed gate over the best constant: +{gate*1000:.0f} ms (Kingston Qwen gate vs no gate: -113); SHARE(fixed) = {100*share:.0f}%")
print("  pre-registered (Qwen): the fixed gate may be ~0 or negative here -- the rule is the arm under test; see (C).")
AD=sys.argv[4]; D=rows(AD); ca=sorted(set(A)&set(Bp)&set(C)&set(D)); ma=st.mean([D[i] for i in ca]); orca=st.mean([min(A[i],Bp[i]) for i in ca]); besta=min(st.mean([A[i] for i in ca]),st.mean([Bp[i] for i in ca]))
ceila=besta-orca; rule=besta-ma; sharea=rule/ceila if ceila>0 else float('nan'); dv=[C[i]-D[i] for i in ca]; V=st.mean(dv); se=st.stdev(dv)/math.sqrt(len(ca))
print(f"(C) THE RULE on the R6 triple: adaptive {ma*1000:.0f} ms; rule over the best constant: +{rule*1000:.0f} ms; SHARE(rule) = {100*sharea:.0f}% vs SHARE(fixed) = {100*share:.0f}%  {dev(AD)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{AD}.json')}")
print(f"  RULE VALUE (fixed 256 MB minus adaptive rule, QWEN, conc 8, Crucial, same session, same-state guarded): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={V/se:+.1f}, n={len(ca)}")
best_arm = K if st.mean([A[i] for i in ca]) <= st.mean([Bp[i] for i in ca]) else Y; BA = rows(best_arm)
db=[D[i]-BA[i] for i in ca]; best_rule=st.mean(db); se_b=st.stdev(db)/math.sqrt(len(ca)); t_b=best_rule/se_b   # rule minus BEST CONSTANT, with its own t (09-04 10:00: the first version judged this with the fixed-vs-rule t and printed 'holds' on a 144 ms loss)
print(f"  rule minus best constant ({best_arm}): {best_rule*1000:+.0f} +/- {se_b*1000:.0f} ms, t={t_b:+.1f}; SHARE(rule) {100*sharea:.0f}% vs SHARE(fixed) {100*share:.0f}%")
print("  pre-registered (Qwen, no direct prior; Kingston gate vs no gate -113): SHARE(rule) >= SHARE(fixed) and the rule not worse than the best constant by > 100 ms at t > 3; FALSIFIER: rule loses to a constant by > 100 ms at t > 3.", "FALSIFIER TRIPPED for the rule on Qwen" if (best_rule > 0.100 and t_b > 3) else "the rule holds on Qwen")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$GATE.json" "results/prefetch_ceiling/$ADAPT.json" >> $LOG 2>&1
  echo "=== T34B COMPLETE (Qwen: $KEEP/$BYP/$GATE/$ADAPT) ===" >> $LOG
else
  echo "=== T34B FAILED: an arm did not bank, a gate never acted, the rule never moved, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t34b_qwen_quad $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
