#!/bin/bash
# T234 LAUNCHER (2026-11-07; G3, the chain's fallback: the user's three-day plan, "Gemma-3-4B only if the chain is early") --
# scripts/t234_gemma3_b.sh. Predecessor: T229's FINISHED marker (Qwen3-8B, the last goal-1 task). Starts ONLY before the deadline
# (Mon 11-09 14:00: a 6.5 h task then ends before the user is back that evening); past it, writes NOT RUN without an alert. The pilot k8 runs decision 1 alone (the
# first Gemma-3-4B arm on this box, so also the engine smoke); the estimate's constants are fitted from it (tools/t234_analysis.py --offc
# -> RLKV_T234_OFF_C); then u8 (forward) and v8 (reverse). logs/T234_HOLD between sessions stops the chain.
#
# NOT NAMED t234_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t234_launch.log
RUNNER=scripts/t234_gemma3_b.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t234] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T234 NOT RUN: $1 ===" >> "$LOG"; echo "T234_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T229; PREDLOG=logs/t229_launch.log
DEADLINE='2026-11-09 14:00'   # the chain's fallback: not started past this (the user is back Monday evening)
say "armed; waiting for $PRED's FINISHED marker, then only before $DEADLINE; pilot k8, sessions ${RLKV_T234_SESSIONS:-the default}"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
if [ "$(date +%s)" -ge "$(date -d "$DEADLINE" +%s)" ]; then
  say "past the deadline ($DEADLINE) -- the chain was not early; T234 is not started (no alert: this is the registered fallback rule)"
  echo "=== T234 NOT RUN: past the deadline $DEADLINE (the fallback rule) ===" >> "$LOG"; exit 0
fi
HELD=0
while [ -f logs/T234_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T234_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T234 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800G3; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t234_gemma3_b.sh ] || stop "scripts/t234_gemma3_b.sh is not on the tree"
[ -f tools/t219_analysis.py ] && [ -f tools/t234_analysis.py ] || stop "the readers are not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--google--gemma-3-4b-it/snapshots" ] || stop "Gemma-3-4B is not in the Hugging Face cache"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_k8mz_s8b4 lm_u8mn_s8b4 lm_u8ma_s8b4 lm_u8me_s8b4 lm_u8mz_s8b4 lm_v8mn_s8b4 lm_v8ma_s8b4 lm_v8me_s8b4 lm_v8mz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T234_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T234_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T234 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t234" > logs/ARM_ALERT
  echo "=== T234 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t234_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; pilot k8 (decision 1 alone, the engine smoke), then sessions ${RLKV_T234_SESSIONS:-gemma3 u8 forward|gemma3 v8 reverse}"
RC_ALL=0
# the PILOT: decision 1 alone (session k8, cell mz) -- the first Gemma-3-4B arm on this box, so also the engine smoke (the chain gate's
# preflight and the effect gate end it if the engine, LMCache or the rule misbehave); then the estimate's constants are fitted from its
# quiet half (registered: T225's rule), as the runner's gemma3 phase reads RLKV_T234_OFF_C
if [ -z "${RLKV_T234_OFF_C:-}" ]; then
  say "pilot gemma3 k8: cell mz_s8b4 (decision 1 alone; the engine smoke)"
  RLKV_T155_CELLS="mz_s8b4" bash "$RUNNER" gemma3 k8 forward; RC=$?
  say "pilot gemma3 k8: runner exit $RC"
  [ "$RC" = "0" ] || { say "the pilot did not bank -- T234 stops here; the user decides"; echo "=== T234 FINISHED (the pilot failed; runner exit $RC) ===" >> "$LOG"; exit $RC; }
  OFFC=$(.venv/bin/python3 tools/t234_analysis.py --offc 2>> "$LOG" | tail -1)
  case "$OFFC" in RLKV_SCHED_OFFLINE_P_US=*) export RLKV_T234_OFF_C="$OFFC"; say "the estimate's constants from the pilot: $OFFC";;
    *) say "the pilot gave no constants ($OFFC) -- T234 stops here; the user decides"; echo "=== T234 FINISHED (no constants from the pilot) ===" >> "$LOG"; exit 1;; esac
fi
IFS="|" read -r -a SESSIONS <<< "${RLKV_T234_SESSIONS:-gemma3 u8 forward|gemma3 v8 reverse}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t234_gemma3_b.sh
  [ -f logs/T234_HOLD ] && { say "logs/T234_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/t234_analysis.py lm_u8 lm_v8"
.venv/bin/python3 tools/t234_analysis.py lm_u8 lm_v8 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T234 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
