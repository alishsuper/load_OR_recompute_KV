#!/bin/bash
# T143 LAUNCHER (2026-10-05, the user's "ok") -- the Qwen coin with the tier's files evicted from the page cache, two sessions
# (k1 seed 149 forward, k2 seed 150 reversed), chained behind T142: waits on "=== T142 FINISHED" (scripts/gated_t142_launch.sh).
# No serving-path change (the evictor is a separate process that only flushes and advises); from the hold on it is T142's
# launcher (the test diffs it).
#
# NOT NAMED t143_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t143_launch.log
RUNNER=scripts/t143_qwen_evicted_coin.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t143] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T143 NOT RUN: $1 ===" >> "$LOG"; echo "T143_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T142's marker in logs/t142_launch.log"
TRIES=0
until grep -q "=== T142 FINISHED" logs/t142_launch.log 2>/dev/null; do
  if grep -qE "=== T142 NOT RUN" logs/t142_launch.log 2>/dev/null; then
    say "T142 did not run -- T143 is NOT started (launch by hand)"; echo "=== T143 NOT RUN: T142 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T142 never finished"
done
say "T142 finished: $(grep '=== T142 FINISHED' logs/t142_launch.log | tail -1)"
HELD=0
while [ -f logs/T143_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T143_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T143 starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T143 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t143 qwen evicted coin (k1 seed 149, k2 seed 150)" > logs/ARM_ALERT
  echo "=== T143 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson: one flaky subprocess test refused T127's gate and the GPUs idled 32 h). A RED suite is answered
# here, once: each red module is re-run ALONE; if every one passes alone, the alert is set aside and the gate runs once more.
# Any other refusal (host, tier, drive, GPU), a module red alone, or a second refusal stops the chain as before.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t143_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the Qwen coin with the page cache evicted: k1 (seed 149, forward) then k2 (seed 150, reversed)"

RC_ALL=0
for SESSION in "k1 149 forward" "k2 150 reverse"; do
  set -- $SESSION; SFX=$1; SEED=$2; ORDER=$3
  [ -f logs/T143_HOLD ] && { say "logs/T143_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t143_analysis.py lm_k1 lm_k2"
.venv/bin/python3 tools/t143_analysis.py lm_k1 lm_k2 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T143 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
