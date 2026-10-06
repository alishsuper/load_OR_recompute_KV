#!/bin/bash
# T55 — PRICED STORE ADMISSION (2026-09-10). The criterion C11 states, run live for the first time.
#
# WHY THIS EXISTS. C11 says a block earns tier residency when the recompute it saves in expectation exceeds
# the write it costs. What ships is `touch >= N`, a constant. The figures and the text claim a price; the code
# has never run one. That gap is RISK 20, the highest open risk on the board, and no amount of re-analysis can
# close it -- only an arm can.
#
#     admit iff  P(reuse | touch) x (recompute - read) > write     <=>   P > theta = write / (recompute - read)
#
# Nothing is tuned. recompute is the prefill-seconds-per-token EMA the engine already keeps, times this run's
# tokens; read and write are bytes over this drive's MEASURED service rate; P(reuse|k) is counted online from
# the engine's own sightings, by the same definition tools/sim_priced_admission.py uses off-engine.
#
# QWEN, NOT LLAMA, and that is a finding rather than a convenience. The simulator step (09-07, re-run 09-10 on
# the correct trace) priced both: on Llama-2 a 0.5 MB/token KV makes reading a block back cost 524 us/token
# against 250 us to recompute, so recompute <= read, the margin is negative and the criterion admits NOTHING --
# on that substrate the price says do not write the tier at all, which is T46's empirical finding restated on
# the write side. On Qwen (56 KB/token, GQA) read is 57 us/token against ~300 to recompute, theta = 23.6%, the
# implied k* is 1 against the counter's 2, and the two criteria disagree on 41.7% of 1.27M store decisions.
#
# PRE-REGISTERED (data/task_queue.json T55):
#   Two arms, same session, Qwen2.5-7B: the shipped touch>=2 counter, then the PRICED criterion in its place.
#   V2 = mean TTFT(counter) - mean TTFT(priced), paired on the common request indices.
#   PASSES if V2 > +100 ms at t > 3 AND the admit sets disagree on >= 10% of decisions.
#   FAILS  if V2 < -100 ms at t < -3.
#   INCONCLUSIVE if disagreement < 10% -- the two criteria chose the same blocks and the pair is an A/A.
#   A TIE at >= 10% disagreement is the REGISTERED NULL, not a failure: it says the counter is a sufficient
#   statistic for the price on this tier, which is a result C11 can be written around honestly.
#
#   VERIFY-BY-EFFECT: the PRICED banner; the criterion EVALUATED rather than merely configured --
#   admit_price_decisions > 0, the cold share under 50% by 1,500 requests, at least one P(reuse|k) bucket over
#   its sample floor, a measured theta, and the disagreement over 10%. The failure this arm can actually have
#   is not a wrong threshold: it is running a CONSTANT under a price's name, which a cold start that never
#   warms and a degenerate margin both look like from outside. tools/effect_gate.py checks every one of those
#   at 300 and then every 600 requests, so that costs five minutes rather than six hours.
#
#   Machinery (run_arm / run_guarded / hard_teardown / guards / ENOSPC guard / effect gate / arm verdict) is
#   scripts/t37b_counterfactual.sh's VERBATIM; only the arms, their env, the verify and the analysis differ.
MODEL=${1:-qwen}; SUFFIX=${2:-p1}
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_${MODEL}_${SUFFIX}"
LOCK=logs/.t55_priced_admission${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t55_priced_admission${SFX}, exiting" >> logs/t55_priced_admission${SFX}_chain.log; exit 0; }
LOG=logs/t55_priced_admission${SFX}_chain.log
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
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

if [ "$MODEL" = qwen ]; then
  # T34b's Qwen config VERBATIM (the banked Qwen arms' provenance)
  PORT=8070; REF_WAIT=4.0; ABS_LIMIT=10
  TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
  WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
else
  PORT=8071; REF_WAIT=12.5; ABS_LIMIT=20
  TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
  WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
fi
REL_LIMIT=1.4
MILESTONES="600 1200 1800 2400 3000 3600 4200"
COUNT=t55_count_${SUFFIX}${M}; PRICED=t55_priced_${SUFFIX}${M}
# The counter is the CONTROL and runs first; the price REPLACES it in the treatment arm. Both carry
# RLKV_STORE_ADMIT_SEEN=2 so the admission path is entered identically and the only difference is which
# criterion decides -- the treatment adds exactly one variable.
# RLKV_MEASURE_PREFILL=1 is on BOTH arms and used by NEITHER rule: it installs the scheduler-side prefill
# recorder so the two arms carry the identical hook and differ only in whether the price CONSULTS it. The 09-10
# run failed exactly here -- the recorder installs only for a fetch-gate mode, T55 carries none by design, so
# `c` stayed None and 3,726 of 3,726 decisions took the cold-start branch: the arm admitted everything and
# called it a price. Same shape as T62, where removing the wait rule removed the hook that implements admission.
COUNT_ENV="RLKV_STORE_ADMIT_SEEN=2 RLKV_MEASURE_PREFILL=1"
PRICED_ENV="RLKV_STORE_ADMIT_SEEN=2 RLKV_MEASURE_PREFILL=1 RLKV_STORE_ADMIT_PRICE=1"
say "T55 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$COUNT,$PRICED port=$PORT abs_limit=$ABS_LIMIT"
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
hard_teardown() {
  tools/reap_engine.sh >> $LOG 2>&1 || true
  pkill -9 -f 'from multiprocessing.spawn' 2>/dev/null; sleep 10
  for i in $(seq 1 30); do
    BUSY=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | wc -l)
    [ "$BUSY" = "0" ] && return 0; sleep 10
  done
  say "  WARNING: GPUs still busy after teardown -- refusing to start another engine"; return 1
}
LMB=1   # no LMCache phase in T55

