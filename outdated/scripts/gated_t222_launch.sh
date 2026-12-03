#!/bin/bash
# T222 LAUNCHER (2026-11-04; H, P at up to 32; the user: "plan the up-to-32 version after T221") -- scripts/t222_shared_up32.sh.
# No serving-path change. Predecessor: T221's FINISHED marker (P'). First the PILOT (decision 1 and + the plain preload at 4 GB, session
# k7, and at 8 GB, m7), then the registered gate (tools/t222_analysis.py --pilot prints the tier or NONE), then the full seven arms at
# that tier (x3 forward, y3 reverse). logs/T222_HOLD between sessions stops the chain.
#
# NOT NAMED t222_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t222_launch.log
RUNNER=scripts/t222_shared_up32.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t222] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T222 NOT RUN: $1 ===" >> "$LOG"; echo "T222_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T221; PREDLOG=logs/t221_launch.log
say "armed; waiting for $PRED's FINISHED marker (the user, 11-04: the up-to-32 version after T221); pilot k7 (4 GB) and m7 (8 GB), then x3 / y3 at the tier the gate picks"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T222_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T222_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T222 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t222_shared_up32.sh ] || stop "scripts/t222_shared_up32.sh is not on the tree"
[ -f tools/t222_analysis.py ] && [ -f tools/analyze_both_decisions_shared_host.py ] || stop "the readers are not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_k7tz_s32b4 lm_k7tp_s32b4 lm_m7tz_s32b4 lm_m7tp_s32b4 lm_x3tn_s32b4 lm_x3ta_s32b4 lm_x3te_s32b4 lm_x3tz_s32b4 lm_x3tp_s32b4 lm_x3tg_s32b4 lm_x3tc_s32b4 lm_y3tn_s32b4 lm_y3ta_s32b4 lm_y3te_s32b4 lm_y3tz_s32b4 lm_y3tp_s32b4 lm_y3tg_s32b4 lm_y3tc_s32b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T222_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T222_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T222 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t222" > logs/ARM_ALERT
  echo "=== T222 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t222_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the pilot first: llama3 k7 forward at 4 GB, llama3 m7 reverse at 8 GB (decision 1 and + the plain preload)"
RC_ALL=0
run_session() {   # <suffix> <order> <tier GB> [cells]
  local SFX=$1 ORDER=$2 GB=$3 CELLS=${4:-}
  [ -f logs/T222_HOLD ] && { say "logs/T222_HOLD appeared before $SFX -- stopping the chain here"; return 2; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; return 2; fi
  say "session llama3 $SFX: cells $ORDER, tier ${GB} GB${CELLS:+, cells $CELLS}"
  RLKV_T222_CPU_GB=$GB RLKV_T155_CELLS=$CELLS bash "$RUNNER" llama3 "$SFX" "$ORDER"; local RC=$?
  say "session llama3 $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  return 0
}
PILOT_CELLS="tz_s32b4 tp_s32b4"
run_session k7 forward 4 "$PILOT_CELLS" && run_session m7 reverse 8 "$PILOT_CELLS" || { echo "=== T222 FINISHED (stopped before the gate; worst runner exit $RC_ALL) ===" >> "$LOG"; exit $RC_ALL; }
TIER=$(.venv/bin/python3 tools/t222_analysis.py --pilot 2>> "$LOG" | tail -1)
.venv/bin/python3 tools/t222_analysis.py --pilot --verbose >> "$LOG" 2>&1
say "the pilot gate (registered): $TIER"
case "$TIER" in
  4|8) ;;
  *) say "no tier passes the pilot gate -- the full run is NOT started; the user decides"
     echo "=== T222 FINISHED (the pilot gate closed: no tier passes; worst runner exit $RC_ALL) ===" >> "$LOG"; exit $RC_ALL;;
esac
if run_session x3 forward "$TIER"; then
  # the FUTILITY CHECK (registered 11-04, before any T222 arm; the user: "yes, add the futility check"): every goal-1 bar needs both
  # sessions, so if no decision-2 variant (g, c, d) beat every other arm by 300 ms in x3, y3 cannot make one CONFIRM -- it is not run
  FUT=$(.venv/bin/python3 tools/t222_analysis.py --futility lm_x3 2>> "$LOG" | tail -1)
  .venv/bin/python3 tools/t222_analysis.py --futility --verbose lm_x3 >> "$LOG" 2>&1
  say "the futility check after x3 (registered): $FUT"
  case "$FUT" in
    STOP) say "no decision-2 variant beat every other arm in x3 -- y3 is NOT run (about 8.5 h saved); the user decides what next";;
    *) run_session y3 reverse "$TIER";;
  esac
fi
say "the reading: tools/t222_analysis.py lm_x3 lm_y3"
.venv/bin/python3 tools/t222_analysis.py lm_x3 lm_y3 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T222 FINISHED (tier ${TIER} GB; worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
