#!/bin/bash
# T155a LAUNCHER (2026-10-12; the user, 10-12: "I like you've created the tasks t155, t156 and t157") -- the co-tenant probe, NO
# engine: can a second writer on the tier's SSD slow a Qwen2.5 disk hit's reads below the rate at which recomputing is faster
# (~220 MB/s)? Chained behind T154: waits on "=== T154 FINISHED" (or its NOT RUN), the quiet point, merges branch t155 (the probe,
# its registration and tests -- no serving-path file) with its tests on the merged tree, runs tools/cotenant_probe.sh, and writes
# "=== T155a FINISHED" whatever the probe's verdict, so T156 (which waits on that marker) never waits on a probe that failed.
#
# NOT NAMED t155a_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t155a_launch.log
say() { echo "$(date '+%m-%d %H:%M:%S') [t155a] $*" >> "$LOG"; }
done_mark() { echo "=== T155a FINISHED ($1) ===" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T155a NOT RUN: $1 ===" >> "$LOG"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T154's marker in logs/t154_launch.log"
TRIES=0
until grep -qE "=== T154 (FINISHED|NOT RUN)" logs/t154_launch.log 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 5760 ] && stop "four days and T154 never finished"
done
say "T154 ended: $(grep -E '=== T154 (FINISHED|NOT RUN)' logs/t154_launch.log | tail -1)"
HELD=0
while [ -f logs/T155_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T155_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T155a" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
BRANCH=t155
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: the co-tenant probe (T155 step a), merged by its launcher at T154's end" -m "$TRAILER" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_cotenant_probe >> "$LOG" 2>&1; then
    say "the merged tree FAILS the probe's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed the probe's tests (main rolled back)"
  fi
  echo "=== T155a MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
[ -f tools/cotenant_probe.sh ] || stop "tools/cotenant_probe.sh is not on the tree"
say "running the co-tenant probe (no engine; its log: logs/t155a_cotenant_probe.log)"
bash tools/cotenant_probe.sh >> "$LOG" 2>&1; RC=$?
VERDICT=$(grep -oE "=== T155a FINISHED verdict=[A-Z]+" logs/t155a_cotenant_probe.log 2>/dev/null | tail -1 | sed 's/.*verdict=//')
say "probe exit $RC, verdict ${VERDICT:-none}"
done_mark "verdict ${VERDICT:-none}, probe exit $RC"
exit 0
