#!/bin/bash
# FIXED 256 MB CONSTANT vs ADAPTIVE RULE — T33 (09-02 17:40; the user's "go, run t33"). Crucial, same session.
#
# WHY. T27 banked no-gate minus adaptive = +2,721 +/- 100 ms and T31 banked no-gate minus FIXED = +2,932 +/- 100
# on the same drive, two nights apart. Read across the pairs, the adaptive rule sits ~211 ms BEHIND the constant --
# but that is a cross-pair inference and the error bars do not compose. This pair puts the two gates in ONE
# session, same-state guarded, with RLKV_FETCH_GATE_MODE the only variable. It is the direct answer to the
# advisor's "something smarter than a 256 MB constant": a null result is evidence FOR a constant sufficing.
# Derived line-for-line from t26_cost_learner_crucial.sh (the reviewed Crucial runner); only the arms, the
# verify-by-effect and the verdict bands differ. Control = fixed (first), treatment = adaptive (second).
#
# PRE-REGISTERED 2026-09-02 17:40, before any arm ran. V = fixed minus adaptive (ms, + = adaptive better):
#   * prior from the cross-pair inference: V = -211 +/- ~141.
#   * TIE (|V| <= 100 ms or |t| < 2): the rule ties the constant on the Crucial as it did on the Kingston (T16);
#     report as measured -- a null here is the proof the advisor asked for, not a failure.
#   * CONSTANT WINS (V < -100 at t < -3): the adaptive rule is behind the constant at this load; confirms the
#     cross-pair inference; the rule's congestion signal is not earning its adaptivity here.
#   * ADAPTIVE WINS (V > +100 at t > 3): the cross-pair inference was wrong.
#   * VOID (plumbing, not a result): fixed arm lacks the CONGESTION-GATED banner or shows the ADAPTIVE banner;
#     adaptive arm lacks the ADAPTIVE banner or its cap never moved (cap_min == cap_max); or gate_deferred = 0
#     on either arm (the gate never fired: an A/A').
set -u
cd "$(dirname "$0")/.."
# SUFFIX names the pair (c3 = the pre-registered pair; another suffix = a second seed, banked under its own names).
SUFFIX=${1:-c3}; SFX=""; [ "$SUFFIX" = c3 ] || SFX="_$SUFFIX"
LOCK=logs/.t33_fixed_adaptive_crucial${SFX}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t33_fixed_adaptive_crucial${SFX}, exiting" >> logs/t33_fixed_adaptive_crucial_chain.log; exit 0; }
LOG=logs/t33_fixed_adaptive_crucial_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
# 09-01: the substrate is FIXED here, not inherited from the drift A/B verdict (which is Kingston-era
# logic). The Kingston degraded under our write load and is now the OS disk only.
export TIER_DIR=/mnt/tier/ssd_tier; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted"; exit 1; }
# 09-09: this compared the kernel device name, which is NOT stable -- the 09-08 23:50 reboot swapped ours
# (Crucial nvme1n1 -> nvme0n1) and this guard would have aborted every runner in the tree. The intent was
# always "am I on the Crucial", so ask that: tier_ident.sh identifies the drive by serial, then model.
[ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || { say "ABORT: /mnt/tier is not the Crucial (identity is by serial, not by nvme name)"; exit 1; }
# 09-02 17:27: the first launch aborted here with 453G free -- the 402G residue of the previous arm's tier.
# run_baseline.sh clears the tier at every engine start (cold start), so the residue is dead data and the
# check was measuring space the run would never lack. Clear it first, with the same guard run_baseline uses,
# and only when no engine is running; then check the space the run will actually have.
case "$TIER_DIR" in /mnt/tier/*) ;; *) say "ABORT: refusing to clear TIER_DIR='$TIER_DIR' (not under /mnt/tier)"; exit 1;; esac
V='vllm '   # split literal: a command line that CONTAINS the engine's two-word name (a launcher, a pkill, this file's tests) must not read as an engine
if ! pgrep -f "${V}serve" >/dev/null 2>&1; then
  RES=$(du -sBG "$TIER_DIR" 2>/dev/null | cut -f1); find "${TIER_DIR:?}" -mindepth 1 -delete 2>/dev/null || true
  say "cleared stale tier residue in $TIER_DIR (${RES:-?} before; run_baseline clears it again at each engine start)"
fi
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 500 ] || { say "ABORT: /mnt/tier has only ${FREE}G free after clearing the tier, need >= 500G"; exit 1; }
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8065
REF_WAIT=12.5     # s/lookup, the CRUCIAL's measured Llama-2 band (09-01: 11.4-12.8)
ABS_LIMIT=20      # 09-01: 1.6 x a 12.5 CRUCIAL reference. The Kingston's 12.8 would abort a
                  # healthy Crucial arm about half the time (T31 read 12.77 at 1,200).
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=fixed_$SUFFIX; GATE=adaptive_$SUFFIX
FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"
GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"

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

verify_gate() {  # $1 = adaptive tag -> sets GB (banner) and GD (0 unless the cap MOVED and both gates fired)
  local FB AK; FB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)
  AK=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null)   # must be 0: the fixed arm must NOT adapt
  GB=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$1.log" 2>/dev/null)
  local MN MX; MN=$(grep -oE 'fetch_gate_cap_min=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  MX=$(grep -oE 'fetch_gate_cap_max=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  local DK DG; DK=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null | tail -1 | cut -d= -f2)
  DG=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  GD=${DG:-0}
  [ -n "$MN" ] && [ -n "$MX" ] && [ "$MX" -le "$MN" ] && GD=0   # cap never moved -> the adaptive arm was a fixed gate -> VOID
  [ "${DK:-0}" -gt 0 ] || GD=0                                    # the constant never fired -> A/A' -> VOID
  say "  fixed banner=${FB:-0} adaptive-banner-in-fixed=${AK:-0} deferred=${DK:-0} in $KEEP; adaptive banner=$GB deferred=${DG:-0} cap ${MN:-?}..${MX:-?} bytes in $1 (fixed: gated but not adaptive; adaptive: banner, a MOVING cap and deferrals -- else VOID)"
  [ "${FB:-0}" -gt 0 ] || GB=0
  [ "${AK:-0}" = 0 ] || GB=0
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
print(f"ADAPTIVE-RULE VALUE (fixed 256 MB constant minus adaptive rule, Llama, conc 8, Crucial, same session, same-state guarded): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  control      {K}: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}  wait {wk:.1f} s/lookup")
print(f"  treatment    {G}: ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}  wait {wg:.1f} s/lookup  (throughput {100*(tg/ta-1):+.1f}%)")
for lo, hi, lab in ((0, 600, "fill 0-600"), (600, 2400, "600-2400"), (2400, 4800, "2400-4800")):
    dd = [A[i] - B[i] for i in c if lo <= i < hi]; print(f"  {lab:<12}{st.mean(dd)*1000:+7.0f} ms  n={len(dd)}")
t = m / se; v = m * 1000
verdict = ("CONSTANT WINS: the adaptive rule is behind the 256 MB constant (V < -100 at t < -3) -- confirms the cross-pair inference" if (v < -100 and t < -3)
           else "ADAPTIVE WINS: the rule beats the constant (V > +100 at t > 3) -- the cross-pair inference was wrong" if (v > 100 and t > 3)
           else "TIE: the rule ties the constant (|V| <= 100 or |t| < 2) -- a null is evidence FOR a constant sufficing" if (abs(v) <= 100 or abs(t) < 2)
           else "between the bands -- report as measured")
print("  pre-registered prior: V = -211 +/- 141 from T27 vs T31.", verdict)
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  echo "=== T33 PAIR COMPLETE ($KEEP vs $GATE) ===" >> $LOG
else
  echo "=== T33 PAIR FAILED: an arm did not bank, or a gate never acted (VOID) ===" >> $LOG
  echo "ARM_FAILED t33_fixed_adaptive $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
