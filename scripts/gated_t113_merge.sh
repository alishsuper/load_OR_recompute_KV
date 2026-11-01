#!/bin/bash
# T113 MERGE-AT-MARKER (2026-09-22) -- land the term timers on main the moment the pilot chain is over, and not one minute before.
#
# WHY A LAUNCHER AT ALL. lmcache_hook/ is a serving path. check_pairing FAILs a pair whose two arms were banked on commits that
# differ in any serving-path file, by the letter, even for an inert change -- and a "session" is not just an engine: T123 runs
# four sessions back to back with 20-minute cool-downs between arms, and a merge landing in one of those gaps would split the
# session as surely as one landing mid-arm. So the timers were built on the `t113` worktree branch, main's tree never changed,
# and this waits for T123's LAST marker before merging.
#
# WHAT IT DOES NOT DO: start anything. T113's deliverable is merged code, not a run -- T114's runner is written tomorrow on the
# merged main, with the new schedule levels. A launcher that also started a run would be arming an experiment whose registration
# does not exist yet.
#
# Refuses, and says why, if: an engine or a t-runner is alive; a hold or alert marker is present; main's tree is dirty; the merge
# is not clean; or the merged tree fails T113's own tests plus the fast invariants. On any refusal main is left exactly as it was.
#
# NOT NAMED t113_*.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t113_merge.log
BRANCH=t113
say() { echo "$(date '+%m-%d %H:%M:%S') [t113] $*" >> "$LOG"; }
stop() { say "REFUSED: $1"; echo "=== T113 NOT MERGED: $1 ===" >> "$LOG"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for every T123 session to write its terminal marker"
TRIES=0
until [ "$(grep -lE '=== T123 COMPLETE' logs/t123_gpu_load_pilot_*_chain.log 2>/dev/null | wc -l)" -ge 4 ] \
      || grep -qE "=== T123 FINISHED" logs/t123_launch.log 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 720 ] && stop "twelve hours and the pilot never finished"
done
say "pilot done: $(grep -hoE '=== T123 COMPLETE [a-z]+ mns=[0-9]+' logs/t123_gpu_load_pilot_*_chain.log 2>/dev/null | tr '\n' ' ')"

# the dangerous window is a live SESSION, engine or no engine (the 09-09 lesson: a serving-path commit in a cool-down splits a pair)
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/T113_HOLD ]  && stop "logs/T113_HOLD present"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the pilot's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "T123: the pilot's remaining arm file(s) banked at its marker, before T113 merges

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>" >> "$LOG" 2>&1 || stop "could not bank the pilot's loose arm file(s)"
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
        tests.test_term_timers tests.test_prefill_under_load tests.test_lmcache_crash_guard \
        tests.test_provenance_covers_tier tests.test_effect_gate >> "$LOG" 2>&1; then
  say "the merged tree FAILS T113's tests -- rolling main back to $BEFORE"
  git reset --hard "$BEFORE" >> "$LOG" 2>&1
  echo "T113_MERGE_FAILED $(date '+%m-%d %H:%M') the merged tree failed its own tests; main rolled back" > logs/ARM_ALERT
  stop "merged tree failed T113's tests (main rolled back)"
fi

say "T113 MERGED and verified on the merged tree. The timers are OFF by default (RLKV_TERM_TIMERS unset), so nothing changes for"
say "any arm that does not ask for them; T114's runner is written next, on this tree."
echo "=== T113 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
exit 0
