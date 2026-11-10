#!/bin/bash
# T175 LAUNCHER (2026-10-18; the user: "go with B, run the clean Llama-3 control") -- Llama-3 on the same two GPUs as Llama-2, the
# page cache evicted, our copy. Predecessor: T174 (waits for its FINISHED marker; never two chain gates at once). The quiet point,
# the gate with its responder, THE ANSWER CHECK on Llama-3 with our copy (scripts/t162_output_check.sh llama3 fix; not CORRECT = no
# timing arm), then two sessions of one arm: u9 (seed 651), v9 (652). Registered in docs/notes/t175_llama3_control_2026-10-18.md.
#
# NOT NAMED t175_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t175_launch.log
RUNNER=scripts/t175_llama3_ssd.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t175] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T175 NOT RUN: $1 ===" >> "$LOG"; echo "T175_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; waiting for T174's FINISHED marker"
until grep -qE "=== T174 (FINISHED|NOT RUN)" logs/t174_launch.log 2>/dev/null; do sleep 60; done
say "T174 ended: $(grep -E '=== T174 (FINISHED|NOT RUN)' logs/t174_launch.log | tail -1)"
HELD=0
while [ -f logs/T175_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T175_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T175 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_u9t_s8b4 lm_v9t_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T175_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T175_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T175 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t175 the Llama-3 control (u9, v9)" > logs/ARM_ALERT
  echo "=== T175 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t175_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; step 0, the answer check on Llama-3 with our copy (scripts/t162_output_check.sh llama3 fix)"
[ -f logs/t162_llama3_fix.log ] && mv logs/t162_llama3_fix.log "logs/t162_llama3_fix.log.before_$(date +%m%d_%H%M)"
bash scripts/t162_output_check.sh llama3 fix; say "answer check exit $?: $(grep -E '^VERDICT|FINISHED' logs/t162_llama3_fix.log | tail -2 | tr '\n' ' ')"
AC=$(.venv/bin/python3 -c "import sys; sys.path.insert(0, 'tools'); import t175_analysis as T; print(T.answer_check()[0])" 2>>"$LOG")
[ "$AC" = CORRECT ] || stop "the answer check on Llama-3 reads ${AC:-nothing}, not CORRECT -- no timing arm runs"
say "answer check CORRECT; the timing cell: llama3 u9 (651), v9 (652)"
RC_ALL=0
for SESSION in "llama3 u9 651 forward" "llama3 v9 652 forward"; do
  set -- $SESSION; PHASE=$1; SFX=$2; SEED=$3; ORDER=$4
  [ -f logs/T175_HOLD ] && { say "logs/T175_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: seed $SEED, cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$SEED" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t175_analysis.py lm_u9 lm_v9"
.venv/bin/python3 tools/t175_analysis.py lm_u9 lm_v9 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T175 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
