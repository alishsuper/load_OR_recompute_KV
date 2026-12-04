#!/bin/bash
# RISK-1 RECOVERY TEST v2 — v1 (21:25) was VOID: the profile keeper re-pinned `performance` in the same
# second the runner set power-saver, and rec_b ran as a second reference. v2 holds both keepers
# (logs/PROFILE_HOLD, logs/TRIM_HOLD) for its duration, places its one trim itself, and re-verifies
# the EPP right before each arm's engine starts (a mismatch VOIDS the arm instead of banking it).
# Otherwise identical to v1.
#
# (v1 header follows)
# RISK-1 RECOVERY TEST — is the slow substrate state reversible, and by what?
#
# WHY (08-28 19:30). The slow state is the SSD's per-request service latency under the tier's
# saturated queue (sar: fast arms 121-163 ms await, slow arms 187-227). Two triggers reach it:
# the CPU power profile (drift B reproduced it: 230 ms await, 14.7 s/lookup) and, we think,
# untrimmed churn (the keeper's weekend record is the one-sided evidence for that). This is the
# two-sided test for the trigger we CAN switch on demand: put the box in the slow state, undo it
# with the fix we run in production (profile back to performance + fstrim + idle), and show the
# wait return. Three SHORT arms of belady_rec_v4's config (RLKV_LIMIT=1000, ~30 min each), like
# drift_ab.sh, same session, one boot:
#   rec_a  performance, trimmed (reference)
#   rec_b  power-saver                      (must reproduce the slow state, else the test is VOID)
#   rec_c  performance + fstrim + 10 min idle (recovery)
# PRE-REGISTERED 2026-08-28 19:30, before any arm ran: wait_b / wait_a >= 1.4 (drift B gave 1.58);
# wait_c / wait_a <= 1.15 (recovered). FALSIFIER: wait_c / wait_a > 1.3 => the slow state is NOT
# undone by profile + trim + idle; risk 1 stays P1 and the drive keeps its own state across arms.
# Readouts beside the waits: the drive's await from sar for each arm (tools, post hoc), thermal
# counters, and the trim keeper's bytes. Never a false COMPLETE: markers only from banked arms.
set -u
cd "$(dirname "$0")/.."
LOCK=logs/.recovery_test_v2.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate recovery_test_v2, exiting" >> logs/recovery_test_v2_chain.log; exit 0; }
LOG=logs/recovery_test_v2_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
restore_profile() { sudo -n powerprofilesctl set performance 2>/dev/null; }
trap 'restore_profile; rm -f logs/PROFILE_HOLD logs/TRIM_HOLD; rmdir "$LOCK" 2>/dev/null' EXIT
touch logs/TRIM_HOLD   # the runner places its own trim; the keeper stays out
: > $LOG
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done

epp() { cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null; }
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
run_arm() {  # $1 = arm tag, $2 = required EPP ('performance' | 'power')
  local ARM=$1 WANT_EPP=$2 B='bench_cl'
  while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 30
  tools/reap_shm.sh >> $LOG 2>&1
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM"; return 1; }
  rm -f "results/prefetch_ceiling/${ARM}.json.partial.json"
  [ "$(epp)" = "$WANT_EPP" ] || { say "$ARM VOID: EPP reads '$(epp)', wanted '$WANT_EPP' — a keeper or another process changed the profile; not starting"; return 1; }
  local TH0; TH0=$(thermal)
  say "=== $ARM START (epp=$(epp) profile=$(powerprofilesctl get 2>/dev/null) nvme=$(temps) thermal_before: $TH0) ==="
  nohup setsid bash tools/idle_sampler.sh "$ARM" 250 > /dev/null 2>&1 &
  ( for i in $(seq 1 90); do sleep 60
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && ! pgrep -f "${V}serve" >/dev/null 2>&1; then
        say "ORPHANED CLIENT on $ARM — ending the client"; pkill -TERM -f "${B}ient.py"; break; fi
    done ) & local WD=$!
  # belady_rec_v4's config VERBATIM (scripts/belady_v4_pair.sh), plus RLKV_LIMIT only — as drift_ab.sh.
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 RLKV_LIMIT=1000 RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  local RC=$?
  say "  $ARM exit $RC (epp at end=$(epp) nvme=$(temps) thermal_before: $TH0 thermal_after: $(thermal))"
  kill $WD 2>/dev/null; pkill -f "idle_sampler.sh $ARM" 2>/dev/null
  [ -s "results/prefetch_ceiling/${ARM}.json" ] && { say "  BANKED $ARM"; return 0; }
  say "  $ARM did NOT bank; reaping engine"; tools/reap_engine.sh >> $LOG 2>&1 || true; sleep 20; return 1
}
wait_of() { PYTHONPATH=.:tools .venv/bin/python -c "import check_pairing as cp,sys; w=cp.lookup_wait(sys.argv[1]); print('' if w is None else f'{w:.2f}')" "results/prefetch_ceiling/$1.json" 2>/dev/null; }

