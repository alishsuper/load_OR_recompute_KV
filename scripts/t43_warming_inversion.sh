#!/bin/bash
# T43 — IDLE-GATED WARMING ON THE CRUCIAL: the inversion pair, second substrate (09-03 13:05; the user's "follow your recommendation").
# Novelty 3 (C7, WRITEUP B.2-B.4) is entirely Kingston, August: none 8.328 s / qthresh:1 7.137 / blanket 6.845 / clairvoyant 6.576 /
# trough 5.448 s (+2,889 ms; a one-bit idle signal beat clairvoyance by 1,127 ms). Nothing on the Crucial touched it.
# Same session, one engine at a time, Llama-2, T34a's machinery VERBATIM (run_arm / guards / ENOSPC guard + arm verdict) with the
# 4A stochastic schedule (RLKV_SCHED_FILE=stoch_a) that the policy table used; warming is CLIENT-side (the client's warmer):
#   warm_none_w4     no warming (control; absolute guard, role=first)
#   warm_qthresh_w4  RLKV_WARM_POLICY=qthresh:1 -- the queue-trigger family (AttentionStore / PCR / LMCache 5.2): fire when in-flight <= 1
#   warm_trough_w4   RLKV_WARM_POLICY=trough    -- OUR one-bit idle gate: fire only when the client observes an idle engine
#   warm_clair_w4    RLKV_WARM_POLICY=clairv2   -- ON BY DEFAULT since 09-04 12:00 (the user: the inversion needs the oracle arm on the Crucial; T43_CLAIRVOYANT=0 skips it): reads the true schedule; +2 h 35
# Selection is the ONLINE selector (RLKV_WARM_ONLINE=1: no indices file, no foreknowledge) for every warm arm -- B.4 showed selection
# is dead (oracle = first-k = random), so the no-foreknowledge selector is the honest one. Warm arms run WATCHED, not guarded: warms
# add lookups, so the connector's per-lookup delay is not comparable to the control's (the 09-03 bypass lesson); the control keeps
# the absolute guard.
#
# PRE-REGISTERED 2026-09-03 19:40, before any arm ran (second minus first; NEGATIVE = second faster):
#   S1 = none -> trough   < -100 ms at t < -3   (the sign: idle-gated warming helps on the Crucial)
#   S2 = qthresh -> trough < -100 ms at t < -3  (THE INVERSION: the idle gate beats the queue trigger on the second substrate)
#   FALSIFIERS: trough >= none at t > 3 (idle-gated warming hurts here) or qthresh <= trough by > 100 ms at t > 3 (the inversion reverses).
#   Magnitudes expected SMALLER than the Kingston's (slower tier => warms cost more); the SIGNS are the claim (risk 5).
#   Verify-by-effect: every warm arm's sidecar (logs/warm_<arm>.json) has > 0 fired warms and the client log names its policy;
#   the control has none. tools/arm_verdict.py at bank time.
SUFFIX=${1:-w4}; SFX=""; [ "$SUFFIX" = w4 ] || SFX="_$SUFFIX"
LOCK=logs/.t43_warming_inversion${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t43_warming_inversion${SFX}, exiting" >> logs/t43_warming_inversion_chain.log; exit 0; }
LOG=logs/t43_warming_inversion_chain.log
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

PORT=8069
REF_WAIT=12.5     # s/lookup, the CRUCIAL's measured Llama-2 band (09-01: 11.4-12.8)
ABS_LIMIT=20      # the Crucial's guard (1.6 x a 12.5 reference); the Kingston's 12.8 would abort healthy arms
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
NONE=warm_none_$SUFFIX; QT=warm_qthresh_$SUFFIX; TR=warm_trough_$SUFFIX; CL=warm_clair_$SUFFIX
WARM_COMMON="RLKV_WARM_ONLINE=1 RLKV_WARM_LEAD=12 RLKV_WARM_PRIORITY=-1"   # B.3's lead and queue-jumping priority; ONLINE selector, no indices file
NONE_ENV=""                                                                # control: no warming at all
QT_ENV="$WARM_COMMON RLKV_WARM_POLICY=qthresh:1"                            # queue trigger: fire when in-flight <= 1
TR_ENV="$WARM_COMMON RLKV_WARM_POLICY=trough"                               # our one-bit idle gate
CL_ENV="$WARM_COMMON RLKV_WARM_POLICY=clairv2:$PWD/data/sched/stoch_a.json"   # optional: the clairvoyant reads the true schedule (warm_policy.ClairvoyantV2)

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
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" RLKV_WARM_SIDECAR="$PWD/logs/warm_${ARM}.json" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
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

run_watched() {  # a warm arm: watch and record the milestones, never abort (warms add lookups; the delay is not comparable)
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
LMB=1   # no LMCache phase in T43

# ---------------------------------------------------------------- (B) R6 ORACLE TRIPLE on our stack
run_guarded "$NONE" first none "$NONE_ENV"
run_watched "$QT" second "$NONE" "$QT_ENV"
run_watched "$TR" second "$NONE" "$TR_ENV"
ARMS="$NONE $QT $TR"; [ "${T43_CLAIRVOYANT:-1}" = 1 ] && { run_watched "$CL" second "$NONE" "$CL_ENV"; ARMS="$ARMS $CL"; }   # ON by default (user 09-04 12:00); T43_CLAIRVOYANT=0 skips it

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
verify_warm() {
  WARMOK=1
  local A N P
  N=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(sum(1 for r in d if r.get('ok')))" "logs/warm_${NONE}.json" 2>/dev/null || echo 0)
  say "  control verify $NONE: fired warms=${N:-0} (must be 0)"; [ "${N:-0}" = 0 ] || WARMOK=0
  for A in $ARMS; do
    [ "$A" = "$NONE" ] && continue
    N=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(sum(1 for r in d if r.get('ok')))" "logs/warm_${A}.json" 2>/dev/null || echo 0)
    # 09-06 17:00: the policy is attested by the SIDECAR (every fired row carries policy=<name>), not by a client-log banner --
    # the 'warm policy:' log line never reached logs/<arm>.out and this check failed a valid four-arm set (guard variant 5).
    P=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(next((r.get('policy') for r in d if r.get('policy')), ''))" "logs/warm_${A}.json" 2>/dev/null)
    say "  warm verify $A: fired warms=${N:-0} (> 0 required); warm policy: ${P:-MISSING (no policy field in the sidecar)}"
    { [ "${N:-0}" -gt 0 ] && [ -n "$P" ]; } || WARMOK=0
  done
}
verify_warm
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WARMOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - $ARMS >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
def pair(a,b,lab):
    A,B=rows(a),rows(b); c=sorted(set(A)&set(B)); d=[B[i]-A[i] for i in c]; m=st.mean(d); se=st.stdev(d)/math.sqrt(len(c))
    print(f"  {lab:<46}{m*1000:>+7.0f} +/- {se*1000:<4.0f} t={m/se:>+5.1f} n={len(c)}"); return m, m/se
arms=sys.argv[1:]; NONE,QT,TR=arms[0],arms[1],arms[2]; CL=arms[3] if len(arms)>3 else None
print("T43 WARMING INVERSION on the Crucial (Llama-2, conc 8, stoch_a schedule, same session). second minus first; NEGATIVE = second faster")
for a in arms:
    try: n=sum(1 for r in json.load(open(f"logs/warm_{a}.json")) if r.get("ok"))
    except Exception: n=0
    print(f"  {a:<18}mean ttft {st.mean(rows(a).values())*1000:.0f} ms  warms fired {n}  {dev(a)}")
S1,t1=pair(NONE,TR,"S1 none -> trough (idle gate; helps if <0)")
S2,t2=pair(QT,TR,"S2 qthresh -> trough (THE INVERSION if <0)")
pair(NONE,QT,"    none -> qthresh (queue trigger)")
if CL: pair(CL,TR,"    clairvoyant -> trough (Kingston: -1,127 ms)")
print("  Kingston (Aug): none 8,328 / qthresh:1 7,137 / clairvoyant 6,576 / trough 5,448 ms. pre-registered: S1 < -100 at t < -3 and S2 < -100 at t < -3; FALSIFIERS: trough >= none at t > 3, or qthresh beats trough by > 100 at t > 3.")
sign = "S1 HOLDS" if (S1 < -0.100 and t1 < -3) else ("S1 FALSIFIED: idle-gated warming hurts here" if (S1 > 0 and t1 > 3) else "S1 inconclusive")
inv = "S2 HOLDS: the inversion replicates on the Crucial" if (S2 < -0.100 and t2 < -3) else ("S2 FALSIFIED: the queue trigger beats the idle gate here" if (S2 > 0.100 and t2 > 3) else "S2 inconclusive")
print(f"  {sign}; {inv}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$NONE.json" "results/prefetch_ceiling/$TR.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$NONE.json" "results/prefetch_ceiling/$QT.json" >> $LOG 2>&1
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$QT.json" "results/prefetch_ceiling/$TR.json" >> $LOG 2>&1
  echo "=== T43 COMPLETE (warming: $ARMS) ===" >> $LOG
else
  echo "=== T43 FAILED: an arm did not bank, a warm arm never fired, the control warmed, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t43_warming_inversion $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
