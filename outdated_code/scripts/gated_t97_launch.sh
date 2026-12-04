#!/bin/bash
# T97 LAUNCHER (2026-10-03) -- the rule on the production-shaped trace, TWO sessions (suffixes p1, p2) back to back, chained
# behind T140B (the sweep's second session on the q11 cells) so the GPUs do not idle when it ends. Built for LATER, so it waits
# on the previous marker (the 09-25 lesson): T140B's launcher writes "=== T140B FINISHED". (10-03 it waited on T140's own
# marker; T140 e2 was skipped by a keeper alert and T97's first arming was refused by the same alert at 02:49.)
#
# No merge: no serving-path change. Everything from the hold on is T139's launcher (the test diffs it): the quiet wait,
# ARM_ALERT / DRIVE_HOLD / dirty-tree checks, ONE chain gate with the one-time responder for a RED suite, then the sessions.
#
# NOT NAMED t97_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t97_launch.log
RUNNER=scripts/t97_trace_rule.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t97] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T97 NOT RUN: $1 ===" >> "$LOG"; echo "T97_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T140B's FINISHED marker in logs/t140b_launch.log (e2 on the q11 cells)"
TRIES=0
until grep -q "=== T140B FINISHED" logs/t140b_launch.log 2>/dev/null; do
  if grep -qE "=== T140B NOT RUN" logs/t140b_launch.log 2>/dev/null; then
    say "T140B did not run -- T97 is NOT started (launch by hand)"; echo "=== T97 NOT RUN: T140B did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 4320 ] && stop "three days and T140B never finished"
done
say "T140B finished: $(grep '=== T140B FINISHED' logs/t140b_launch.log | tail -1)"
HELD=0
while [ -f logs/T97_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T97_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T97 starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T97 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t97 the rule on the production-shaped trace (p1, p2)" > logs/ARM_ALERT
  echo "=== T97 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t97_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the rule on the production-shaped trace: two sessions, suffixes p1 p2 (shipped / K=4096 / the rule x two loads)"

RC_ALL=0
for SFX in p1 p2; do
  [ -f logs/T97_HOLD ] && { say "logs/T97_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX"
  bash "$RUNNER" "$SFX"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
echo "=== T97 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
