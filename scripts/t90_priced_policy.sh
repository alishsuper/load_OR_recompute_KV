#!/bin/bash
# T90 — THE CONGESTION-PRICED BANDIT: T80's learner with the externality in its objective (2026-09-11).
#
# WHY. T80's learner found the room (its own inversions were +1,230 ms faster each, n=1,038) and lost the arm
# (-511 +/- 59) to two costs its reward could not see: exploration that kept paying after the strata had locked
# (-1,413 s) and the queue time its extra deferrals imposed on the 2,181 requests it never decided (-2,319 s,
# -4.48 s per excess deferral). T89 measures that price near the rule's operating point. If the price there is
# low enough (T90 GATE: PRICE(+5) < 3.0 s), a learner that charges it can invert only where the gain clears it.
#
# TWO CHANGES over T80, both in bounded_fs_tier.py behind knobs that default to T80's behaviour:
#   RLKV_WAIT_POLICY_PRICE_MS   the bar for an inversion that ADDS a deferral (the rule said fetch) is the measured
#                               price, not 0. An inversion that fetches relieves the queue and keeps the bar of 0.
#                               THE PRICE IS READ FROM results/sim/t89_price.json (the +10 arm, the excess a priced
#                               learner is expected to sit at) and never typed anywhere.
#   RLKV_WAIT_POLICY_EPS_LOCKED once a stratum has >= nmin rewards on both sides the coin drops from 20% to 5%.
#                               T80 explored at 20% for 2,200 decisions after its strata had locked by ~400.
#
# ARMS (one session, the rule first): t90_rule_<sfx> (the wait rule as shipped) / t90_priced_<sfx> (the learner).
#
# PRE-REGISTERED (data/task_queue.json T90) -- the same bars as T80, so the two are comparable:
#   PASS if V = rule - learner > +200 ms at t > 3 AND >= 60% of the gain is in the buckets the learner acts in;
#   FAIL if V < -100 ms at t < -3; REGISTERED NULL otherwise (|V| <= 200: the price closes the room the learner
#   could reach, and the paper says "priced correctly, the learner is the rule").
#   PREDICTION, before the run: NULL. Charging the price removes q2 and probably q1 from the inverting set; what is
#   left (q0, +5.1 s against a price of a few seconds) is a few hundred requests' worth of gain, inside the band.
#
#   VERIFY-BY-EFFECT: the T80 ONLINE banner, the CONGESTION PRICE banner and the EXPLORATION LOCKS banner all in
#   the learner's serve log and none in the control's; rewards > 0; explored share 5-40% (locked exploration lands
#   near 9%); estimates in >= 3 quintiles. Machinery is scripts/t90_priced_policy.sh's VERBATIM.
MODEL=${1:-llama}; SUFFIX=${2:-p1}
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_${MODEL}_${SUFFIX}"
LOCK=logs/.t90_priced_policy${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t90_priced_policy${SFX}, exiting" >> logs/t90_priced_policy${SFX}_chain.log; exit 0; }
LOG=logs/t90_priced_policy${SFX}_chain.log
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
RULE=t90_rule_${SUFFIX}${M}; POL=t90_priced_${SUFFIX}${M}
RLOG=$PWD/logs/wait_decisions_${RULE}.jsonl; PLOG=$PWD/logs/wait_decisions_${POL}.jsonl
# The control is the wait rule EXACTLY as shipped. The treatment adds one mechanism: the online policy (six knobs, none fitted).
BASE="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"
RULE_ENV="$BASE RLKV_WAIT_DECISION_LOG=$RLOG RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$RULE.jsonl"
# THE PRICE IS MEASURED, NEVER TYPED: read from T89's banked analysis (the +10 arm). The launcher checked the gate;
# the runner re-reads it so a hand launch cannot run a priced learner without a price.
PRICE_MS=$(.venv/bin/python3 -c "import json; d=json.load(open('results/sim/t89_price.json')); print(int(round(abs(d['arms'][1]['price_s'])*1000)) if d.get('valid') else 0)" 2>/dev/null)
if [ -z "$PRICE_MS" ] || [ "$PRICE_MS" -le 0 ]; then
  say "ABORT: no measured price in results/sim/t89_price.json (T89 not banked, or INVALID)"
  echo "=== T90 NOT RUN: no measured price ===" >> $LOG; exit 1
fi
say "congestion price from T89 (the +10 arm): ${PRICE_MS} ms per added deferral; exploration locks at 5%"
POL_ENV="$BASE RLKV_WAIT_DECISION_LOG=$PLOG RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$POL.jsonl RLKV_WAIT_POLICY_ONLINE=1 RLKV_WAIT_POLICY_EPS=0.2 RLKV_WAIT_POLICY_NMIN=10 RLKV_WAIT_POLICY_WINDOW=500 RLKV_WAIT_POLICY_WARMUP=100 RLKV_WAIT_POLICY_FORGET=300 RLKV_WAIT_POLICY_SEED=80 RLKV_WAIT_POLICY_PRICE_MS=$PRICE_MS RLKV_WAIT_POLICY_EPS_LOCKED=0.05"
# 09-10 16:45: THE ARM NAMES AND ENVS USED TO BE DEFINED 40 LINES BELOW THIS POINT, and the preflight
# therefore ran with POL_ENV and RULE_ENV both EMPTY. It built a default tier (mode=fixed, cap 0), the
# policy branch was unreachable in the HARNESS rather than in the arm, and T79 refused to start at 16:45
# with the machine idle behind it. The check that exists to stop an arm running as something else was
# itself running as something else. They are defined here now, immediately before the only thing that
# reads them this early. tests/test_preflight_after_env.py enforces the order for every runner.
# TREATMENT PREFLIGHT. tools/treatment_preflight.py was written 09-09 after T58's measured arm ran twice
# without executing its own rule -- and until now NO runner called it. It builds a tier from THIS arm's
# env, drives a real load and six real decisions, and checks the counter written only inside the branch
# this arm exists to exercise. It costs no writes and happens before the quiet-wait, so an unreachable
# treatment aborts in seconds rather than after a cool-down and an engine start.
PRE_OK=1
.venv/bin/python3 tools/treatment_preflight.py --env "$POL_ENV" \
  --expect wait_policy_decisions --expect wait_policy_warmup --name "$POL" >> $LOG 2>&1 || PRE_OK=0
# (wait_policy_inverted is NOT expected here: the preflight's six decisions carry identical margins, ties rank
#  high, and a margin equal to its whole window follows the rule by design. The effect gate proves inversion live.)
# and the CONTROL must NOT move them: a counter that moves for both arms identifies nothing.
.venv/bin/python3 tools/treatment_preflight.py --env "$RULE_ENV" \
  --expect wait_policy_decisions --name "$RULE" >> $LOG 2>&1 && PRE_OK=0
if [ "$PRE_OK" != 1 ]; then
  say "ABORT: treatment preflight failed -- either the policy branch is unreachable under POL_ENV, or the"
  say "       control reaches it too, which would make the pair an A/A. See the preflight lines above."
  echo "=== T90 NOT RUN: the treatment is not reachable, or the control carries it too ===" >> $LOG
  exit 1
fi
say "treatment preflight: the policy branch runs under POL_ENV and NOT under RULE_ENV"
Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

if [ "$MODEL" = qwen ]; then
  PORT=8070; REF_WAIT=4.0; ABS_LIMIT=10
  TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
  WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
else
  # T34a's Llama-2 config VERBATIM (belady_rec_v4's, the Crucial's guard)
  PORT=8071; REF_WAIT=12.5; ABS_LIMIT=20
  TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
  WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
fi
REL_LIMIT=1.4
MILESTONES="600 1200 1800 2400 3000 3600 4200"
say "T90 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$RULE,$POL port=$PORT abs_limit=$ABS_LIMIT"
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
LMB=1   # no LMCache phase in T90

# ---------------------------------------------------------------- the pair: the rule, then the policy
rm -f "$RLOG" "$PLOG"
run_guarded "$RULE" first  none    "$RULE_ENV"
run_guarded "$POL"  second "$RULE" "$POL_ENV"

# ---------------------------------------------------------------- verify-by-effect
wstat() { grep -oE "$1=[0-9]+" "$2" 2>/dev/null | cut -d= -f2 | sort -n | tail -1; }
verify_policy() {
  local SP=logs/serve_standard_lru_${POL}.log SR=logs/serve_standard_lru_${RULE}.log
  local PB RB WB DEC INV WU EX RW STRATA POST EXSHARE SHARE NROWS NINV NEX
  PB=$(grep -c 'T80 ONLINE' "$SP" 2>/dev/null)
  PRB=$(grep -c 'CONGESTION PRICE ACTIVE' "$SP" 2>/dev/null); LKB=$(grep -c 'EXPLORATION LOCKS' "$SP" 2>/dev/null)
  PRC=$(grep -c 'CONGESTION PRICE ACTIVE' "$SR" 2>/dev/null)
  RB=$(grep -c 'RESTRICTED WAIT POLICY ACTIVE' "$SR" 2>/dev/null)
  WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "$SR" 2>/dev/null)
  DEC=$(wstat wait_policy_decisions "$SP"); INV=$(wstat wait_policy_inverted "$SP"); WU=$(wstat wait_policy_warmup "$SP")
  EX=$(wstat wait_policy_explored "$SP"); RW=$(wstat wait_policy_rewards "$SP")
  STRATA=$(grep -oE 'wait_policy_online_q[0-4]_est_milli=-?[0-9]+' "$SP" 2>/dev/null | cut -d_ -f4 | sort -u | wc -l)
  # Same redirection trap as T55's and T79's verify: without the parentheses awk reads `> 0` as an output
  # redirection and the share comes back EMPTY, failing a healthy arm.
  POST=$(awk -v d="${DEC:-0}" -v w="${WU:-0}" 'BEGIN{p=d-w; printf "%d", (p>0 ? p : 0)}')
  EXSHARE=$(awk -v e="${EX:-0}" -v p="${POST:-0}" 'BEGIN{printf "%.1f", (p>0 ? 100*e/p : 0)}')
  SHARE=$(awk -v i="${INV:-0}" -v d="${DEC:-0}" 'BEGIN{printf "%.1f", (d>0 ? 100*i/d : 0)}')
  NROWS=$(wc -l < "$PLOG" 2>/dev/null | tr -dc 0-9); NINV=$(grep -c '"policy_inverted":true' "$PLOG" 2>/dev/null); NEX=$(grep -c '"explored":true' "$PLOG" 2>/dev/null)
  say "  policy verify: banner online=${PB:-0} (>0) control=${RB:-0} (MUST be 0); wait rule banner on the control=${WB:-0} (>0)"
  say "  price verify: price banner=${PRB:-0} (>0) lock banner=${LKB:-0} (>0) on the learner; price banner on the control=${PRC:-0} (MUST be 0)"
  say "  policy counters: decisions=${DEC:-0} warm-up=${WU:-0} (configured 100) rewards=${RW:-0} (>0: the feed reaches the learner)"
  say "                   explored=${EX:-0} of ${POST} post-warm-up = ${EXSHARE}% (registered 5-40% around eps=20%)"
  say "                   quintiles with an estimate: ${STRATA:-0} of 5 (>= 3); inverted=${INV:-0} = ${SHARE}% (REPORTED, not banded)"
  say "  decision log: rows=${NROWS:-0}, policy_inverted=true: ${NINV:-0}, explored=true: ${NEX:-0} ($PLOG)"
  WOK=0
  [ "${PB:-0}" -gt 0 ] && [ "${RB:-0}" = 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${DEC:-0}" -gt 0 ] && [ "${RW:-0}" -gt 0 ] \
    && [ "${PRB:-0}" -gt 0 ] && [ "${LKB:-0}" -gt 0 ] && [ "${PRC:-0}" = 0 ] \
    && [ "${STRATA:-0}" -ge 3 ] && awk -v s="$EXSHARE" 'BEGIN{exit !(s >= 5.0 && s <= 40.0)}' && WOK=1
  INV_SHARE=$SHARE
}
verify_policy
ALL=1; for A in "$RULE" "$POL"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$RULE" "$POL"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis (the registration is printed before any number)"
  .venv/bin/python3 - "$RULE" "$POL" "$PLOG" "$INV_SHARE" >> $LOG 2>&1 <<'PY'
import json, math, re, sys, statistics as st
R, P, PLOG, SHARE = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
_RID = re.compile(r"rlkv\d{6}")
def rows(a):
    d = json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"]
    return {r["index"]: r["ttft"] for r in d if not r.get("error") and r.get("ttft") is not None}
print("(T90) THE CONGESTION-PRICED BANDIT vs THE WAIT RULE (Crucial, Llama-2 TP2, same session; the price from T89, exploration locked at 5%)")
print("  registered: PASS if V > +200 ms at t > 3 AND >= 60% of the gain is in the buckets the policy acts in;")
print("  FAIL if V < -100 ms at t < -3; the REGISTERED NULL is |V| <= 200 ms -- the room is real, reachable in")
print("  replay, and not reachable by a learner whose actions change the state it measures (the footprint result).")
X, Y = rows(R), rows(P)
common = sorted(set(X) & set(Y))
for a, lab in ((R, "rule"), (P, "policy")):
    r = rows(a)
    print(f"  {a:<18}({lab:<6}) mean ttft {st.mean(r.values())*1000:.0f} ms   n={len(r)}")
d = [X[i] - Y[i] for i in common]
V = st.mean(d); se = st.stdev(d)/math.sqrt(len(d)) if len(d) > 1 else float("nan"); t = V/se if se else float("nan")
print(f"  V = rule minus policy (+ = the POLICY is faster): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(common)}")
print(f"  policy inverted {SHARE:.1f}% of its decisions (reported, not banded)")
try:
    SP = open(f"logs/serve_standard_lru_{P}.log", errors="ignore").read()
    def last(k):
        v = re.findall(r"\b%s=(-?\d+)" % k, SP); return int(v[-1]) if v else None
    print("  the learner's final estimates (followed - inverted, ms; + = inverting faster) and rewards per action:")
    for q in range(5):
        e, nf, ni = last(f"wait_policy_online_q{q}_est_milli"), last(f"wait_policy_online_q{q}_n_follow"), last(f"wait_policy_online_q{q}_n_invert")
        print(f"    q{q}: est {e if e is not None else 'n/a':>7}   followed n={nf if nf is not None else 0:<5} inverted n={ni if ni is not None else 0}")
    print(f"  explored {last('wait_policy_explored') or 0} decisions; rewards {last('wait_policy_rewards') or 0}; warm-up {last('wait_policy_warmup') or 0}")
except OSError:
    pass
# ATTRIBUTION: is the gain where the bound said the room was?
inv_ids, fol_ids = set(), set()
try:
    for line in open(PLOG):
        line = line.strip()
        if not line: continue
        row = json.loads(line)
        m = _RID.search(str(row.get("req_id") or ""))
        if not m: continue
        (inv_ids if row.get("policy_inverted") else fol_ids).add(int(m.group(0)[4:]))
except FileNotFoundError:
    pass
gi = [X[i] - Y[i] for i in common if i in inv_ids]
gf = [X[i] - Y[i] for i in common if i in fol_ids]
attributed = None
if gi and gf:
    tot = sum(gi) + sum(gf)
    attributed = (sum(gi) / tot) if tot else None
    print(f"  attribution: {len(gi):,} requests where the policy INVERTED contribute {st.mean(gi)*1000:+.0f} ms each;")
    print(f"               {len(gf):,} where it FOLLOWED the rule contribute {st.mean(gf)*1000:+.0f} ms each")
    if attributed is not None:
        print(f"               -> {attributed:.0%} of the total gain comes from the buckets the policy acts in (registered >= 60%)")
if V*1000 > 200 and t > 3 and (attributed is None or attributed >= 0.60):
    verdict = ("PASS -- HEADLINE: a learner that fits nothing, explores inside the rule's own quintiles and rewards itself "
               "from the client's feed BEATS the wait rule. The lane-4 headroom is reachable in-engine by a causal, "
               "self-calibrating policy, and C6 stops being a pure negative")
elif V*1000 > 200 and t > 3:
    verdict = (f"PASS ON TTFT, FAILS ATTRIBUTION ({attributed:.0%} < 60%): the policy is faster but the gain is not "
               "coming from the buckets it acts in, so the mechanism is not the one registered -- report as such")
elif V*1000 < -100 and t < -3:
    verdict = ("FAIL CONDITION MET -- the online learner is WORSE than the rule it is anchored to. Its estimates were "
               "causal and taken under its own regime, so what beat it is the footprint: acting on the room changes "
               "the queueing state the room was measured in. Read the per-quintile table above before saying more")
else:
    verdict = ("REGISTERED NULL -- the room is real, a learner reaches it in prequential replay, and a learner that "
               "acts on it live does not: its own actions move the state the room was measured in. This is the "
               "footprint result -- a mechanism, and C6's strongest form")
print(f"  VERDICT: {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python3 tools/check_pairing.py "results/prefetch_ceiling/$RULE.json" "results/prefetch_ceiling/$POL.json" >> $LOG 2>&1
  echo "=== T90 COMPLETE (online policy $MODEL: $RULE/$POL) ===" >> $LOG
else
  echo "=== T90 FAILED ($MODEL): an arm did not bank, the learner never engaged, was never rewarded, stopped exploring, or has estimates in fewer than 3 quintiles ===" >> $LOG
  echo "ARM_FAILED t90_priced_policy_$MODEL $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
