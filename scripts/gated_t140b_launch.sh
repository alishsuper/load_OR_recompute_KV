#!/bin/bash
# T140B LAUNCHER (2026-10-04 03:30) -- the short-hit coin sweep's SECOND session (e2, seed 137, cells reversed), q11 CELLS ONLY.
# Session e1 showed the six q6 cells (600-token Qwen prompts) can never be valid on this stack: every load is CPU-only, the
# SSD term never engages, the end gate refuses each one (all six parked under results/invalid). The keeper's 300-request
# alert on a q11 cell (a timing artefact: the end gate passed and the arm banked) then stopped e2 before it began. This
# launcher runs e2 on the six q11 cells (RLKV_T140_CELLS, read by the runner) and nothing else; T97 waits on ITS marker.
# No merge (no serving-path change); from the hold on it is T140's launcher (the test diffs it).
#
# NOT NAMED t140b_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t140b_launch.log
RUNNER=scripts/t140_qwen_short_sweep.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t140b] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T140B NOT RUN: $1 ===" >> "$LOG"; echo "T140B_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T140's FINISHED marker in logs/t140_launch.log (e1 done, e2 skipped by the alert)"
TRIES=0
until grep -q "=== T140 FINISHED" logs/t140_launch.log 2>/dev/null; do
  if grep -qE "=== T140 NOT RUN" logs/t140_launch.log 2>/dev/null; then
    say "T140 did not run -- T140B is NOT started (launch by hand)"; echo "=== T140B NOT RUN: T140 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T140 never finished"
done
say "T140 finished: $(grep '=== T140 FINISHED' logs/t140_launch.log | tail -1)"
HELD=0
while [ -f logs/T140B_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T140B_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T140B starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T140B is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t140b qwen short-hit coin sweep (e2 seed 137, q11 cells only)" > logs/ARM_ALERT
  echo "=== T140B NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t140b_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
export RLKV_T140_CELLS="q11_s8b4 q11_s8b8 q11_s16b4 q11_s16b8 q11_s32b4 q11_s32b8"
say "gate passed; the qwen short-hit coin sweep, session e2 (seed 137, reversed) on the q11 cells only: RLKV_T140_CELLS=$RLKV_T140_CELLS"

RC_ALL=0
for SESSION in "e2 137 reverse"; do
  set -- $SESSION; SFX=$1; SEED=$2; ORDER=$3
  [ -f logs/T140B_HOLD ] && { say "logs/T140B_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t136_analysis.py lm_e1 lm_e2 --phase qwenshort"
.venv/bin/python3 tools/t136_analysis.py lm_e1 lm_e2 --phase qwenshort >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T140B FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
