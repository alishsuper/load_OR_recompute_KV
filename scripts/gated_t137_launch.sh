#!/bin/bash
# T137 LAUNCHER (2026-10-01, the user's "yes") -- the coin sweep on QWEN2.5, two sessions, chained directly behind T136 so the
# GPUs do not idle when the Llama sweep ends: session d1 (coin seed 136, cells forward), then d2 (seed 137, cells reversed).
# Built for LATER, so it waits on the previous marker (the 09-25 lesson): T136's launcher writes "=== T136 FINISHED".
#
# No merge here: T137 needs no serving-path change -- coin mode merged with T136 (bce3475); the runner, the Qwen-token workloads
# and the reader's Qwen grid are plain commits on main. Everything from the quiet wait on is T136's launcher minus its
# commit-and-merge block (the test diffs it): hold, ARM_ALERT / DRIVE_HOLD / dirty-tree checks, ONE chain gate with the one-time
# responder for a RED suite (each red module alone, then one more gate), the sessions, the two-session analysis.
#
# NOT NAMED t137_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t137_launch.log
RUNNER=scripts/t137_qwen_coin_sweep.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t137] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T137 NOT RUN: $1 ===" >> "$LOG"; echo "T137_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T136's FINISHED marker in logs/t136_launch.log"
TRIES=0
until grep -q "=== T136 FINISHED" logs/t136_launch.log 2>/dev/null; do
  if grep -qE "=== T136 NOT RUN" logs/t136_launch.log 2>/dev/null; then
    say "T136 did not run -- T137 is NOT started (launch by hand)"; echo "=== T137 NOT RUN: T136 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 4320 ] && stop "three days and T136 never finished"
done
say "T136 finished: $(grep '=== T136 FINISHED' logs/t136_launch.log | tail -1)"
HELD=0
while [ -f logs/T137_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T137_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T137 starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T137 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t137 qwen coin sweep (d1 seed 136, d2 seed 137)" > logs/ARM_ALERT
  echo "=== T137 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson: one flaky subprocess test refused T127's gate and the GPUs idled 32 h). A RED suite is answered
# here, once: each red module is re-run ALONE; if every one passes alone, the alert is set aside and the gate runs once more.
# Any other refusal (host, tier, drive, GPU), a module red alone, or a second refusal stops the chain as before.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t137_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the qwen coin sweep: d1 (seed 136, forward) then d2 (seed 137, reversed)"

RC_ALL=0
for SESSION in "d1 136 forward" "d2 137 reverse"; do
  set -- $SESSION; SFX=$1; SEED=$2; ORDER=$3
  [ -f logs/T137_HOLD ] && { say "logs/T137_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t136_analysis.py lm_d1 lm_d2 --phase qwengrid"
.venv/bin/python3 tools/t136_analysis.py lm_d1 lm_d2 --phase qwengrid >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T137 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
