#!/bin/bash
# T117 MERGE-AT-READY (2026-09-23) -- land the scheduler-side rule on main the moment the build is declared done AND the box is
# quiet, and not one minute before.
#
# WHY A LAUNCHER. lmcache_hook/ is a serving path: check_pairing FAILs a pair whose two arms were banked on commits that differ
# in any serving-path file, by the letter, even for an inert change -- and a session is not just an engine (a merge landing in a
# cool-down splits it as surely as one landing mid-arm). T117 was built on the t117 worktree branch, main's tree never changed,
# and this merges only after two things: logs/T117_READY exists (placed by hand after the branch's suite and the live smoke are
# green) and no engine or runner has been alive for two minutes. Unlike the earlier merge launcher, this is not tied to any one
# task's marker: the build finishes when it finishes, and whichever session is running then must end first.
#
# WHAT IT DOES NOT DO: start anything. T118's launcher waits for THIS launcher's marker.
#
# Refuses, and says why, if: a hold or alert marker is present; main's tree is dirty; the merge is not clean; or the merged tree
# fails the rule's own tests plus the guards that read the hook. On any refusal main is left exactly as it was.
#
# NOT NAMED t117_*.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t117_merge.log
BRANCH=t117
say() { echo "$(date '+%m-%d %H:%M:%S') [t117] $*" >> "$LOG"; }
stop() { say "REFUSED: $1"; echo "=== T117 NOT MERGED: $1 ===" >> "$LOG"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for logs/T117_READY (placed by hand when the branch's suite and the live smoke are green)"
TRIES=0
until [ -f logs/T117_READY ]; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 7200 ] && stop "five days and T117 was never declared ready"
done
say "T117 declared ready: $(head -c 120 logs/T117_READY 2>/dev/null)"

# the dangerous window is a live SESSION, engine or no engine (the 09-09 lesson: a serving-path commit in a cool-down splits a pair)
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/T117_HOLD ]  && stop "logs/T117_HOLD present"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T117 merges

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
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
  say "the merged tree FAILS T117's tests -- rolling main back to $BEFORE"
  git reset --hard "$BEFORE" >> "$LOG" 2>&1
  echo "T117_MERGE_FAILED $(date '+%m-%d %H:%M') the merged tree failed its own tests; main rolled back" > logs/ARM_ALERT
  stop "merged tree failed T117's tests (main rolled back)"
fi

say "T117 MERGED and verified on the merged tree. The rule is OFF by default (RLKV_SCHED_RULE unset) and the gate's measure mode"
say "is a value nobody sets by accident, so nothing changes for any arm that does not ask; T118's launcher takes it from here."
echo "=== T117 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
exit 0
