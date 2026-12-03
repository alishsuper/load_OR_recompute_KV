#!/bin/bash
# T238 LAUNCHER (2026-11-10; the fixed-writer pilot: the user, "yes add both bars, six arms, 800 MB/s, go ahead") --
# scripts/t238_fixed_writer_llama31.sh. Only the other job changes (tools/cotenant_phases.sh fixed mode); no serving-path change.
# Predecessor: T236's FINISHED marker (Qwen3-14B, done 11-10 07:58). Sessions r8 (forward) then s8 (reverse); NO futility check (the bar
# is the spread between the two sessions -- it needs both). logs/T238_HOLD between sessions stops the chain. H31 (T237) is deferred by the
# user (its launcher waits on logs/T237_HOLD).
#
# NOT NAMED t238_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t238_launch.log
RUNNER=scripts/t238_fixed_writer_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t238] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T238 NOT RUN: $1 ===" >> "$LOG"; echo "T238_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
PRED=T236; PREDLOG=logs/t236_launch.log
say "armed; waiting for $PRED's FINISHED marker, then logs/T238_HOLD if present; sessions ${RLKV_T238_SESSIONS:-the default}"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T238_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T238_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T238 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t238_fixed_writer_llama31.sh ] || stop "scripts/t238_fixed_writer_llama31.sh is not on the tree"
[ -f tools/analyze_fixed_writer_pilot.py ] || stop "the reader is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T238) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_r8vn_s16b4 lm_r8vz_s16b4 lm_r8vp_s16b4 lm_r8vg_s16b4 lm_r8vd_s16b4 lm_r8vf_s16b4 lm_s8vn_s16b4 lm_s8vz_s16b4 lm_s8vp_s16b4 lm_s8vg_s16b4 lm_s8vd_s16b4 lm_s8vf_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T238_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T238_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T238 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t238" > logs/ARM_ALERT
  echo "=== T238 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t238_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions ${RLKV_T238_SESSIONS:-llama31 r8 forward|llama31 s8 reverse}; the registration: docs/notes/t238_fixed_writer_2026-11-10.md"
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T238_SESSIONS:-llama31 r8 forward|llama31 s8 reverse}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t238_fixed_writer_llama31.sh
  [ -f logs/T238_HOLD ] && { say "logs/T238_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/analyze_fixed_writer_pilot.py lm_r8 lm_s8"
.venv/bin/python3 tools/analyze_fixed_writer_pilot.py lm_r8 lm_s8 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T238 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
