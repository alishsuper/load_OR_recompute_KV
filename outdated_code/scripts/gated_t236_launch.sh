#!/bin/bash
# T236 LAUNCHER (2026-11-08; Q14*: Qwen3-14B's second session -- the user, 20:45: "go") -- T232's runner (scripts/t232_qwen314_at16.sh),
# session q6 (reverse) only. T232's p6 had decision 1 + decision 2 best of all nine arms but 0.22-0.27 s ahead of decision 1, under the
# 300 ms bar, so the registered futility rule stopped q6; the user asked for the second session anyway: is "best of all" repeatable?
# Predecessor: T229's FINISHED marker (Qwen3-8B, the last goal-1 task). No pilot: the estimate's constants are the ones T232's pilot
# fitted (p 404 us a token, R_S 805 MB/s). logs/T236_HOLD pauses the start. T232's reader reads both sessions (lm_p6 lm_q6).
#
# NOT NAMED t236_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t236_launch.log
RUNNER=scripts/t232_qwen314_at16.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t236] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T236 NOT RUN: $1 ===" >> "$LOG"; echo "T236_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T229; PREDLOG=logs/t229_launch.log
export RLKV_T232_OFF_C="RLKV_SCHED_OFFLINE_P_US=404 RLKV_SCHED_OFFLINE_RS_MBPS=805"   # T232's pilot (lm_i6yz_s16b4, 11-08 00:17): no pilot here
say "armed; waiting for $PRED's FINISHED marker, then logs/T236_HOLD if present; no pilot (T232's constants), session ${RLKV_T236_SESSIONS:-qwen314 q6 reverse}"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T236_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T236_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T236 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t232_qwen314_at16.sh ] || stop "scripts/t232_qwen314_at16.sh is not on the tree"
[ -f tools/t232_analysis.py ] || stop "the reader is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--Qwen--Qwen3-14B/snapshots" ] || stop "Qwen3-14B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_q6yn_s16b4 lm_q6ya_s16b4 lm_q6ye_s16b4 lm_q6yz_s16b4 lm_q6yp_s16b4 lm_q6yg_s16b4 lm_q6yc_s16b4 lm_q6yd_s16b4 lm_q6yf_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T236_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T236_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T236 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t236" > logs/ARM_ALERT
  echo "=== T236 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t236_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; no pilot (T232's constants: $RLKV_T232_OFF_C); session ${RLKV_T236_SESSIONS:-qwen314 q6 reverse}"
RC_ALL=0
# the PILOT: decision 1 alone at the 4 GB tier (session i6, cell yz) -- the first Qwen3-8B arm on this box, so also the engine smoke
# (the chain gate's preflight and the effect gate end it if the engine, LMCache or the rule misbehave); then the estimate's constants
# are fitted from its quiet half (registered: T225's rule), as the runner's qwen3 phase reads RLKV_T232_OFF_C
if [ -z "${RLKV_T232_OFF_C:-}" ]; then
  say "pilot qwen314 i6: cell wz_s16b4 (decision 1 alone; the engine smoke)"
  RLKV_T155_CELLS="yz_s16b4" bash "$RUNNER" qwen314 i6 forward; RC=$?
  say "pilot qwen314 i6: runner exit $RC"
  [ "$RC" = "0" ] || { say "the pilot did not bank -- T232 stops here; the user decides"; echo "=== T236 FINISHED (the pilot failed; runner exit $RC) ===" >> "$LOG"; exit $RC; }
  OFFC=$(.venv/bin/python3 tools/t232_analysis.py --offc 4 2>> "$LOG" | tail -1)
  case "$OFFC" in RLKV_SCHED_OFFLINE_P_US=*) export RLKV_T232_OFF_C="$OFFC"; say "the estimate's constants from the pilot: $OFFC";;
    *) say "the pilot gave no constants ($OFFC) -- T232 stops here; the user decides"; echo "=== T236 FINISHED (no constants from the pilot) ===" >> "$LOG"; exit 1;; esac
fi
IFS="|" read -r -a SESSIONS <<< "${RLKV_T236_SESSIONS:-qwen314 q6 reverse}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t232_qwen314_at16.sh
  [ -f logs/T236_HOLD ] && { say "logs/T236_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  if [ "$SFX" = p6 ]; then
    # the FUTILITY CHECK (registered for H, carried to P2 and T232 before any arm): every goal-1 bar needs both sessions, so if no decision-2
    # variant (g, c, d) beat every other arm by 300 ms in p6, q6 cannot make one CONFIRM -- it is not run
    FUT=$(.venv/bin/python3 tools/t232_analysis.py --futility lm_p6 2>> "$LOG" | tail -1)
    .venv/bin/python3 tools/t232_analysis.py --futility --verbose lm_f5 >> "$LOG" 2>&1
    say "the futility check after p6 (registered): $FUT"
    [ "$FUT" = STOP ] && { say "no decision-2 variant beat every other arm in p6 -- q6 is NOT run; the user decides what next"; break; }
  fi
done
say "the reading: tools/t232_analysis.py lm_p6 lm_q6"
.venv/bin/python3 tools/t232_analysis.py lm_p6 lm_q6 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T236 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