# A: reference — performance, drive trimmed by the keeper.
sudo -n powerprofilesctl set performance 2>>$LOG; say "profile: $(powerprofilesctl get) epp=$(epp)"
run_arm rec2_a performance
# B: the on-demand trigger. VERIFY BY EFFECT: EPP must read 'power', else the arm is VOID.
touch logs/PROFILE_HOLD; sleep 2
if sudo -n powerprofilesctl set power-saver 2>>$LOG && [ "$(epp)" = "power" ]; then
  say "profile: $(powerprofilesctl get) epp=$(epp) (keeper held)"; run_arm rec2_b power
else
  say "B VOID: could not set power-saver (profile=$(powerprofilesctl get 2>/dev/null) epp=$(epp))"
fi
# C: the fix as run in production — profile back, fstrim (bytes logged), 10 idle minutes.
sudo -n powerprofilesctl set performance 2>>$LOG; rm -f logs/PROFILE_HOLD; say "profile: $(powerprofilesctl get) epp=$(epp) (keeper released)"
T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim: $T"
say "10 idle minutes before C"; sleep 600
run_arm rec2_c performance

WA=$(wait_of rec2_a); WB=$(wait_of rec2_b); WC=$(wait_of rec2_c)
say "waits: a=${WA:-?} b=${WB:-?} c=${WC:-?} s/lookup"
if [ -n "$WA" ] && [ -n "$WB" ] && [ -n "$WC" ]; then
  RB=$(awk -v a="$WA" -v b="$WB" 'BEGIN{printf "%.2f", b/a}'); RC_=$(awk -v a="$WA" -v c="$WC" 'BEGIN{printf "%.2f", c/a}')
  say "ratios: b/a=$RB (>= 1.4 reproduces) c/a=$RC_ (<= 1.15 recovered; > 1.3 FALSIFIER)"
  if awk -v r="$RB" 'BEGIN{exit !(r < 1.4)}'; then
    say "VERDICT [VOID]: power-saver did not reproduce the slow state (b/a=$RB) — nothing to recover from"
  elif awk -v r="$RC_" 'BEGIN{exit !(r <= 1.15)}'; then
    say "VERDICT [RECOVERED]: profile + trim + idle undo the slow state (c/a=$RC_)"
  elif awk -v r="$RC_" 'BEGIN{exit !(r > 1.3)}'; then
    say "VERDICT [FALSIFIER TRIPPED]: the slow state persists after profile + trim + idle (c/a=$RC_) — risk 1 stays P1"
  else
    say "VERDICT [PARTIAL]: c/a=$RC_ between 1.15 and 1.3 — report as measured"
  fi
  echo "=== RECOVERY TEST V2 COMPLETE ===" >> $LOG
else
  echo "=== RECOVERY TEST V2 FAILED: an arm did not bank ===" >> $LOG
  echo "ARM_FAILED recovery_test_v2 $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
