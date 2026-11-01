#!/bin/bash
# T81 LAUNCHER — merge the stock-arm gate and verdict branches, then start the anchor (2026-09-11).
#
# WHY A LAUNCHER. tools/effect_gate.py and tools/arm_verdict.py are read by every running runner at its milestones, so
# their stock-arm branches live on branch t81 until the chain reaches this slot (T80's marker, Saturday). The merge
# happens here, unattended, with the same refusals T55's and T80's launchers carry.
# LITERALS, not $1/$2: tests/test_chain_log_paths.py evaluates this derivation with the argv the exec line carries.
SUFFIX=n1
SFX=""
[ "$SUFFIX" = n1 ] || SFX="_$SUFFIX"
LOG=logs/t81_stock_anchor${SFX}_chain.log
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
if ! git rev-parse --verify -q t81 >/dev/null; then
  say "ABORT: branch t81 does not exist -- nothing to merge"; exit 1
fi
if git merge-base --is-ancestor t81 HEAD; then
  say "t81 is already merged; going straight to the arms"
else
  if ! git merge-tree --write-tree main t81 >/dev/null 2>&1; then
    say "ABORT: merge-tree reports CONFLICTS between main and t81 -- not merging unattended"; exit 1
  fi
  BEFORE=$(git ls-tree -r --name-only HEAD | wc -l)
  if ! git merge --no-edit -q t81 >> "$LOG" 2>&1; then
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
  say "merged t81: $BEFORE -> $AFTER tracked files, HEAD now $(git rev-parse --short HEAD)"
  bash tools/hooks/install.sh >> "$LOG" 2>&1   # the merge changes the hook; keep the installed copy in step
fi

# 3. THE STOCK BRANCHES MUST ACTUALLY BE IN THE TOOLS THE RUNNER CALLS. Verified by effect, not by commit id.
if ! grep -q 'STOCK VLLM ARM' tools/effect_gate.py || ! grep -q 'STOCK VLLM ARM' tools/arm_verdict.py; then
  say "ABORT: the stock-arm branch is missing from the gate or the verdict after the merge -- the stock arm would be failed for serving no hits"; exit 1
fi
say "verified: the stock-arm branches are present in the gate and the verdict"
# 4. THE RUNNER'S OWN TESTS on the merged tree, so a merge that is clean by git and wrong by effect still starts nothing.
if ! .venv/bin/python3 -m unittest tests.test_t81_stock_anchor tests.test_t81_stock_branches tests.test_t81_launcher >> "$LOG" 2>&1; then
  say "ABORT: T81's tests fail on the merged tree; starting nothing"; exit 1
fi
say "T81's tests pass on the merged tree"

exec bash scripts/t81_stock_anchor.sh n1
