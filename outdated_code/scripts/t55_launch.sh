#!/bin/bash
# T55 RE-RUN LAUNCHER — merge the priced-admitter fix, then start the pair (2026-09-10).
#
# WHY A LAUNCHER AND NOT JUST THE RUNNER. The fix lives on branch t55b because bounded_fs_tier.py is a serving
# path and T68's pair was running when it was written. It has to land BEFORE T55's first engine and AFTER T68's
# last one -- a window that opens at T68's completion marker and closes when the next engine starts. A human is
# not going to be awake for it, so this does the merge itself and refuses to launch if anything about the merge
# is not clean.
#
# BOTH ARMS RE-RUN, under suffix p3. t55_count_p2q banked cleanly at 15:54 and is thrown away anyway: the merge
# changes the serving path, so a control banked before it and a treatment banked after it would differ in
# code_version as well as in criterion, which is the one difference the pair is made of. check_pairing would FAIL
# it by the letter and be right to.
# LITERALS, not $1/$2. tests/test_chain_log_paths.py evaluates this derivation with a probe argv and the runner's
# with the argv the exec line literally carries; a launcher that reads $1 while its exec passes a constant derives
# a different log the moment they differ, and the chain then waits on a file nobody writes (the 09-08 T54 stall).
MODEL=qwen; SUFFIX=p3
SFX="_${MODEL}_${SUFFIX}"
LOG=logs/t55_priced_admission${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) [launch] $*" >> "$LOG"; }
: > "$LOG"
cd "$(dirname "$0")/.." || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

# 1. NOTHING MAY BE SERVING. A merge that changes the serving path while an engine holds those files open is the
#    09-08 mistake in a new form; and chain_next already waited, so this is belt and braces.
if pgrep -f "${V}serve" >/dev/null 2>&1; then
  say "ABORT: an engine is still alive; refusing to merge the serving path under it"; exit 1
fi

# 2. THE MERGE, dry-run first. git merge-tree reports conflicts without touching anything.
if ! git rev-parse --verify -q t55b >/dev/null; then
  say "ABORT: branch t55b does not exist -- nothing to merge"; exit 1
fi
if git merge-base --is-ancestor t55b HEAD; then
  say "t55b is already merged; going straight to the arms"
else
  if ! git merge-tree --write-tree main t55b >/dev/null 2>&1; then
    say "ABORT: merge-tree reports CONFLICTS between main and t55b -- not merging unattended"; exit 1
  fi
  BEFORE=$(git ls-tree -r --name-only HEAD | wc -l)
  if ! git merge --no-edit -q t55b >> "$LOG" 2>&1; then
    say "ABORT: the merge failed; working tree left for inspection"; git merge --abort 2>/dev/null; exit 1
  fi
  AFTER=$(git ls-tree -r --name-only HEAD | wc -l)
  # 09-10: a commit on this branch once recorded a tree of 6 files where its parent had 893, because the test
  # suite rewrote the index from inside the pre-commit hook. It was caught by a diffstat, by luck. A merge that
  # loses files is never intended here, so it is checked rather than trusted.
  if [ "$AFTER" -lt "$BEFORE" ]; then
    say "ABORT: the merge REMOVED files ($BEFORE -> $AFTER tracked); rolling back"
    git reset --hard "HEAD^" >> "$LOG" 2>&1; exit 1
  fi
  say "merged t55b: $BEFORE -> $AFTER tracked files, HEAD now $(git rev-parse --short HEAD)"
  bash tools/hooks/install.sh >> "$LOG" 2>&1   # the merge changes the hook; keep the installed copy in step
fi

# 3. THE FIX MUST ACTUALLY BE IN THE FILE THE ENGINE WILL IMPORT. Verified by effect, not by commit id.
if ! grep -q '_reuse_estimate' bounded_fs_tier.py; then
  say "ABORT: bounded_fs_tier.py has no _reuse_estimate after the merge -- the engine would run the old price"; exit 1
fi
say "verified: the adaptive reference class is present in the serving path"

exec bash scripts/t55_priced_admission.sh qwen p3
