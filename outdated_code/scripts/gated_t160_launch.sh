#!/bin/bash
# T160 LAUNCHER (2026-10-14; the user: "let's add one more experiment with higher batch", one column with the batch held full; "add
# the ssd run, go ahead") -- the terms at a batch of eight. No predecessor: the box is idle; the runners, the reader and the
# registration are committed on main before this starts (nothing to merge). The quiet point, the gate with its responder, then ten
# sessions: Llama-2 CPU n8 (seed 601), o8 (602); Llama-2 GPU n8, o8; Qwen2.5 CPU n8, o8; Qwen2.5 GPU n8, o8; Llama-2 SSD n8, o8 --
# the SSD part last, with its same-session B = 4 control only if logs/T160_SSD_CONTROL exists when the SSD part starts.
# Registered in docs/notes/t160_batch_of_eight_2026-10-14.md.
#
# NOT NAMED t160_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t160_launch.log
RUNNER=scripts/t160_batch8_terms.sh
SSD_RUNNER=scripts/t160_ssd_batch8.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t160] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T160 NOT RUN: $1 ===" >> "$LOG"; echo "T160_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; no predecessor -- starting at the quiet point"
HELD=0
while [ -f logs/T160_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T160_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T160 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800LGh50 hiloc4800QGh50 hiloc4800LG hiloc4800QG hiloc4800L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f "$SSD_RUNNER" ] || stop "$SSD_RUNNER is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_n8lc_s32b8 lm_o8lc_s32b8 lm_n8lg_s32b8 lm_o8lg_s32b8 lm_n8qc_s32b8 lm_o8qc_s32b8 lm_n8qg_s32b8 lm_o8qg_s32b8 lm_n8l_s32b8 lm_o8l_s32b8 lm_n8l_s32b4 lm_o8l_s32b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T160_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T160_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T160 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t160 the terms at a batch of eight (n8 seed 601, o8 seed 602)" > logs/ARM_ALERT
  echo "=== T160 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t160_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the terms at a batch of eight: llama cpu, gpu; qwen cpu, gpu (n8 601, o8 602); then the llama SSD part"
RC_ALL=0
for SESSION in "llama cpu n8 601 forward" "llama cpu o8 602 reverse" "llama gpu n8 601 forward" "llama gpu o8 602 reverse" \
               "qwen cpu n8 601 forward" "qwen cpu o8 602 reverse" "qwen gpu n8 601 forward" "qwen gpu o8 602 reverse" \
               "llama ssd n8 601 forward" "llama ssd o8 602 reverse"; do
  set -- $SESSION; PHASE=$1; TERM=$2; SFX=$3; SEED=$4; ORDER=$5
  [ -f logs/T160_HOLD ] && { say "logs/T160_HOLD appeared before $PHASE $TERM $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $TERM $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  if [ "$TERM" = ssd ]; then
    CTRL=0; [ -f logs/T160_SSD_CONTROL ] && CTRL=1
    say "session $PHASE ssd $SFX: seed $SEED, cells $ORDER, the same-session B = 4 control $( [ $CTRL = 1 ] && echo ON || echo OFF) (logs/T160_SSD_CONTROL)"
    RLKV_T160_SSD_CONTROL=$CTRL bash "$SSD_RUNNER" "$SFX" "$SEED" "$ORDER"; RC=$?
  else
    say "session $PHASE $TERM $SFX: seed $SEED, cells $ORDER"
    bash "$RUNNER" "$PHASE" "$TERM" "$SFX" "$SEED" "$ORDER"; RC=$?
  fi
  say "session $PHASE $TERM $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
for PHASE in llama qwen; do
  say "both sessions, $PHASE: tools/t160_analysis.py lm_n8 lm_o8 --phase $PHASE"
  .venv/bin/python3 tools/t160_analysis.py lm_n8 lm_o8 --phase "$PHASE" >> "$LOG" 2>&1 || say "the two-session analysis ($PHASE) did not complete"
done
echo "=== T160 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
