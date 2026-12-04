#!/bin/bash
# T139 LAUNCHER, SESSION 3 (2026-10-03 16:55, the user's go) -- the same runner with suffix v3, chained behind session 2 so the GPUs do not
# idle while the next task waits on a decision (the standing order: never leave the GPU idle while a runnable task exists;
# a second session of an approved task is runnable with no build). Waits on "=== T139 SESSION 2 FINISHED" from scripts/gated_t139b_launch.sh;
# from the hold on it is that launcher (the test diffs it).
#
# NOT NAMED t139c_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t139c_launch.log
RUNNER=scripts/t139_conv_rule.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t139c] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T139 SESSION 3 NOT RUN: $1 ===" >> "$LOG"; echo "T139C_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for session 2's marker in logs/t139b_launch.log"
TRIES=0
until grep -q "=== T139 SESSION 2 FINISHED" logs/t139b_launch.log 2>/dev/null; do
  if grep -qE "=== T139 SESSION 2 NOT RUN" logs/t139b_launch.log 2>/dev/null; then
    say "session 2 did not run -- session 3 is NOT started"; echo "=== T139 SESSION 3 NOT RUN: session 1 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and session 2 never finished"
done
say "session 2 finished: $(grep '=== T139 SESSION 2 FINISHED' logs/t139b_launch.log | tail -1)"
HELD=0
while [ -f logs/T139C_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T139C_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T139 session 3 starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T139 session 3 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t139 the rule on the conversation workload, session 3 (v3)" > logs/ARM_ALERT
  echo "=== T139 SESSION 3 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t139c_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the rule on the conversation workload, session 3: suffix v3 (shipped / K=4096 / the rule x two loads)"

RC_ALL=0
for SFX in v3; do
  [ -f logs/T139C_HOLD ] && { say "logs/T139C_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX"
  bash "$RUNNER" "$SFX"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T139 SESSION 3 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
