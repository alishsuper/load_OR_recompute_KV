#!/bin/bash
# ROBUST PAIR — learned-controller lane, STEP 3 (T16): the fixed 256 MB gate vs the learned controller
# in the INDUCED slow state (08-29 13:20; prepared for Sunday at the user's ask, launched only on GO).
#
# WHY. The slow substrate state is where the constant fails (risk 1) and where a controller that
# measures should shine -- the advisor's argument in one experiment. It is induced on demand:
# `power-saver` reproduces it 1.76x (recovery v2, 08-29 00:15). Both arms run under power-saver with
# logs/PROFILE_HOLD set so the keeper does not re-pin, and the EPP is re-verified right before each
# engine starts (a mismatch VOIDS the arm). MODE=$1 selects the treatment: bandit (step 2's learner),
# ttft (T20's), or adaptive (the hand rule). The absolute guard is lifted to 20 s/lookup (the induced
# state sits at 11-12; only a catastrophe aborts); the relative guard (1.4x) still holds the two arms
# to one state. Config verbatim from bandit_pair.sh; one variable differs (the gate mode).
#
# PRE-REGISTERED 2026-08-29 13:20, before any arm ran (docs/notes/learned_gate_plan.md, step 3):
#   * the controller's advantage over the fixed gate in the slow state EXCEEDS its fast-state advantage
#     (fast-state reference computed at analysis time from the banked pairs: gated_g11:adaptive_g11 plus
#     adaptive_gNN:<mode>_gNN, index-paired), at t > 3.
#   * FALSIFIER: smaller than the fast-state advantage => the controller is not using the drive-state
#     signal; feature ablation next (T20 context), and the slow state stays a guard-only matter.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.robust_pair.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate robust_pair, exiting" >> logs/robust_pair_chain.log; exit 0; }
LOG=logs/robust_pair_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set performance 2>/dev/null; }
trap 'restore_profile; rm -f logs/PROFILE_HOLD; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
eval "$(.venv/bin/python tools/claim1_substrate.py logs/drift_ab_chain.log | grep -E '^(TIER_DIR|TRIM|PROFILE)=')"
say "substrate from the A/B verdict: TIER_DIR='${TIER_DIR}' TRIM=${TRIM} PROFILE='${PROFILE}'"
if [ -n "$TIER_DIR" ] && ! mountpoint -q /mnt/tier; then say "falling back to the OS drive"; TIER_DIR=""; fi
say "substrate PROFILE='$PROFILE' from the A/B verdict is NOT applied here: this pair runs the induced slow state"
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

MODE=${1:-bandit}
case "$MODE" in bandit) BANNER='BANDIT FETCH GATE ACTIVE'; STATP=bandit; FEED_ENV="";;
  ttft) BANNER='TTFT-REWARD BANDIT ACTIVE'; STATP=ttft; FEED_ENV="RLKV_TTFT_FEED=$PWD/logs/ttft_feed_${MODE}_ps.jsonl";;
  adaptive) BANNER='ADAPTIVE FETCH GATE ACTIVE'; STATP=fetch_gate_cap; FEED_ENV="";;
  *) say "unknown MODE '$MODE'"; echo "=== ROBUST PAIR FAILED: unknown mode ===" >> $LOG; exit 1;; esac
epp() { cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null; }
# INDUCE the slow state: power-saver, keeper held; verified by effect (EPP must read 'power').
touch logs/PROFILE_HOLD; sleep 2
sudo -n powerprofilesctl set power-saver 2>>$LOG
[ "$(epp)" = "power" ] || { say "could not induce power-saver (epp=$(epp))"; echo "=== ROBUST PAIR FAILED: profile ===" >> $LOG; exit 1; }
say "induced slow state: profile=$(powerprofilesctl get) epp=$(epp) (keeper held)"

