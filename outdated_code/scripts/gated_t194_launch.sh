#!/bin/bash
# T194 LAUNCHER (2026-10-25; the user, offered slide 12's one miss: "yeah go for it"; then "No, wait for a gap" -- no hook skipped) --
# the rule with the CPU part counted beyond the GPU prefix, Llama-2 under the Mooncake conversation trace. Predecessor: T193 (waits for
# its FINISHED marker; never two chain gates at once). The code reaches main in the gap after T193, committed WITH the hook's full
# suite (no side-branch merge: scripts/../t194_gap_commit, the session's, applies the worktree's change to main and starts this
# launcher), so there is nothing to merge here. Then the quiet point, the gate with its responder, and two sessions: llama t3
# (forward), u3 (reverse); three arms each (never-load, the rule + the fix, LMCache as shipped). Registered in
# docs/notes/t194_cpu_beyond_gpu_2026-10-25.md.
#
# NOT NAMED t194_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t194_launch.log
RUNNER=scripts/t194_cpu_beyond_gpu.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t194] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T194 NOT RUN: $1 ===" >> "$LOG"; echo "T194_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T193's FINISHED marker (the user, 10-25: T194 after T193, the code on main in the gap)"
until grep -qE "=== T193 (FINISHED|NOT RUN)" logs/t193_launch.log 2>/dev/null; do sleep 60; done
say "T193 ended: $(grep -E '=== T193 (FINISHED|NOT RUN)' logs/t193_launch.log | tail -1)"
HELD=0
while [ -f logs/T194_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T194_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T194 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in mcconv1500l; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f tools/t194_analysis.py ] || stop "tools/t194_analysis.py is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
grep -q "RLKV_SCHED_CPU_BEYOND_GPU" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fix (T194) is not on main -- the gap commit did not land"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_t3ln_mc lm_t3lz_mc lm_t3la_mc lm_u3ln_mc lm_u3lz_mc lm_u3la_mc; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T194_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T194_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T194 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t194 the CPU part beyond the GPU prefix on Llama-2 (t3, u3)" > logs/ARM_ALERT
  echo "=== T194 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t194_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the CPU part beyond the GPU prefix on Llama-2 under the trace: t3 (forward), u3 (reverse); three arms each"
RC_ALL=0
for SESSION in "llama t3 forward" "llama u3 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3
  [ -f logs/T194_HOLD ] && { say "logs/T194_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t194_analysis.py lm_t3 lm_u3"
.venv/bin/python3 tools/t194_analysis.py lm_t3 lm_u3 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T194 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
