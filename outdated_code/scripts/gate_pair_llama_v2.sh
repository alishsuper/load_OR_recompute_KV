#!/bin/bash
# CLOSED-LOOP LLAMA GATE PAIR, v2 — the g9 pair re-run WITH A SAME-STATE GUARD.
#
# WHY. The 08-28 pair (gated_g9 06:15, belady_rec_g9 re-run 08:40) is confounded: the keep arm
# fell into the slow substrate state (15.6 s per SSD lookup, 11.56 s mean TTFT, 42% GPU stall)
# while the gated arm sat at 8.1 s/lookup, with the CPU profile pinned to `performance` the whole
# time. The raw +5,145 ms measured two machine states, not the gate. Nothing watched the lookup
# wait while the arm ran, so 2.9 h of GPU went into an arm that was void after its first hour.
# This runner is the same pair — always-fetch vs gated, Llama-2-7B, conc 8, 4,800 requests each,
# config VERBATIM from scripts/gate_pair_llama.sh — with the lookup wait watched from the
# engine's /metrics at request milestones:
#   * first arm: aborted if its wait exceeds ABS_LIMIT (1.6x the same-state reference 8.0 s:
#     belady_rec_v9 7.9, gated_g9 8.1) at >= 1,200 requests;
#   * second arm: aborted if its wait at a milestone exceeds REL_LIMIT x the first arm's wait at
#     the same milestone (the two states differ by 1.7-2.0x; same-state twins by < 1.1x);
#   * an aborted arm never banks; it is retried after 10 idle minutes, twice; the third attempt
#     runs unguarded so that a persistent slow state still yields data for check 9 to judge;
#   * after both arms bank, the pairing gate runs; if check 9 (substrate) FAILS, the arm with the
#     higher wait is re-run once (guarded against the other arm) and the analysis uses the re-run.
# Order: keep first, gated second — the order of the provisional same-state pair.
#
# PRE-REGISTERED 2026-08-27 20:20 (unchanged), restated 2026-08-28 12:15 before any arm ran:
#   * gate value (keep minus gated, mean TTFT) POSITIVE at conc 8: +300..+1,200 ms. The
#     provisional same-state pair (belady_rec_v9 : gated_g9, 7 h apart) gave +602 +/- 120 (t=5.0).
#   * the gate must fire (banner + gate_deferred > 0), else the arm is an A/A' and VOID.
#   * FALSIFIER: gate value < 0 at t < -2 => the closed-loop gate claim leaves the paper and
#     the gate is described only by the open-loop curve.
#   * Throughput reported beside TTFT (n_ok / duration); both arms' per-lookup wait reported
#     beside the delta — a delta without its two waits is not a result of this runner.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.gate_pair_llama_v2.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate gate_pair_llama_v2, exiting" >> logs/gate_pair_llama_v2_chain.log; exit 0; }
LOG=logs/gate_pair_llama_v2_chain.log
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
KEEP=belady_rec_g10; GATE=gated_g10
GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456"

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
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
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

run_guarded "$KEEP" first none
run_guarded "$GATE" second "$KEEP" "$GATE_ENV"

verify_gate() {  # $1 = gated tag -> sets GB, GD
  GB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$1.log" 2>/dev/null)
  GD=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  say "  gate banner=$GB deferred=${GD:-0} in $1 (both MUST be > 0, else the arm is an A/A' and VOID)"
}
lookup_wait() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.1f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }
substrate_verdict() {  # $1 keep tag, $2 gate tag -> prints PASS/WARN/FAIL/NOTE
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$1.json" "results/prefetch_ceiling/$2.json" 2>/dev/null \
    | awk '/substrate:/ {print $1}'
}

if [ -s "results/prefetch_ceiling/$KEEP.json" ] && [ -s "results/prefetch_ceiling/$GATE.json" ]; then
  SV=$(substrate_verdict "$KEEP" "$GATE"); WK=$(lookup_wait "$KEEP"); WG=$(lookup_wait "$GATE")
  say "check 9 on the pair as run: $SV (keep $WK s/lookup, gated $WG)"
  if [ "$SV" = "FAIL" ]; then
    # Re-run the arm with the higher wait, guarded against the other one.
    if awk -v a="$WK" -v b="$WG" 'BEGIN{exit !(a > b)}'; then
      say "keep arm is the deviating one ($WK vs $WG): re-running it once as ${KEEP}_r"
      run_guarded "${KEEP}_r" second "$GATE" && KEEP="${KEEP}_r"
    else
      say "gated arm is the deviating one ($WG vs $WK): re-running it once as ${GATE}_r"
      run_guarded "${GATE}_r" second "$KEEP" "$GATE_ENV" && GATE="${GATE}_r"
    fi
    SV=$(substrate_verdict "$KEEP" "$GATE"); say "check 9 after the re-run ($KEEP vs $GATE): $SV"
  fi
fi

verify_gate "$GATE"
if [ -s "results/prefetch_ceiling/$KEEP.json" ] && [ -s "results/prefetch_ceiling/$GATE.json" ] && [ "${GB:-0}" -gt 0 ] && [ "${GD:-0}" -gt 0 ]; then
  say "analysis ($KEEP vs $GATE)"
  .venv/bin/python - "$KEEP" "$GATE" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
K, G = sys.argv[1], sys.argv[2]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A, B = rows(K), rows(G); c = sorted(set(A) & set(B)); d = [A[i] - B[i] for i in c]
m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c)); sa, sg = s(K), s(G)
ta, tg = sa['n_ok'] / sa['duration_s'], sg['n_ok'] / sg['duration_s']
wk, wg = cp.lookup_wait(f"results/prefetch_ceiling/{K}.json"), cp.lookup_wait(f"results/prefetch_ceiling/{G}.json")
print(f"CLOSED-LOOP GATE VALUE (Llama, conc 8, same session, same-state guarded): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  always fetch {K}: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}  wait {wk:.1f} s/lookup")
print(f"  gated        {G}: ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}  wait {wg:.1f} s/lookup  (throughput {100*(tg/ta-1):+.1f}%)")
for lo, hi, lab in ((0, 600, "fill 0-600"), (600, 2400, "600-2400"), (2400, 4800, "2400-4800")):
    dd = [A[i] - B[i] for i in c if lo <= i < hi]; print(f"  {lab:<12}{st.mean(dd)*1000:+7.0f} ms  n={len(dd)}")
print("  pre-registered +300..+1,200 ms.", "FALSIFIER TRIPPED: gate LOSES at t<-2" if (m < 0 and m/se < -2) else "consistent" if 300 <= m*1000 <= 1200 else "outside the pre-registered band -- report as measured")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  echo "=== GATE PAIR LLAMA V2 COMPLETE ($KEEP vs $GATE) ===" >> $LOG
else
  echo "=== GATE PAIR LLAMA V2 FAILED: an arm did not bank or the gate was inert ===" >> $LOG
  echo "ARM_FAILED gate_pair_llama_v2 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
