#!/bin/bash
# T56 launcher (09-07 22:20): merge the t56 side branch into main AT THE CHAIN'S END, then run the sweep. The backlog
# coefficient lives in bounded_fs_tier.py (serving path): merging it mid-chain would change the rule between two arms of
# a running pair and fail check 9, so the branch waits for T54's marker -- the last link of tonight's chain. If the merge
# cannot complete cleanly, or the merged tree's tests are red, this writes the FAILED marker and the alert and does NOT
# start an engine.
#
# The merge also brings T54's branch content if it landed first; both branches touch different files (lmcache_hook vs
# bounded_fs_tier), so they compose. A conflict is reported, never resolved blind.
SUFFIX=${1:-b1}
cd "$(dirname "$0")/.." || exit 1
LOG=logs/t56_backlog_alpha_${SUFFIX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
V='vllm '
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is running; refusing to merge or launch"; exit 1; fi
[ -z "$(git status --porcelain -- bounded_fs_tier.py rlkv_engine_ext.py lmcache_hook/ tools/effect_gate.py)" ] || { say "ABORT: serving-path files are dirty on main; merge by hand"; echo "ARM_FAILED t56_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
if git merge-base --is-ancestor t56 HEAD 2>/dev/null; then
  say "t56 already merged into $(git rev-parse --short HEAD)"
elif git merge --no-edit --no-verify t56 >> $LOG 2>&1; then
  say "t56 merged: HEAD now $(git rev-parse --short HEAD)"
else
  git merge --abort 2>/dev/null; say "ABORT: merging t56 failed (see above); no engine started"
  echo "=== T56 FAILED: the side branch did not merge ===" >> $LOG; echo "ARM_FAILED t56_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1
fi
.venv/bin/python3 -m unittest tests.test_t56_backlog_alpha tests.test_interim_verdict tests.test_wait_gate tests.test_bounded_fs_tier tests.test_effect_gate >> $LOG 2>&1 || { say "ABORT: the merged tree's T56 tests are red; no engine started"; echo "ARM_FAILED t56_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
say "merged tree green; launching scripts/t56_backlog_alpha.sh llama $SUFFIX"
exec bash scripts/t56_backlog_alpha.sh llama "$SUFFIX"
