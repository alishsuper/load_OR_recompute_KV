#!/bin/bash
# T200 LAUNCHER (2026-10-26; the user, offered three ways to make the results stronger: "Add all three") -- the read's fixed cost capped at
# 0.1 s (T195's design, RLKV_SCHED_READ_T0_MAX=0.1), Llama-3 with another job writing to the SSD. Predecessor: T199 (waits for its FINISHED
# marker; never two chain gates at once). No serving-path change (the bound is T195's own variable). Then T175's answer check, the quiet
# point, the gate with its responder, and two sessions: llama3 s5 (forward), u5 (reverse); three arms each. T201's launcher waits for
# this one's marker and reads its bar 1. Registered in docs/notes/t200_t0_cap_2026-10-26.md.
#
# NOT NAMED t200_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t200_launch.log
RUNNER=scripts/t200_t0_cap.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t200] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T200 NOT RUN: $1 ===" >> "$LOG"; echo "T200_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T199's FINISHED marker (the user, 10-26: T199, T200, T201 after T198)"
until grep -qE "=== T199 (FINISHED|NOT RUN)" logs/t199_launch.log 2>/dev/null; do sleep 60; done
say "T199 ended: $(grep -E '=== T199 (FINISHED|NOT RUN)' logs/t199_launch.log | tail -1)"
AC=$(.venv/bin/python3 -c "import sys; sys.path.insert(0, 'tools'); import t175_analysis as T; print(T.answer_check()[0])" 2>>"$LOG")   # T178's: loaded KV answers right
[ "$AC" = CORRECT ] || stop "T175's answer check on Llama-3 reads ${AC:-nothing}, not CORRECT -- no Llama-3 arm runs"
say "T175's answer check on Llama-3: CORRECT"
HELD=0
while [ -f logs/T200_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T200_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T200 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f tools/t200_analysis.py ] || stop "tools/t200_analysis.py is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
grep -q "RLKV_SCHED_READ_T0_MAX" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "T195's read fix and its bound are not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_s5tn_s8b4 lm_s5ta_s8b4 lm_s5tz_s8b4 lm_u5tn_s8b4 lm_u5ta_s8b4 lm_u5tz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T200_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T200_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T200 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t200 the read's fixed cost capped at 0.1 s on Llama-3 (s5, u5)" > logs/ARM_ALERT
  echo "=== T200 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t200_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the read's fixed cost capped at 0.1 s on Llama-3 with another job on the SSD: s5 (forward), u5 (reverse); three arms each"
RC_ALL=0
for SESSION in "llama3 s5 forward" "llama3 u5 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3
  [ -f logs/T200_HOLD ] && { say "logs/T200_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t200_analysis.py lm_s5 lm_u5"
.venv/bin/python3 tools/t200_analysis.py lm_s5 lm_u5 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T200 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
