#!/bin/bash
# T167 LAUNCHER (2026-10-15; the user: "go for all of it") -- the rule against never-load and LMCache as shipped, on the fixed copy.
# Predecessor: T166 (waits for its FINISHED marker; never two chain gates at once). The quiet point, the gate with its responder,
# then four sessions: Llama-2 e6 (forward), f6 (reverse), then Qwen2.5 e6, f6. Registered in
# docs/notes/t167_rule_fixed_copy_2026-10-15.md.
#
# NOT NAMED t167_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t167_launch.log
RUNNER=scripts/t167_rule_fixed.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t167] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T167 NOT RUN: $1 ===" >> "$LOG"; echo "T167_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; waiting for T166's FINISHED marker"
until grep -qE "=== T166 (FINISHED|NOT RUN)" logs/t166_launch.log 2>/dev/null; do sleep 60; done
say "T166 ended: $(grep -E '=== T166 (FINISHED|NOT RUN)' logs/t166_launch.log | tail -1)"
HELD=0
while [ -f logs/T167_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T167_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T167 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_e6ln_s8b4 lm_e6lz_s8b4 lm_e6la_s8b4 lm_e6qn_s8b4 lm_e6qz_s8b4 lm_e6qa_s8b4 lm_f6ln_s8b4 lm_f6lz_s8b4 lm_f6la_s8b4 lm_f6qn_s8b4 lm_f6qz_s8b4 lm_f6qa_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T167_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T167_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T167 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t167 the rule on the fixed copy (e6, f6)" > logs/ARM_ALERT
  echo "=== T167 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t167_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the rule on the fixed copy: llama e6 (forward), f6 (reverse), then qwen e6, f6"
RC_ALL=0
for SESSION in "llama e6 forward" "llama f6 reverse" "qwen e6 forward" "qwen f6 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3
  [ -f logs/T167_HOLD ] && { say "logs/T167_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
for PHASE in llama qwen; do
  say "both sessions, $PHASE: tools/analyze_rule_on_fixed_copy.py lm_e6 lm_f6 --phase $PHASE"
  .venv/bin/python3 tools/analyze_rule_on_fixed_copy.py lm_e6 lm_f6 --phase "$PHASE" >> "$LOG" 2>&1 || say "the two-session analysis ($PHASE) did not complete"
done
echo "=== T167 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
