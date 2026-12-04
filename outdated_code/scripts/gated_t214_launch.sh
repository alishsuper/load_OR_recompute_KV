#!/bin/bash
# T214 LAUNCHER (2026-11-02; the user: "run (a) first, then (b); the meeting is at 2pm") -- the tight CPU tier on Llama-3: the rule alone,
# the plain preload and the gated choice with the room check at up to 16 offered, LMCACHE_MAX_LOCAL_CPU_SIZE=4 (scripts/t214_tight_tier.sh).
# No serving-path change. Predecessor: T210 (its FINISHED marker, already there). The sessions it runs come from RLKV_T214_SESSIONS
# ("llama3 b8 forward" before the meeting; "llama3 c8 reverse" after it, armed again then), so T213 can take the box in between.
#
# NOT NAMED t214_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t214_launch.log
RUNNER=scripts/t214_tight_tier.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t214] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T214 NOT RUN: $1 ===" >> "$LOG"; echo "T214_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T210's FINISHED marker (the user, 11-02: \"run (a) first, then (b)\")"
until grep -qE "=== T210 (FINISHED|NOT RUN)" logs/t210_launch.log 2>/dev/null; do sleep 60; done
say "T210 ended: $(grep -E '=== T210 (FINISHED|NOT RUN)' logs/t210_launch.log | tail -1)"
HELD=0
while [ -f logs/T214_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T214_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T214 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t214_tight_tier.sh ] || stop "scripts/t214_tight_tier.sh is not on the tree"
[ -f tools/t214_analysis.py ] || stop "tools/t214_analysis.py is not on the tree"
for K in "PREFETCH OUTCOME GATE ACTIVE" "PREFETCH CPU ROOM ACTIVE"; do grep -q "$K" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "$K is not on the tree"; done
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
for K in "PREFETCH OUTCOME GATE ACTIVE" "PREFETCH FULL RATE ACTIVE" "PREFETCH WHOLE HIT ACTIVE" "PREFETCH LEVERS ACTIVE"; do grep -q "$K" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "$K is not on the tree"; done
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_b8tz_s16b4 lm_b8tp_s16b4 lm_b8tc_s16b4 lm_c8tz_s16b4 lm_c8tp_s16b4 lm_c8tc_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T214_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T214_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T214 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t214 the tight CPU tier on Llama-3 (b8 / c8)" > logs/ARM_ALERT
  echo "=== T214 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t214_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the tight CPU tier on Llama-3: sessions ${RLKV_T214_SESSIONS:-llama3 b8 forward|llama3 c8 reverse}"
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T214_SESSIONS:-llama3 b8 forward|llama3 c8 reverse}"   # 11-02: the sessions this launch runs
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t214_tight_tier.sh
  [ -f logs/T214_HOLD ] && { say "logs/T214_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/t214_analysis.py lm_b8 lm_c8"
.venv/bin/python3 tools/t214_analysis.py lm_b8 lm_c8 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T214 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
