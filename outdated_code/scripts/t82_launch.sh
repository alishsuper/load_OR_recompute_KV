#!/bin/bash
# T82 LAUNCHER — merge MTDS's Eq. 9 into the LMCache hook, then start the ladder (2026-09-11).
#
# WHY A LAUNCHER. lmcache_hook/ is a serving path and tools/effect_gate.py + tools/arm_verdict.py are read by every
# running runner, so T82 lives on branch t82 until the chain reaches its slot (T81's marker, Saturday evening). The
# merge happens here, unattended, with the same refusals T55's, T80's and T81's launchers carry.
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
SUFFIX=m1
SFX=""
[ "$SUFFIX" = m1 ] || SFX="_$SUFFIX"
LOG=logs/t82_lmcache_mtds${SFX}_chain.log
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
if ! git rev-parse --verify -q t82 >/dev/null; then
  say "ABORT: branch t82 does not exist -- nothing to merge"; exit 1
fi
if git merge-base --is-ancestor t82 HEAD; then
  say "t82 is already merged; going straight to the arms"
else
  if ! git merge-tree --write-tree main t82 >/dev/null 2>&1; then
    say "ABORT: merge-tree reports CONFLICTS between main and t82 -- not merging unattended"; exit 1
  fi
  BEFORE=$(git ls-tree -r --name-only HEAD | wc -l)
  if ! git merge --no-edit -q t82 >> "$LOG" 2>&1; then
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
  say "merged t82: $BEFORE -> $AFTER tracked files, HEAD now $(git rev-parse --short HEAD)"
  bash tools/hooks/install.sh >> "$LOG" 2>&1   # the merge changes the hook; keep the installed copy in step
fi

# 3. THE MODE MUST ACTUALLY BE IN THE FILES THE ENGINE AND THE RUNNER LOAD. Verified by effect, not by commit id.
if ! grep -q 'LMCACHE MTDS RULE ACTIVE' lmcache_hook/rlkv_lmcache_gate.py || ! grep -q 'LMCACHE MTDS RULE ACTIVE' tools/effect_gate.py || ! grep -q 'LMCACHE MTDS RULE ACTIVE' tools/arm_verdict.py; then
  say "ABORT: the mtds mode is missing from the hook, the gate or the verdict after the merge -- the rung would run the cap gate under MTDS's name"; exit 1
fi
say "verified: the mtds mode is present in the hook, the gate and the verdict"
# 4. THE RUNNER'S OWN TESTS on the merged tree, so a merge that is clean by git and wrong by effect still starts nothing.
if ! .venv/bin/python3 -m unittest tests.test_t82_lmcache_mtds tests.test_t82_mtds_hook tests.test_t82_launcher >> "$LOG" 2>&1; then
  say "ABORT: T82's tests fail on the merged tree; starting nothing"; exit 1
fi
say "T82's tests pass on the merged tree"

exec bash scripts/t82_lmcache_mtds.sh m1
