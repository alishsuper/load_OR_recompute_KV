#!/bin/bash
# T229 LAUNCHER (2026-11-06; P2's design on Qwen3-8B: the user, "build the qwen3 runner now") -- scripts/t229_qwen3_at16.sh.
# A new runner (serving path): lands at a quiet point. Predecessor: T230's FINISHED marker (the two never-load cells, after P2). The user
# said Go on 11-06 18:25 (the three-day plan); logs/T229_HOLD, if someone creates it, pauses the start. The pilot p5 runs decision 1 alone (its first arm is also the engine smoke for Qwen3-8B);
# the estimate's constants are fitted from it (tools/t229_analysis.py --offc 4 -> RLKV_T229_OFF_C); then f5 (forward), the registered
# futility check, j5 (reverse). logs/T229_HOLD between sessions stops the chain.
#
# NOT NAMED t229_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t229_launch.log
RUNNER=scripts/t229_qwen3_at16.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t229] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T229 NOT RUN: $1 ===" >> "$LOG"; echo "T229_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T232; PREDLOG=logs/t232_launch.log
say "armed; waiting for $PRED's FINISHED marker, then the user's word (logs/T229_HOLD); pilot p5, sessions ${RLKV_T229_SESSIONS:-the default}"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T229_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T229_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T229 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t229_qwen3_at16.sh ] || stop "scripts/t229_qwen3_at16.sh is not on the tree"
[ -f tools/t229_analysis.py ] || stop "the reader is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--Qwen--Qwen3-8B/snapshots" ] || stop "Qwen3-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_p5wz_s16b4 lm_f5wn_s16b4 lm_f5wa_s16b4 lm_f5we_s16b4 lm_f5wz_s16b4 lm_f5wp_s16b4 lm_f5wg_s16b4 lm_f5wc_s16b4 lm_f5wd_s16b4 lm_j5wn_s16b4 lm_j5wa_s16b4 lm_j5we_s16b4 lm_j5wz_s16b4 lm_j5wp_s16b4 lm_j5wg_s16b4 lm_j5wc_s16b4 lm_j5wd_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T229_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T229_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T229 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t229" > logs/ARM_ALERT
  echo "=== T229 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t229_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; pilot p5 (decision 1 alone, the engine smoke), then sessions ${RLKV_T229_SESSIONS:-qwen3 f5 forward|qwen3 j5 reverse}"
RC_ALL=0
# the PILOT: decision 1 alone at the 4 GB tier (session p5, cell wz) -- the first Qwen3-8B arm on this box, so also the engine smoke
# (the chain gate's preflight and the effect gate end it if the engine, LMCache or the rule misbehave); then the estimate's constants
# are fitted from its quiet half (registered: T225's rule), as the runner's qwen3 phase reads RLKV_T229_OFF_C
if [ -z "${RLKV_T229_OFF_C:-}" ]; then
  say "pilot qwen3 p5: cell wz_s16b4 (decision 1 alone; the engine smoke)"
  RLKV_T155_CELLS="wz_s16b4" bash "$RUNNER" qwen3 p5 forward; RC=$?
  say "pilot qwen3 p5: runner exit $RC"
  [ "$RC" = "0" ] || { say "the pilot did not bank -- T229 stops here; the user decides"; echo "=== T229 FINISHED (the pilot failed; runner exit $RC) ===" >> "$LOG"; exit $RC; }
  OFFC=$(.venv/bin/python3 tools/t229_analysis.py --offc 4 2>> "$LOG" | tail -1)
  case "$OFFC" in RLKV_SCHED_OFFLINE_P_US=*) export RLKV_T229_OFF_C="$OFFC"; say "the estimate's constants from the pilot: $OFFC";;
    *) say "the pilot gave no constants ($OFFC) -- T229 stops here; the user decides"; echo "=== T229 FINISHED (no constants from the pilot) ===" >> "$LOG"; exit 1;; esac
fi
IFS="|" read -r -a SESSIONS <<< "${RLKV_T229_SESSIONS:-qwen3 f5 forward|qwen3 j5 reverse}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t229_qwen3_at16.sh
  [ -f logs/T229_HOLD ] && { say "logs/T229_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  if [ "$SFX" = f5 ]; then
    # the FUTILITY CHECK (registered for H, carried to P2 and T229 before any arm): every goal-1 bar needs both sessions, so if no decision-2
    # variant (g, c, d) beat every other arm by 300 ms in f5, j5 cannot make one CONFIRM -- it is not run
    FUT=$(.venv/bin/python3 tools/t229_analysis.py --futility lm_f5 2>> "$LOG" | tail -1)
    .venv/bin/python3 tools/t229_analysis.py --futility --verbose lm_f5 >> "$LOG" 2>&1
    say "the futility check after f5 (registered): $FUT"
    [ "$FUT" = STOP ] && { say "no decision-2 variant beat every other arm in f5 -- j5 is NOT run; the user decides what next"; break; }
  fi
done
say "the reading: tools/t229_analysis.py lm_f5 lm_j5"
.venv/bin/python3 tools/t229_analysis.py lm_f5 lm_j5 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T229 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
