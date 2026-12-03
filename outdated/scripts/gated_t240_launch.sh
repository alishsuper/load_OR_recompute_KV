#!/bin/bash
# T240 LAUNCHER (2026-11-10; plain preload against the throughput rule, on decision 1 at the current rate) --
# scripts/t240_preload_vs_rule_llama31.sh. No serving-path change: T239's code, two new env combinations. Predecessor: T239's FINISHED
# marker. The user, 11-10: "build them now and run them after t239 if it makes sense" -- it makes sense only on a decision-1 fix that
# T239 did not refute: the launcher reads T239's verdict and, on REFUTES or no verdict, creates logs/T240_HOLD and waits for the
# user. logs/T240_HOLD also holds it at any time. Sessions z8 (forward) then l8 (reverse).
#
# NOT NAMED t240_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t240_launch.log
RUNNER=scripts/t240_preload_vs_rule_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t240] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T240 NOT RUN: $1 ===" >> "$LOG"; echo "T240_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
PRED=T239; PREDLOG=logs/t239_launch.log
say "armed; waiting for $PRED's FINISHED marker, then logs/T240_HOLD if present; sessions ${RLKV_T240_SESSIONS:-the default}"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
# "if it makes sense" (the user): T240 builds on the decision-1 fix -- it runs only if T239 did not refute it
VER=$(.venv/bin/python3 tools/analyze_decision1_current_rate.py lm_t8 lm_u8 2>/dev/null | grep -E "^VERDICT:" | tail -1)
say "T239's reading: ${VER:-no verdict}"
case "$VER" in "VERDICT: CONFIRMS"|"VERDICT: INCONCLUSIVE") ;; *) [ -f logs/T240_GO ] || { say "T239 left no fix to build on (${VER:-no verdict}) -- holding for the user (logs/T240_HOLD; logs/T240_GO overrides)"; touch logs/T240_HOLD; };; esac
HELD=0
while [ -f logs/T240_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T240_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T240 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t240_preload_vs_rule_llama31.sh ] || stop "scripts/t240_preload_vs_rule_llama31.sh is not on the tree"
[ -f tools/analyze_plain_preload_vs_rate_rule.py ] || stop "the reader is not on the tree"
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q "PREFETCH RATE RULE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the throughput rule (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_z8vx_s16b4 lm_z8vq_s16b4 lm_z8vr_s16b4 lm_z8vs_s16b4 lm_l8vx_s16b4 lm_l8vq_s16b4 lm_l8vr_s16b4 lm_l8vs_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T240_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T240_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T240 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t240" > logs/ARM_ALERT
  echo "=== T240 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t240_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions ${RLKV_T240_SESSIONS:-llama31 z8 forward|llama31 l8 reverse}; the registration: docs/notes/t240_preload_vs_rule_2026-11-10.md"
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T240_SESSIONS:-llama31 z8 forward|llama31 l8 reverse}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t240_preload_vs_rule_llama31.sh
  [ -f logs/T240_HOLD ] && { say "logs/T240_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/analyze_plain_preload_vs_rate_rule.py lm_z8 lm_l8"
.venv/bin/python3 tools/analyze_plain_preload_vs_rate_rule.py lm_z8 lm_l8 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T240 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
