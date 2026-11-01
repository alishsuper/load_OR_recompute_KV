#!/bin/bash
# T102 LAUNCHER -- apply the serving-path patch AT THE MARKER, prove it, commit it, gate, run (2026-09-19 night).
#
# WHY IT LOOKS LIKE THIS. T102 changes lmcache_hook/ (the gate), and T96 is running: check 9 compares serving-path files
# across a pair by the letter, and the commit guard refuses a serving-path commit while a session is live -- correctly.
# The usual answer is a side-branch COMMIT merged at the marker, but a branch commit is refused by the same guard and its
# override is the user's to give, not a script's at 02:00. So nothing is committed anywhere until T96's session is over:
# the change lives UNCOMMITTED in the worktree (/home/alisher/RL_KV_t102, where its tests already pass), and this
# launcher -- started from the worktree, so main stays clean -- waits for T96's terminal marker and a quiet box, turns
# the worktree's diff into a patch, applies it to main, runs the patch's own tests ON MAIN, commits (no session is live
# at that moment, so the guard passes on its own -- no override anywhere in this file), then hands the runner to the
# chain gate (full suite, tier room, drive gate, GPU gate) and starts it. Any failure before the commit REVERSES the
# patch, writes a terminal marker and an ARM_ALERT, and starts nothing.
#
# WHY NOT NAMED t102_launch.sh. tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm
# runner; a launcher with that shape would refuse its own commit at the one moment no runner is alive.
MAIN=$(cd "$(dirname "$0")/.." && pwd); WT=/home/alisher/RL_KV_t102
LOG=$MAIN/logs/t102_launch.log
PREV=$MAIN/logs/t96_qwen_pagecache_chain.log
PATCH=$WT/.t102.patch; MSG=$WT/.t102_commit_msg
say() { echo "$(date '+%m-%d %H:%M:%S') [t102] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T102 NOT RUN: $1 ===" >> "$LOG"; echo "T102_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed; waiting for T96's terminal marker in $PREV"
TRIES=0
until grep -qE "=== T96 (COMPLETE|FAILED|NOT RUN)" "$PREV" 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 600 ] && stop "ten hours and T96 never wrote a terminal marker"
done
say "T96 marker: $(grep -E '=== T96 (COMPLETE|FAILED|NOT RUN)' "$PREV" | tail -1 | cut -c1-120)"
Q=0; TRIES=0
while [ $Q -lt 12 ]; do     # two quiet minutes: no engine, no multi-arm runner
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  TRIES=$((TRIES+1)); [ "$TRIES" -gt 360 ] && stop "an hour past T96's marker and the box never went quiet"
  sleep 10
done
# 09-20 01:16: this read `git status --porcelain` bare, saw T96's own freshly banked (untracked) result files, and aborted the launch;
# the session was disconnected and the machine sat idle for eleven hours. Banked arms under results/ are not dirt -- tools/chain_gate.sh
# has excluded them since 09-09 for the same reason -- so they are excluded here, and tests/test_t102_runner.py pins it.
DIRT=$(git status --porcelain | grep -v '^?? results/' || true)
[ -z "$DIRT" ] || stop "main's tree is not clean at the marker: $(echo "$DIRT" | head -3 | tr '\n' ' ')"
[ "$(git rev-parse HEAD)" = "$(git -C "$WT" rev-parse HEAD)" ] || stop "main moved since the worktree was cut ($(git rev-parse --short HEAD) vs $(git -C "$WT" rev-parse --short HEAD)); the patch is against the wrong base"

# the worktree's change as ONE patch (staging in the worktree's index is not a commit, so no hook runs there)
rm -f "$PATCH"
git -C "$WT" add -A lmcache_hook tools tests scripts data/task_queue.json >> "$LOG" 2>&1 || stop "could not stage the worktree's change"
git -C "$WT" diff --cached --binary HEAD > "$PATCH" || stop "could not write the patch"
[ -s "$PATCH" ] || stop "the worktree carries no change"
say "patch: $(grep -c '^diff --git' "$PATCH") files ($(git -C "$WT" diff --cached --stat HEAD | tail -1))"
git apply --index "$PATCH" >> "$LOG" 2>&1 || stop "the patch does not apply to main"
revert() { git apply -R --index "$PATCH" >> "$LOG" 2>&1 && say "patch reversed; main is back at $(git rev-parse --short HEAD)" || say "WARNING: the reverse apply FAILED -- main's tree needs a human"; }

say "running the patch's own tests on main"
if ! .venv/bin/python -m unittest tests.test_t102_gated_admission tests.test_t102_runner tests.test_lmcache_gate tests.test_t54_lmcache_admission \
      tests.test_lmcache_hook_real tests.test_treatment_preflight_lmcache tests.test_effect_gate tests.test_t82_mtds_hook \
      tests.test_lmcache_runner_effect_gate tests.test_preflight_after_env tests.test_chain_log_paths >> "$LOG" 2>&1; then
  revert; stop "the patch's tests are RED on main"
fi
[ -s "$MSG" ] || { revert; stop "no commit message at $MSG"; }
if ! git commit -q -F "$MSG" >> "$LOG" 2>&1; then
  revert; stop "the commit was refused (see the hook's lines above)"
fi
say "committed: $(git log --oneline -1 | cut -c1-110)"

if ! tools/chain_gate.sh scripts/t102_gated_admission.sh >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: the patch is committed, the runner is NOT started"
  echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t102 gated admission" > logs/ARM_ALERT
  echo "=== T102 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; starting scripts/t102_gated_admission.sh (arms lm_g1l_cpuonly / lm_g1l_gated / lm_g1q_disk / lm_g1q_gated)"
bash scripts/t102_gated_admission.sh; RC=$?
say "runner exit $RC; the set's own verdict is in logs/t102_gated_admission_chain.log"
echo "=== T102 FINISHED: the runner ran; its verdict is in the runner's chain log ===" >> "$LOG"
exit $RC
