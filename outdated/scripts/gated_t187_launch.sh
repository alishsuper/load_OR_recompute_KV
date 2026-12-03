#!/bin/bash
# T187 LAUNCHER (2026-10-23; the user: "yeah do it, don't need to stop before Monday. just keep going") -- the timing choice at the
# full promotion rate, whole hits only, on Llama-2 and Llama-3. Predecessor: T191 (waits for its FINISHED marker; never two chain
# gates at once). The quiet point, the gate with its responder, then four sessions: llama y0 (forward), z0 (reverse); llama3 p0
# (forward), q0 (reverse); two arms each (T186's better fixed-timing arm on that model, the rule + the timing choice at the full
# rate). The full-rate fit is a serving-path change: the launcher refuses to start unless it is on main's tree.
# Registered in docs/notes/t187_fit_full_2026-10-23.md.
#
# NOT NAMED t187_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t187_launch.log
RUNNER=scripts/t187_fit_full.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t187] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T187 NOT RUN: $1 ===" >> "$LOG"; echo "T187_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
say "armed; waiting for T191's FINISHED marker"
until grep -qE "=== T191 (FINISHED|NOT RUN)" logs/t191_launch.log 2>/dev/null; do sleep 60; done
say "T191 ended: $(grep -E '=== T191 (FINISHED|NOT RUN)' logs/t191_launch.log | tail -1)"
HELD=0
while [ -f logs/T187_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T187_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T187 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800L hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
grep -q "RLKV_PREFETCH_WHOLE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the full-rate fit (T187) is not on the tree -- merge t187-fit-full first"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_y0lz_s8b4 lm_y0lf_s8b4 lm_z0lz_s8b4 lm_z0lf_s8b4 lm_p0tp_s8b4 lm_p0tf_s8b4 lm_q0tp_s8b4 lm_q0tf_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T187_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T187_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T187 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t187 the timing choice at the full rate (Llama-2 y0, z0; Llama-3 p0, q0)" > logs/ARM_ALERT
  echo "=== T187 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t187_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the timing choice at the full rate: Llama-2 y0 (forward), z0 (reverse); Llama-3 p0 (forward), q0 (reverse); two arms each"
RC_ALL=0
for SESSION in "llama y0 forward" "llama z0 reverse" "llama3 p0 forward" "llama3 q0 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3
  [ -f logs/T187_HOLD ] && { say "logs/T187_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "all sessions: tools/analyze_timing_choice_full_rate.py --phase llama lm_y0 lm_z0; --phase llama3 lm_p0 lm_q0; --two-models lm_y0 lm_z0 lm_p0 lm_q0"
.venv/bin/python3 tools/analyze_timing_choice_full_rate.py --phase llama lm_y0 lm_z0 >> "$LOG" 2>&1 || say "the Llama-2 analysis did not complete"
.venv/bin/python3 tools/analyze_timing_choice_full_rate.py --phase llama3 lm_p0 lm_q0 >> "$LOG" 2>&1 || say "the Llama-3 analysis did not complete"
.venv/bin/python3 tools/analyze_timing_choice_full_rate.py --two-models lm_y0 lm_z0 lm_p0 lm_q0 >> "$LOG" 2>&1 || say "the two-model analysis did not complete"
echo "=== T187 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
