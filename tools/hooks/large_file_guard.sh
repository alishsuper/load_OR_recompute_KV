#!/bin/bash
# NO HUGE FILES INTO GIT (2026-09-09, user's call: block at 50 MB, warn from 10).
#
# WHY. This repo has never been pushed, and one reason is two archived serve logs of 365 MB and 98 MB -- the larger
# one holding 1,769,376 repetitions of the same "Errno 28" line. GitHub warns at 50 MB and refuses at 100, so those
# files made the remote unreachable, and removing them now needs a history rewrite. The cheap fix is to never add
# the next one.
#
# TWO SEPARATE CONCERNS, deliberately. Serve and chain logs are excluded by PATH in .gitignore at any size, because
# their size is incidental to the fact that they do not belong in git. This guard is about SIZE alone, and catches
# kinds no path rule anticipated.
#
# Usage: tools/hooks/large_file_guard.sh <staged files...>
set -u
BLOCK_MB=${RLKV_MAX_FILE_MB:-50}
WARN_MB=${RLKV_WARN_FILE_MB:-10}
rc=0
for f in "$@"; do
  [ -f "$f" ] || continue
  sz=$(stat -c %s "$f" 2>/dev/null || echo 0)
  mb=$(( sz / 1048576 ))
  if [ "$mb" -ge "$BLOCK_MB" ]; then
    echo "PRE-COMMIT: refused -- ${f} is ${mb} MB (limit ${BLOCK_MB} MB)."
    echo "  GitHub warns at 50 MB and refuses at 100. A file committed once stays in history, and this repo is"
    echo "  already unpushable because of two archived serve logs (365 MB and 98 MB) that got in that way."
    echo "  If it is evidence, leave it on disk and gitignore it; if it is data, regenerate it from a manifest."
    echo "  Override (rarely right): RLKV_MAX_FILE_MB=<bigger> git commit ..."
    rc=1
  elif [ "$mb" -ge "$WARN_MB" ]; then
    echo "  note: ${f} is ${mb} MB (warning from ${WARN_MB} MB, blocked at ${BLOCK_MB} MB) -- committed once, it is"
    echo "        in history for good. Prefer gitignoring evidence and regenerating data."
  fi
done
exit $rc
