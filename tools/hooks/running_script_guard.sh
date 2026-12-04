#!/bin/bash
# REFUSE TO REWRITE A SCRIPT THAT IS CURRENTLY EXECUTING (2026-09-07 14:10).
#
# THE FAILURE. At 13:18 a commit rewrote scripts/t36_admission_attest.sh while that script was running its first arm.
# bash reads a script incrementally by byte offset, so rewriting it in place moves the ground under the running shell:
# the runner banked its control arm at 13:30 and then died silently -- no marker, no second arm, and the chain waiter
# sat forever on a marker that would never come. 40 minutes lost, and it could as easily have killed a banked pair.
# The rule "never edit a running bash script" was already written down; discipline is not a mechanism, so this is one.
#
# WHAT IT DOES. Given a list of paths (the staged files, from the pre-commit hook), it reports any that a live process
# is executing right now: `bash scripts/x.sh`, `/bin/bash tools/y.sh`, `setsid ... bash scripts/z.sh`.
#
#   tools/hooks/running_script_guard.sh path [path ...]      -> exit 1 and a list if any path is being executed
#   RLKV_ALLOW_RUNNING_EDIT=1 ...                      -> report but allow (the user's explicit say-so)
#
# Matching is by the /proc command line of every process, and the guard never matches its own arguments: it compares
# resolved paths, not a grep of the command text (the 09-02 self-matching-literal lesson).
set -u
cd "$(git rev-parse --show-toplevel 2>/dev/null || echo .)" || exit 0
[ "$#" -gt 0 ] || exit 0

busy=""
for pid in $(ls /proc 2>/dev/null | grep -E '^[0-9]+$'); do
    [ "$pid" = "$$" ] && continue
    cmd=$( { tr '\0' '\n' < "/proc/$pid/cmdline"; } 2>/dev/null ) || continue     # a pid that exits mid-scan is not an error
    [ -n "$cmd" ] || continue
    # a shell EXECUTING a script: the interpreter is bash/sh and the first non-option argument is the script it runs.
    # 09-07 22:30: matching every .sh in argv was wrong -- `bash tools/chain_next.sh LOG PAT scripts/x.sh arg` is running
    # chain_next, and x.sh is only the name of what it will launch LATER. That false positive refused a legitimate
    # commit. Only the executed script counts.
    echo "$cmd" | head -1 | grep -qE '(^|/)(ba)?sh$' || continue
    script=""
    first=1
    while IFS= read -r arg; do
        if [ "$first" = 1 ]; then first=0; continue; fi          # argv[0] is the interpreter itself
        case "$arg" in
            -*) continue ;;                                      # bash options: -c, -e, --norc ...
            *.sh) script="$arg"; break ;;
            *) break ;;                                          # the first non-option argument was not a script
        esac
    done <<< "$cmd"
    [ -n "$script" ] || continue
    full=$(readlink -f "$script" 2>/dev/null) || continue
    for want in "$@"; do
        target=$(readlink -f "$want" 2>/dev/null) || continue
        [ "$full" = "$target" ] && busy="$busy$want (pid $pid)\n"
    done
done

busy=$(printf "%b" "$busy" | sort -u)
[ -n "$busy" ] || exit 0

echo "RUNNING SCRIPT(S) IN THIS CHANGE -- rewriting a script that a shell is executing kills it mid-run:"
printf "%s\n" "$busy" | sed 's/^/  /'
if [ "${RLKV_ALLOW_RUNNING_EDIT:-0}" = "1" ]; then
    echo "  RLKV_ALLOW_RUNNING_EDIT=1 -- allowed by explicit say-so"
    exit 0
fi
echo "  Wait for the arm to finish, or commit the change on a side branch and merge at the next marker."
echo "  (Deliberate override: RLKV_ALLOW_RUNNING_EDIT=1 git commit ...)"
exit 1
