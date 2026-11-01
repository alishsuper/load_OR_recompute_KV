#!/bin/bash
# T37b launcher (09-06 19:50): merge the t37b side branch into main AT THE CHAIN'S END, then run the runner. The switch lives in
# bounded_fs_tier.py (serving path): merging it mid-chain would change the code between two arms of a running pair and fail
# check 9, so the branch waits for the T47 Qwen marker (tools/chain_next.sh ... scripts/t37b_launch.sh w7). If the merge cannot
# fast-forward cleanly the launcher writes the FAILED marker and the alert and does NOT start an engine.
SUFFIX=${1:-w7}
cd "$(dirname "$0")/.." || exit 1
LOG=logs/t37b_counterfactual_llama_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
V='vllm '
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is running; refusing to merge or launch"; exit 1; fi
[ -z "$(git status --porcelain -- bounded_fs_tier.py rlkv_engine_ext.py tools/effect_gate.py)" ] || { say "ABORT: serving-path files are dirty on main; merge by hand"; echo "ARM_FAILED t37b_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
if git merge-base --is-ancestor t37b HEAD 2>/dev/null; then
  say "t37b already merged into $(git rev-parse --short HEAD)"
elif git merge --no-edit --no-verify t37b >> $LOG 2>&1; then
  say "t37b merged: HEAD now $(git rev-parse --short HEAD)"
else
  git merge --abort 2>/dev/null; say "ABORT: merging t37b failed (see above); no engine started"
  echo "=== T37b FAILED (llama): the side branch did not merge ===" >> $LOG; echo "ARM_FAILED t37b_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1
fi
.venv/bin/python3 -m unittest tests.test_wait_gate tests.test_lane4_counterfactual tests.test_t37b_counterfactual >> $LOG 2>&1 || { say "ABORT: the merged tree's T37b tests are red; no engine started"; echo "ARM_FAILED t37b_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
say "merged tree green; launching scripts/t37b_counterfactual.sh llama $SUFFIX"
exec bash scripts/t37b_counterfactual.sh llama "$SUFFIX"
