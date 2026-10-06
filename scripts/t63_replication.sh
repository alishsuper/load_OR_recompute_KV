#!/bin/bash
# T63 — BOTH HEADLINES REPLICATED IN ONE SESSION (09-08 09:45; the user, on finding the engine idle 52 h against 20.5 h
# of planned work: "queue all three"). Every headline we have is a SINGLE session. T30 banked the wait rule at
# +2,818 +/- 96 ms over always-fetch and T41 banked it at +2,233 +/- 95 ms over MTDS's Eq. 9 -- and T41's pairing check
# needed adjudication before it stood. Neither number has ever been repeated.
#
# CUT TO TWO ARMS 09-08 12:50 (user), because T56 replicated the T30 half for free. Its arm 1 (always-fetch) against
# arm 2 (the shipped rule) is exactly T30's comparison, and it came back +2,794 +/- 95 ms against T30's banked
# +2,818 +/- 96 -- 24 ms apart, different session, different day, n=4,800 both. That half needs no further run.
# What remains unreplicated is T41's: MTDS's Eq. 9 against our rule, still a single session, and the one whose pairing
# check needed adjudication before it stood. So this is T41's pair, repeated.
#   MTDS = their Eq. 9 at the NOMINAL 3.5 GB/s     -- T41's arm, character for character  -- runs FIRST (guarded absolute)
#   WAIT = our zero-constant rule                   -- T30's and T41's arm, character for character
# The three-arm version would additionally have put all three policies against ONE control in one session. That is worth
# having and is not worth 2.6 h and ~8 TB of a drive with ~14 days of runway, now that the T30 half is answered.
#
# NO NEW CODE RUNS. If any env string differs from the banked runs this is not a replication, and
# tests/test_t63_replication.py asserts all three match T30's and T41's exactly.
#
# PRE-REGISTERED 2026-09-08 09:45, before any arm ran:
#   passes if: MTDS minus WAIT > 1,500 ms at t > 3 AND within 500 ms of T41's banked +2,233. Then the prior-art number is
#              reported as a mean over two sessions with its spread, not as a single measurement.
#   fails if:  it flips sign, or lands more than 1,000 ms from +2,233 -- then the effect is SESSION-DEPENDENT and the
#              paper reports a range across sessions rather than a point estimate, and says why.
#   Verify: MTDS carries the mtds banner and not the wait one; WAIT the reverse; mtds_decisions > 0 and
#   wait_decisions > 0 with a measured prefill and service rate.
SUFFIX=${1:-r1}; MODEL=llama
LOCK=logs/.t63_replication_${SUFFIX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t63_replication_${SUFFIX}, exiting" >> logs/t63_replication_${SUFFIX}_chain.log; exit 0; }
LOG=logs/t63_replication_${SUFFIX}_chain.log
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

# T34a's Llama-2 config VERBATIM
PORT=8073; REF_WAIT=12.5; ABS_LIMIT=20
TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
MTDS=mtds_$SUFFIX; WAIT=wait_$SUFFIX
MTDS_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_BPS=3500000000"   # their Eq. 9 at the drive's NOMINAL bandwidth
WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"                              # ours (T30)
say "T41 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$MTDS/$WAIT port=$PORT abs_limit=$ABS_LIMIT"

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
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=$TP \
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
LMB=1   # no LMCache phase in T41

# ------------------------------------------------ two arms: T41's pair, repeated (T56 replicated the T30 half)
run_guarded "$MTDS" first none "$MTDS_ENV"            # their Eq. 9: behaves as always-fetch, the absolute guard's reference (T41)
run_guarded "$WAIT" second "$MTDS" "$WAIT_ENV"        # ours: a fetching arm too, so the lookup delay is comparable

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$LAST" | tail -1 | cut -d= -f2; }
verify_arms() {
  local MB MW WB WM MD WD PUT SVC
  MB=$(grep -c 'MTDS NOMINAL-BANDWIDTH RULE ACTIVE' "logs/serve_standard_lru_$MTDS.log" 2>/dev/null)
  MW=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$MTDS.log" 2>/dev/null)
  WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null)
  WM=$(grep -c 'MTDS NOMINAL-BANDWIDTH RULE ACTIVE' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null)
  # T58 added RLKV_MTDS_BW_MODE; a REPLICATION must run the nominal arm, so its banner must be ABSENT here
  local MMEAS; MMEAS=$(grep -c 'MTDS BANDWIDTH = MEASURED' "logs/serve_standard_lru_$MTDS.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$MTDS.log" 2>/dev/null | tail -1); MD=$(wstat mtds_decisions)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null | tail -1); WD=$(wstat wait_decisions); PUT=$(wstat wait_prefill_us_per_token); SVC=$(wstat wait_svc_mbps)
  say "  MTDS (their Eq. 9, NOMINAL): mtds banner=${MB:-0} (>0) wait banner=${MW:-0} (0) measured banner=${MMEAS:-0} (must be 0 -- a replication runs the nominal arm); decisions=${MD:-0}"
  say "  WAIT (ours):                 wait banner=${WB:-0} (>0) mtds banner=${WM:-0} (0); decisions=${WD:-0} prefill ${PUT:-MISSING} us/token service ${SVC:-MISSING} MB/s"
  POK=0
  [ "${MB:-0}" -gt 0 ] && [ "${MW:-0}" = 0 ] && [ "${MMEAS:-0}" = 0 ] && [ "${MD:-0}" -gt 0 ] \
    && [ "${WB:-0}" -gt 0 ] && [ "${WM:-0}" = 0 ] && [ "${WD:-0}" -gt 0 ] && [ -n "$PUT" ] && [ -n "$SVC" ] && POK=1
}
verify_arms
ALL=1; for A in "$MTDS" "$WAIT"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$MTDS" "$WAIT"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$POK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$MTDS" "$WAIT" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
BANKED_T41 = 2233.0
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"read {d['bytes_read']/1e9:,.0f} GB / wrote {d['bytes_written']/1e9:,.0f} GB"
    except Exception: return "device_reads: n/a"
