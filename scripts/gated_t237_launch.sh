#!/bin/bash
# T237 (H31) LAUNCHER (2026-11-08; P2's nine arms on Llama-3.1-8B at up to 32: the user, "yes to llama-3.1 at 32") -- scripts/t237_llama31_at32.sh.
# Predecessor: T236's FINISHED marker (Qwen3-14B's second session). No pilot: the estimate keeps Llama-3's constants (L31's rule). Sessions m8
# (forward) then p8 (reverse); the registered futility check after m8 (tools/analysis/t237_analysis.py --futility lm_m8: STOP skips p8).
# logs/T237_HOLD, if present, pauses the start; created between sessions, it stops the chain.
#
# NOT NAMED t237_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t237_launch.log
RUNNER=scripts/t237_llama31_at32.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t237] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T237 NOT RUN: $1 ===" >> "$LOG"; echo "T237_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T236; PREDLOG=logs/t236_launch.log
say "armed; waiting for $PRED's FINISHED marker, then logs/T237_HOLD if present; no pilot, sessions ${RLKV_T237_SESSIONS:-the default}"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T237_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T237_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T237 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t237_llama31_at32.sh ] || stop "scripts/t237_llama31_at32.sh is not on the tree"
[ -f tools/analysis/t237_analysis.py ] || stop "the reader is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenants/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/run/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_m8vn_s32b4 lm_m8va_s32b4 lm_m8ve_s32b4 lm_m8vz_s32b4 lm_m8vp_s32b4 lm_m8vg_s32b4 lm_m8vc_s32b4 lm_m8vd_s32b4 lm_m8vf_s32b4 lm_p8vn_s32b4 lm_p8va_s32b4 lm_p8ve_s32b4 lm_p8vz_s32b4 lm_p8vp_s32b4 lm_p8vg_s32b4 lm_p8vc_s32b4 lm_p8vd_s32b4 lm_p8vf_s32b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T237_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T237_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T237 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t237" > logs/ARM_ALERT
  echo "=== T237 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson): a RED suite is answered once -- each red module re-run ALONE; if every one passes alone, the
# alert is set aside and the gate runs once more. Any other refusal, a module red alone, or a second refusal stops the chain.
if ! tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t237_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; no pilot (constants from Llama-3, the same architecture; the first arm is the engine smoke); sessions ${RLKV_T237_SESSIONS:-llama31 m8 forward|llama31 p8 reverse}"
RC_ALL=0
# no pilot: Llama-3.1-8B shares Llama-3-8B's architecture and tokenizer, so the estimate keeps Llama-3's constants (the runner's llama31 case)
IFS="|" read -r -a SESSIONS <<< "${RLKV_T237_SESSIONS:-llama31 m8 forward|llama31 p8 reverse}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t237_llama31_at32.sh
  [ -f logs/T237_HOLD ] && { say "logs/T237_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  if [ "$SFX" = m8 ]; then
    # the FUTILITY CHECK (registered for H, carried to P2 and T237 before any arm): every goal-1 bar needs both sessions, so if no decision-2
    # variant (g, c, d, f) beat every other arm by 300 ms in m8, p8 cannot make one CONFIRM -- it is not run
    FUT=$(.venv/bin/python3 tools/analysis/t237_analysis.py --futility lm_m8 2>> "$LOG" | tail -1)
    .venv/bin/python3 tools/analysis/t237_analysis.py --futility --verbose lm_m8 >> "$LOG" 2>&1
    say "the futility check after m8 (registered): $FUT"
    [ "$FUT" = STOP ] && { say "no decision-2 variant beat every other arm in m8 -- p8 is NOT run; the user decides what next"; break; }
  fi
done
say "the reading: tools/analysis/t237_analysis.py lm_m8 lm_p8"
.venv/bin/python3 tools/analysis/t237_analysis.py lm_m8 lm_p8 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T237 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
