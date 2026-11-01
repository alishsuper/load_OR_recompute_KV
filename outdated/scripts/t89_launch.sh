#!/bin/bash
# T89 LAUNCHER (merge-then-launch, 2026-09-11): armed on T88's marker. Merges branch t89 (the forced-deferral dose
# and the congestion price in the serving path, T89's runner, T90's runner) into main once no engine is alive,
# refuses on conflicts or a shrinking tree, verifies the dose is in bounded_fs_tier.py, then runs T89. The chain
# gate ran the full suite on the tree it saw; the merge changes serving-path files, so the launcher runs the
# suites that cover them again on the MERGED tree before any engine starts.
MODEL=llama; SUFFIX=d1
SFX="_${MODEL}_${SUFFIX}"
LOG=logs/t89_deferral_price${SFX}_chain.log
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
# 09-12 21:22: the branch is DELETED once its worktree is pruned after the merge, and this launcher aborted on a
# relaunch because it asked for the branch before asking whether the merge was already in HEAD. The serving-path
# grep below is the real question; a missing branch with the dose already in the tier means "merged", not "nothing".
if ! git rev-parse --verify -q t89 >/dev/null; then
  if grep -q 'wait_force_defer_frac' bounded_fs_tier.py; then
    say "branch t89 is gone but its merge is in HEAD (the dose is in bounded_fs_tier.py); going straight to the arms"
  else
    say "ABORT: branch t89 does not exist and the dose is not in bounded_fs_tier.py -- nothing to merge and nothing to run"; exit 1
  fi
elif git merge-base --is-ancestor t89 HEAD; then
  say "t89 is already merged; going straight to the arms"
else
  if ! git merge-tree --write-tree main t89 >/dev/null 2>&1; then
    say "ABORT: merge-tree reports CONFLICTS between main and t89 -- not merging unattended"; exit 1
  fi
  BEFORE=$(git ls-tree -r --name-only HEAD | wc -l)
  if ! git merge --no-edit -q t89 >> "$LOG" 2>&1; then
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
  say "merged t89: $BEFORE -> $AFTER tracked files, HEAD now $(git rev-parse --short HEAD)"
  bash tools/hooks/install.sh >> "$LOG" 2>&1   # the merge changes the hook; keep the installed copy in step
fi

# 3. THE LEARNER MUST ACTUALLY BE IN THE FILE THE ENGINE WILL IMPORT. Verified by effect, not by commit id.
if ! grep -q 'wait_force_defer_frac' bounded_fs_tier.py; then
  say "ABORT: bounded_fs_tier.py has no wait_force_defer_frac after the merge -- every dosed arm would be the control under a dose's name"; exit 1
fi
say "verified: the online policy is present in the serving path"
# 4. THE RUNNER'S OWN TESTS on the merged tree, so a merge that is clean by git and wrong by effect still starts nothing.
if ! .venv/bin/python3 -m unittest tests.test_t89_t90 tests.test_t89_runner tests.test_t90_runner tests.test_t89_t90_launchers tests.test_t89_price >> "$LOG" 2>&1; then
  say "ABORT: T89's tests fail on the merged tree; starting nothing"; exit 1
fi
say "T89's tests pass on the merged tree"

exec bash scripts/t89_deferral_price.sh llama d1
