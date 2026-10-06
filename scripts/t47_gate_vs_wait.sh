#!/bin/bash
# T47 — THE FIXED GATE vs THE WAIT RULE, SAME SESSION, BOTH MODELS (09-05 22:30; the user: "build t47 and chain it after t41").
# One runner, one model per invocation: `t47_gate_vs_wait.sh llama` / `t47_gate_vs_wait.sh qwen` [SUFFIX, default g7].
# T30's machinery verbatim (T34b run_arm / run_guarded / ENOSPC guard / arm verdict / temp stamp).
#
# WHY. T30 measured the wait rule against ALWAYS-FETCH (Llama-2 +2,818 ms; Qwen tie). Against the FIXED GATE the comparison
# is cross-session so far: Llama 5,776 (T30) vs 5,877-5,975 (T29/T34a); Qwen 4,608 (T30) vs 4,711 (T34b), whose always-fetch
# controls agree within 3 ms. The report's sentence "the rule beats the gate on both models" needs both numbers same-session.
#   GATE = RLKV_FETCH_GATE_MODE=fixed, 256 MB   (the ladder's first rung; T29 showed the cap value is not load-bearing)   -- first
#   WAIT = RLKV_FETCH_GATE_MODE=wait            (the zero-constant rule, T30)                                              -- second
#
# PRE-REGISTERED 2026-09-05 22:30, before any arm ran (V = GATE minus WAIT, + = the rule is faster):
#   LLAMA: passes if the rule is not worse than the gate (V >= -100 ms or t > -3); ADDS VALUE if V > +100 ms at t > 3
#          (cross-session prior 100-200 ms); fails if V < -100 ms at t < -3.
#   QWEN:  passes if the rule beats the gate by > 50 ms at t > 3 (the case a byte cap cannot handle: prior 110 ms);
#          INCONCLUSIVE if |V| <= 50 ms; fails if the rule loses > 50 ms at t < -3.
#   QWEN (extended 2026-09-06 15:11, before any arm ran): the session opens with ALWAYS-FETCH (belady_rec_g7q, no gate env) = the
#          final rule's re-measurement of T30 Qwen (w4q ran the PRE-FIX rule 764e099). V0 = ALWAYS-FETCH minus WAIT: passes only if
#          ALSO V0 >= -50 ms (or t > -3); fails if V0 < -50 ms at t < -3.
#   Verify: the fixed banner and deferrals > 0 in GATE, no wait banner; the wait banner and decisions > 0 in WAIT;
#           ALWAYS-FETCH (Qwen): no fixed banner, no wait banner, loads > 0.
MODEL=${1:?usage: t47_gate_vs_wait.sh llama|qwen [SUFFIX]}; SUFFIX=${2:-g7}
case "$MODEL" in qwen) M=q;; llama) M=l;; *) echo "MODEL must be qwen or llama" >&2; exit 2;; esac
SFX="_$MODEL"; [ "$SUFFIX" = g7 ] || SFX="_${MODEL}_$SUFFIX"
LOCK=logs/.t47_gate_vs_wait${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t47_gate_vs_wait${SFX}, exiting" >> logs/t47_gate_vs_wait_${MODEL}_chain.log; exit 0; }
LOG=logs/t47_gate_vs_wait_${MODEL}_chain.log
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
  PORT=8075; REF_WAIT=4.0; ABS_LIMIT=10
  TP=1; RLKV_MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; SSD_B=46976204800; DRAM_B=7633633280; KV_B=3758096384
  WORKLOAD=$PWD/data/workload/hiloc4800/requests.jsonl
else
  # T34a's Llama-2 config VERBATIM (belady_rec_v4's, the Crucial's guard)
  PORT=8076; REF_WAIT=12.5; ABS_LIMIT=20
  TP=2; RLKV_MODEL_PATH=$PWD/models/llama-2-7b-hf; SSD_B=429496729600; DRAM_B=69793218560; KV_B=17179869184
  WORKLOAD=$PWD/data/workload/hiloc4800L/requests.jsonl
fi
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
GATE=gated_${SUFFIX}${M}; WAIT=wait_${SUFFIX}${M}; KEEP=belady_rec_${SUFFIX}${M}
GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"      # the fixed 256 MB gate (T29: the cap value is not load-bearing)
WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"       # the zero-constant rule
KEEP_ENV=""                                                                # always fetch (Qwen only, 09-06 audit: T30's Qwen pair ran the PRE-FIX rule -- this session re-measures the final rule against always-fetch)
say "T47 model=$MODEL tp=$TP workload=$(basename "$(dirname "$WORKLOAD")") arms=$GATE/$WAIT port=$PORT abs_limit=$ABS_LIMIT"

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
LMB=1   # no LMCache phase in T47

# ---------------------------------------------------------------- Llama: the fixed gate, then the wait rule. Qwen: always-fetch first (the final rule's re-measurement), then gate, then wait.
if [ "$MODEL" = qwen ]; then
  run_guarded "$KEEP" first none "$KEEP_ENV"
  run_guarded "$GATE" second "$KEEP" "$GATE_ENV"
  run_guarded "$WAIT" second "$KEEP" "$WAIT_ENV"
else
  run_guarded "$GATE" first none "$GATE_ENV"
  run_guarded "$WAIT" second "$GATE" "$WAIT_ENV"     # both are gated fetching arms: comparable lookup delay -> guarded
fi

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
wstat() { grep -oE "$1=[0-9]+" <<< "$LAST" | tail -1 | cut -d= -f2; }
verify_pair() {
  local GB GW GD WB WG WD PUT SVC
  GB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$GATE.log" 2>/dev/null); GW=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$GATE.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$GATE.log" 2>/dev/null | tail -1); GD=$(wstat fetch_gate_deferred)
  WB=$(grep -c 'WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null)
  LAST=$(grep 'RLKV-SSD tier=' "logs/serve_standard_lru_$WAIT.log" 2>/dev/null | tail -1); WD=$(wstat wait_decisions); PUT=$(wstat wait_prefill_us_per_token); SVC=$(wstat wait_svc_mbps)
  say "  GATE arm: fixed banner=${GB:-0} (>0) wait-banner=${GW:-0} (0) deferred=${GD:-0} (>0)"
  say "  WAIT arm: wait banner=${WB:-0} (>0) decisions=${WD:-0} (>0) prefill ${PUT:-MISSING} us/token service ${SVC:-MISSING} MB/s"
  KB=0; if [ "$MODEL" = qwen ]; then KB=$(grep -cE 'CONGESTION-GATED FETCH ACTIVE|WAIT-VS-RECOMPUTE GATE ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
    say "  ALWAYS-FETCH arm: gate banners=${KB:-0} (0)"; fi
  POK=0; [ "${GB:-0}" -gt 0 ] && [ "${GW:-0}" = 0 ] && [ "${GD:-0}" -gt 0 ] && [ "${WB:-0}" -gt 0 ] && [ "${WD:-0}" -gt 0 ] && [ -n "$PUT" ] && [ -n "$SVC" ] && [ "${KB:-0}" = 0 ] && POK=1
}
verify_pair
ARMS="$GATE $WAIT"; [ "$MODEL" = qwen ] && ARMS="$KEEP $GATE $WAIT"
ALL=1; for A in $ARMS; do [ -s "results/prefetch_ceiling/$A.json" ] || ALL=0; done
VERD=1; for A in $ARMS; do .venv/bin/python3 tools/arm_verdict.py "$A" > /dev/null 2>&1 || VERD=0; done
if [ "$ALL" = 1 ] && [ "$POK" = 1 ] && [ "$VERD" = 1 ]; then
  say "analysis"
  .venv/bin/python - "$GATE" "$WAIT" "$MODEL" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def dev(a):
    try: d=json.load(open(f"logs/device_reads_{a}.json")); return f"device read {d['bytes_read']/1e9:.1f} GB / wrote {d['bytes_written']/1e9:.1f} GB"
    except Exception: return "device_reads: n/a"
G,W,MODEL=sys.argv[1:4]; A,B=rows(G),rows(W); c=sorted(set(A)&set(B))
mg,mw=st.mean([A[i] for i in c]),st.mean([B[i] for i in c]); d=[A[i]-B[i] for i in c]; V=st.mean(d); se=st.stdev(d)/math.sqrt(len(c)); t=V/se
print(f"(T47) FIXED GATE vs WAIT RULE on {MODEL.upper()} (Crucial, conc 8, same session, same-state guarded): gate {mg*1000:.0f} ms, wait rule {mw*1000:.0f} ms over n={len(c)}")
for a in (G,W): print(f"  {a:<16}{dev(a)}  wait {cp.lookup_wait(f'results/prefetch_ceiling/{a}.json')}")
print(f"  RULE OVER GATE (gate minus wait; + = the rule is faster): {V*1000:+.0f} +/- {se*1000:.0f} ms, t={t:+.1f}, n={len(c)}")
if MODEL == "qwen":
    K=G.replace("gated_", "belady_rec_"); A0=rows(K); c0=sorted(set(A0)&set(B)); d0=[A0[i]-B[i] for i in c0]; V0=st.mean(d0); se0=st.stdev(d0)/math.sqrt(len(c0)); t0=V0/se0
    print(f"  FINAL RULE vs ALWAYS-FETCH on Qwen (the T30 Qwen re-measurement; always-fetch {st.mean([A0[i] for i in c0])*1000:.0f} ms): {V0*1000:+.0f} +/- {se0*1000:.0f} ms, t={t0:+.1f}, n={len(c0)}")
    print("  pre-registered (Qwen; priors: the gate loses 114 to always-fetch, the PRE-FIX rule tied it): passes if the final rule is not worse than always-fetch by > 50 ms (t > -3) AND beats the gate by > 50 ms at t > 3; INCONCLUSIVE if |V| <= 50 ms vs the gate; fails if the rule loses > 50 ms at t < -3 to either")
    if (V0 < -0.050 and t0 < -3) or (V < -0.050 and t < -3): verdict = "FAIL CONDITION MET"
    elif V > 0.050 and t > 3: verdict = "PASS"
    else: verdict = "INCONCLUSIVE"
else:
    print("  pre-registered (Llama-2; cross-session prior 100-200 ms): passes if not worse than the gate (V >= -100 ms or t > -3); ADDS VALUE if V > +100 ms at t > 3; fails if V < -100 ms at t < -3")
    verdict = "FAIL CONDITION MET" if (V < -0.100 and t < -3) else ("PASS -- the rule ADDS VALUE over the gate" if (V > 0.100 and t > 3) else "PASS -- not worse than the gate (within 100 ms)")
print(f"  VERDICT ({MODEL}): {verdict}")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$GATE.json" "results/prefetch_ceiling/$WAIT.json" >> $LOG 2>&1
  [ "$MODEL" = qwen ] && PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$WAIT.json" >> $LOG 2>&1
  echo "=== T47 COMPLETE (gate vs wait $MODEL: $ARMS) ===" >> $LOG
else
  echo "=== T47 FAILED ($MODEL): an arm did not bank, a gate never acted, the rule never decided, or an arm verdict is VOID ===" >> $LOG
  echo "ARM_FAILED t47_gate_vs_wait_$MODEL $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
