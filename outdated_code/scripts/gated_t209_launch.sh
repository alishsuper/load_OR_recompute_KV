#!/bin/bash
# T209 LAUNCHER (2026-10-31; the user, offered one more session at up to 8 after T208's o7 rule-alone arm stalled on a 170 MB/s first
# read: "go for it") -- a replicate of T208's up-to-8 pair: T208's runner UNCHANGED, its two up-to-8 cells only (RLKV_T167_CELLS),
# session p7 forward (the order n7 ran). No serving-path change. Predecessor: T208 (its FINISHED marker). Then the quiet point, the gate
# with its responder, and the one session.
#
# NOT NAMED t209_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t209_launch.log
RUNNER=scripts/t208_gain_timing.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t209] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T209 NOT RUN: $1 ===" >> "$LOG"; echo "T209_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T208's FINISHED marker (the user, 10-31: \"go for it\")"
until grep -qE "=== T208 (FINISHED|NOT RUN)" logs/t208_launch.log 2>/dev/null; do sleep 60; done
say "T208 ended: $(grep -E '=== T208 (FINISHED|NOT RUN)' logs/t208_launch.log | tail -1)"
HELD=0
while [ -f logs/T209_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T209_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T209 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f data/sched/stoch_a.json ] || stop "data/sched/stoch_a.json is missing"
[ -f scripts/t208_gain_timing.sh ] || stop "scripts/t208_gain_timing.sh is not on the tree"
[ -f tools/t209_analysis.py ] || stop "tools/t209_analysis.py is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
for K in "PREFETCH OUTCOME GATE ACTIVE" "PREFETCH FULL RATE ACTIVE" "PREFETCH WHOLE HIT ACTIVE" "PREFETCH LEVERS ACTIVE"; do grep -q "$K" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "$K is not on the tree"; done
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_p7tz_s8b4 lm_p7tw_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T209_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T209_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T209 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t209 the up-to-8 replicate (p7)" > logs/ARM_ALERT
  echo "=== T209 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t209_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the up-to-8 replicate: llama3 p7 (forward), cells tz_s8b4 tw_s8b4"
RC_ALL=0
for SESSION in "llama3 p7 forward"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t208_gain_timing.sh
  [ -f logs/T209_HOLD ] && { say "logs/T209_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  RLKV_T167_CELLS="tz_s8b4 tw_s8b4" bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?   # T209: the up-to-8 cells only
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/t209_analysis.py"
.venv/bin/python3 tools/t209_analysis.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T209 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
