#!/bin/bash
# T151 LAUNCHER (2026-10-11, the user's "start it right away and just queue it after t99") -- T92's magnitude run, chained behind
# T99: waits on "=== T99 FINISHED". At the quiet point it first lands T73's exit line (a serving-path change: the crash guard prints
# its count at exit; it goes in HERE so both T151 sessions run on it), then merges the t151 branch (the runner's overrides, the
# reader's --loads, the registration, the tests) with its tests on the merged tree, runs the gate with its responder, and the two
# sessions. T99's launcher in every other step.
#
# NOT NAMED t151_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t151_launch.log
RUNNER=scripts/t92_externality_blocks.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t151] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T151 NOT RUN: $1 ===" >> "$LOG"; echo "T151_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T99's marker in logs/t99_launch.log"
TRIES=0
until grep -q "=== T99 FINISHED" logs/t99_launch.log 2>/dev/null; do
  if grep -qE "=== T99 NOT RUN" logs/t99_launch.log 2>/dev/null; then
    say "T99 did not run -- T151 is NOT started (launch by hand)"; echo "=== T151 NOT RUN: T99 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 5760 ] && stop "four days and T99 never finished"
done
say "T99 finished: $(grep '=== T99 FINISHED' logs/t99_launch.log | tail -1)"
HELD=0
while [ -f logs/T151_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T151_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T151 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
# T73'S EXIT LINE (the crash guard's count at exit; branch t73, worktree /tmp/rlkv_t73). Its script commits on the side branch (the
# hook runs the full suite there, nothing else runs now) and merges t73 into main. A failure here leaves main untouched and does
# not block T151: the guard itself is in every arm since 09-08; only its exit line would be missing.
if git merge-base --is-ancestor t73 HEAD 2>/dev/null && git log -1 --format=%s t73 | grep -q "exit"; then
  say "T73's exit line is already on main"
elif [ -x /tmp/rlkv_scratch_1008/gap_t73_exitline.sh ]; then
  say "landing T73's exit line first (gap_t73_exitline.sh; its log: logs/t73_exitline_landing.log)"
  if bash /tmp/rlkv_scratch_1008/gap_t73_exitline.sh >> "$LOG" 2>&1; then say "T73's exit line LANDED: $(git log --oneline -1 | cut -c1-80)"
  else say "T73's exit line did NOT land (see logs/t73_exitline_landing.log) -- T151 continues without it"; fi
  DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
  [ "$DIRT" = "0" ] || stop "main's tree is dirty after T73's landing ($DIRT modified path(s))"
else
  say "T73's landing script is not present -- T151 continues without the exit line"
fi
# THE MERGE (T136's way: a clean merge or nothing, the task's tests on the merged tree, roll back on failure).
BRANCH=t151
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: T92's magnitude run (T151), merged by its launcher at T99's completion marker" -m "$TRAILER" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t151_t92_magnitude tests.test_t92_externality tests.test_cool_down \
          tests.test_effect_gate tests.test_sched_rule >> "$LOG" 2>&1; then
    say "the merged tree FAILS T151's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T151's tests (main rolled back)"
  fi
  grep -q 'T92_REQS' "$RUNNER" || stop "the merged runner carries no request override -- the branch was not what it was named"
  say "T151 MERGED and verified on the merged tree"
  echo "=== T151 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
[ -s data/workload/hiloc4800L/requests.jsonl ] || stop "data/workload/hiloc4800L/requests.jsonl is missing"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_u1lx_s8b4 lm_u2lx_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T151_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T151_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T151 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t151 T92's magnitude (u1, u2)" > logs/ARM_ALERT
  echo "=== T151 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t151_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; T92's magnitude: u1 then u2, Llama-2's anchor cell, 3,000 requests each"
RC_ALL=0
for SESSION in "u1 181" "u2 182"; do
  set -- $SESSION; SFX=$1; SEED=$2
  [ -f logs/T151_HOLD ] && { say "logs/T151_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: seed $SEED"
  T92_LOADS=s8 T92_REQS=3000 bash "$RUNNER" llama "$SFX" "$SEED" forward; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t92_analysis.py lm_u1 lm_u2 --phase llama --loads s8"
.venv/bin/python3 tools/t92_analysis.py lm_u1 lm_u2 --phase llama --loads s8 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T151 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
