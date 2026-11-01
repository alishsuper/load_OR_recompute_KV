#!/bin/bash
# T109 LAUNCHER -- at T108's terminal marker: bank T108's loose arm file, apply the T109 patch (the bounded probe and the
# skip-existing put in lmcache_hook/, their counters in the effect gate, the preflight step, runner, analysis, tests), prove it,
# commit it, gate, run the third gated Llama session (2026-09-20, user: "go, build the probe and queue the third run").
#
# Same shape as scripts/gated_t107_launch.sh and scripts/gated_t108_launch.sh, for the same reason: this patch changes the SERVING
# PATH (lmcache_hook/), T108's session is live, and the commit guard refuses a serving-path commit while an engine runs. So the change
# lives UNCOMMITTED in its worktree (/home/alisher/RL_KV_t109, where its tests pass) until T108 is over. It runs WHATEVER T108
# concluded, but not past an ARM_ALERT or a DRIVE_HOLD: those are read by a human first. The 16:18 lesson is in the test list: the
# fast invariant that every tier variable is stamped runs HERE, before the commit, not only inside the hook.
#
# NOT NAMED t109_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd); WT=/home/alisher/RL_KV_t109
LOG=$MAIN/logs/t109_launch.log
PREV=$MAIN/logs/t108_length_threshold_chain.log
PATCH=$WT/.t109.patch; MSG=$WT/.t109_commit_msg
say() { echo "$(date '+%m-%d %H:%M:%S') [t109] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T109 NOT RUN: $1 ===" >> "$LOG"; echo "T109_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
say "armed; waiting for T108's terminal marker in $PREV"
TRIES=0
until grep -qE "=== T108 (COMPLETE|FAILED|NOT RUN)" "$PREV" 2>/dev/null; do
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 600 ] && stop "ten hours and T108 never wrote a terminal marker"
done
say "T108 marker: $(grep -E '=== T108 (COMPLETE|FAILED|NOT RUN)' "$PREV" | tail -1 | cut -c1-120)"
Q=0; TRIES=0
while [ $Q -lt 12 ]; do     # two quiet minutes: no engine, no multi-arm runner
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  TRIES=$((TRIES+1)); [ "$TRIES" -gt 360 ] && stop "an hour past T108's marker and the box never went quiet"
  sleep 10
done
[ -e logs/ARM_ALERT ] && stop "logs/ARM_ALERT exists ($(head -c 120 logs/ARM_ALERT)): a human reads it before another engine starts"
[ -e logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD exists: the drive guard has said stop"

# 1. bank the finished session's loose arm files (results only, by name; nothing else is staged by this step)
LOOSE=$(git status --porcelain | sed -n 's/^?? \(results\/prefetch_ceiling\/lm_k1[a-z_]*\.json\)$/\1/p')
if [ -n "$LOOSE" ]; then
  # shellcheck disable=SC2086
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "T108: the session's remaining arm file(s) banked at its marker, so T109's arms stamp a clean tree

$(echo "$LOOSE" | tr '\n' ' ')

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01WZ5rcp12nxdgTXaPRH5tjo" >> "$LOG" 2>&1 || stop "could not commit T108's loose arm files"
  say "banked loose arm files: $(echo "$LOOSE" | tr '\n' ' ')"
fi
DIRT=$(git status --porcelain | grep -v '^?? results/' || true)
[ -z "$DIRT" ] || stop "main's tree is not clean at the marker: $(echo "$DIRT" | head -3 | tr '\n' ' ')"

# 2. the worktree's change as ONE patch (staging in the worktree's index is not a commit, so no hook runs there)
rm -f "$PATCH"
git -C "$WT" add -A lmcache_hook tools tests scripts >> "$LOG" 2>&1 || stop "could not stage the worktree's change"
git -C "$WT" diff --cached --binary HEAD > "$PATCH" || stop "could not write the patch"
[ -s "$PATCH" ] || stop "the worktree carries no change"
say "patch: $(grep -c '^diff --git' "$PATCH") files ($(git -C "$WT" diff --cached --stat HEAD | tail -1)); main is at $(git rev-parse --short HEAD), the worktree was cut at $(git -C "$WT" rev-parse --short HEAD)"
git apply --index --check "$PATCH" >> "$LOG" 2>&1 || stop "the patch does not apply to main (a file it touches changed on main since the worktree was cut)"
git apply --index "$PATCH" >> "$LOG" 2>&1 || stop "the patch passed --check and then did not apply"
revert() { git apply -R --index "$PATCH" >> "$LOG" 2>&1 && say "patch reversed; main is back at $(git rev-parse --short HEAD)" || say "WARNING: the reverse apply FAILED -- main's tree needs a human"; }

say "running the patch's own tests on main"
if ! .venv/bin/python -m unittest tests.test_t109_probe tests.test_provenance_covers_tier tests.test_t102_gated_admission tests.test_t102b_shared_latch \
      tests.test_t107_runner tests.test_t108_runner tests.test_t102_runner tests.test_lmcache_gate tests.test_t54_lmcache_admission tests.test_lmcache_hook_real \
      tests.test_treatment_preflight_lmcache tests.test_effect_gate tests.test_t82_mtds_hook tests.test_lmcache_runner_effect_gate tests.test_preflight_after_env \
      tests.test_chain_log_paths tests.test_task_queue_rules tests.test_no_self_matching_detectors >> "$LOG" 2>&1; then
  revert; stop "the patch's tests are RED on main"
fi
[ -s "$MSG" ] || { revert; stop "no commit message at $MSG"; }
if ! git commit -q -F "$MSG" >> "$LOG" 2>&1; then
  revert; stop "the commit was refused (see the hook's lines above)"
fi
say "committed: $(git log --oneline -1 | cut -c1-110)"

if ! tools/chain_gate.sh scripts/t109_gated_probe_llama.sh >> "$LOG" 2>&1; then
  say "REFUSED by chain_gate: the patch is committed, the runner is NOT started"
  echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t109 gated probe llama" > logs/ARM_ALERT
  echo "=== T109 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
fi
say "gate passed; starting scripts/t109_gated_probe_llama.sh (arms lm_g3l_cpuonly / l_probe / l_probe_skip)"
bash scripts/t109_gated_probe_llama.sh; RC=$?
say "runner exit $RC; the set's own verdict is in logs/t109_gated_probe_llama_chain.log"
echo "=== T109 FINISHED: the runner ran; its verdict is in the runner's chain log ===" >> "$LOG"
exit $RC
