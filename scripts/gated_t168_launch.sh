#!/bin/bash
# T168 LAUNCHER (2026-10-16; the user: "re-run t155b on the fixed copy after t165") -- T155b's co-tenant phases on the fixed copy.
# Predecessor: T165's RE-RUN. logs/t165_launch.log already carries one marker (its first launch, 10-16 04:33, ended at the coin gate),
# so this waits for a SECOND "=== T165 FINISHED|NOT RUN" line (never two chain gates at once). The quiet point, the gate with its
# responder, then two Qwen2.5 sessions: o5 (forward), o6 (reverse), each never-load, LMCache as shipped and the rule + probe, every
# arm with RLKV_FUSED_COPY_FIX=1. Registered in docs/notes/t168_cotenant_fixed_copy_2026-10-16.md.
#
# NOT NAMED t168_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t168_launch.log
RUNNER=scripts/t168_cotenant_fixed.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t168] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T168 NOT RUN: $1 ===" >> "$LOG"; echo "T168_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; waiting for the SECOND T165 marker (its re-run) in logs/t165_launch.log"
until [ "$(grep -cE '^=== T165 (FINISHED|NOT RUN)' logs/t165_launch.log 2>/dev/null)" -ge 2 ]; do sleep 60; done
say "T165 (re-run) ended: $(grep -E '^=== T165 (FINISHED|NOT RUN)' logs/t165_launch.log | tail -1)"
HELD=0
while [ -f logs/T168_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T168_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T168 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
[ -x tools/cotenant_phases.sh ] && grep -q 'SCHED PROBE ACTIVE' lmcache_hook/rlkv_sched_rule.py || stop "the co-tenant driver or the probe is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_o5qn_s8b4 lm_o5qa_s8b4 lm_o5qz_s8b4 lm_o6qn_s8b4 lm_o6qa_s8b4 lm_o6qz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T168_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T168_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T168 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t168 T155b on the fixed copy (o5, o6)" > logs/ARM_ALERT
  echo "=== T168 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t168_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; T155b on the fixed copy: qwen o5 (forward), o6 (reverse)"
RC_ALL=0
for SESSION in "o5 forward" "o6 reverse"; do
  set -- $SESSION; SFX=$1; ORDER=$2
  [ -f logs/T168_HOLD ] && { say "logs/T168_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session qwen $SFX: cells $ORDER"
  bash "$RUNNER" qwen "$SFX" "$ORDER"; RC=$?
  say "session qwen $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t168_analysis.py lm_o5 lm_o6"
.venv/bin/python3 tools/t168_analysis.py lm_o5 lm_o6 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T168 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
