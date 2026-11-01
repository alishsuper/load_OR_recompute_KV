#!/bin/bash
# T80 LAUNCHER — merge the online policy, then start the pair (2026-09-11).
#
# WHY A LAUNCHER AND NOT JUST THE RUNNER. T80's learner lives on branch t80 because bounded_fs_tier.py is a serving
# path and T76 -> T55 -> T53 -> T70 were chained on main when it was written. It has to land AFTER T70's last engine
# and BEFORE T80's first -- a window that opens at T70's completion marker, at about three in the morning. Nobody is
# awake for it, so this does the merge itself and refuses to launch if anything about the merge is not clean.
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
MODEL=llama; SUFFIX=p1
SFX="_${MODEL}_${SUFFIX}"
LOG=logs/t80_online_policy${SFX}_chain.log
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
if ! git rev-parse --verify -q t80 >/dev/null; then
  say "ABORT: branch t80 does not exist -- nothing to merge"; exit 1
fi
if git merge-base --is-ancestor t80 HEAD; then
  say "t80 is already merged; going straight to the arms"
else
  if ! git merge-tree --write-tree main t80 >/dev/null 2>&1; then
    say "ABORT: merge-tree reports CONFLICTS between main and t80 -- not merging unattended"; exit 1
  fi
  BEFORE=$(git ls-tree -r --name-only HEAD | wc -l)
  if ! git merge --no-edit -q t80 >> "$LOG" 2>&1; then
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
  say "merged t80: $BEFORE -> $AFTER tracked files, HEAD now $(git rev-parse --short HEAD)"
  bash tools/hooks/install.sh >> "$LOG" 2>&1   # the merge changes the hook; keep the installed copy in step
fi

# 3. THE LEARNER MUST ACTUALLY BE IN THE FILE THE ENGINE WILL IMPORT. Verified by effect, not by commit id.
if ! grep -q 'online_policy_state' bounded_fs_tier.py; then
  say "ABORT: bounded_fs_tier.py has no online_policy_state after the merge -- the engine would run the rule under the policy's name"; exit 1
fi
say "verified: the online policy is present in the serving path"
# 4. THE RUNNER'S OWN TESTS on the merged tree, so a merge that is clean by git and wrong by effect still starts nothing.
if ! .venv/bin/python3 -m unittest tests.test_t80_online_policy tests.test_t80_runner tests.test_t80_launcher >> "$LOG" 2>&1; then
  say "ABORT: T80's tests fail on the merged tree; starting nothing"; exit 1
fi
say "T80's tests pass on the merged tree"

exec bash scripts/t80_online_policy.sh llama p1
