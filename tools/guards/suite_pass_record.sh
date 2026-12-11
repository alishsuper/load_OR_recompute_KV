#!/bin/bash
# A RECORDED PASS OF THE FULL SUITE (2026-12-11, the user's decision: "the launch gate skips its test run when the full suite
# has already passed on exactly the same code").
#
# WHY. The full suite runs in two places: in the pre-commit hook for a serving-path commit, and in tools/guards/chain_gate.sh
# before every launch. A launch right after such a commit ran the same suite twice on the same code -- by 12-11 that was an hour
# of idle GPU each time (Ran 2467 tests in 3600 s). This file is the memory between the two: whoever sees the suite pass writes a
# record, and the gate asks for one before it runs the suite again.
#
# THE KEY IS A GIT TREE HASH, because a tree hash names every tracked byte and nothing else:
#   * the hook records the tree of the INDEX (`git write-tree`) -- the tree the commit will carry, whatever its sha, its parent
#     or its branch turn out to be -- and only when the working tree the suite actually ran on EQUALS that index;
#   * the gate records, and looks up, the tree of HEAD, and only with a clean working tree.
# A commit made in a worktree under .claude/worktrees/ and fast-forwarded into main has the same tree there, so the record is kept
# in the COMMON git dir (<common>/rlkv_suite_pass/<tree>), which every worktree shares. Nothing is written into a work tree, so
# recording a pass cannot dirty the tree an arm is about to stamp, and cannot be committed.
#
# WHAT A RECORD DOES NOT COVER, said here so nobody reads more into it: files git does not track. The suite also reads ignored
# inputs (logs/, data/workload/*, models, .venv) and a worktree seeded with fewer of them SKIPS tests that main would run. The
# record keeps the suite's own last line ("OK (skipped=N)") and where it ran, and the gate prints both when it reuses one.
#
# Usage (the cwd is inside the work tree; `find` and the keys are read-only):
#   suite_pass_record.sh dir                         the records' directory
#   suite_pass_record.sh index-key                   the hook: the index's tree, or exit 1 and the reason (tree != what the suite ran on)
#   suite_pass_record.sh head-key                    the gate: HEAD's tree, or exit 1 and the reason (the tree is dirty)
#   suite_pass_record.sh write TREE hook|gate OUT    record a pass; OUT is the suite's output (its tail is enough)
#   suite_pass_record.sh find                        the gate: exit 0 and ONE line saying what is reused, or exit 1 and why not
#
# Switches read by `find`:
#   RLKV_GATE_SUITE_REUSE_STRICT=1      identical tree only (turns the data/notes allowance below off)
#   RLKV_GATE_SUITE_REUSE_MAX_AGE_S     how old a record may be (default 86400 = 24 h)
set -u
MAX_AGE=${RLKV_GATE_SUITE_REUSE_MAX_AGE_S:-86400}
STRICT=${RLKV_GATE_SUITE_REUSE_STRICT:-0}

# THE DATA/NOTES ALLOWANCE (the only widening; everything else is "identical tree").
#
# HEAD's tree moves between a pass and the next launch without any code moving: tools/guards/arm_file_keeper.sh commits every
# banked arm file inside the cool-down ("arm file(s) banked"), and a registration note is turned BINDING, or a result is written
# into its note, in a commit of its own. A worktree's serving-path commit is also MERGED into a main that has taken such commits
# meanwhile, so the merge's tree is never the tree the hook tested. With identical-tree-only, the record would almost never be
# found in the cases it was built for.
#
# So a record made for tree R may be reused for HEAD's tree T when `git diff-tree R T` shows NOTHING BUT
#   A  results/prefetch_ceiling/<name>.json      a file ADDED where the keeper banks arms (never modified, never deleted), or
#   A/M docs/notes/<name>.md                      a note added or edited.
# Any other path, any deletion, any rename, any path git has to quote -> no reuse, the suite runs.
#
# IS THAT SAFE? Not unconditionally, which is why it is named, logged distinctly and has a switch. Tests DO read both kinds of
# file: 14 test modules name a docs/notes file (the registration reads DRAFT or BINDING, the launcher's note path), and a few list
# the real results/prefetch_ceiling (session names a task may use). A banked arm or an edited note can therefore turn a test red,
# and it has: "task tests must survive their own run" was learnt three times in October and again on 12-09 (3a8b4a79). What it
# cannot do is change a byte an arm LOADS: the code, the runners, the hooks and the tests are identical by construction. Every red
# suite the gate logged from 10-24 to 11-30 was of the bookkeeping kind (a registration test, the tools index, a queue row, the
# gate's own timeout test) and none was a serving-path defect. The cost of the allowance is that one of those is found at the next
# full run instead of at this launch; the cost of not having it is the hour this file exists to save.
# RLKV_GATE_SUITE_REUSE_STRICT=1 buys the old certainty back for one launch.
ALLOW_RE=$'^(A\tresults/prefetch_ceiling/[^/"]+\\.json|[AM]\tdocs/notes/[^/"]+\\.md)$'

dir() { echo "$(cd "$(git rev-parse --git-common-dir)" && pwd)/rlkv_suite_pass"; }
field() { sed -n "s/^$2=//p" "$1" | head -1; }

# every untracked, not ignored file except those under results/ (the runners' own output) and symlinks (a worktree's links to
# main's inputs): a stray module can be imported by the suite here and be absent where the record is reused
stray_untracked() { git ls-files --others --exclude-standard | grep -v '^results/' | while IFS= read -r f; do [ -L "$f" ] || echo "$f"; done; }

