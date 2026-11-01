#!/bin/bash
# T169 LAUNCHER (2026-10-17; the user: "yes, register and run it on qwen") -- T_SSD seen on Qwen2.5, T165's design on the other
# model. Predecessor: T168 (waits for its FINISHED marker; never two chain gates at once). The quiet point, the gate with its
# responder, then two Qwen2.5 sessions: g7 (forward), h7 (reverse), each every hit loaded without and with T150's prefetch at arrival,
# the fixed copy. Registered in docs/notes/t169_ssd_seen_qwen_2026-10-17.md.
#
# NOT NAMED t169_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t169_launch.log
RUNNER=scripts/t169_ssd_seen_qwen.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t169] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T169 NOT RUN: $1 ===" >> "$LOG"; echo "T169_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; waiting for T168's FINISHED marker"
until grep -qE "^=== T168 (FINISHED|NOT RUN)" logs/t168_launch.log 2>/dev/null; do sleep 60; done
say "T168 ended: $(grep -E '^=== T168 (FINISHED|NOT RUN)' logs/t168_launch.log | tail -1)"
HELD=0
while [ -f logs/T169_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T169_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T169 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
[ -f lmcache_hook/rlkv_prefetch.py ] && grep -q "the coin is pinned" tools/effect_gate.py || stop "the prefetch hook or the pinned-coin gate is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_g7qa_s8b4 lm_g7qf_s8b4 lm_h7qa_s8b4 lm_h7qf_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T169_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T169_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T169 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t169 T_SSD seen on Qwen2.5 (g7, h7)" > logs/ARM_ALERT
  echo "=== T169 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t169_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; T_SSD seen on Qwen2.5: qwen g7 (forward), h7 (reverse)"
RC_ALL=0
for SESSION in "g7 forward" "h7 reverse"; do
  set -- $SESSION; SFX=$1; ORDER=$2
  [ -f logs/T169_HOLD ] && { say "logs/T169_HOLD appeared before $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session qwen $SFX: cells $ORDER"
  bash "$RUNNER" qwen "$SFX" "$ORDER"; RC=$?
  say "session qwen $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t169_analysis.py lm_g7 lm_h7"
.venv/bin/python3 tools/t169_analysis.py lm_g7 lm_h7 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T169 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
