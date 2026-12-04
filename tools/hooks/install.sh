#!/bin/bash
# INSTALL THE TRACKED HOOKS (2026-09-09).
#
# WHY. Every commit guard we have -- the full-suite gate, the running-script guard, the mid-run serving-path guard --
# lived only in .git/hooks/, which git does not track. They were one clone, one reset, or one lost .git away from
# vanishing silently, and a guard that can disappear without a trace is not a guard. The authoritative copy is
# tools/hooks/pre-commit; this installs it.
set -eu
cd "$(git rev-parse --show-toplevel)"
# 09-10: this wrote to the literal `.git/hooks`, which inside a WORKTREE is not a directory -- `.git` is a file
# pointing at the common dir, and that is where git looks for hooks. Run from a worktree it would have failed, or
# worse, created a stray file nothing reads. Ask git where the hooks belong (honouring core.hooksPath), the same
# way tools/guards/git_health.sh now does.
HOOKDIR=$(git config --path core.hooksPath 2>/dev/null || true)
[ -n "${HOOKDIR:-}" ] || HOOKDIR="$(git rev-parse --git-common-dir)/hooks"
mkdir -p "$HOOKDIR"
install -m 755 tools/hooks/pre-commit "$HOOKDIR/pre-commit"
echo "installed $HOOKDIR/pre-commit from tools/hooks/pre-commit"