case "${1:-}" in
  dir) dir ;;

  index-key)
    git diff --quiet 2>/dev/null || { echo "the working tree differs from what is staged -- the suite ran on files this commit does not carry"; exit 1; }
    S=$(stray_untracked | head -3 | tr '\n' ' ')
    [ -z "$S" ] || { echo "untracked files the commit does not carry: $S"; exit 1; }
    git write-tree 2>/dev/null || { echo "the index has no tree (unmerged?)"; exit 1; } ;;

  head-key)
    D=$(git status --porcelain -uall 2>/dev/null | grep -v '^?? results/' | head -3 | tr '\n' ' ')
    [ -z "$D" ] || { echo "the tree is dirty: $D"; exit 1; }
    git rev-parse --verify -q 'HEAD^{tree}' || { echo "no HEAD"; exit 1; } ;;

  write)
    TREE=${2:?tree}; WHERE=${3:?hook or gate}; OUT=${4:-}
    echo "$TREE" | grep -qE '^[0-9a-f]{40,64}$' || { echo "not a tree hash: $TREE"; exit 1; }
    case "$WHERE" in hook|gate) ;; *) echo "where is hook or gate"; exit 1 ;; esac
    D=$(dir); mkdir -p "$D" || exit 1
    {
      echo "tree=$TREE"
      echo "time=$(date +%s)"
      echo "when=$(date '+%m-%d %H:%M')"
      echo "where=$WHERE"
      echo "toplevel=$(git rev-parse --show-toplevel 2>/dev/null)"
      echo "ran=$(echo "$OUT" | grep -oE 'Ran [0-9]+ tests? in [0-9.]+s' | tail -1)"
      echo "last=$(echo "$OUT" | sed '/^[[:space:]]*$/d' | tail -1 | cut -c1-200)"
    } > "$D/.$TREE.$$" && mv -f "$D/.$TREE.$$" "$D/$TREE" || exit 1
    find "$D" -maxdepth 1 -type f -mtime +7 -delete 2>/dev/null          # a record is useless after a day; a week is for reading back
    echo "$D/$TREE" ;;

  find)
    T=$(git rev-parse --verify -q 'HEAD^{tree}') || { echo "no HEAD"; exit 1; }
    ST=$(git status --porcelain -uall 2>/dev/null) || { echo "git status failed"; exit 1; }
    DIRTY=$(echo "$ST" | grep -v '^?? results/' | sed '/^$/d' | head -3 | tr '\n' ' ')
    [ -z "$DIRTY" ] || { echo "the tree is dirty ($DIRTY)"; exit 1; }
    LOOSE=$(echo "$ST" | grep -c '^?? results/')
    if [ "$LOOSE" -gt 0 ] && [ "$STRICT" = 1 ]; then echo "strict: $LOOSE untracked file(s) under results/"; exit 1; fi
    LOOSE_SAY=""; [ "$LOOSE" -gt 0 ] && LOOSE_SAY="; $LOOSE result file(s) not committed yet"
    D=$(dir); NOW=$(date +%s)
    fresh() {                                                        # a whole, young record named after its own tree
      [ -f "$1" ] || return 1
      [ "$(field "$1" tree)" = "$(basename "$1")" ] || return 1
      local t; t=$(field "$1" time); echo "$t" | grep -qE '^[0-9]+$' || return 1
      [ "$t" -le "$NOW" ] && [ $(( NOW - t )) -lt "$MAX_AGE" ]
    }
    what() { echo "tree $(echo "$2" | cut -c1-12) passed $(field "$1" when) in the $(field "$1" where) ($(field "$1" toplevel); $(field "$1" ran), $(field "$1" last))"; }
    if fresh "$D/$T"; then
      echo "the full suite already passed on exactly this code: $(what "$D/$T" "$T")$LOOSE_SAY"; exit 0
    fi
    [ "$STRICT" = 1 ] && { echo "strict: no record younger than ${MAX_AGE}s for tree $(echo "$T" | cut -c1-12)"; exit 1; }
    for F in $(ls -t "$D" 2>/dev/null); do                           # newest first; names are hashes
      F="$D/$F"; fresh "$F" || continue
      R=$(basename "$F")
      git cat-file -e "$R^{tree}" 2>/dev/null || continue
      DIFF=$(git diff-tree -r --no-renames --name-status "$R" "$T" 2>/dev/null) || continue
      [ -n "$DIFF" ] || continue
      echo "$DIFF" | grep -qvE "$ALLOW_RE" && continue               # one line outside the allowance and this record is not for us
      PATHS=$(echo "$DIFF" | cut -f2)
      NP=$(echo "$PATHS" | wc -l)
      C=$(git log -n 2000 --format='%H %T' HEAD 2>/dev/null | awk -v r="$R" '$2 == r { print $1; exit }')
      N="an unknown number of"; [ -n "$C" ] && N=$(git rev-list --count "$C..HEAD" 2>/dev/null || echo "an unknown number of")
      SHOWN=$(echo "$PATHS" | head -12 | tr '\n' ' '); [ "$NP" -gt 12 ] && SHOWN="$SHOWN(+$(( NP - 12 )) more)"
      echo "the full suite passed on the same code: $(what "$F" "$R"), reused across $N data/notes-only commits: $SHOWN($NP path(s); HEAD's tree $(echo "$T" | cut -c1-12); RLKV_GATE_SUITE_REUSE_STRICT=1 turns this off)$LOOSE_SAY"
      exit 0
    done
    echo "no record younger than ${MAX_AGE}s for tree $(echo "$T" | cut -c1-12), nor one that differs from it only in banked arm files and notes"; exit 1 ;;

  *) echo "usage: $0 dir | index-key | head-key | write TREE hook|gate OUT | find"; exit 2 ;;
esac
