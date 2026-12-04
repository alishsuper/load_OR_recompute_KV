#!/bin/bash
# NO-GATE vs ADAPTIVE-RULE PAIR, per model (08-30 10:20; the three "tonight" runs the user asked for).
#   llama2  -> the single citable headline for the rule: always-fetch vs the measured rule (expected ~ +957 + 241)
#   llama3  -> T25: the rule must do no harm on the GQA member of Llama's own family (fetching is cheap there)
#   qwen    -> step 4: the same on Qwen2.5-7B (the fixed gate cost -85 there; the rule's cap opens when the drive is fast)
# One variable differs between the arms: RLKV_FETCH_GATE_BYTES (0 = gate off = always fetch; 256 MB with the
# adaptive mode = the measured rule). Config per model verbatim from adaptive_pair.sh / llama3_pair.sh /
# gate_pair_qwen.sh. Same session, same-state guarded (per-model absolute limit; relative 1.4x).
# Verify by effect: the keep arm shows NO gate banner; the adaptive arm shows the ADAPTIVE banner and a MOVING cap.
#
# PRE-REGISTERED 2026-08-30 10:20, before any arm ran:
#   llama2: value (no-gate minus adaptive) +900..+1,500 ms at t > 5; FAIL CONDITION: < +600.
#   llama3, qwen: value within +/-150 ms (the rule does no harm where fetching is cheap); FAIL CONDITION:
#            < -300 ms at t > 3 => the rule harms GQA and is scoped to MHA / saturated tiers.
# 09-02 00:30 — TWO DEFECTS in the first generated copy of this runner, both caught before an
# engine started, one of them serious:
#   (1) LOG and LOCK kept the ORIGINAL variable-based names (logs/nogate_adaptive_${M}_chain.log),
#       because the generator's regex only matched literal paths. The chain waited on a file that
#       would never exist -- it would have hung for its full 12 h timeout and never run T26. It also
#       TRUNCATED the Kingston-era log of the 08-31 aborted attempt.
#   (2) WORSE: the per-model `case` below re-set ABS_LIMIT=12.8 for llama2, silently overriding the
#       20 set above. This runner would have judged Crucial arms against the KINGSTON's guard -- the
#       exact false-abort trap the re-registration existed to prevent (T31 read 12.77 at 1,200).
# A generated runner is not a reviewed runner. tests/test_crucial_runners.py now pins both.
set -u
cd "$(dirname "$0")/.."
M=${1:-llama2}
case "$M" in llama2|llama3|qwen) ;; *) echo "unknown model $M"; exit 1;; esac
LOCK=logs/.t27_nogate_rule_crucial_${M}.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t27_nogate_rule_crucial_${M}, exiting" >> logs/t27_nogate_rule_crucial_chain.log; exit 0; }
LOG=logs/t27_nogate_rule_crucial_chain.log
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
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 500 ] || { say "ABORT: /mnt/tier has only ${FREE}G free, need >= 500G"; exit 1; }
say "substrate PRE-REGISTERED (Crucial): TIER_DIR='$TIER_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8063
REF_WAIT=12.5     # s/lookup, the CRUCIAL's measured Llama-2 band (09-01: 11.4-12.8)
ABS_LIMIT=20      # 09-01: 1.6 x a 12.5 CRUCIAL reference. The Kingston's 12.8 would abort a
                  # healthy Crucial arm about half the time (T31 read 12.77 at 1,200).
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=${M}_nogate_n1; GATE=${M}_adaptive_n1
case "$M" in
  llama2) MODEL_PATH=$PWD/models/llama-2-7b-hf; TP=2; WORKLOAD=hiloc4800L
          SSD_BYTES=429496729600; DRAM_BYTES=69793218560; KV_CACHE_BYTES=17179869184; ABS_LIMIT=20 ;;   # CRUCIAL, not the Kingston's 12.8
  llama3) MODEL_PATH=$PWD/models/llama-3-8b-hf; TP=2; WORKLOAD=hiloc4800L
          eval "$(.venv/bin/python tools/tier_geometry.py "$MODEL_PATH" 2)"; ABS_LIMIT=6.0 ;;   # GQA: UNVALIDATED on the Crucial; this runner is used for llama2
  qwen)   MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; TP=1; WORKLOAD=hiloc4800; BLOCK=917504
          SSD_BYTES=$((51200*BLOCK)); DRAM_BYTES=$((8320*BLOCK)); KV_CACHE_BYTES=$((4096*BLOCK)); ABS_LIMIT=6.0 ;;