# ---------------------------------------------------------------- the pair: the counter, then the price
# The control runs FIRST and the treatment is guarded against its milestone waits, so a substrate drift
# between them aborts the treatment rather than being read as the price's effect.
run_guarded "$COUNT"  first  none     "$COUNT_ENV"
run_guarded "$PRICED" second "$COUNT" "$PRICED_ENV"

# ---------------------------------------------------------------- verify-by-effect
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_price() {
  local SP=logs/serve_standard_lru_${PRICED}.log SC=logs/serve_standard_lru_${COUNT}.log
  local PB CB AB DEC COLD BK TH AG DG DEGEN TOT SHARE
  PB=$(grep -c 'PRICED STORE ADMISSION ACTIVE' "$SP" 2>/dev/null)
  CB=$(grep -c 'PRICED STORE ADMISSION ACTIVE' "$SC" 2>/dev/null)
  AB=$(grep -c 'STORE ADMISSION ACTIVE' "$SC" 2>/dev/null)
  DEC=$(wstat admit_price_decisions "$SP"); COLD=$(wstat admit_price_cold "$SP")
  BK=$(wstat admit_price_buckets "$SP");    TH=$(wstat admit_price_theta_milli "$SP")
  AG=$(wstat admit_price_agree "$SP");      DG=$(wstat admit_price_disagree "$SP")
  DEGEN=$(wstat admit_price_degenerate "$SP")
  TOT=$(( ${AG:-0} + ${DG:-0} ))
  # PARENTHESES ARE LOAD-BEARING: in awk, `printf FMT, expr > x` is a REDIRECTION, so the unparenthesised
  # form wrote the value into a file literally named "0" and returned an empty SHARE -- which is why the 09-10
  # run logged "DISAGREEMENT: 2470 of 3726 decisions = %".
  SHARE=$(awk -v d="${DG:-0}" -v t="$TOT" 'BEGIN{printf "%.1f", (t>0 ? 100*d/t : 0)}')
  say "  price verify: PRICED banner priced=${PB:-0} (>0), control=${CB:-0} (MUST be 0 -- the control is the shipped counter)"
  say "  price verify: admission banner on the control=${AB:-0} (>0: both arms enter the same admission path)"
  say "  price counters: decisions=${DEC:-0} cold=${COLD:-0} buckets=${BK:-0} theta=${TH:-0}/1000 degenerate=${DEGEN:-0}"
  say "  DISAGREEMENT: ${DG:-0} of ${TOT} decisions = ${SHARE}% (registered: >= 10%, or the pair is an A/A and INCONCLUSIVE)"
  WOK=0
  [ "${PB:-0}" -gt 0 ] && [ "${CB:-0}" = 0 ] && [ "${AB:-0}" -gt 0 ] \
    && [ "${DEC:-0}" -gt 0 ] && [ "${BK:-0}" -gt 0 ] && [ "${TH:-0}" -gt 0 ] \
    && awk -v c="${COLD:-0}" -v d="${DEC:-1}" 'BEGIN{exit !(c < 0.5*d)}' \
    && awk -v s="$SHARE" 'BEGIN{exit !(s >= 10.0)}' && WOK=1
  DISAGREE_SHARE=$SHARE
}
verify_price
ALL=1; for A in "$COUNT" "$PRICED"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$COUNT" "$PRICED"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python3 - "$COUNT" "$PRICED" "$DISAGREE_SHARE" >> $LOG 2>&1 <<'PY'
import json, math, sys, statistics as st
C, P, SHARE = sys.argv[1], sys.argv[2], float(sys.argv[3])
def rows(a):
    d = json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]: r["ttft"] for r in d if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try:
        d = json.load(open(f"logs/device_reads_{a}.json")); return d["bytes_read"]/1e9, d["bytes_written"]/1e9
    except Exception:
        return None, None
