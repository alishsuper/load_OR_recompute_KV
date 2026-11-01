#!/bin/bash
# T72 LAUNCHER (2026-09-10): T56's backlog-coefficient sweep on QWEN, under T72's own registration.
#
# THE PREDICTION IS THE POINT. T56 asked "does one constant recover T37b's 2,548 ms?" on Llama-2 and got a
# registered NO -- alpha 0.5 lost by 262 +/- 56 ms, and alpha 0.0 collapsed to never-fetch (100% defers),
# firing T56's own watch. Stage 1 then measured WHY that might be Llama-specific: Llama's lane-4 headroom
# splits 6 buckets to 4 with the positive mass at 51%, which is context and needs a policy; QWEN's favours
# flipping in all TEN buckets at 100% positive mass, which is a CONSTANT and should therefore be reachable by
# exactly the sweep that failed on Llama.
#
# Registering that before running it is much stronger than either result alone. And the failure mode is
# symmetric: if no alpha beats the rule on Qwen either, the shape diagnostic is wrong or incomplete -- which
# would also undercut the reason T68 targets Llama. This is a check on our own instrument, not only on the rule.
#
# WHY A LAUNCHER. scripts/t56_backlog_alpha.sh carries a complete Qwen configuration and refuses non-llama at
# line 31, deliberately: T56's question was about a SATURATED tier. That guard stays. This script is the one
# place that says "this run is T72", exactly as scripts/t61_launch.sh does for T37b on Qwen.
#
# IT WRITES TO THE RUNNER'S CHAIN LOG rather than keeping its own. On 09-10 at 02:59 a chained runner refused
# into a stderr pointed at /dev/null and left a zero-byte log: no arm, no alert, and nothing for a waiter to
# see. A launcher that can refuse must refuse where something is looking.
cd "$(dirname "$0")/.." || exit 1
# THE SUFFIX IS A LITERAL, on both this line and the exec below, and that is deliberate. t56 names its log
# by SUFFIX rather than by MODEL, and tests/test_chain_log_paths.py resolves the runner's log from the
# LITERAL argv on the exec line -- so a "$SUFFIX" or a "${1:-q1}" there does not expand, and the launcher
# and its runner end up naming different files. They must name the same one, or a waiter watches a log
# nobody writes: that cost an hour on 09-07 and produced an empty log on 09-10. A fixed q1 also cannot
# collide with T56's own llama runs (b1), which matters because the model is NOT in the name.
# A retry uses t56 directly with RLKV_T72=1 and a different suffix.
SUFFIX=q1
LOG=logs/t56_backlog_alpha_${SUFFIX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }

if [ ! -f scripts/t56_backlog_alpha.sh ]; then
  say "ABORT: scripts/t56_backlog_alpha.sh is missing"
  echo "=== T72 NOT RUN: the runner is missing ===" >> "$LOG"; exit 1
fi
if pgrep -f 'vll[m] serv[e]' >/dev/null 2>&1; then
  say "ABORT: an engine is running; refusing to start T72 beside it"
  echo "=== T72 NOT RUN: an engine was already running ===" >> "$LOG"; exit 1
fi
say "T72 = T56's alpha sweep on Qwen, under T72's own registration (RLKV_T72=1). Stage 1 predicts a constant"
say "     RECOVERS the headroom here (10 of 10 buckets uniformly signed) where it failed on Llama (6 of 10)."
echo "=== T72 FINISHED handing over to scripts/t56_backlog_alpha.sh qwen ${SUFFIX} ===" >> "$LOG"
export RLKV_T72=1
exec bash scripts/t56_backlog_alpha.sh qwen q1
