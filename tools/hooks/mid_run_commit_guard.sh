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
# Usage: tools/hooks/mid_run_commit_guard.sh <staged files...>
set -u

# the same list check_pairing.py enforces; kept in sync by tests/test_mid_run_commit_guard.py
SERVING="run_baseline.sh bench_client.py bounded_fs_tier.py rlkv_engine_ext.py warm_policy.py tier_tracker.py
         learned_policy.py pcie_dose.py pcie_hook/ lmcache_hook/ hw_etiquette.py data/sched/"

# 09-09: "is an engine alive" is NOT the dangerous window -- it is a subset of it. A multi-arm session spends
# ~20 minutes between arms in cool-down with no engine running at all, and a serving-path commit made THERE gives
# arm N and arm N+1 different shas just as surely as one made mid-arm. Caught while scheduling the t54 merge into
# exactly that gap during T58 x3, which would have voided the session the same way 3faf4bd voided T56.
# So: a live RUNNER means a session is in progress, engine or no engine.
engine_alive() { pgrep -f 'vll[m] serv[e]' > /dev/null 2>&1; }
runner_alive() { pgrep -f 'bash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh' > /dev/null 2>&1; }   # 12-03: + experiments/<what>/run_*.sh
session_live()  { engine_alive || runner_alive; }
why_live() { engine_alive && echo "an engine is RUNNING" || echo "a multi-arm RUNNER is between arms (cool-down)"; }

hits=""
for f in "$@"; do
  for p in $SERVING; do
    case "$f" in "$p"|"$p"*) hits="$hits $f"; break;; esac
  done
done

if [ -z "${hits// /}" ]; then
  session_live && echo "  note: $(why_live); this commit touches no serving-path file, so check_pairing" \
                       "reports at most a NOTE on the sha difference."
  exit 0
fi

if session_live; then
  echo "PRE-COMMIT: refused -- $(why_live), and this commit changes the serving path:"
  for f in $hits; do echo "    $f"; done
  echo "  check_pairing FAILs a pair whose arms were banked on different serving-path commits, by the letter,"
  echo "  even for an inert change. That is what voided T56's alpha-0 arm on 09-09 after a full 2.5 h run."
  echo "  The COOL-DOWN GAP between two arms is not a safe window: no engine runs there, but the arms on either"
  echo "  side still end up on different shas. Wait for the session's own completion marker."
  echo "  To keep working now: build it on a side branch and merge at that marker (tools/hooks, T54/T56 precedent)."
  echo "  Override (only if no arm will be compared across this point): RLKV_ALLOW_MIDRUN_COMMIT=1 git commit ..."
  exit 1
fi
exit 0
