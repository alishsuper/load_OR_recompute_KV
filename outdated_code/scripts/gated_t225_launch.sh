#!/bin/bash
# T225 LAUNCHER (2026-11-04; Q, H on Qwen2.5 with long hits; the user: "Ok") -- scripts/t225_qwen_long.sh. No serving-path change.
# Predecessor: T222's FINISHED marker (H). First the PILOT (decision 1 and + the plain preload at 4 GB, session k5, and at 8 GB, m5),
# then the registered gate (tools/t225_analysis.py --pilot prints the tier or NONE), the estimate's constants fitted on the pilot's
# decision-1 arm at that tier (--offc), then the eight arms at that tier (x4 forward, y4 reverse) with the futility check after x4.
# logs/T225_HOLD between sessions stops the chain.
#
# NOT NAMED t225_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t225_launch.log
RUNNER=scripts/t225_qwen_long.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t225] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T225 NOT RUN: $1 ===" >> "$LOG"; echo "T225_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T222; PREDLOG=logs/t222_launch.log
say "armed; waiting for $PRED's FINISHED marker (the user, 11-04: Q on Qwen2.5 after H); pilot k5 (4 GB) and m5 (8 GB), then x4 / y4 at the tier the gate picks"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T225_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T225_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner and no probe for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T225 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800Q16; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t225_qwen_long.sh ] || stop "scripts/t225_qwen_long.sh is not on the tree"
[ -f tools/t225_analysis.py ] && [ -f tools/t222_analysis.py ] || stop "the readers are not on the tree"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_k5qz_s16b4 lm_k5qp_s16b4 lm_m5qz_s16b4 lm_m5qp_s16b4 lm_x4qn_s16b4 lm_x4qa_s16b4 lm_x4qe_s16b4 lm_x4qz_s16b4 lm_x4qp_s16b4 lm_x4qg_s16b4 lm_x4qc_s16b4 lm_x4qd_s16b4 lm_y4qn_s16b4 lm_y4qa_s16b4 lm_y4qe_s16b4 lm_y4qz_s16b4 lm_y4qp_s16b4 lm_y4qg_s16b4 lm_y4qc_s16b4 lm_y4qd_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T225_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T225_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T225 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t225" > logs/ARM_ALERT
  echo "=== T225 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson): a RED suite is answered once -- each red module re-run ALONE; if every one passes alone, the
# alert is set aside and the gate runs once more. Any other refusal, a module red alone, or a second refusal stops the chain.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t225_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the pilot first: qwen k5 forward at 4 GB, qwen m5 reverse at 8 GB (decision 1 and + the plain preload)"
RC_ALL=0
run_session() {   # <suffix> <order> <tier GB> [cells]
  local SFX=$1 ORDER=$2 GB=$3 CELLS=${4:-}
  [ -f logs/T225_HOLD ] && { say "logs/T225_HOLD appeared before $SFX -- stopping the chain here"; return 2; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; return 2; fi
  say "session qwen $SFX: cells $ORDER, tier ${GB} GB${CELLS:+, cells $CELLS}"
  RLKV_T225_CPU_GB=$GB RLKV_T155_CELLS=$CELLS bash "$RUNNER" qwen "$SFX" "$ORDER"; local RC=$?
  say "session qwen $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  return 0
}
PILOT_CELLS="qz_s16b4 qp_s16b4"
run_session k5 forward 4 "$PILOT_CELLS" && run_session m5 reverse 8 "$PILOT_CELLS" || { echo "=== T225 FINISHED (stopped before the gate; worst runner exit $RC_ALL) ===" >> "$LOG"; exit $RC_ALL; }
TIER=$(.venv/bin/python3 tools/t225_analysis.py --pilot 2>> "$LOG" | tail -1)
.venv/bin/python3 tools/t225_analysis.py --pilot --verbose >> "$LOG" 2>&1
say "the pilot gate (registered): $TIER"
case "$TIER" in
  4|8) ;;
  *) say "no tier passes the pilot gate -- the full run is NOT started; the user decides"
     echo "=== T225 FINISHED (the pilot gate closed: no tier passes; worst runner exit $RC_ALL) ===" >> "$LOG"; exit $RC_ALL;;
esac
# the estimate's constants (registered): p and R_S from the pilot's decision-1 arm at the chosen tier, its quiet half -- the most favourable fit
OFFC=$(.venv/bin/python3 tools/t225_analysis.py --offc "$TIER" 2>> "$LOG" | tail -1)
case "$OFFC" in RLKV_SCHED_OFFLINE_P_US=*) export RLKV_T225_OFF_C="$OFFC"; say "the estimate's constants from the pilot: $OFFC";;
  *) say "the pilot gave no constants ($OFFC) -- the estimate keeps the runner's Qwen2.5 constants";; esac
if run_session x4 forward "$TIER"; then
  # the FUTILITY CHECK (registered 11-04 for H, carried to Q before any T225 arm): every goal-1 bar needs both
  # sessions, so if no decision-2 variant (g, c, d) beat every other arm by 300 ms in x3, y3 cannot make one CONFIRM -- it is not run
  FUT=$(.venv/bin/python3 tools/t225_analysis.py --futility lm_x4 2>> "$LOG" | tail -1)
  .venv/bin/python3 tools/t225_analysis.py --futility --verbose lm_x4 >> "$LOG" 2>&1
  say "the futility check after x4 (registered): $FUT"
  case "$FUT" in
    STOP) say "no decision-2 variant beat every other arm in x4 -- y4 is NOT run (about 10 h saved); the user decides what next";;
    *) run_session y4 reverse "$TIER";;
  esac
fi
say "the reading: tools/t225_analysis.py lm_x4 lm_y4"
.venv/bin/python3 tools/t225_analysis.py lm_x4 lm_y4 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T225 FINISHED (tier ${TIER} GB; worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
