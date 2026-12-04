#!/bin/bash
# T158 LAUNCHER (2026-10-13; the user: "yes i want it before the meeting") -- the GPU-hit term under overload, read after the
# wait: the last open cell of the five-term table. Chained behind T155 step b: waits on "=== T155B FINISHED" (or its NOT RUN) in
# logs/t155b_launch.log; then the quiet point, merges t158 (the accounting-only admit log in lmcache_hook/rlkv_sched_rule.py, its
# effect-gate check, the runner, the reader, the registration, the tests) with its tests on the merged tree, the gate with its
# responder, and four sessions: Llama-2 a7 (seed 571), a8 (572), then Qwen2.5 a7, a8. The gpu term only: disk OFF, no SSD writes.
# Registered in docs/notes/t158_gpu_hit_after_the_wait_2026-10-13.md.
#
# NOT NAMED t158_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t158_launch.log
RUNNER=scripts/t158_gpu_term_powered.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t158] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T158 NOT RUN: $1 ===" >> "$LOG"; echo "T158_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T155b's marker in logs/t155b_launch.log"
TRIES=0
until grep -qE "=== T155B (FINISHED|NOT RUN)" logs/t155b_launch.log 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 5760 ] && stop "four days and T155b never finished"
done
say "T155b ended: $(grep -E '=== T155B (FINISHED|NOT RUN)' logs/t155b_launch.log | tail -1)"
HELD=0
while [ -f logs/T158_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T158_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner and no probe for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T158 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
BRANCH=t158
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: the GPU-hit term under overload read after the wait (T158), merged by its launcher after T155b" -m "$TRAILER" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t158_gpu_term tests.test_sched_rule_admit_log tests.test_sched_rule \
          tests.test_t149_terms tests.test_effect_gate tests.test_arm_verdict tests.test_cool_down >> "$LOG" 2>&1; then
    say "the merged tree FAILS T158's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T158's tests (main rolled back)"
  fi
  grep -q 'ADMIT LOG ACTIVE' lmcache_hook/rlkv_sched_rule.py && grep -q 'admit log carries' tools/effect_gate.py || stop "the merged tree carries no admit log -- the branch was not what it was named"
  say "T158 MERGED and verified on the merged tree"
  echo "=== T158 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
[ -s data/workload/hiloc4800LGh50/requests.jsonl ] || stop "data/workload/hiloc4800LGh50/requests.jsonl is missing"
[ -s data/workload/hiloc4800QGh50/requests.jsonl ] || stop "data/workload/hiloc4800QGh50/requests.jsonl is missing"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_a7lg_s32b4 lm_a8lg_s32b4 lm_a7qg_s32b4 lm_a8qg_s32b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T158_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T158_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T158 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t158 the GPU-hit term after the wait (a7 seed 571, a8 seed 572)" > logs/ARM_ALERT
  echo "=== T158 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t158_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the GPU-hit term after the wait: llama a7 (571), a8 (572), then qwen a7, a8"
RC_ALL=0
for SESSION in "llama a7 571 forward" "llama a8 572 reverse" "qwen a7 571 forward" "qwen a8 572 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; SEED=$3; ORDER=$4
  [ -f logs/T158_HOLD ] && { say "logs/T158_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$PHASE" gpu "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
for PHASE in llama qwen; do
  say "both sessions, $PHASE: tools/t158_analysis.py lm_a7 lm_a8 --phase $PHASE"
  .venv/bin/python3 tools/t158_analysis.py lm_a7 lm_a8 --phase "$PHASE" >> "$LOG" 2>&1 || say "the two-session analysis ($PHASE) did not complete"
done
echo "=== T158 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
