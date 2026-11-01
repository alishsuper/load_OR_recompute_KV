#!/bin/bash
# T31 — THE GATE PAIR ON A SECOND DRIVE. Does C7 port off the Kingston?
#
# WHY. Every closed-loop number we have was measured on one storage device, a Kingston FURY Renegade
# (Phison E18) that we then destroyed by writing 172.5 TB through it in 4.9 days (09-01 ledger). Risk 1
# in the register reads "slow substrate state ... hardware axis pending", and the two vehicles for that
# axis were T15 (an A100 box, not available) and T31 (a second drive). We have a second drive: the
# Crucial P5 Plus at /mnt/tier, a physically different device -- Micron controller, ~1.2 GB/s flat
# against the Kingston's 3.3 GB/s bursty, 2% worn against 18%. If the gate's value survives that
# change, C7 is a property of the decision and not of one disk. If it does not, we have been reporting
# a device artifact for two weeks and need to know before Thursday.
#
# This is scripts/gate_pair_llama_v2.sh with the tier moved and the guard re-scaled. Everything else --
# model, workload, concurrency, block geometry, request count, the same-state guard, the pairing gate --
# is VERBATIM, so the pair differs from the 08-28 reference in the substrate and nothing else.
#
# SUBSTRATE, stated as one thing. /mnt/tier is ext4 `rw,noatime,discard` on nvme1n1; the Kingston tier
# was a directory on `/` (`rw,relatime`, no discard, trimmed by the keeper). The mount option travels
# with the drive and we are deliberately NOT changing it hours before an arm: T31 tests portability to a
# second SUBSTRATE (device + mount), which is what risk 1 asks. The 08-27 note that online discard on
# unlink may add latency (drift_d, 13.5 s/lookup on a fast-looking drive) is recorded as a limitation --
# it pushes the Crucial slower, i.e. toward the predicted direction, so a positive result is attributed
# to "a slower substrate" and not to the device alone.
#
# PRE-REGISTERED 2026-09-01 14:05, before any arm runs:
#   * REFERENCE: the 08-28 17:08 Kingston pair, +957 +/- 96 ms (t=10.0, n=4,800); always fetch 6.919 s /
#     p99 34.9 / 7.8 s/lookup vs gated 5.962 / p99 18.5 / 6.3.
#   * PRIMARY: the gate PAYS on the Crucial -- gate value > 0 at t > 2.
#   * DIRECTIONAL: it pays MORE than +957 ms. The gate's mechanism is removing the fetch tail; a slower
#     substrate lengthens that tail, so the same decision should be worth more. This is the sharp
#     prediction and the reason the run is worth GPU time.
#   * FAIL CONDITION A (the serious one): gate value <= 0 at t < -2 => C7 is device-specific; the
#     closed-loop gate claim is restricted to the Kingston and the deck's headline changes.
#   * FAIL CONDITION B: gate value > 0 but BELOW the Kingston's +957 with non-overlapping intervals =>
#     the value is not tail-removal; the mechanism story in C3/C7 needs restating.
#   * The gate must fire (banner + gate_deferred > 0), else the arm is an A/A' and VOID.
#   * NOT claimed by this run: any absolute TTFT comparable to a banked Kingston number. The two
#     substrates are a deliberate boundary (data/system_events.json); only the WITHIN-PAIR delta ports.
#
# GUARD, re-scaled and pre-registered with the rest. The Crucial's measured Llama-2 band is 11.8-12.8
# s/lookup (09-01 02:05 tierdir A/B: 11.83 12.77 12.27 11.94, a healthy peak-then-settle shape). The
# Kingston's ABS_LIMIT of 12.8 would abort a healthy Crucial arm roughly half the time, so it moves to
# 20 s/lookup = 1.6 x a 12.5 reference, the same 1.6 ratio the Kingston guard used. REL_LIMIT is
# unchanged at 1.4 -- it compares the two arms to each other and needs no re-scaling.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.t31_drive_ab.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate t31_drive_ab, exiting" >> logs/t31_drive_ab_chain.log; exit 0; }
LOG=logs/t31_drive_ab_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set balanced 2>/dev/null; }
trap 'restore_profile; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
# T31 fixes the substrate rather than inheriting it: this run IS the substrate variable.
export TIER_DIR=/mnt/tier/ssd_tier; TRIM=0; PROFILE=performance
mountpoint -q /mnt/tier || { say "ABORT: /mnt/tier is not mounted — T31 has no second drive to test"; exit 1; }
# 09-09: this compared the kernel device name, which is NOT stable -- the 09-08 23:50 reboot swapped ours
# (Crucial nvme1n1 -> nvme0n1) and this guard would have aborted every runner in the tree. The intent was
# always "am I on the Crucial", so ask that: tier_ident.sh identifies the drive by serial, then model.
[ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || { say "ABORT: /mnt/tier is not the Crucial (identity is by serial, not by nvme name)"; exit 1; }
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge 500 ] || { say "ABORT: /mnt/tier has only ${FREE}G free, need >= 500G for a 400G tier"; exit 1; }
say "substrate PRE-REGISTERED for T31: TIER_DIR='$TIER_DIR' on $(findmnt -no SOURCE,OPTIONS /mnt/tier), ${FREE}G free, TRIM=$TRIM (mount carries discard), PROFILE='$PROFILE'"
if [ -n "$PROFILE" ]; then sudo -n powerprofilesctl set "$PROFILE" 2>>$LOG && say "profile set: $(powerprofilesctl get)"; fi
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