PORT=8055
REF_WAIT=8.0      # s/lookup, same-state reference: belady_rec_v9 7.9, gated_g9 8.1
ABS_LIMIT=20      # induced slow state sits at 11-12 s/lookup (rec2_b); only a catastrophe aborts
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=gated_ps; GATE=${MODE}_ps
FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"
GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=$MODE $FEED_ENV"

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
  [ "$(epp)" = "power" ] || { say "$ARM VOID: EPP reads '$(epp)', wanted power -- the keeper or another process changed the profile; not starting"; return 1; }
  rm -f "logs/ttft_feed_${ARM}.jsonl"   # fresh feed per attempt (ttft mode)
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

run_guarded "$KEEP" first none "$FIXED_ENV"
run_guarded "$GATE" second "$KEEP" "$GATE_ENV"

verify_gate() {  # $1 = bandit tag -> sets GB (banner) and GD (0 unless updates > 0 AND both actions taken)
  local AB; AB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
  GB=$(grep -c "$BANNER" "logs/serve_standard_lru_$1.log" 2>/dev/null)   # 08-30: was single-quoted -> grepped the literal '$BANNER' -> false VOID
  local UP F DF; UP=$(grep -oE '$STATP_updates=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  F=$(grep -oE '$STATP_fetch=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  DF=$(grep -oE '$STATP_defer=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  if [ "$MODE" = adaptive ]; then GD=${UP:-0}; else GD=0; [ "${UP:-0}" -gt 0 ] && [ "${F:-0}" -gt 0 ] && [ "${DF:-0}" -gt 0 ] && GD=$UP; fi
  say "  keep banner=$AB in $KEEP; treatment banner=$GB updates=${UP:-0} fetch=${F:-0} defer=${DF:-0} in $1 (banner, updates and both actions required, else the arm is an A/A' and VOID)"
  [ "${AB:-0}" -gt 0 ] || GB=0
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
      run_guarded "${KEEP}_r" second "$GATE" "$FIXED_ENV" && KEEP="${KEEP}_r"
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
print(f"ROBUST VALUE (fixed gate minus ${MODE} controller, Llama, conc 8, INDUCED SLOW STATE, same session): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  keep         {K}: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}  wait {wk:.1f} s/lookup")
print(f"  treatment    {G}: ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}  wait {wg:.1f} s/lookup  (throughput {100*(tg/ta-1):+.1f}%)")
for lo, hi, lab in ((0, 600, "fill 0-600"), (600, 2400, "600-2400"), (2400, 4800, "2400-4800")):
    dd = [A[i] - B[i] for i in c if lo <= i < hi]; print(f"  {lab:<12}{st.mean(dd)*1000:+7.0f} ms  n={len(dd)}")
import os
mode = G.split("_")[0]
def pair_delta(a, b):
    if not (os.path.exists(f"results/prefetch_ceiling/{a}.json") and os.path.exists(f"results/prefetch_ceiling/{b}.json")): return None
    X, Y = rows(a), rows(b); cc = sorted(set(X) & set(Y)); return st.mean(X[i] - Y[i] for i in cc) if cc else None
fast = pair_delta("gated_g11", "adaptive_g11")
if mode != "adaptive":
    step = next((pair_delta(k, g) for k, g in (("adaptive_g12", "bandit_g12"), ("adaptive_g13", "ttft_g13")) if g.startswith(mode)), None)
    fast = None if (fast is None or step is None) else fast + step
if fast is None: print("  fast-state reference unavailable (a banked pair is missing) -- report the slow-state value as measured")
else:
    print(f"  fast-state advantage of {mode} over the fixed gate (banked pairs, index-paired): {fast*1000:+.0f} ms")
    print("  " + ("CONSISTENT: the controller's advantage is LARGER in the induced slow state" if (m > fast and m/se > 3) else "FALSIFIER TRIPPED: the advantage is not larger in the slow state -- the drive-state signal is not being used"))
print("  pre-registered: slow-state advantage > fast-state advantage (see reference below) at t > 3.")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  echo "=== ROBUST PAIR COMPLETE ($KEEP vs $GATE) ===" >> $LOG
else
  echo "=== ROBUST PAIR FAILED: an arm did not bank or a gate was inert ===" >> $LOG
  echo "ARM_FAILED robust_pair $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
