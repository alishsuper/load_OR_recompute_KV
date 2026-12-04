#!/bin/bash
# MAKE A WORKTREE THAT THE TEST SUITE CAN ACTUALLY RUN IN (2026-09-09).
#
# WHY. A git worktree lets serving-path work proceed while an engine holds the main checkout -- a new engine imports
# bounded_fs_tier.py from disk, so a modified file in the main tree leaks into the next arm and voids the pair. That
# is worth having. What is not worth having is what happened on 09-09: the suite in a fresh worktree failed 43 tests,
# then 24, then 4, then 2, each round a different gitignored path discovered by hand, and roughly forty minutes lost
# to chasing phantom failures that all passed on main.
#
# The cause is that this repo's tests read things git does not track: models/ (5 GB), the banked arms under
# results/prefetch_ceiling/ (untracked by choice), the generated workloads, slides/, reference_papers/, the venvs.
# A worktree gets the code and none of that.
#
# So the links are DERIVED from .gitignore plus the untracked directories the suite actually reads, not guessed. And
# --verify runs the full suite in the worktree and compares it to main's, because a worktree that silently differs
# from main is worse than no worktree: it reports failures that are not real and hides ones that are.
#
# Usage: tools/worktree_up.sh <branch> [dir]        default dir: /tmp/rlkv_<branch>
set -u
BRANCH=${1:?usage: worktree_up.sh <branch> [dir]}
DIR=${2:-/tmp/rlkv_$BRANCH}
MAIN=$(cd "$(dirname "$0")/.." && pwd)

# Everything the suite reads that git does not carry. Directory entries are linked whole; the glob entries are
# linked file-by-file inside a directory the worktree already has.
LINK_WHOLE=".venv .venv_lmcache logs slides reference_papers models data/traces data/ssd_tier
            data/workload/_corpus_cache results/prefetch_ceiling results/sim"
LINK_INSIDE="data/workload/*/requests.jsonl"
# Directories git TRACKS but whose useful contents it does not: results/prefetch_ceiling holds 200 tracked arms and
# 248 untracked ones, so the worktree cannot link the directory (the tracked files must stay) and must instead link
# the missing FILES. Skipping this is what made tests/test_catalogue_audit report WARN where main reports FAIL --
# it audits which claim pairs have banked results, and the worktree could see less than half of them.
FILL_DIRS="results/prefetch_ceiling results/sim"

if [ -d "$DIR" ]; then
  echo "worktree_up: $DIR exists; reusing it"
else
  git -C "$MAIN" worktree add -q "$DIR" "$BRANCH" || { echo "worktree_up: could not create $DIR on $BRANCH"; exit 1; }
fi

n=0
for p in $LINK_WHOLE; do
  [ -e "$MAIN/$p" ] || continue
  mkdir -p "$(dirname "$DIR/$p")"
  # a tracked-but-empty dir in the worktree must give way to the link, or the untracked contents stay missing
  [ -d "$DIR/$p" ] && [ ! -L "$DIR/$p" ] && rmdir "$DIR/$p" 2>/dev/null
  [ -e "$DIR/$p" ] || { ln -s "$MAIN/$p" "$DIR/$p" && n=$((n+1)); }
done
for src in $MAIN/$LINK_INSIDE; do
  [ -e "$src" ] || continue
  rel=${src#$MAIN/}
  mkdir -p "$(dirname "$DIR/$rel")"
  [ -e "$DIR/$rel" ] || { ln -s "$src" "$DIR/$rel" && n=$((n+1)); }
done
for d in $FILL_DIRS; do
  [ -d "$MAIN/$d" ] || continue
  mkdir -p "$DIR/$d"
  for f in "$MAIN/$d"/*; do
    [ -e "$f" ] || continue
    b=$(basename "$f")
    [ -e "$DIR/$d/$b" ] || { ln -s "$f" "$DIR/$d/$b" && n=$((n+1)); }
  done
done
echo "worktree_up: $DIR on $BRANCH, $n link(s) created"

if [ "${3:-}" = "--verify" ] || [ "${2:-}" = "--verify" ]; then
  echo "worktree_up: verifying the suite matches main's (this takes ~6 min each side)"
  a=$(cd "$DIR"  && .venv/bin/python3 -W ignore -m unittest discover -s tests -q 2>&1 | tail -3 | tr '\n' ' ')
  b=$(cd "$MAIN" && .venv/bin/python3 -W ignore -m unittest discover -s tests -q 2>&1 | tail -3 | tr '\n' ' ')
  echo "  worktree: $a"
  echo "  main    : $b"
  ra=$(grep -oE "^Ran [0-9]+" <<< "$a" | grep -oE "[0-9]+"); rb=$(grep -oE "^Ran [0-9]+" <<< "$b" | grep -oE "[0-9]+")
  if [ "${a##*Ran}" = "${b##*Ran}" ]; then echo "  AGREE -- this worktree can gate a commit"; exit 0
  else echo "  DIFFER -- do NOT trust this worktree's suite; a failure here may not be real"; exit 1; fi
fi