M, W = sys.argv[1:3]
R = {a: rows(a) for a in (M, W)}
c = sorted(set(R[M]) & set(R[W]))
print("(T63) T41'S PAIR, REPEATED (Llama-2, Crucial, conc 8, same session, same-state guarded)")
print("  The T30 half needed no run: T56's arms 1-2 today gave +2,794 +/- 95 ms against T30's banked +2,818 +/- 96,")
print("  24 ms apart on a different day. What was still a single measurement is the comparison against prior art.")
for a, lab in ((M, "MTDS nominal 3.5 GB/s"), (W, "our wait rule")):
    print(f"  {lab:<24}{st.mean([R[a][i] for i in c])*1000:>7.0f} ms   {dev(a)}   wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
d = [R[M][i] - R[W][i] for i in c]; m = st.mean(d) * 1000; se = st.stdev(d) / math.sqrt(len(d)) * 1000
delta = m - BANKED_T41
print(f"  PRIOR-ART VALUE (MTDS minus ours; + = ours faster): {m:+.0f} +/- {se:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  banked T41: {BANKED_T41:+.0f}   delta {delta:+.0f} ms   "
      f"{'REPRODUCES' if abs(delta) <= 500 else ('SESSION-DEPENDENT' if abs(delta) > 1000 else 'within 1,000 but not 500')}")
print(f"  two-session mean: {(m + BANKED_T41)/2:+.0f} ms   spread {abs(delta):.0f} ms")
print("  pre-registered: PASS if > 1,500 ms at t > 3 AND within 500 ms of +2,233; FAIL if it flips sign or lands more")
print("  than 1,000 ms away, in which case the paper reports a RANGE across sessions and says why")
if m > 1.500 * 1000 and m / se > 3 and abs(delta) <= 500:
    v = "PASS -- the prior-art number reproduces; report it as a two-session mean with its spread"
elif m < 0 or abs(delta) > 1000:
    v = "FAIL CONDITION MET -- session-dependent; the paper reports a RANGE, not a point estimate"
else:
    v = "INCONCLUSIVE -- within 1,000 ms but not 500 of the banked value"
print(f"  VERDICT: {v}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$MTDS.json" "results/prefetch_ceiling/$WAIT.json" >> $LOG 2>&1
  echo "=== T63 COMPLETE (T41 pair repeated: $MTDS/$WAIT) ===" >> $LOG
else
  echo "=== T63 FAILED: an arm did not bank, a rule never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t63_replication $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
