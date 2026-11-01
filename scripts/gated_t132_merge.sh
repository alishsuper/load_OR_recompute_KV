#!/bin/bash
# T132 MERGE-AT-T95 (2026-09-30) -- land the T132 fixes (estimator floor, the CPU tier never priced free, the runner's final check)
# on main the moment T95 has FINISHED and the box is quiet, and not one minute before.
#
# WHY A LAUNCHER. lmcache_hook/ is a serving path: check_pairing FAILs a pair whose two arms were banked on commits that differ in
# any serving-path file. T132 was built on the t132 worktree branch (/tmp/rlkv_t132) while T95 ran, main's tree never changed, and
# the branch commit itself was deferred: a serving-path commit runs the FULL suite as its own gate, and that suite must not share
# the host with a measurement arm. So this (1) waits for T95's FINISHED marker, (2) waits for a quiet box, (3) COMMITS the staged
# work on the branch -- the full suite runs there as the commit's gate -- then (4) merges T117's way: clean merge or nothing,
# the rule's tests on the merged tree, roll back on failure.
#
# WHAT IT DOES NOT DO: start anything. T133's launcher (T118 session 5) waits for THIS launcher's marker.
#
# NOT NAMED t132_*.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t132_merge.log
BRANCH=t132
WT=/tmp/rlkv_t132
MSG=$MAIN/logs/t132_commit_message.txt
say() { echo "$(date '+%m-%d %H:%M:%S') [t132] $*" >> "$LOG"; }
stop() { say "REFUSED: $1"; echo "=== T132 NOT MERGED: $1 ===" >> "$LOG"; echo "T132_MERGE_REFUSED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T95's FINISHED marker in logs/t95_launch.log"
TRIES=0
until grep -q "=== T95 FINISHED" logs/t95_launch.log 2>/dev/null; do
  if grep -qE "=== T95 NOT RUN" logs/t95_launch.log 2>/dev/null; then stop "T95 did not run; nothing to wait for -- merge by hand"; fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T95 never finished"
done
say "T95 finished: $(grep '=== T95 FINISHED' logs/t95_launch.log | tail -1)"

# the dangerous window is a live SESSION, engine or no engine (the 09-09 lesson: a serving-path commit in a cool-down splits a pair)
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/T132_HOLD ]  && stop "logs/T132_HOLD present"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T132 merges

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi

# (3) the branch commit, with the full suite as its gate -- now, on a quiet box
[ -d "$WT" ] || stop "the t132 worktree $WT is gone"
[ "$(git -C "$WT" rev-parse --abbrev-ref HEAD)" = "$BRANCH" ] || stop "the worktree is not on $BRANCH"
if [ -n "$(git -C "$WT" diff --cached --name-only)" ]; then
  say "committing the staged T132 work on $BRANCH (the full suite runs as the commit's gate)"
  if ! (cd "$WT" && git commit -q -F "$MSG") >> "$LOG" 2>&1; then
    stop "the branch commit was refused (its full-suite gate failed); nothing merged, main untouched -- see $LOG"
  fi
  say "branch commit: $(git -C "$WT" log --oneline -1)"
else
  say "nothing staged on $BRANCH; merging what is committed there"
fi

BEFORE=$(git rev-parse HEAD)
say "merging $BRANCH into main at $BEFORE"
if ! git merge --no-ff --no-edit "$BRANCH" >> "$LOG" 2>&1; then
  git merge --abort >> "$LOG" 2>&1
  stop "the merge was not clean; main is untouched"
fi
say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"

# A merge clean by git can still be wrong by effect: run the task's own tests, plus the guards that read the hook, ON THE MERGED TREE.
if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest \
        tests.test_sched_rule tests.test_term_timers tests.test_lmcache_crash_guard tests.test_provenance_covers_tier \
        tests.test_effect_gate tests.test_t118_sched_rule >> "$LOG" 2>&1; then
  say "the merged tree FAILS T132's tests -- rolling main back to $BEFORE"
  git reset --hard "$BEFORE" >> "$LOG" 2>&1
  echo "T132_MERGE_FAILED $(date '+%m-%d %H:%M') the merged tree failed its own tests; main rolled back" > logs/ARM_ALERT
  stop "merged tree failed T132's tests (main rolled back)"
fi

say "T132 MERGED and verified on the merged tree; T133's launcher (T118 session 5) takes it from here."
echo "=== T132 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
exit 0
