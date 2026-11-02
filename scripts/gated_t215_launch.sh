#!/bin/bash
# T215 LAUNCHER (2026-11-02; the user: "let's go for three models, let's run overnight") -- the offline-estimate rule, after Mooncake's
# Algorithm 1, beside the rule alone on the three models of slide 14 at up to 8 and up to 32 (scripts/t215_offline_estimate.sh).
# Serving-path change: RLKV_SCHED_OFFLINE in lmcache_hook/rlkv_sched_rule.py (off by default; committed before this launch, the full suite
# in the hook). Predecessor: T213 (its FINISHED marker, already written). Sessions from RLKV_T215_SESSIONS, "<phase> <suffix> <order> <load>":
# the busy column first (e8 forward, f8 reverse: three models each), then the overloaded column (g8, h8). logs/T215_HOLD between sessions
# stops the chain (the user may stop at the busy column in the morning).
#
# NOT NAMED t215_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t215_launch.log
RUNNER=scripts/t215_offline_estimate.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t215] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T215 NOT RUN: $1 ===" >> "$LOG"; echo "T215_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T213's FINISHED marker (the user, 11-02: \"let's run overnight\")"
until grep -qE "=== T213 (FINISHED|NOT RUN)" logs/t213_launch.log 2>/dev/null; do sleep 60; done
say "T213 ended: $(grep -E '=== T213 (FINISHED|NOT RUN)' logs/t213_launch.log | tail -1)"
HELD=0
while [ -f logs/T215_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T215_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T215 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800L hiloc4800 hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t215_offline_estimate.sh ] || stop "scripts/t215_offline_estimate.sh is not on the tree"
[ -f tools/t215_analysis.py ] || stop "tools/t215_analysis.py is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
for K in "PREFETCH OUTCOME GATE ACTIVE" "PREFETCH FULL RATE ACTIVE" "PREFETCH WHOLE HIT ACTIVE" "PREFETCH LEVERS ACTIVE"; do grep -q "$K" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "$K is not on the tree"; done
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_e8lz_s8b4 lm_e8le_s8b4 lm_e8qz_s8b4 lm_e8qe_s8b4 lm_e8tz_s8b4 lm_e8te_s8b4 lm_f8lz_s8b4 lm_f8le_s8b4 lm_f8qz_s8b4 lm_f8qe_s8b4 lm_f8tz_s8b4 lm_f8te_s8b4 lm_g8lz_s32b4 lm_g8le_s32b4 lm_g8qz_s32b4 lm_g8qe_s32b4 lm_g8tz_s32b4 lm_g8te_s32b4 lm_h8lz_s32b4 lm_h8le_s32b4 lm_h8qz_s32b4 lm_h8qe_s32b4 lm_h8tz_s32b4 lm_h8te_s32b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T215_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T215_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T215 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t215 the offline-estimate rule (e8 / f8 / g8 / h8)" > logs/ARM_ALERT
  echo "=== T215 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t215_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the offline-estimate rule beside the rule alone: sessions ${RLKV_T215_SESSIONS:-llama e8 forward 8|llama3 e8 forward 8|qwen e8 forward 8|llama f8 reverse 8|llama3 f8 reverse 8|qwen f8 reverse 8|llama g8 forward 32|llama3 g8 forward 32|qwen g8 forward 32|llama h8 reverse 32|llama3 h8 reverse 32|qwen h8 reverse 32}"
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T215_SESSIONS:-llama e8 forward 8|llama3 e8 forward 8|qwen e8 forward 8|llama f8 reverse 8|llama3 f8 reverse 8|qwen f8 reverse 8|llama g8 forward 32|llama3 g8 forward 32|qwen g8 forward 32|llama h8 reverse 32|llama3 h8 reverse 32|qwen h8 reverse 32}"   # 11-02: the busy column (both runs) first, then the overloaded column
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; LOAD=$4; RUNNER=scripts/t215_offline_estimate.sh
  [ -f logs/T215_HOLD ] && { say "logs/T215_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX at up to $LOAD: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER" "$LOAD"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/t215_analysis.py"
.venv/bin/python3 tools/t215_analysis.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T215 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
