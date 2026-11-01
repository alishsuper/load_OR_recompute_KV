#!/bin/bash
# CAP SWEEP — T29 (08-30 14:55; user's ask: "queue T29 right after T27"). Four arms, one session, fast state
# (Llama-2, conc 8, config verbatim from gate_pair_llama_v2.sh): the fixed gate at 256 MB (the reference, absolute
# guard) then 128 MB, 512 MB, 1,024 MB (relative guard 1.4x against the 256 arm's milestones). One variable
# (RLKV_FETCH_GATE_BYTES). The constant was set by hand on 08-27; this measures the loss surface the adaptive rule
# navigates (its cap ran 64 MB..2 GB in the fast state and ~256 MB in the slow state).
#
# PRE-REGISTERED 2026-08-30 14:55, before any arm ran: TTFT is convex in the cap with the optimum well above
# 256 MB in the fast state -- 512 or 1,024 beats 256 by > +100 ms at t > 3. FAIL CONDITION: 256 is the best of the
# four => the rule's +241 came from the transitions, not the level. Every arm's wait beside its delta.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.cap_sweep.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate cap_sweep, exiting" >> logs/cap_sweep_chain.log; exit 0; }
LOG=logs/cap_sweep_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
eval "$(.venv/bin/python tools/claim1_substrate.py logs/drift_ab_chain.log | grep -E '^(TIER_DIR|TRIM|PROFILE)=')"
say "substrate from the A/B verdict: TIER_DIR='${TIER_DIR}' TRIM=${TRIM} PROFILE='${PROFILE}'"
if [ -n "$TIER_DIR" ] && ! mountpoint -q /mnt/tier; then say "falling back to the OS drive"; TIER_DIR=""; fi
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8055
REF_WAIT=8.0      # s/lookup, same-state reference: belady_rec_v9 7.9, gated_g9 8.1
ABS_LIMIT=$(tools/tier_ident.sh "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null | sed -n 's/^TIER_ABS_LIMIT=//p')
ABS_LIMIT=${ABS_LIMIT:-12.8}   # 09-02 (T32): derived per drive; 12.8 is the KINGSTON's and
                               # would false-abort every Crucial arm (which sits at 11.4-12.8 healthy)
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=cap256_s1
CAPS="128 512 1024"
cap_env() { echo "RLKV_FETCH_GATE_BYTES=$(( $1 * 1048576 ))"; }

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
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: both arms start from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json" "$ABORT"; : > "$WAITS"
  local TH0; TH0=$(thermal)
  say "=== $ARM START role=$ROLE guard=$GUARD ref=$REFTAG (tier=${TIER_DIR:-data/ssd_tier} nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( LAST=-1; ST=0; DONE_M=""
    for i in $(seq 1 400); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 8 ] && { say "$ARM STALLED 8 min"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
      # SAME-STATE GUARD: record the wait at each milestone, judge it.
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
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal)) waits: $(tr '\n' ' ' < "$WAITS")"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  if [ -f "$ABORT" ]; then
    # An aborted arm must never bank: remove anything the client wrote for it.
    rm -f "results/prefetch_ceiling/${ARM}.json" "results/prefetch_ceiling/${ARM}.json.partial.json"
    say "  $ARM ABORTED by the same-state guard; nothing banked; reaping engine"
    tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 2
  fi
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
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
    [ "$RC" = 0 ] && return 0
    [ "$RC" = 2 ] && { say "$ARM attempt $TRY aborted by the guard; 10 idle minutes, then retry"; sleep 600; continue; }
    say "$ARM attempt $TRY failed (rc=$RC); teardown then retry"; sleep 60
  done
  say "$ARM GAVE UP after 3 attempts"; return 1
}

run_guarded "$KEEP" first none "$(cap_env 256)"
for C in $CAPS; do run_guarded "cap${C}_s1" second "$KEEP" "$(cap_env $C)"; done

lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
say "analysis (cap sweep vs $KEEP)"
OK=1; for C in 256 $CAPS; do [ -s "results/prefetch_ceiling/cap${C}_s1.json" ] || OK=0; done
if [ "$OK" = 1 ]; then
  .venv/bin/python - "$KEEP" $CAPS >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
K = sys.argv[1]; caps = sys.argv[2:]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A = rows(K); sa = s(K); wk = cp.lookup_wait(f"results/prefetch_ceiling/{K}.json")
print(f"CAP SWEEP (Llama, conc 8, same session, fast state; deltas = 256 MB arm minus cap arm, positive = the cap is better)")
print(f"  256 MB   {K}: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {sa['n_ok']/sa['duration_s']:.3f}  wait {wk:.1f} s/lookup  (reference)")
best = ("256", 0.0, 0.0)
for c in caps:
    a = f"cap{c}_s1"; B = rows(a); sb = s(a); cc = sorted(set(A) & set(B)); d = [A[i] - B[i] for i in cc]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(cc)); wb = cp.lookup_wait(f"results/prefetch_ceiling/{a}.json")
    print(f"  {c:>4} MB   {a}: ttft {sb['ttft_mean']:.3f}  p99 {sb['ttft_p99']:.2f}  thr {sb['n_ok']/sb['duration_s']:.3f}  wait {wb:.1f}  ->  {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}")
    if m > best[1]: best = (c, m, m/se)
print("  pre-registered: 512 or 1,024 beats 256 by > +100 ms at t > 3.", "consistent" if (best[0] in ("512", "1024") and best[1]*1000 > 100 and best[2] > 3) else ("FAIL CONDITION MET: 256 is the best of the four" if best[0] == "256" else "outside the band -- report as measured"))
PY
  for C in $CAPS; do PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/cap${C}_s1.json" 2>&1 | grep -E 'substrate|PAIRING' | sed "s/^/  [$C MB] /" >> $LOG; done
  echo "=== CAP SWEEP COMPLETE ===" >> $LOG
else
  echo "=== CAP SWEEP FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED cap_sweep $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
