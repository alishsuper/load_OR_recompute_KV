#!/bin/bash
# T192 LAUNCHER (2026-10-24; the user: "i think we still can do something about slide 14" -> "Price from the last probe" -> "yeah
# register it please") -- the probe priced from the LAST disk read, on Llama-2 with another job writing to the same SSD.
# Predecessor: T190 (waits for its FINISHED marker; never two chain gates at once). Then the quiet point, merges branch
# t192-probe-last (the knob in lmcache_hook/rlkv_sched_rule.py, its effect-gate check, the runner, the reader, the tests) in that gap
# -- no running pair straddles it -- with T192's tests on the merged tree (main rolled back on red), the gate with its responder,
# and two sessions: llama a2 (forward), b2 (reverse); two arms each (never-load, the rule + the probe priced from the last read).
# T188's launcher waits for this one's marker. Registered in docs/notes/t192_probe_last_2026-10-24.md.
#
# NOT NAMED t192_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t192_launch.log
RUNNER=scripts/t192_probe_last.sh
BRANCH=t192-probe-last
say() { echo "$(date '+%m-%d %H:%M:%S') [t192] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T192 NOT RUN: $1 ===" >> "$LOG"; echo "T192_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T190's FINISHED marker (the user, 10-24: T192 after T190, the searching time last)"
until grep -qE "=== T190 (FINISHED|NOT RUN)" logs/t190_launch.log 2>/dev/null; do sleep 60; done
say "T190 ended: $(grep -E '=== T190 (FINISHED|NOT RUN)' logs/t190_launch.log | tail -1)"
HELD=0
while [ -f logs/T192_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T192_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T192 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "Merge $BRANCH: the probe priced from the last disk read (RLKV_SCHED_PROBE_LAST, off by default), T192's runner, reader and tests -- merged by its launcher after T190" -m "$TRAILER" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t192_probe_last tests.test_sched_rule_probe_last tests.test_sched_rule_probe_priced \
          tests.test_sched_rule tests.test_effect_gate tests.test_t188_lookup_alone tests.test_t189_overloaded_tie >> "$LOG" 2>&1; then
    say "the merged tree FAILS T192's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T192's tests (main rolled back)"
  fi
  say "T192 MERGED and verified on the merged tree"
  echo "=== T192 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
for W in hiloc4800L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f tools/t192_analysis.py ] || stop "tools/t192_analysis.py is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
grep -q "RLKV_SCHED_PROBE_DUTY" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the priced probe (T191) is not on the tree"
grep -q "RLKV_SCHED_PROBE_LAST" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the last-read pricing (T192) is not on the tree -- the merge of $BRANCH did not land"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_a2ln_s8b4 lm_a2lz_s8b4 lm_b2ln_s8b4 lm_b2lz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T192_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T192_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T192 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t192 the probe priced from the last read on Llama-2 (a2, b2)" > logs/ARM_ALERT
  echo "=== T192 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t192_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the probe priced from the last read on Llama-2: a2 (forward), b2 (reverse); two arms each"
RC_ALL=0
for SESSION in "llama a2 forward" "llama b2 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3
  [ -f logs/T192_HOLD ] && { say "logs/T192_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t192_analysis.py lm_a2 lm_b2"
.venv/bin/python3 tools/t192_analysis.py lm_a2 lm_b2 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T192 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
