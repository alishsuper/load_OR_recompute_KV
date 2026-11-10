#!/bin/bash
# T108 LAUNCHER -- at T107's terminal marker: bank T107's loose arm file, apply the T108 patch (runner, analysis, effect-gate
# branch, tests), prove it, commit it, gate, run the token-size ladder (2026-09-20, user: "build piece A and run it tonight
# after T107").
#
# Same shape as scripts/gated_t107_launch.sh. T108 changes no serving-path file -- the K arms use LMCache's own setting -- but
# it does change tools/effect_gate.py, which T107's live runner calls at every 300 requests; a slip there would end T107's arm.
# So the change lives UNCOMMITTED in its worktree (/home/alisher/RL_KV_t108, where its tests pass) until T107 is over, exactly
# like a serving-path change. It runs WHATEVER T107 concluded (T108 does not depend on T107's verdict), but not past an
# ARM_ALERT or a DRIVE_HOLD: those are read by a human first.
#
# NOT NAMED t108_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd); WT=/home/alisher/RL_KV_t108
LOG=$MAIN/logs/t108_launch.log
PREV=$MAIN/logs/t107_gated_llama_pair_chain.log
PATCH=$WT/.t108.patch; MSG=$WT/.t108_commit_msg
say() { echo "$(date '+%m-%d %H:%M:%S') [t108] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T108 NOT RUN: $1 ===" >> "$LOG"; echo "T108_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed; waiting for T107's terminal marker in $PREV"
TRIES=0
until grep -qE "=== T107 (COMPLETE|FAILED|NOT RUN)" "$PREV" 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 600 ] && stop "ten hours and T107 never wrote a terminal marker"
done
say "T107 marker: $(grep -E '=== T107 (COMPLETE|FAILED|NOT RUN)' "$PREV" | tail -1 | cut -c1-120)"
Q=0; TRIES=0
while [ $Q -lt 12 ]; do     # two quiet minutes: no engine, no multi-arm runner
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  TRIES=$((TRIES+1)); [ "$TRIES" -gt 360 ] && stop "an hour past T107's marker and the box never went quiet"
  sleep 10
done
[ -e logs/ARM_ALERT ] && stop "logs/ARM_ALERT exists ($(head -c 120 logs/ARM_ALERT)): a human reads it before another engine starts"
[ -e logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD exists: the drive guard has said stop"

# 1. bank the finished session's loose arm files (results only, by name; nothing else is staged by this step)
LOOSE=$(git status --porcelain | sed -n 's/^?? \(results\/prefetch_ceiling\/lm_g2[a-z_]*\.json\)$/\1/p')
if [ -n "$LOOSE" ]; then
  # shellcheck disable=SC2086
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "T107: the session's remaining arm file(s) banked at its marker, so T108's arms stamp a clean tree

$(echo "$LOOSE" | tr '\n' ' ')

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01WZ5rcp12nxdgTXaPRH5tjo" >> "$LOG" 2>&1 || stop "could not commit T107's loose arm files"
  say "banked loose arm files: $(echo "$LOOSE" | tr '\n' ' ')"
fi
DIRT=$(git status --porcelain | grep -v '^?? results/' || true)
[ -z "$DIRT" ] || stop "main's tree is not clean at the marker: $(echo "$DIRT" | head -3 | tr '\n' ' ')"

# 2. the worktree's change as ONE patch (staging in the worktree's index is not a commit, so no hook runs there)
rm -f "$PATCH"
git -C "$WT" add -A tools tests scripts >> "$LOG" 2>&1 || stop "could not stage the worktree's change"
git -C "$WT" diff --cached --binary HEAD > "$PATCH" || stop "could not write the patch"
[ -s "$PATCH" ] || stop "the worktree carries no change"
say "patch: $(grep -c '^diff --git' "$PATCH") files ($(git -C "$WT" diff --cached --stat HEAD | tail -1)); main is at $(git rev-parse --short HEAD), the worktree was cut at $(git -C "$WT" rev-parse --short HEAD)"
git apply --index --check "$PATCH" >> "$LOG" 2>&1 || stop "the patch does not apply to main (a file it touches changed on main since the worktree was cut)"
git apply --index "$PATCH" >> "$LOG" 2>&1 || stop "the patch passed --check and then did not apply"
revert() { git apply -R --index "$PATCH" >> "$LOG" 2>&1 && say "patch reversed; main is back at $(git rev-parse --short HEAD)" || say "WARNING: the reverse apply FAILED -- main's tree needs a human"; }

say "running the patch's own tests on main"
if ! .venv/bin/python -m unittest tests.test_t108_runner tests.test_effect_gate tests.test_lmcache_runner_effect_gate tests.test_t102_gated_admission \
      tests.test_t102b_shared_latch tests.test_t107_runner tests.test_t102_runner tests.test_treatment_preflight_lmcache tests.test_preflight_after_env \
      tests.test_chain_log_paths tests.test_task_queue_rules tests.test_provenance_covers_tier >> "$LOG" 2>&1; then
  revert; stop "the patch's tests are RED on main"
fi
[ -s "$MSG" ] || { revert; stop "no commit message at $MSG"; }
if ! git commit -q -F "$MSG" >> "$LOG" 2>&1; then
  revert; stop "the commit was refused (see the hook's lines above)"
fi
say "committed: $(git log --oneline -1 | cut -c1-110)"

if ! tools/chain_gate.sh scripts/t108_length_threshold.sh >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: the patch is committed, the runner is NOT started"
  echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t108 length threshold" > logs/ARM_ALERT
  echo "=== T108 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; starting scripts/t108_length_threshold.sh (arms lm_k1l_cpuonly / l_disk / l_minret / l_wait / q_disk / q_minret)"
bash scripts/t108_length_threshold.sh; RC=$?
say "runner exit $RC; the set's own verdict is in logs/t108_length_threshold_chain.log"
echo "=== T108 FINISHED: the runner ran; its verdict is in the runner's chain log ===" >> "$LOG"
exit $RC
