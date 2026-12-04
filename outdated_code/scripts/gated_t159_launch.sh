#!/bin/bash
# T159 LAUNCHER (2026-10-14; the user, on slide 4's negative busy GPU-hit cells: "2 go ahead") -- the GPU-hit term at the busy
# load, read after the wait (T158's method). No predecessor: the box is idle; the runner, the reader change (--state) and the
# registration are committed on main before this starts (nothing to merge; the admit log is on main since T158). The quiet point,
# the gate with its responder, and four sessions: Llama-2 a9 (seed 591), b9 (592), then Qwen2.5 a9, b9. Disk off, no drive writes.
# Registered in docs/notes/t159_gpu_hit_busy_after_the_wait_2026-10-14.md.
#
# NOT NAMED t159_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t159_launch.log
RUNNER=scripts/t159_gpu_term_busy.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t159] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T159 NOT RUN: $1 ===" >> "$LOG"; echo "T159_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; no predecessor -- starting at the quiet point"
HELD=0
while [ -f logs/T159_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T159_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner and no probe for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T159 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
[ -s data/workload/hiloc4800LGh50/requests.jsonl ] || stop "data/workload/hiloc4800LGh50/requests.jsonl is missing"
[ -s data/workload/hiloc4800QGh50/requests.jsonl ] || stop "data/workload/hiloc4800QGh50/requests.jsonl is missing"
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_a9lg_s8b4 lm_b9lg_s8b4 lm_a9qg_s8b4 lm_b9qg_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T159_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T159_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T159 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t159 the busy GPU-hit term after the wait (a9 seed 591, b9 seed 592)" > logs/ARM_ALERT
  echo "=== T159 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson): a RED suite is answered once -- each red module re-run ALONE; if every one passes alone, the
# alert is set aside and the gate runs once more. Any other refusal, a module red alone, or a second refusal stops the chain.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t159_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the busy GPU-hit term after the wait: llama a9 (591), b9 (592), then qwen a9, b9"
RC_ALL=0
for SESSION in "llama a9 591 forward" "llama b9 592 reverse" "qwen a9 591 forward" "qwen b9 592 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; SEED=$3; ORDER=$4
  [ -f logs/T159_HOLD ] && { say "logs/T159_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$PHASE" gpu "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
for PHASE in llama qwen; do
  say "both sessions, $PHASE: tools/t158_analysis.py lm_a9 lm_b9 --phase $PHASE --state s8b4"
  .venv/bin/python3 tools/t158_analysis.py lm_a9 lm_b9 --phase "$PHASE" --state s8b4 >> "$LOG" 2>&1 || say "the two-session analysis ($PHASE) did not complete"
done
echo "=== T159 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