PORT=8059
REF_WAIT=12.5     # s/lookup, the Crucial band measured 09-01 02:05: 11.83 12.77 12.27 11.94
ABS_LIMIT=20      # 1.6 x REF_WAIT, the same ratio the Kingston guard used (pre-registered 09-01 14:05)
REL_LIMIT=1.4     # second arm vs first arm at the same milestone
MILESTONES="600 1200 1800 2400 3000 3600 4200"
KEEP=belady_rec_cr; GATE=gated_cr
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
  local WAITS=logs/t31_waits_${ARM}.txt ABORT=logs/.t31_abort_${ARM}
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  [ "$TRIM" = "1" ] && { T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"; sleep 60; }
  NVME_TEMP_FIELD=4 tools/cool_down.sh 45 1200 "$LOG"   # field 4 = nvme1 composite: the TIER drive here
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
          R=$(awk -v m="$M" '$1==m {print $2}' "logs/t31_waits_${REFTAG}.txt" 2>/dev/null)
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
print(f"T31 GATE VALUE ON THE CRUCIAL (Llama, conc 8, same session, same-state guarded): {m*1000:+.0f} +/- {se*1000:.0f} ms, t={m/se:+.1f}, n={len(c)}")
print(f"  always fetch {K}: ttft {sa['ttft_mean']:.3f}  p99 {sa['ttft_p99']:.2f}  thr {ta:.3f}  wait {wk:.1f} s/lookup")
print(f"  gated        {G}: ttft {sg['ttft_mean']:.3f}  p99 {sg['ttft_p99']:.2f}  thr {tg:.3f}  wait {wg:.1f} s/lookup  (throughput {100*(tg/ta-1):+.1f}%)")
for lo, hi, lab in ((0, 600, "fill 0-600"), (600, 2400, "600-2400"), (2400, 4800, "2400-4800")):
    dd = [A[i] - B[i] for i in c if lo <= i < hi]; print(f"  {lab:<12}{st.mean(dd)*1000:+7.0f} ms  n={len(dd)}")
REF, REFSE = 957.0, 96.0
mm, ss = m*1000, se*1000
print(f"  REFERENCE (Kingston, 08-28 17:08): {REF:+.0f} +/- {REFSE:.0f} ms")
if m < 0 and m/se < -2:
    print("  FAIL CONDITION A MET: the gate LOSES on a second drive at t<-2 -- C7 is device-specific")
elif mm - 2*ss > REF + 2*REFSE:
    print("  DIRECTIONAL PREDICTION MET: pays MORE than the Kingston, intervals disjoint -- tail-removal confirmed on a second substrate")
elif mm + 2*ss < REF - 2*REFSE:
    print("  FAIL CONDITION B MET: pays, but LESS than the Kingston with disjoint intervals -- restate the mechanism")
else:
    print("  gate pays; not separable from the Kingston at 2 sigma -- C7 ports, magnitude indistinguishable")
PY
  PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json" "results/prefetch_ceiling/$GATE.json" >> $LOG 2>&1
  echo "=== T31 DRIVE A/B COMPLETE ($KEEP vs $GATE) ===" >> $LOG
else
  echo "=== T31 DRIVE A/B FAILED: an arm did not bank or the gate was inert ===" >> $LOG
  echo "ARM_FAILED t31_drive_ab $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
