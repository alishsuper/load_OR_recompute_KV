#!/bin/bash
# T155 STEP B LAUNCHER (2026-10-12; the user approved T155, and T155a's probe PASSED at 23:05) -- the rule against both fixed policies
# on a drive whose state changes: Qwen2.5, a co-tenant writer at full speed on completions 250-499 and 750-999 of every arm;
# never-load, LMCache as shipped, the rule + the one-chunk probe. Chained behind T156: waits on "=== T156 FINISHED" or its NOT RUN
# in logs/t156_launch.log. Then the quiet point, merges t155b (the probe in lmcache_hook/rlkv_sched_rule.py, the co-tenant driver,
# the runner and its generator, the reader, the registration, the tests) with its tests on the merged tree, the gate with its
# responder, and two sessions: o3 (cells forward) and o4 (reverse). Registered in docs/notes/t155b_cotenant_phases_2026-10-12.md.
# 10-13 08:30: o1 was VOIDED by a driver defect (one writer phase of two; see the note's amendment) -- the rerun is o3 / o4, new names
# because tools/arm_banked.sh skips a cell whose file exists.
#
# NOT NAMED t155b_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t155b_launch.log
RUNNER=scripts/t155_cotenant_phases.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t155b] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T155B NOT RUN: $1 ===" >> "$LOG"; echo "T155B_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T156's marker in logs/t156_launch.log"
TRIES=0
until grep -qE "=== T156 (FINISHED|NOT RUN)" logs/t156_launch.log 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 5760 ] && stop "four days and T156 never finished"
done
say "T156 ended: $(grep -E '=== T156 (FINISHED|NOT RUN)' logs/t156_launch.log | tail -1)"
HELD=0
while [ -f logs/T155B_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T155B_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T155b starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
BRANCH=t155b
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: the co-tenant phases and the one-chunk probe (T155 step b), merged by its launcher after T156" -m "$TRAILER" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t155b_cotenant_phases tests.test_sched_rule_one_chunk_probe tests.test_sched_rule \
          tests.test_t154_prefetch_v3 tests.test_effect_gate tests.test_arm_verdict tests.test_cool_down >> "$LOG" 2>&1; then
    say "the merged tree FAILS T155b's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T155b's tests (main rolled back)"
  fi
  grep -q 'SCHED PROBE ACTIVE' lmcache_hook/rlkv_sched_rule.py && [ -x tools/cotenant_phases.sh ] || stop "the merged tree carries no probe or no co-tenant driver -- the branch was not what it was named"
  say "T155b MERGED and verified on the merged tree"
  echo "=== T155B MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
[ -s data/workload/hiloc4800/requests.jsonl ] || stop "data/workload/hiloc4800/requests.jsonl is missing"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_o3qn_s8b4 lm_o3qa_s8b4 lm_o3qz_s8b4 lm_o4qn_s8b4 lm_o4qa_s8b4 lm_o4qz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T155B_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T155B_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T155b is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t155b the co-tenant phases (o3 forward, o4 reverse)" > logs/ARM_ALERT
  echo "=== T155B NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson): a RED suite is answered once -- each red module re-run ALONE; if every one passes alone, the
# alert is set aside and the gate runs once more. Any other refusal, a module red alone, or a second refusal stops the chain.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t155b_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the co-tenant phases: o3 (cells forward) then o4 (cells reverse), Qwen2.5, the busy load"
RC_ALL=0
for SESSION in "o3 forward" "o4 reverse"; do
  set -- $SESSION; SFX=$1; ORDER=$2
  [ -f logs/T155B_HOLD ] && { say "logs/T155B_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: cells $ORDER"
  bash "$RUNNER" qwen "$SFX" "$ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t155_analysis.py lm_o3 lm_o4"
.venv/bin/python3 tools/t155_analysis.py lm_o3 lm_o4 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T155B FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
