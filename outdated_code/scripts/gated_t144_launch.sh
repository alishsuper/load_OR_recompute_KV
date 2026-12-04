#!/bin/bash
# T144 LAUNCHER (2026-10-06, the user's "ok") -- the coin on Llama-2 at a light load, two sessions (m1 seed 151 forward, m2 seed
# 152 reversed), chained behind T142's owed session: waits on "=== T142B FINISHED" (scripts/gated_t142b_launch.sh). No
# engine code changes, but T144's schedule files are serving-path INPUTS, so the task is built on the t144 branch and merged
# here at the marker (the merge block; T136's precedent). Apart from that block it is T143's launcher from the hold on (the
# test diffs it). A hold file logs/T144_HOLD keeps it waiting after the marker -- used on 10-06 for the pause in which every
# runner's clean-up line is replaced.
#
# NOT NAMED t144_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t144_launch.log
RUNNER=scripts/t144_llama2_light_coin.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t144] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T144 NOT RUN: $1 ===" >> "$LOG"; echo "T144_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T142B's marker in logs/t142b_launch.log"
TRIES=0
until grep -q "=== T142B FINISHED" logs/t142b_launch.log 2>/dev/null; do
  if grep -qE "=== T142B NOT RUN" logs/t142b_launch.log 2>/dev/null; then
    say "T142B did not run -- T144 is NOT started (launch by hand)"; echo "=== T144 NOT RUN: T142B did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T142B never finished"
done
say "T142B finished: $(grep '=== T142B FINISHED' logs/t142b_launch.log | tail -1)"
HELD=0
while [ -f logs/T144_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T144_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T144 starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

# THE MERGE (T136's way: a clean merge or nothing, the task's tests on the merged tree, roll back on failure). T144's schedule
# files are serving-path inputs (data/sched/): the commit hook refuses them on main while a session is between arms, because
# check_pairing compares a session's arms across serving-path shas. So T144 lives on the t144 branch until T142's owed session
# has written its marker, and is merged HERE, at the quiet point, before the gate.
BRANCH=t144
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "merge $BRANCH: the coin on Llama-2 at a light load (T144), merged by its launcher at T142's completion marker" \
       -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  # a merge clean by git can still be wrong by effect: the task's own tests ON THE MERGED TREE
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t144_llama2_light_coin tests.test_t143_qwen_evicted_coin \
          tests.test_effect_gate tests.test_mk_stoch_sched >> "$LOG" 2>&1; then
    say "the merged tree FAILS T144's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T144's tests (main rolled back)"
  fi
  [ -s data/sched/light_p8.json ] || stop "data/sched/light_p8.json is not on the tree -- the merge did not carry it"
  say "T144 MERGED and verified on the merged tree"
  echo "=== T144 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T144 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t144 llama-2 light-load coin (m1 seed 151, m2 seed 152)" > logs/ARM_ALERT
  echo "=== T144 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson: one flaky subprocess test refused T127's gate and the GPUs idled 32 h). A RED suite is answered
# here, once: each red module is re-run ALONE; if every one passes alone, the alert is set aside and the gate runs once more.
# Any other refusal (host, tier, drive, GPU), a module red alone, or a second refusal stops the chain as before.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t144_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the Llama-2 coin at a light load: m1 (seed 151, forward) then m2 (seed 152, reversed)"

RC_ALL=0
for SESSION in "m1 151 forward" "m2 152 reverse"; do
  set -- $SESSION; SFX=$1; SEED=$2; ORDER=$3
  [ -f logs/T144_HOLD ] && { say "logs/T144_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t144_analysis.py lm_m1 lm_m2"
.venv/bin/python3 tools/t144_analysis.py lm_m1 lm_m2 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T144 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
