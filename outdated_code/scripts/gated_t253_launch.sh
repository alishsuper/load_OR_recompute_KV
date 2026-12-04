#!/bin/bash
# T253 LAUNCHER (2026-11-15; RV: the rate variant of decision 2 beside the heavy writer, Llama-3.1-8B: seven arms n a e x q j s in T241's
# setting, the other job writing 430 GB a start) -- scripts/t253_rate_variant_llama31.sh. No serving-path change. The user, 11-15:
# "ok, write the registration and queue it held". Predecessor: a NEW T247 FINISHED / NOT RUN marker (T247 is the last task of the
# chain of 11-13; no condition on its outcome). HELD: it sets logs/T253_HOLD at arming unless logs/T253_GO exists, and does not start
# while logs/T253_HOLD exists unless logs/T253_GO exists (the user's word; logs/T253_GO releases the hold). Started by hand only.
# Sessions: f4 (forward), u4 (reverse), v4 (forward); ONE session first is RLKV_T253_SESSIONS="llama31 f4 forward" (6 h, 6 TB of
# writes), then the user decides. After session one the registered first look (tools/t253_analysis.py --first-look) may stop the run.
# Not in the watchdog's list.
#
# NOT NAMED t253_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t253_launch.log
RUNNER=scripts/t253_rate_variant_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t253] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T253 NOT RUN: $1 ===" >> "$LOG"; echo "T253_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T253_GO exists
[ -f logs/T253_GO ] || touch logs/T253_HOLD
PRED=T247; PREDLOG=logs/t247_launch.log; N0=$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null)
say "armed; waiting for a NEW $PRED FINISHED / NOT RUN marker ($N0 at arming), then logs/T253_HOLD if present; sessions ${RLKV_T253_SESSIONS:-the default}"
until [ "$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null)" -gt "${N0:-0}" ]; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T253_HOLD ]; do
  [ -f logs/T253_GO ] && { rm -f logs/T253_HOLD; say "logs/T253_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T253_HOLD present -- waiting; logs/T253_GO (the user's word) or removing the hold lets it proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T253 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t253_rate_variant_llama31.sh ] || stop "scripts/t253_rate_variant_llama31.sh is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 t242_analysis analyze_heavy_writer_qwen3 analyze_heavy_writer_mistral t253_analysis; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q "PREFETCH RATE RULE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the throughput rule (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in $(for K in n a e x q j s; do echo lm_f4v${K}_s16b4 lm_u4v${K}_s16b4 lm_v4v${K}_s16b4; done); do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T253_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T253_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T253 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t253" > logs/ARM_ALERT
  echo "=== T253 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t253_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions ${RLKV_T253_SESSIONS:-llama31 f4 forward|llama31 u4 reverse|llama31 v4 forward}; the registration: docs/notes/t253_rate_variant_2026-11-15.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T253_SESSIONS:-llama31 f4 forward|llama31 u4 reverse|llama31 v4 forward}"; NS=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t253_rate_variant_llama31.sh
  [ -f logs/T253_HOLD ] && { say "logs/T253_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  NS=$((NS+1))
  if [ "$NS" = 1 ] && [ "${#SESSIONS[@]}" -gt 1 ]; then      # the registered first look, after session one only (not a result)
    .venv/bin/python3 tools/t253_analysis.py --first-look "lm_$SFX" >> "$LOG" 2>&1; FL=$?
    [ "$FL" = 3 ] && { say "FIRST LOOK after $SFX: the throughput rule is behind decision 1 beyond the noise -- the run stops here; report to the user (registered)"; break; }
  fi
done
say "the reading: tools/t253_analysis.py"
.venv/bin/python3 tools/t253_analysis.py $(for SESSION in "${SESSIONS[@]}"; do set -- $SESSION; echo "lm_$2"; done) >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T253 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
