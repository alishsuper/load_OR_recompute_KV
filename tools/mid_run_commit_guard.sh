#!/bin/bash
# DO NOT CHANGE THE SERVING PATH WHILE AN ARM IS RUNNING (2026-09-09).
#
# WHY. check_pairing's code_version check FAILs a pair whose two arms were banked on commits that differ in any
# serving-path file, by the letter, even for an inert change. On 09-08 commit 3faf4bd changed bounded_fs_tier.py
# between T56's arms; on 09-09 that was one of four reasons its alpha-0 verdict had to be voided after a full
# 2.5-hour arm. The arms were fine. The commit was fine. Making them in that order was not.
#
# A dirty tree is the same problem one step earlier: provenance stamps git_dirty at arm start, and every arm that
# starts dirty is stamped "not reproducible" (it did that to T54).
#
# WHAT IT DOES. Refuses a commit that touches a serving-path file while a vLLM engine is alive. Warns, without
# blocking, for anything else -- a docs or tools commit only shifts the sha, which check_pairing reports as a NOTE.
# Override with RLKV_ALLOW_MIDRUN_COMMIT=1 when you mean it (e.g. no arm will be compared across this point).
#
# Usage: tools/mid_run_commit_guard.sh <staged files...>
set -u

# the same list check_pairing.py enforces; kept in sync by tests/test_mid_run_commit_guard.py
SERVING="run_baseline.sh bench_client.py bounded_fs_tier.py rlkv_engine_ext.py warm_policy.py tier_tracker.py
         learned_policy.py pcie_dose.py pcie_hook/ lmcache_hook/ hw_etiquette.py data/sched/"

engine_alive() { pgrep -f 'vll[m] serv[e]' > /dev/null 2>&1; }

hits=""
for f in "$@"; do
  for p in $SERVING; do
    case "$f" in "$p"|"$p"*) hits="$hits $f"; break;; esac
  done
done

if [ -z "${hits// /}" ]; then
  engine_alive && echo "  note: an engine is running; this commit touches no serving-path file, so check_pairing" \
                       "reports at most a NOTE on the sha difference."
  exit 0
fi

if engine_alive; then
  echo "PRE-COMMIT: refused -- an engine is RUNNING and this commit changes the serving path:"
  for f in $hits; do echo "    $f"; done
  echo "  check_pairing FAILs a pair whose arms were banked on different serving-path commits, by the letter,"
  echo "  even for an inert change. That is what voided T56's alpha-0 arm on 09-09 after a full 2.5 h run."
  echo "  Wait for the session's marker, or use a side branch and merge at it."
  echo "  Override (only if no arm will be compared across this point): RLKV_ALLOW_MIDRUN_COMMIT=1 git commit ..."
  exit 1
fi
exit 0
