#!/bin/bash
# T61 LAUNCHER (2026-09-10): the randomised counterfactual on QWEN, where the tier does not saturate.
#
# WHY A LAUNCHER. T61's experiment is T37b's instrument pointed at the other model -- one runner, two
# calibrations, so the two bounds are comparable by construction rather than by argument. But
# scripts/t37b_counterfactual.sh refuses a non-llama model, deliberately: a Qwen arm banked under T37b's
# name would sit outside T37b's registered question. T61 is registered separately (bound VALID with >= 200
# flips and every bucket populated; off-policy classes non-degenerate at 5-95% defer share), so this script
# is the place that says "this run is T61" and nothing else does.
#
# WHY IT WRITES TO THE RUNNER'S CHAIN LOG. At 02:59:48 tonight the chain launched the runner with 'qwen'
# directly. It exited 2 at its model guard, into a stderr the launcher had pointed at /dev/null, and left a
# zero-byte log: no arm, no alert, and nothing for a waiter to see. A launcher that can refuse must refuse
# somewhere a watcher is looking, so this shares the runner's own chain log and marks every path through it.
cd "$(dirname "$0")/.." || exit 1
LOG=logs/t37b_counterfactual_qwen_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }

if [ ! -f scripts/t37b_counterfactual.sh ]; then
  say "ABORT: scripts/t37b_counterfactual.sh is missing"
  echo "=== T61 NOT RUN: the runner is missing ===" >> "$LOG"; exit 1
fi
if pgrep -f 'vll[m] serv[e]' >/dev/null 2>&1; then
  say "ABORT: an engine is running; refusing to start T61 beside it"
  echo "=== T61 NOT RUN: an engine was already running ===" >> "$LOG"; exit 1
fi
say "T61 = T37b's instrument on Qwen, under T61's own registration (RLKV_T61=1); handing over to the runner"
echo "=== T61 FINISHED handing over to scripts/t37b_counterfactual.sh qwen ${1:-w7} ===" >> "$LOG"
export RLKV_T61=1
exec bash scripts/t37b_counterfactual.sh qwen "${1:-w7}"
