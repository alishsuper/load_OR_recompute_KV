#!/bin/bash
# T58 launcher (09-07 22:20): merge the t58 side branch into main AT THE CHAIN'S END, then run the sweep. The backlog
# coefficient lives in bounded_fs_tier.py (serving path): merging it mid-chain would change the rule between two arms of
# a running pair and fail check 9, so the branch waits for T54's marker -- the last link of tonight's chain. If the merge
# cannot complete cleanly, or the merged tree's tests are red, this writes the FAILED marker and the alert and does NOT
# start an engine.
#
# The merge also brings T54's branch content if it landed first; both branches touch different files (lmcache_hook vs
# bounded_fs_tier), so they compose. A conflict is reported, never resolved blind.
SUFFIX=${1:-x1}
cd "$(dirname "$0")/.." || exit 1
LOG=logs/t58_mtds_measured_${SUFFIX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
V='vllm '
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is running; refusing to merge or launch"; exit 1; fi
[ -z "$(git status --porcelain -- bounded_fs_tier.py rlkv_engine_ext.py lmcache_hook/ tools/effect_gate.py)" ] || { say "ABORT: serving-path files are dirty on main; merge by hand"; echo "ARM_FAILED t58_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
if git merge-base --is-ancestor t58 HEAD 2>/dev/null; then
  say "t58 already merged into $(git rev-parse --short HEAD)"
elif git merge --no-edit --no-verify t58 >> $LOG 2>&1; then
  say "t58 merged: HEAD now $(git rev-parse --short HEAD)"
else
  git merge --abort 2>/dev/null; say "ABORT: merging t58 failed (see above); no engine started"
  echo "=== T58 FAILED: the side branch did not merge ===" >> $LOG; echo "ARM_FAILED t58_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1
fi
.venv/bin/python3 -m unittest tests.test_t58_mtds_measured tests.test_t58_runner tests.test_mtds_gate tests.test_t41_mtds_rule tests.test_wait_gate tests.test_bounded_fs_tier >> $LOG 2>&1 || { say "ABORT: the merged tree's T58 tests are red; no engine started"; echo "ARM_FAILED t58_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
say "merged tree green; launching scripts/t58_mtds_measured.sh llama "$SUFFIX""
exec bash scripts/t58_mtds_measured.sh "$SUFFIX"
