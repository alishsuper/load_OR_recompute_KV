#!/bin/bash
# COMMIT A BANKED ARM FILE AS SOON AS IT IS BANKED (2026-09-22).
#
# WHY. Provenance is stamped at ARM START, so an arm that starts while anything is uncommitted is stamped
# `git_dirty: True` -- "not reproducible" by this project's own convention (it did that to T54). The multi-arm runners
# write results/prefetch_ceiling/<arm>.json when an arm banks and then sleep through a ~20-minute cool-down; if nobody
# commits that file inside the cool-down, the NEXT arm of the same session starts dirty. On 09-22 that happened twice
# in one session (T124 arms 2 and 4) -- once from a subagent's loose files, once from a banked arm file of our own --
# because the tree was only clean when a human happened to look. The gated launchers check `DIRT=0` before a SESSION;
# nothing checked between arms.
#
# WHAT IT DOES. Every PERIOD seconds: if the working tree's ONLY change is untracked
# results/prefetch_ceiling/<arm>.json files whose arm has a "BANKED <arm>" line in some logs/*_chain.log, commit
# exactly those files. Anything else dirty -> do nothing and say so. It therefore cannot sweep up work in progress,
# cannot touch a serving-path file, and cannot commit a half-written result (the BANKED line is written after the
# runner's own `[ -s <file> ]` check).
#
# Usage: tools/guards/arm_file_keeper.sh [period_s] [logfile]     (started by scripts/keepers_up.sh)
set -u
cd "$(dirname "$0")/../.." || exit 1
PERIOD=${1:-60}; LOG=${2:-logs/arm_file_keeper.log}
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> "$LOG"; }
say "arm_file_keeper up (period ${PERIOD}s)"

while true; do
  sleep "$PERIOD"
  [ -f logs/ARM_FILE_KEEPER_HOLD ] && continue          # the human's off switch (guards need hold markers)

  # every change in the tree, and the subset that is an untracked arm file
  MAPFILE=$(git status --porcelain -uall 2>/dev/null) || continue   # -uall: git collapses an untracked DIRECTORY to one line
  [ -z "$MAPFILE" ] && continue
  OTHER=$(echo "$MAPFILE" | grep -v '^?? results/prefetch_ceiling/[^/]*\.json$' | grep -v '^[[:space:]]*$')
  if [ -n "$OTHER" ]; then
    say "standing by: the tree has changes that are not banked arm files -- $(echo "$OTHER" | head -3 | tr '\n' ' ' | cut -c1-160)"
    continue
  fi

  FILES=$(echo "$MAPFILE" | sed -n 's/^?? \(results\/prefetch_ceiling\/[^/]*\.json\)$/\1/p' | grep -v '\.partial\.json$')
  [ -z "$FILES" ] && continue

  TO_ADD=""; NAMES=""
  for F in $FILES; do
    ARM=$(basename "$F" .json)
    # the runner writes "  BANKED <arm>" only after its own non-empty check; without that line the file may be mid-write
    if grep -qE "BANKED ${ARM}\$" logs/*_chain.log 2>/dev/null; then
      TO_ADD="$TO_ADD $F"; NAMES="$NAMES $ARM"
    else
      say "holding $ARM: no BANKED line yet (arm may still be writing)"
    fi
  done
  [ -z "$TO_ADD" ] && continue

  # THE COMMIT IS LIMITED TO ITS OWN PATHS (`-- $TO_ADD`). 10-02 23:27: a queue update was staged by a session in the same
  # second as this commit -- after the status read above had found the tree clean -- and a commit of the whole index swept it
  # into "arm file(s) banked" (19030e4). The content was right and the message was not. With a pathspec, whatever anyone else
  # has staged stays staged for its own commit.
  # shellcheck disable=SC2086
  if git add $TO_ADD 2>>"$LOG" && git commit -q -m "arm file(s) banked:$NAMES -- committed by tools/guards/arm_file_keeper.sh inside the cool-down so the next arm stamps a clean tree

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>" -- $TO_ADD >>"$LOG" 2>&1; then
    say "committed:$NAMES ($(git rev-parse --short HEAD))"
  else
    say "COMMIT FAILED for$NAMES -- left in the tree for a human"
    # shellcheck disable=SC2086
    git reset -q -- $TO_ADD 2>/dev/null                 # unstage only what this keeper staged
  fi
done
