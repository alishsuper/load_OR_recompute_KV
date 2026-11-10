#!/bin/bash
# T136 LAUNCHER (2026-09-30, the user's go at 22:00) -- MERGE the coin mode at T133's marker, then run the coin sweep TWICE.
#
# WHY ONE LAUNCHER DOES BOTH. Coin mode is serving-path code (lmcache_hook/), built on the t136 worktree branch (/tmp/rlkv_t136)
# while T95 and T133 ran; main's tree never changed under a live pair. Its branch commit is deferred to here for T132's reason: a
# serving-path commit runs the FULL suite as its own gate, and that suite must not share the host with a measurement arm. So this
# (1) waits for T133's FINISHED marker, (2) waits for a quiet box, (3) commits the staged work on the branch (the full suite runs
# as the commit's gate), (4) merges it T132's way -- clean merge or nothing, the tests on the merged tree, roll back on failure --
# and only then (5) runs the chain gate and the two sessions:
#     session 1: suffix c1, coin seed 136, cells forward;  session 2: suffix c2, coin seed 137, cells reversed
# each llama (16 cells) then qwen (the control cell).
#
# NOT NAMED t136_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t136_launch.log
BRANCH=t136
WT=/tmp/rlkv_t136
MSG=$MAIN/logs/t136_commit_message.txt
RUNNER=scripts/t136_coin_sweep.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t136] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T136 NOT RUN: $1 ===" >> "$LOG"; echo "T136_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T133's FINISHED marker in logs/t133_launch.log"
TRIES=0
until grep -q "=== T133 FINISHED" logs/t133_launch.log 2>/dev/null; do
  if grep -qE "=== T133 NOT RUN" logs/t133_launch.log 2>/dev/null; then
    say "T133 did not run -- T136 is NOT started (merge and launch by hand)"; echo "=== T136 NOT RUN: T133 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T133 never finished"
done
say "T133 finished: $(grep '=== T133 FINISHED' logs/t133_launch.log | tail -1)"
HELD=0
while [ -f logs/T136_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T136_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"

# the dangerous window is a live SESSION, engine or no engine (the 09-09 lesson: a serving-path commit in a cool-down splits a pair)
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T136 merges

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

# (3) the branch commit, with the full suite as its gate -- now, on a quiet box
[ -d "$WT" ] || stop "the t136 worktree $WT is gone"
[ "$(git -C "$WT" rev-parse --abbrev-ref HEAD)" = "$BRANCH" ] || stop "the worktree is not on $BRANCH"
if [ -n "$(git -C "$WT" diff --cached --name-only)" ]; then
  say "committing the staged T136 work on $BRANCH (the full suite runs as the commit's gate)"
  if ! (cd "$WT" && git commit -q -F "$MSG") >> "$LOG" 2>&1; then
    stop "the branch commit was refused (its full-suite gate failed); nothing merged, main untouched -- see $LOG"
  fi
  say "branch commit: $(git -C "$WT" log --oneline -1)"
else
  say "nothing staged on $BRANCH; merging what is committed there"
fi

BEFORE=$(git rev-parse HEAD)
say "merging $BRANCH into main at $BEFORE"
if ! git merge --no-ff --no-edit "$BRANCH" >> "$LOG" 2>&1; then
  git merge --abort >> "$LOG" 2>&1
  stop "the merge was not clean; main is untouched"
fi
say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"

# A merge clean by git can still be wrong by effect: the task's own tests, plus the guards that read the hook, ON THE MERGED TREE.
if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest \
        tests.test_sched_rule tests.test_term_timers tests.test_lmcache_crash_guard tests.test_provenance_covers_tier \
        tests.test_effect_gate tests.test_t118_sched_rule tests.test_t136_coin_sweep tests.test_t136_analysis >> "$LOG" 2>&1; then
  say "the merged tree FAILS T136's tests -- rolling main back to $BEFORE"
  git reset --hard "$BEFORE" >> "$LOG" 2>&1
  stop "merged tree failed T136's tests (main rolled back)"
fi
grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py || stop "the merged hook carries no coin mode -- the merge did not land what it should"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree -- the merge did not carry it"
say "T136 MERGED and verified on the merged tree"
echo "=== T136 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"

refused() {
  say "REFUSED by chain_gate: T136 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t136 coin sweep (c1 seed 136, c2 seed 137)" > logs/ARM_ALERT
  echo "=== T136 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t136_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the coin sweep: c1 (seed 136, forward) then c2 (seed 137, reversed), llama then qwen in each"

RC_ALL=0
for SESSION in "llama c1 136 forward" "qwen c1 136 forward" "llama c2 137 reverse" "qwen c2 137 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; SEED=$3; ORDER=$4
  [ -f logs/T136_HOLD ] && { say "logs/T136_HOLD appeared before $SFX $PHASE -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX $PHASE -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX $PHASE: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $SFX $PHASE: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t136_analysis.py lm_c1 lm_c2 --phase llama"
.venv/bin/python3 tools/t136_analysis.py lm_c1 lm_c2 --phase llama >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T136 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
