#!/bin/bash
# GIT HEALTH (2026-09-10, the user: "can we create some guard for git issues so we resolve them earlier?").
#
# Every check here exists because the thing it checks actually went wrong, and went wrong SILENTLY -- which is
# the only kind worth a guard. Read-only: it reports and exits non-zero, it never fixes anything, because a
# tool that rewrites git state unattended is a worse problem than the ones it solves.
#
# Usage: tools/guards/git_health.sh [--quiet]     exit 0 clean, 1 problems found, 2 warnings only
set -u
cd "$(dirname "$0")/../.." || exit 2
QUIET=${1:-}
BAD=0; WARN=0
say()  { [ "$QUIET" = --quiet ] || echo "$@"; }
ok()   { say "  OK    $*"; }
warn() { say "  WARN  $*"; WARN=1; }
bad()  { echo "  FAIL  $*"; BAD=1; }

say "GIT HEALTH $(date '+%m-%d %H:%M')"

# 1. LOCKS. A stale index.lock makes every later commit fail with a message that does not name the cause.
L=$(ls .git/index.lock .git/HEAD.lock .git/config.lock 2>/dev/null)
[ -z "$L" ] && ok "no stale locks" || bad "stale lock(s): $L -- remove only if no git process is alive"

# 2. UNMERGED PATHS. A half-finished merge silently makes 'git add -A' commit conflict markers.
U=$(git ls-files -u | wc -l)
[ "$U" = 0 ] && ok "no unmerged paths" || bad "$U unmerged path(s) -- a merge is half-finished"

# 3. THE BRANCH. Committing on a detached HEAD loses the commit as soon as you check something else out.
B=$(git rev-parse --abbrev-ref HEAD)
[ "$B" = HEAD ] && bad "DETACHED HEAD -- commits here are unreachable once you switch away" || ok "on branch $B"

# 3b. IS THERE A WORK TREE AT ALL. 09-10 18:50: `core.bare` was flipped to TRUE on this repo, so every work-tree
# operation -- commit, status, checkout -- failed with "this operation must be run in a work tree" and the branch
# could not be advanced at all. The cause was the same environment leak that corrupted the index: the suite runs
# from inside the pre-commit hook, git exports GIT_DIR to hooks, and a test's `git init <tmpdir>` inherited it and
# re-initialised OUR repository as bare. It cost half an hour to find because nothing in the health check looked
# at the one config value that had changed. It does now.
if [ "$(git config --bool core.bare 2>/dev/null)" = true ] || [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" != true ]; then
  bad "core.bare is TRUE (or there is no work tree): commits, status and checkout will all refuse. Fix with: git config --local core.bare false"
else
  ok "work tree present (core.bare is false)"
fi

# 4. THE HOOK. Untracked for months: it lived only in .git/hooks, so a fresh clone had no guard at all.
# 09-10: the path was the literal `.git/hooks/pre-commit`, which does not exist inside a WORKTREE -- there `.git`
# is a FILE pointing at the common dir, and the hooks live in the common dir. So this reported "hook is NOT
# installed" in every worktree, i.e. exactly where serving-path changes are developed, while the hook was in fact
# running and refusing commits. A guard whose own FAIL is wrong teaches you to ignore it. Ask git where the hooks
# are instead of assuming, and honour core.hooksPath if one is set.
HOOKDIR=$(git config --path core.hooksPath 2>/dev/null)
[ -n "$HOOKDIR" ] || HOOKDIR="$(git rev-parse --git-common-dir 2>/dev/null || echo .git)/hooks"
if [ ! -x "$HOOKDIR/pre-commit" ]; then
  bad "pre-commit hook is NOT installed at $HOOKDIR -- run tools/hooks/install.sh"
elif ! diff -q tools/hooks/pre-commit "$HOOKDIR/pre-commit" >/dev/null 2>&1; then
  bad "the installed hook DIFFERS from the tracked copy -- one of them is stale"
else
  ok "pre-commit hook installed and matches its tracked copy"
fi

# 5. PROVENANCE'S DIRTY FLAG. tools/run/provenance.py stamps git_dirty from a BARE `git status --porcelain`, so
#    untracked results files make it True forever. Found 09-10: it has been True on every arm this week --
#    T61, T66, T62 -- which means it cannot fail, and a flag that cannot fail records nothing. Worse, clearing
#    the untracked files BETWEEN two arms of a pair flips it and makes the pair disagree about its own tree.
PORC=$(git status --porcelain | wc -l)
NONRES=$(git status --porcelain | grep -cv '^?? results/' || true)
if [ "$PORC" = 0 ]; then
  ok "git_dirty will stamp FALSE (working tree completely clean)"
elif [ "$NONRES" = 0 ]; then
  warn "git_dirty will stamp TRUE on every arm from $PORC untracked results/ entries alone."
  warn "      Nothing is wrong with the CODE, but the flag carries no information while this holds."
  warn "      Do NOT clear these between two arms of a live pair: the flag would flip mid-pair."
else
  warn "git_dirty will stamp TRUE. $NONRES tracked change(s) are uncommitted, so an arm started now records a"
  warn "      different sha than one started before them -- which is what check_pairing's code_version compares."
fi

# 6. WORKTREES. A worktree under /tmp disappears on reboot and leaves a registration git still believes.
git worktree list --porcelain | awk '/^worktree /{print $2}' | while read -r W; do
  [ "$W" = "$PWD" ] && continue
  case "$W" in /tmp/*) echo "  WARN  worktree in /tmp: $W -- vanishes on reboot, leaving a stale registration";; esac
  [ -d "$W" ] || echo "  WARN  worktree registered but MISSING: $W -- run: git worktree prune"
done
# main's own branch is trivially an ancestor of main; counting it gave "6 of 5", which is how a counter
# tells you it is counting the wrong set.
SIDE=0; M=0
for BR in $(git worktree list --porcelain | awk '/^branch /{sub("refs/heads/","",$2); print $2}'); do
  [ "$BR" = main ] && continue
  SIDE=$((SIDE+1))
  git merge-base --is-ancestor "$BR" main 2>/dev/null && M=$((M+1))
done
if [ "$M" -gt 0 ]; then
  warn "$M of $SIDE side worktrees are on branches ALREADY MERGED into main -- prunable clutter"
else
  ok "$SIDE side worktree(s), none on a merged branch"
fi

# 7. STASHES. Work parked and forgotten reads as "I already did that" months later.
S=$(git stash list | wc -l)
[ "$S" = 0 ] && ok "no stashes" || warn "$S stash entry/entries -- parked work that no test covers"

# 8. THE COMMIT THAT CANNOT LAND. The hook runs ~1,770 tests (about 6.5 minutes) and refuses on ANY failure,
#    so a two-second invariant error costs a full suite run to discover. Surface it here instead.
if [ -x tools/hooks/precommit_fast.sh ]; then
  if tools/hooks/precommit_fast.sh >/dev/null 2>&1; then
    ok "fast invariants pass (a commit will not be refused for one of them)"
  else
    bad "fast invariants FAIL -- a commit would be refused after ~6.5 minutes. Run: tools/hooks/precommit_fast.sh"
  fi
fi

[ "$BAD" = 1 ] && { say ""; say "VERDICT: problems found"; exit 1; }
[ "$WARN" = 1 ] && { say ""; say "VERDICT: clean, with warnings"; exit 2; }
say ""; say "VERDICT: clean"; exit 0
