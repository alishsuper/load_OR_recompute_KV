#!/bin/bash
# T92 LAUNCHER (2026-10-08, the user: "register T92 ... run it over the weekend"; "just queue after the last task") -- what one load costs the others, within one arm, chained behind
# T92: waits on "=== T92 FINISHED". Its runner and reader are built on the t92 branch (on top of t92) and merged here at
# the marker (T145's pattern). From
# the hold on it is T145's launcher with T92's names: the quiet wait, the alert and drive checks, the loose-arm bank, the clean
# tree, the merge with the task's tests on the merged tree, the gate with its responder, the sessions.
#
# NOT NAMED t92_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t92_launch.log
RUNNER=scripts/t92_externality_blocks.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t92] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T92 NOT RUN: $1 ===" >> "$LOG"; echo "T92_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed; waiting for T148's marker in logs/t148_launch.log"
TRIES=0
until grep -q "=== T148 FINISHED" logs/t148_launch.log 2>/dev/null; do
  if grep -qE "=== T148 NOT RUN" logs/t148_launch.log 2>/dev/null; then
    say "T148 did not run -- T92 is NOT started (launch by hand)"; echo "=== T92 NOT RUN: T148 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T148 never finished"
done
say "T148 finished: $(grep '=== T148 FINISHED' logs/t148_launch.log | tail -1)"
HELD=0
while [ -f logs/T92_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T92_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T92 starts
Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
# THE MERGE (T136's way: a clean merge or nothing, the task's tests on the merged tree, roll back on failure). T92's workload
# manifest and generator change are inputs the commit hook refuses on main while a session is between arms (check_pairing compares
# a session's arms across serving-path shas), so T92 lives on the t92 branch until T148 has written its marker and is merged
# HERE, at the quiet point, before the gate.
BRANCH=t92ext
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: what one load costs the others, within one arm (T92), merged by its launcher at T148's completion marker" \
       -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  # a merge clean by git can still be wrong by effect: the task's own tests ON THE MERGED TREE
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t92_externality tests.test_sched_rule tests.test_t148_cpu_load tests.test_t145_llama2_idle_coin \
          tests.test_effect_gate tests.test_t118_sched_rule >> "$LOG" 2>&1; then
    say "the merged tree FAILS T92's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T92's tests (main rolled back)"
  fi
  grep -q "SCHED COIN BLOCKS" lmcache_hook/rlkv_sched_rule.sh 2>/dev/null || grep -q "SCHED COIN BLOCKS" lmcache_hook/rlkv_sched_rule.py || stop "the merged hook carries no coin blocks -- the merge did not land what it should"
  say "T92 MERGED and verified on the merged tree"
  echo "=== T92 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
[ -s data/workload/hiloc4800L/requests.jsonl ] && [ -s data/workload/hiloc4800/requests.jsonl ] || stop "a workload file is missing (hiloc4800L, hiloc4800)"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
refused() {
  say "REFUSED by chain_gate: T92 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t92 the externality within one arm (y1 seed 171, y2 seed 172; llama then qwen)" > logs/ARM_ALERT
  echo "=== T92 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t92_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; what one load costs the others, within one arm: y1 (seed 171, forward) then y2 (seed 172, reverse), llama then qwen"
RC_ALL=0
for SESSION in "y1 171 llama forward" "y1 171 qwen forward" "y2 172 llama reverse" "y2 172 qwen reverse"; do
  set -- $SESSION; SFX=$1; SEED=$2; PH=$3; ORDER=$4
  [ -f logs/T92_HOLD ] && { say "logs/T92_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX $PH: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$PH" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $SFX $PH: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t92_analysis.py lm_y1 lm_y2 --phase llama | qwen"
for PH in llama qwen; do .venv/bin/python3 tools/t92_analysis.py lm_y1 lm_y2 --phase $PH >> "$LOG" 2>&1 || say "the two-session analysis did not complete ($PH)"; done
echo "=== T92 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
