#!/bin/bash
# T24 — THE HYBRID: THE TTFT-REWARD LEARNER ON TOP OF THE WAIT RULE, vs THE WAIT RULE ALONE (09-05 08:00; the user: "build the
# t24 and t37 runners now"; meeting point 7: "combining the adaptive rule with RL is great as long as it outperforms the rule
# itself"). Llama-2 on the Crucial (where the rule acts: T30 +2,818 ms), same session, T30's machinery verbatim.
#   RULE = RLKV_FETCH_GATE_MODE=wait                        (T30's zero-constant rule; first, absolute guard)
#   HYB  = RLKV_FETCH_GATE_MODE=ttft RLKV_TTFT_FLOOR=wait   (the two-arm Thompson TTFT learner whose FLOOR is the wait rule's
#          decision; it overrides only when its posterior gap >= 0.25 s, at most 30% of decisions, and reverts to the rule for
#          200 requests when its overrides realise worse TTFT than its own estimate of the rule; rewarded from the client's
#          measured TTFT through RLKV_TTFT_FEED -- T20's path, not the prefill hook that misled T26)
#   Both arms carry RLKV_TTFT_FEED (so the client stamps X-Request-Id = rlkv<index>, which T37's decision log joins on) and
#   RLKV_WAIT_DECISION_LOG (T37's within-run lane-4 bound reads the RULE arm's log). The feed is inert in wait mode.
#
# PRE-REGISTERED 2026-09-05 08:00, before any arm ran (V = RULE minus HYB, + = the hybrid is faster):
#   passes if: the hybrid is not worse than the rule (V >= -100 ms, or t > -3) -- the floor holds; and if V > +100 ms at t > 3
#              the learner ADDS value on top of the rule (the RL headline, point 7);
#   fails if:  V < -100 ms at t < -3 -- the floor mechanism failed (overrides cost more than the rule);
#   verify:    RULE has the wait banner and decisions > 0; HYB has the TTFT banner and the 'FLOOR = WAIT RULE' banner,
#              ttft_updates > 0, both actions taken, feed lines > 0; overrides and reverts are reported.
SUFFIX=${1:-h7}; MODEL=llama
SFX=""; [ "$SUFFIX" = h7 ] || SFX="_$SUFFIX"
LOCK=logs/.t24_hybrid${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t24_hybrid${SFX}, exiting" >> logs/t24_hybrid_chain.log; exit 0; }
LOG=logs/t24_hybrid_chain.log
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
PORT=8074; REF_WAIT=12.5; ABS_LIMIT=20
TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
RULE=wait_$SUFFIX; HYB=hybrid_$SUFFIX
RULE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$RULE.jsonl RLKV_WAIT_DECISION_LOG=$PWD/logs/wait_decisions_$RULE.jsonl"
HYB_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=ttft RLKV_TTFT_FLOOR=wait RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$HYB.jsonl RLKV_TTFT_BANDIT_SEED=7 RLKV_TTFT_BANDIT_MARGIN_S=0.25 RLKV_TTFT_BANDIT_OVERRIDE_CAP=0.3 RLKV_WAIT_DECISION_LOG=$PWD/logs/wait_decisions_$HYB.jsonl"
say "T24 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$RULE/$HYB port=$PORT abs_limit=$ABS_LIMIT"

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
LMB=1   # no LMCache phase in T24

# ---------------------------------------------------------------- the pair: the rule alone, then the learner on top of it
rm -f "logs/ttft_feed_$RULE.jsonl" "logs/wait_decisions_$RULE.jsonl" "logs/ttft_feed_$HYB.jsonl" "logs/wait_decisions_$HYB.jsonl"   # append-mode sidecars: fresh per run
run_guarded "$RULE" first none "$RULE_ENV"
run_guarded "$HYB" second "$RULE" "$HYB_ENV"       # a FETCHING arm with the same floor -> comparable lookup delay -> guarded

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$LAST" | tail -1 | cut -d= -f2; }
verify_pair() {
  local RB RT HB HF HW RD UP HFE HDE FEED OVR REV RLOG HLOG
  RB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$RULE.log" 2>/dev/null); RT=$(grep -c 'TTFT-REWARD BANDIT ACTIVE' "logs/serve_standard_lru_$RULE.log" 2>/dev/null)
  HB=$(grep -c 'TTFT-REWARD BANDIT ACTIVE' "logs/serve_standard_lru_$HYB.log" 2>/dev/null); HF=$(grep -c 'TTFT LEARNER FLOOR = WAIT RULE' "logs/serve_standard_lru_$HYB.log" 2>/dev/null); HW=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$HYB.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$RULE.log" 2>/dev/null | tail -1); RD=$(wstat wait_decisions)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$HYB.log" 2>/dev/null | tail -1); UP=$(wstat ttft_updates); HFE=$(wstat ttft_fetch); HDE=$(wstat ttft_defer); OVR=$(wstat ttft_override); REV=$(wstat ttft_reverts)
  FEED=$(wc -l < "logs/ttft_feed_$HYB.jsonl" 2>/dev/null || echo 0); RLOG=$(wc -l < "logs/wait_decisions_$RULE.jsonl" 2>/dev/null || echo 0); HLOG=$(wc -l < "logs/wait_decisions_$HYB.jsonl" 2>/dev/null || echo 0)
  say "  RULE arm: wait banner=${RB:-0} (>0) ttft-banner=${RT:-0} (0) decisions=${RD:-0} (>0) decision-log lines=${RLOG:-0} (>0, T37 reads this)"
  say "  HYB arm: ttft banner=${HB:-0} (>0) floor banner=${HF:-0} (>0) wait-mode banner=${HW:-0} (0); updates=${UP:-0} fetch=${HFE:-0} defer=${HDE:-0} (all > 0) feed lines=${FEED:-0} (>0); overrides=${OVR:-0} reverts=${REV:-0}; decision-log lines=${HLOG:-0}"
  POK=0; [ "${RB:-0}" -gt 0 ] && [ "${RT:-0}" = 0 ] && [ "${RD:-0}" -gt 0 ] && [ "${RLOG:-0}" -gt 0 ] && [ "${HB:-0}" -gt 0 ] && [ "${HF:-0}" -gt 0 ] && [ "${HW:-0}" = 0 ] \
    && [ "${UP:-0}" -gt 0 ] && [ "${HFE:-0}" -gt 0 ] && [ "${HDE:-0}" -gt 0 ] && [ "${FEED:-0}" -gt 0 ] && POK=1
}
verify_pair
ALL=1; for A in "$RULE" "$HYB"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$RULE" "$HYB"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$POK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$RULE" "$HYB" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys, re
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
R,H=sys.argv[1:3]; A,B=rows(R),rows(H); c=sorted(set(A)&set(B))
mr,mh=st.mean([A[i] for i in c]),st.mean([B[i] for i in c]); d=[A[i]-B[i] for i in c]; V=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); t=V/se
print(f"(T24) THE HYBRID (Llama-2, Crucial, conc 8, same session, same-state guarded): wait rule {mr*1000:.0f} ms, rule + TTFT learner {mh*1000:.0f} ms over n={len(c)}")
for a in (R,H): print(f"  {a:<16}{dev(a)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
txt=open(f"logs/serve_standard_lru_{H}.log", errors="replace").read()
def last(k):
    m=re.findall(k+r"=(\d+)", txt); return int(m[-1]) if m else 0
print(f"  learner: updates {last('ttft_updates')}, overrides {last('ttft_override')}, follows {last('ttft_follow')}, reverts {last('ttft_reverts')}, fetch {last('ttft_fetch')}, defer {last('ttft_defer')}")
print(f"  HYBRID VALUE (rule minus hybrid; + = the learner helps): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(c)}")
print("  pre-registered: passes if not worse than the rule (V >= -100 ms or t > -3), and ADDS VALUE if V > +100 ms at t > 3; fails if V < -100 ms at t < -3 (the floor failed)")
if V < -0.100 and t < -3: verdict = "FAIL CONDITION MET (the floor failed)"
elif V > 0.100 and t > 3: verdict = "PASS -- the learner ADDS VALUE on top of the rule"
else: verdict = "PASS -- the floor holds (the learner neither helps nor hurts beyond 100 ms)"
print(f"  VERDICT: {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$RULE.json" "results/prefetch_ceiling/$HYB.json" >> $LOG 2>&1
  echo "=== T24 COMPLETE (hybrid: $RULE/$HYB) ===" >> $LOG
else
  echo "=== T24 FAILED: an arm did not bank, the learner never learned (no updates/feed), a banner is missing, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t24_hybrid $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
