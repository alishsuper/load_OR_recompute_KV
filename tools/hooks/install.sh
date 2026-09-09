#!/bin/bash
# INSTALL THE TRACKED HOOKS (2026-09-09).
#
# WHY. Every commit guard we have -- the full-suite gate, the running-script guard, the mid-run serving-path guard --
# lived only in .git/hooks/, which git does not track. They were one clone, one reset, or one lost .git away from
# vanishing silently, and a guard that can disappear without a trace is not a guard. The authoritative copy is
# tools/hooks/pre-commit; this installs it.
set -eu
cd "$(git rev-parse --show-toplevel)"
install -m 755 tools/hooks/pre-commit .git/hooks/pre-commit
echo "installed .git/hooks/pre-commit from tools/hooks/pre-commit"
