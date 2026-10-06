#!/bin/bash
# T30 — THE ZERO-CONSTANT RULE (09-04 11:30; the user's "Build T30 today, run it tonight on Qwen + Llama"). One runner, one model
# per invocation: `t30_wait_rule.sh qwen` / `t30_wait_rule.sh llama` [SUFFIX, default w4]. Machinery is t34b_qwen_quad.sh's
# VERBATIM (run_arm / run_guarded / guards / ENOSPC guard / arm verdict); only the model block, the two arms, the verify and the
# registration differ. A PAIR per model, same session, control beside treatment (the 3,710 ms drift rule):
#   KEEP = always fetch (no gate variable, T31's keep arm; a FRESH control -- the banked belady_rec_q4 / belady_rec_c4 are not reused)
#   WAIT = RLKV_FETCH_GATE_MODE=wait: defer a resident hit iff (in-flight load bytes + this request's bytes) / measured capacity
#          MINUS the GPU backlog wait (queued prefill tokens x measured prefill s/token; added 09-04 23:10 after w5 deferred
#          35 of 36 -- a fetch overlaps with the GPU queue, a recompute joins it) > this request's prompt tokens x measured
#          prefill s/token. Capacity = max(delivered window rate, per-load service EMA); prefill cost = GPU step time /
#          prefill tokens (step-level, 09-04 19:50). Nothing is tuned per drive or per model; cold start = fetch; sticky.
#
# WHY (T34b, 09-04 09:52): the throughput rule (cap = delivered rate x 0.5 s) read Qwen's lightly used tier as a SLOW tier -- the
# cap collapsed to its 64 MB floor and 263 fast fetches were deferred: the rule LOST 144 +/- 18 ms (t 7.8) to always-fetch on Qwen
# while winning +2,618 ms on Llama-2 (T34a). Delivered throughput is demand on an idle tier, not capacity. The zero-constant form
# asks the only question that matters, from measured quantities: would waiting for the tier take longer than recomputing?
#
# PRE-REGISTERED 2026-09-04 11:30, before any arm ran (references are the banked Crucial quads, same drive, cross-session):
#   QWEN  (T34b: keep 4,597 / bypass 6,027 / fixed gate 4,711 / throughput rule 4,741 ms):
#         PASS = the wait rule does not lose > 50 ms to always-fetch at t > 3 (it recognises the idle tier and fetches);
#         FALSIFIER = loses > 100 ms at t > 3 (it repeats the throughput rule's failure); between = INCONCLUSIVE.
#   LLAMA (T34a: keep 8,497 / bypass 6,689 / fixed gate 5,975 / throughput rule 5,879 ms; always-fetch is the WORSE constant here):
#         PASS = the wait rule wins >= 2,000 ms over always-fetch at t > 3 (~80% of the fixed gate's +2,522, i.e. it gates under
#         congestion with no constant and beats the never-fetch constant's cross-session +1,808);
#         FALSIFIER = wins < 1,800 ms (it does not even match never-fetch); between = INCONCLUSIVE.
#   The claim under test (C10, contribution 1): one rule, zero constants, helps where the tier is congested (Llama-2) and does no
#   harm where it is idle (Qwen). Both PASS = C10 SUPPORTED on both models; either FALSIFIER = C10 stays GAP for Tuesday.
#   Guards: the wait arm is a FETCHING arm, so its per-lookup delay is comparable to the control's -> run_guarded (relative 1.4x).
#   Verify-by-effect (verify_wait): the wait banner, decisions > 0 with a measured prefill estimate and a measured service rate,
#   cold-start fetches < 5% of decisions; deferrals MAY be 0 (Qwen). tools/arm_verdict.py knows the wait rule (09-04).
MODEL=${1:?usage: t30_wait_rule.sh qwen|llama [SUFFIX]}; SUFFIX=${2:-w4}
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_$MODEL"; [ "$SUFFIX" = w4 ] || SFX="_${MODEL}_$SUFFIX"
LOCK=logs/.t30_wait_rule${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t30_wait_rule${SFX}, exiting" >> logs/t30_wait_rule_${MODEL}_chain.log; exit 0; }
LOG=logs/t30_wait_rule_${MODEL}_chain.log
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

if [ "$MODEL" = qwen ]; then
  # T34b's Qwen config VERBATIM (the banked Kingston Qwen arms' provenance)
  PORT=8070; REF_WAIT=4.0; ABS_LIMIT=10
  TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
  WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
else
  # T34a's Llama-2 config VERBATIM (belady_rec_v4's, the Crucial's guard)
  PORT=8071; REF_WAIT=12.5; ABS_LIMIT=20
  TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
  WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
fi
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=belady_rec_${SUFFIX}${M}; WAIT=wait_${SUFFIX}${M}
FIXED_ENV=""                                                               # always fetch: no gate variable at all (T31's keep arm)
WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"       # the bytes value only switches the gate path on; the wait mode uses no cap
say "T30 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$KEEP/$WAIT port=$PORT abs_limit=$ABS_LIMIT"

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
LMB=1   # no LMCache phase in T30 (T44 covers LMCache)

# ---------------------------------------------------------------- the pair: fresh always-fetch control, then the wait rule
run_guarded "$KEEP" first none "$FIXED_ENV"
run_guarded "$WAIT" second "$KEEP" "$WAIT_ENV"     # a FETCHING arm: its lookup delay is comparable to the control's -> guarded

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$LAST" | tail -1 | cut -d= -f2; }
verify_wait() {
  local KB WB; KB=$(grep -cE 'FETCH ACTIVE|GATE ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
  WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null | tail -1)
  local DEC COLD DEF FET PUT SVC LW LR FB
  DEC=$(wstat wait_decisions); COLD=$(wstat wait_cold_fetch); DEF=$(wstat wait_defer); FET=$(wstat wait_fetch)
  PUT=$(wstat wait_prefill_us_per_token); SVC=$(wstat wait_svc_mbps); LW=$(wstat wait_last_wait_ms); LR=$(wstat wait_last_recompute_ms); FB=$(wstat fetch_gate_deferred)
  say "  wait verify: control gate banners=${KB:-0} (must be 0); wait banner=${WB:-0} (must be > 0); decisions=${DEC:-0} defer=${DEF:-0} fetch=${FET:-0} cold=${COLD:-0} (decisions > 0, cold < 5%; deferrals MAY be 0 on an idle tier)"
  say "  wait measurements: prefill ${PUT:-MISSING} us/token, service ${SVC:-MISSING} MB/s per load, last decision wait ${LW:-?} ms vs recompute ${LR:-?} ms, fetch_gate_deferred=${FB:-0}"
  WOK=0
  [ "${KB:-0}" = 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${DEC:-0}" -gt 0 ] && [ -n "$PUT" ] && [ -n "$SVC" ] \
    && awk -v c="${COLD:-0}" -v d="${DEC:-1}" 'BEGIN{exit !(c < 0.05*d)}' && WOK=1
}
verify_wait
ALL=1; for A in "$KEEP" "$WAIT"; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in "$KEEP" "$WAIT"; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$KEEP" "$WAIT" "$MODEL" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
K,W,MODEL=sys.argv[1:4]; A,B=rows(K),rows(W); c=sorted(set(A)&set(B))
mk,mw=st.mean([A[i] for i in c]),st.mean([B[i] for i in c]); d=[A[i]-B[i] for i in c]; V=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); t=V/se
print(f"(T30) THE ZERO-CONSTANT RULE on {MODEL.upper()} (Crucial, conc 8, same session, same-state guarded): always-fetch {mk*1000:.0f} ms, wait rule {mw*1000:.0f} ms over n={len(c)}")
for a in (K,W): print(f"  {a:<16}{dev(a)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
print(f"  RULE VALUE (always-fetch minus wait rule; + = the rule helps): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(c)}")
if MODEL == "qwen":
    print("  pre-registered (Qwen; T34b: keep 4,597 / bypass 6,027 / fixed gate 4,711 / throughput rule 4,741 -- the throughput rule LOST 144 +/- 18 ms, t 7.8):")
    print("    PASS = the wait rule does not lose > 50 ms at t > 3 (it recognises the idle tier); FALSIFIER = loses > 100 ms at t > 3; between = INCONCLUSIVE")
    verdict = "FALSIFIER TRIPPED" if (V < -0.100 and t < -3) else ("INCONCLUSIVE (loses 50-100 ms at t > 3)" if (V < -0.050 and t < -3) else "PASS")
else:
    print("  pre-registered (Llama-2; T34a: keep 8,497 / bypass 6,689 / fixed gate 5,975 / throughput rule 5,879 -- always-fetch is the WORSE constant):")
    print("    PASS = the wait rule wins >= 2,000 ms at t > 3 (gates under congestion with no constant, beats never-fetch's +1,808); FALSIFIER = wins < 1,800 ms; between = INCONCLUSIVE")
    verdict = "PASS" if (V >= 2.000 and t > 3) else ("FALSIFIER TRIPPED" if V < 1.800 else "INCONCLUSIVE (wins 1,800-2,000 ms or t <= 3)")
print(f"  VERDICT ({MODEL}): {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$WAIT.json" >> $LOG 2>&1
  echo "=== T30 COMPLETE (wait rule $MODEL: $KEEP/$WAIT) ===" >> $LOG
else
  echo "=== T30 FAILED ($MODEL): an arm did not bank, the wait rule never decided from measurements, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t30_wait_rule_$MODEL $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