print("(T55) PRICED STORE ADMISSION vs THE TOUCH COUNTER (Crucial, Qwen2.5-7B, same session)")
print("  registered: PASS if V2 > +100 ms at t > 3 AND disagreement >= 10%; FAIL if V2 < -100 at t < -3;")
print("  INCONCLUSIVE below 10% disagreement; a TIE at >= 10% is the registered NULL -- the counter is a")
print("  sufficient statistic for the price on this tier -- and is a result, not a failure.")
X, Y = rows(C), rows(P)
common = sorted(set(X) & set(Y))
for a in (C, P):
    r = rows(a); rd, wr = dev(a)
    print(f"  {a:<20}mean ttft {st.mean(r.values())*1000:.0f} ms   n={len(r)}   "
          f"device read {rd if rd is None else round(rd,1)} GB / wrote {wr if wr is None else round(wr,1)} GB")
d = [X[i] - Y[i] for i in common]
V = st.mean(d); se = st.stdev(d)/math.sqrt(len(d)) if len(d) > 1 else float("nan"); t = V/se if se else float("nan")
print(f"  V2 = counter minus priced (+ = the PRICE is faster): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(common)}")
_, wC = dev(C); _, wP = dev(P)
if wC and wP:
    print(f"  device writes: {wC:.1f} GB -> {wP:.1f} GB ({100*wP/wC:.0f}% of the counter's)")
print(f"  admit-set disagreement: {SHARE:.1f}% (registered gate 10%)")
if SHARE < 10.0:
    verdict = ("INCONCLUSIVE -- the price and the counter admitted the same blocks; no TTFT difference between "
               "these arms could be attributed to the criterion")
elif V*1000 > 100 and t > 3:
    verdict = ("PASS -- HEADLINE: the priced criterion C11 STATES beats the touch counter C11 SHIPS, so risk 20 "
               "closes in the claim's favour and the text can describe what the code does")
elif V*1000 < -100 and t < -3:
    verdict = ("FAIL CONDITION MET -- the price is WORSE than the counter it claims to formalise; C11 must be "
               "rewritten around the counter, and the priced form reported as tried and beaten")
else:
    verdict = ("REGISTERED NULL -- the two criteria disagree on which blocks to admit and TTFT does not separate "
               "them: on this tier the touch counter is a sufficient statistic for the price. C11 can say that "
               "honestly, which is what risk 20 asked for")
print(f"  VERDICT: {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python3 tools/check_pairing.py "results/prefetch_ceiling/$COUNT.json" "results/prefetch_ceiling/$PRICED.json" >> $LOG 2>&1
  echo "=== T55 COMPLETE (priced admission $MODEL: $COUNT/$PRICED) ===" >> $LOG
else
  echo "=== T55 FAILED ($MODEL): an arm did not bank, the price never engaged, it never left the cold start, or the two criteria agreed (< 10% disagreement) ===" >> $LOG
  echo "ARM_FAILED t55_priced_admission_$MODEL $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
