#!/bin/bash
# T66 STAGE B LAUNCHER (2026-09-09): merge branch t66, prove the tree is green, then run the arm.
#
# WHY A LAUNCHER AT ALL. The arm's treatment lives on branch t66 -- RLKV_STORE_ADMIT_FLIP_FRAC and
# RLKV_STORE_ADMIT_LOG are read by bounded_fs_tier.py only there. Run against main, the runner would set both
# variables, the engine would ignore them, admission would run deterministically, and the log would be a rule
# replayed against itself. Every counter the runner checks would still look healthy. That is exactly how T58's
# measured arm passed its own eye twice over two nights while never executing its decision rule.
#
# The merge is held until here rather than done earlier because bounded_fs_tier.py is a serving path: merging it
# between two arms of a running session gives them different shas and voids the pair (3faf4bd did that to T56).
SUFFIX=${1:-w7}
cd "$(dirname "$0")/.." || exit 1
# The runner's own naming, mirrored exactly: SFX="_$MODEL" for the default suffix and "_${MODEL}_$SUFFIX"
# otherwise. Getting this wrong is not cosmetic -- on 09-07 a launcher and its runner disagreed for the default
# suffix, the waiter watched a file nobody wrote, and the chain sat for an hour. tests/test_chain_log_paths.py
# fails when they diverge, and it caught this one.
SFX="_llama"; [ "$SUFFIX" = w7 ] || SFX="_llama_$SUFFIX"
LOG=logs/t66_write_rl${SFX}_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> "$LOG"; }

if pgrep -f 'vll[m] serv[e]' >/dev/null 2>&1; then say "ABORT: an engine is running; refusing to merge or launch"; exit 1; fi
if pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' | grep -qv "$$"; then
  say "ABORT: another runner is alive; a serving-path merge between its arms would void its pair"; exit 1
fi
[ -z "$(git status --porcelain -- bounded_fs_tier.py rlkv_engine_ext.py lmcache_hook/ tools/effect_gate.py)" ] \
  || { say "ABORT: serving-path files are dirty on main; merge by hand"; echo "ARM_FAILED t66_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }

if git merge-base --is-ancestor t66 HEAD 2>/dev/null; then
  say "t66 already merged into $(git rev-parse --short HEAD)"
elif git merge --no-edit --no-verify t66 >> "$LOG" 2>&1; then
  say "t66 merged: HEAD now $(git rev-parse --short HEAD)"
else
  git merge --abort 2>/dev/null; say "ABORT: merging t66 failed (see above); no engine started"
  echo "=== T66 stage B FAILED: the side branch did not merge ===" >> "$LOG"
  echo "ARM_FAILED t66_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1
fi

.venv/bin/python3 -m unittest tests.test_t66_stage_b_randomised_admission tests.test_store_admission \
  tests.test_bounded_fs_tier tests.test_effect_gate >> "$LOG" 2>&1 \
  || { say "ABORT: the merged tree's T66 tests are red; no engine started"
       echo "ARM_FAILED t66_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }

# The treatment must be REACHABLE on the merged tree before an arm pays for finding out otherwise.
.venv/bin/python3 -c "
import sys; sys.path.insert(0,'.')
from bounded_fs_tier import gate_config_from_env as g
c = g({'RLKV_STORE_ADMIT_FLIP_FRAC':'0.20','RLKV_STORE_ADMIT_LOG':'/tmp/x'})
assert c.get('admit_flip_frac') == 0.2, 'the merged tree does not read RLKV_STORE_ADMIT_FLIP_FRAC'
assert c.get('admit_log') == '/tmp/x', 'the merged tree does not read RLKV_STORE_ADMIT_LOG'
print('treatment reachable on the merged tree')
" >> "$LOG" 2>&1 \
  || { say "ABORT: the merged tree does not read the stage B variables -- the arm would log a deterministic rule"
       echo "ARM_FAILED t66_launch $(date '+%m-%d %H:%M')" > logs/ARM_ALERT; exit 1; }

say "merged tree green and the treatment is reachable; launching scripts/t66_write_rl.sh llama $SUFFIX"
exec bash scripts/t66_write_rl.sh llama "$SUFFIX"
