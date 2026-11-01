#!/bin/bash
# T99 LAUNCHER (2026-10-09, the user's "go with T99 after T150") -- the cool-down floor, chained behind T150: waits on
# "=== T150 FINISHED". Its runner, reader and registration are built on the t99 branch and merged here at the marker (T145's
# pattern); from the hold on it is T150's launcher with T99's names: the quiet wait, the alert and drive checks, the loose-arm
# bank, the clean tree, the merge with the task's tests on the merged tree, the gate with its responder, the two sessions.
#
# NOT NAMED t99_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t99_launch.log
RUNNER=scripts/t99_cooldown_floor.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t99] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T99 NOT RUN: $1 ===" >> "$LOG"; echo "T99_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed; waiting for T150's marker in logs/t150_launch.log"
TRIES=0
until grep -q "=== T150 FINISHED" logs/t150_launch.log 2>/dev/null; do
  if grep -qE "=== T150 NOT RUN" logs/t150_launch.log 2>/dev/null; then
    say "T150 did not run -- T99 is NOT started (launch by hand)"; echo "=== T99 NOT RUN: T150 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 5760 ] && stop "four days and T150 never finished"
done
say "T150 finished: $(grep '=== T150 FINISHED' logs/t150_launch.log | tail -1)"
HELD=0
while [ -f logs/T99_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T99_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T99 starts
Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
# THE MERGE (T136's way: a clean merge or nothing, the task's tests on the merged tree, roll back on failure). T99 touches no
# serving-path file, but tracked files are edited on main only inside a cool-down or at a quiet point, so T99 lives on the t99
# branch until T150 has written its marker and is merged HERE, at the quiet point, before the gate.
BRANCH=t99
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: the cool-down floor (T99), merged by its launcher at T150's completion marker" \
       -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  # a merge clean by git can still be wrong by effect: the task's own tests ON THE MERGED TREE
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t99_cooldown_floor tests.test_t150_prefetch_pilot tests.test_t146_never_load \
          tests.test_cool_down tests.test_effect_gate >> "$LOG" 2>&1; then
    say "the merged tree FAILS T99's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T99's tests (main rolled back)"
  fi
  grep -q 'COOLCAP' scripts/t99_cooldown_floor.sh || stop "the merged runner carries no cool-down cap -- the branch was not what it was named"
  say "T99 MERGED and verified on the merged tree"
  echo "=== T99 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
[ -s data/workload/hiloc4800L/requests.jsonl ] || stop "data/workload/hiloc4800L/requests.jsonl is missing"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
refused() {
  say "REFUSED by chain_gate: T99 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t99 the cool-down floor (q1 forward, q2 reverse)" > logs/ARM_ALERT
  echo "=== T99 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t99_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the cool-down floor: q1 (standard cap first) then q2 (long cap first), Llama-2"
RC_ALL=0
for SESSION in "q1 forward" "q2 reverse"; do
  set -- $SESSION; SFX=$1; ORDER=$2
  [ -f logs/T99_HOLD ] && { say "logs/T99_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: cells $ORDER"
  bash "$RUNNER" llama "$SFX" "$ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t99_analysis.py lm_q1 lm_q2"
.venv/bin/python3 tools/t99_analysis.py lm_q1 lm_q2 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T99 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
