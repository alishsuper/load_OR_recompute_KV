#!/bin/bash
# FAST INVARIANTS (2026-09-10). Run in ~2 seconds what the full suite would otherwise refuse a commit for
# after ~6.5 minutes.
#
# WHY. On 09-10 three consecutive commits were refused by the hook, each after a full ~400-second suite run,
# and every one of them for an invariant that costs milliseconds to check:
#   - a new env var was not in the provenance stamp (T59's guard; two arms differing in it would read as A/A)
#   - the queue's `order` disagreed with the run order the table renders, and two slots overlapped
#   - a test asserted the queue was quiet by COPYING the live queue, which stopped being quiet
# That is ~20 minutes of waiting to learn three things a person could have been told at once. The full suite
# still runs and still has the final word; this only moves the CHEAP failures to the front.
#
# These are the invariant//contract tests -- they touch no engine, no GPU and no disk of consequence.
#
# 2027-01-01: tests.test_tools_index joins them. Twice (11-23, 12-31) a new tool without its row in tools/README.md was found
# only by the launch gate's full suite, about 85 minutes in; here the commit that adds the tool is refused at once.
set -u
cd "$(dirname "$0")/../.." || exit 2
PY=.venv/bin/python3
FAST="tests.test_task_queue_rules
tests.test_summary_tables
tests.test_provenance_covers_tier
tests.test_derive_status
tests.test_no_self_matching_detectors
tests.test_tools_index
tests.test_hooks_are_tracked"
SEL=""
for m in $FAST; do
  f="tests/$(echo "$m" | sed 's/^tests\.//').py"
  [ -f "$f" ] && SEL="$SEL $m"
done
# shellcheck disable=SC2086
OUT=$($PY -m unittest $SEL 2>&1); RC=$?
if [ "$RC" != 0 ]; then
  echo "FAST INVARIANTS FAILED -- the full suite would refuse this commit ~6.5 minutes from now:"
  echo "$OUT" | grep -E '^(FAIL|ERROR):|AssertionError' | head -12 | sed 's/^/  /'
  echo "  (run: $PY -m unittest$SEL)"
  exit 1
fi
echo "$OUT" | tail -1
exit 0
