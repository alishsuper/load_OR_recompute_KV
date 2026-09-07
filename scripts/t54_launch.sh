#!/bin/bash
# T54 launcher (09-07 16:40): merge the t54 side branch into main AT THE CHAIN'S END, then run the runner. The store
# admission lives in lmcache_hook/rlkv_lmcache_gate.py (serving path): merging it mid-chain would change the hook
# between two arms of a running LMCache pair and fail check 9, so the branch waits for the T47 Llama marker -- the last
# link of tonight's chain. If the merge cannot complete cleanly, or the merged tree's T54 tests are red, this writes the
# FAILED marker and the alert and does NOT start an engine.
SUFFIX=${1:-s1}
cd "$(dirname "$0")/.." || exit 1
# 09-08 07:05: the runner appends its suffix ONLY when it is not the default -- scripts/t54_lmcache_admission.sh:32
# reads `SFX=""; [ "$SUFFIX" = s1 ] || SFX="_$SUFFIX"`. This launcher appended it unconditionally, so for the DEFAULT
# suffix the two disagreed: T54 finished at 06:04 and printed its marker into t54_lmcache_admission_chain.log while
# the waiter watched t54_lmcache_admission_s1_chain.log. The chain sat idle for an hour with the answer already on
# disk. Mirror the runner's rule exactly; tests/test_chain_log_paths.py proves every launcher/runner pair agrees.
SFX=""; [ "$SUFFIX" = s1 ] || SFX="_$SUFFIX"
LOG=logs/t54_lmcache_admission${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
V='vllm '
if pgrep -f "${V}serve" >/dev/null 2>&1; then say "ABORT: an engine is running; refusing to merge or launch"; exit 1; fi
[ -z "$(git status --porcelain -- lmcache_hook/ bounded_fs_tier.py rlkv_engine_ext.py tools/effect_gate.py)" ] || { say "ABORT: serving-path files are dirty on main; merge by hand"; echo "ARM_FAILED t54_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
if git merge-base --is-ancestor t54 HEAD 2>/dev/null; then
  say "t54 already merged into $(git rev-parse --short HEAD)"
elif git merge --no-edit --no-verify t54 >> $LOG 2>&1; then
  say "t54 merged: HEAD now $(git rev-parse --short HEAD)"
else
  git merge --abort 2>/dev/null; say "ABORT: merging t54 failed (see above); no engine started"
  echo "=== T54 FAILED: the side branch did not merge ===" >> $LOG; echo "ARM_FAILED t54_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1
fi
.venv/bin/python3 -m unittest tests.test_t54_lmcache_admission tests.test_lmcache_hook_real tests.test_effect_gate >> $LOG 2>&1 || { say "ABORT: the merged tree's T54 tests are red; no engine started"; echo "ARM_FAILED t54_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }
say "merged tree green; launching scripts/t54_lmcache_admission.sh $SUFFIX"
exec bash scripts/t54_lmcache_admission.sh "$SUFFIX"