esac
say "model=$M path=$MODEL_PATH tp=$TP workload=$WORKLOAD kv=$KV_CACHE_BYTES dram=$DRAM_BYTES ssd=$SSD_BYTES abs_limit=$ABS_LIMIT"
FIXED_ENV="RLKV_FETCH_GATE_BYTES=0 RLKV_FETCH_GATE_MODE=adaptive"   # gate OFF: always fetch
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
  NVME_TEMP_FIELD=4 tools/cool_down.sh 45 1200 "$LOG"   # field 4 = nvme1 = the TIER drive   # 08-30: both arms start from a cool drive (<= 45 C, at most 20 min)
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
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=$TP \
    RLKV_MODEL=$MODEL_PATH \
    SSD_BYTES=$SSD_BYTES DRAM_BYTES=$DRAM_BYTES KV_CACHE_BYTES=$KV_CACHE_BYTES \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$ARM" \
    ${TIER_DIR:+RLKV_SSD_DIR="$TIER_DIR"} $EXTRA \
    bash run_baseline.sh standard_lru $PORT \
    "$PWD/data/workload/$WORKLOAD/requests.jsonl" \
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

verify_gate() {  # $1 = adaptive tag -> sets GB, GD (GB counts the ADAPTIVE banner; GD requires the cap to have MOVED)
  local FB; FB=$(grep -c 'CONGESTION-GATED FETCH ACTIVE' "logs/serve_standard_lru_$KEEP.log" 2>/dev/null); [ "${FB:-0}" = 0 ] && FB=1 || FB=0   # keep arm must show NO gate banner
  GB=$(grep -c 'ADAPTIVE FETCH GATE ACTIVE' "logs/serve_standard_lru_$1.log" 2>/dev/null)
  local MN MX; MN=$(grep -oE 'fetch_gate_cap_min=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  MX=$(grep -oE 'fetch_gate_cap_max=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  GD=$(grep -oE 'gate_deferred=[0-9]+' "logs/serve_standard_lru_$1.log" 2>/dev/null | tail -1 | cut -d= -f2)
  [ -n "$MN" ] && [ -n "$MX" ] && [ "$MX" -le "$MN" ] && GD=0   # cap never moved -> inert -> VOID
  say "  no-gate verified=$FB in $KEEP (1 = no gate banner); adaptive banner=$GB deferred=${GD:-0} cap ${MN:-?}..${MX:-?} bytes in $1 (banner and a MOVING cap required, else the arm is an A/A' and VOID)"
  [ "${FB:-0}" -gt 0 ] || GB=0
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
  .venv/bin/python - "$KEEP" "$GATE" "$M" >> $LOG 2>&1 <<'PY'
import json, math, statistics as st, sys
sys.path.insert(0, "tools"); import check_pairing as cp
K, G, M_ = sys.argv[1], sys.argv[2], sys.argv[3]
def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}
def s(a): return json.load(open(f"results/prefetch_ceiling/{a}.json"))["summary"]
A, B = rows(K), rows(G); c = sorted(set(A) & set(B)); d = [A[i] - B[i] for i in c]
m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c)); sa, sg = s(K), s(G)
ta, tg = sa['n_ok'] / sa['duration_s'], sg['n_ok'] / sg['duration_s']
wk, wg = cp.lookup_wait(f"results/prefetch_ceiling/{K}.json"), cp.lookup_wait(f"results/prefetch_ceiling/{G}.json")
print(f"ADAPTIVE RULE vs NO GATE ({M_}, conc 8, same session, same-state guarded; no-gate minus adaptive): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  no gate      {K}: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}  wait {wk:.1f} s/lookup")
print(f"  adaptive     {G}: ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}  wait {wg:.1f} s/lookup  (throughput {100*(tg/ta-1):+.1f}%)")
for lo, hi, lab in ((0, 600, "fill 0-600"), (600, 2400, "600-2400"), (2400, 4800, "2400-4800")):
    dd = [A[i] - B[i] for i in c if lo <= i < hi]; print(f"  {lab:<12}{st.mean(dd)*1000:+7.0f} ms  n={len(dd)}")
if M_ == "llama2":
    print("  RE-REGISTERED 09-01 for the Crucial: +2,700..+3,500 ms at t > 5, derived from T31 (+2,932 +/- 100\n"
        "  for no-gate vs the FIXED gate on this drive) plus the rule's own contribution, which was +241 on the\n"
        "  Kingston and ties in a slow state (T16). FAIL CONDITION: < +2,000 => the rule hurts vs the fixed gate here.",
        "consistent" if (2700 <= m*1000 <= 3500 and m/se > 5) else ("FAIL CONDITION MET: < +2,000" if m*1000 < 2000 else "outside the band -- report as measured"))
else:
    print("  pre-registered within +/-150 ms (no harm on GQA).", "consistent" if abs(m*1000) <= 150 else ("FAIL CONDITION MET: the rule harms GQA (< -300 at t > 3)" if (m*1000 < -300 and m/se < -3) else "outside the band -- report as measured"))
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  echo "=== NOGATE ADAPTIVE PAIR $M COMPLETE ($KEEP vs $GATE) ===" >> $LOG
else
  echo "=== NOGATE ADAPTIVE PAIR $M FAILED: an arm did not bank or a gate was inert ===" >> $LOG
  echo "ARM_FAILED nogate_adaptive_$M $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
