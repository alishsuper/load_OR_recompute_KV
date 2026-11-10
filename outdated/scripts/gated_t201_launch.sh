#!/bin/bash
# T201 LAUNCHER (2026-10-26; the user, offered three ways to make the results stronger: "Add all three") -- one rule, every fix on, on the
# rows each fix touched and one no-change check: Qwen2.5 busy (c6 / d6), Llama-2 under the trace (v5 / w5), Llama-2 with another job on
# the SSD (x5 / y5), Llama-3 with another job on the SSD (a6 / b6); each cell its base design's runner (scripts/t201_one_rule_<cell>.sh).
# Predecessor: T200 (waits for its FINISHED marker; never two chain gates at once). T200's 0.1 s cap on the read's fixed cost rides in
# every rule arm only if T200 CONFIRMED its bar 1 (registered before any arm, docs/notes/t201_one_rule_2026-10-26.md): this launcher
# reads T200's verdict line from logs/t200_launch.log and exports RLKV_T201_T0MAX. No serving-path change.
#
# NOT NAMED t201_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t201_launch.log
RUNNER=scripts/t201_one_rule_busyq.sh   # the gate's name; each session runs its cell's runner
say() { echo "$(date '+%m-%d %H:%M:%S') [t201] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T201 NOT RUN: $1 ===" >> "$LOG"; echo "T201_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T200's FINISHED marker (the user, 10-26: T199, T200, T201 in that order)"
until grep -qE "=== T200 (FINISHED|NOT RUN)" logs/t200_launch.log 2>/dev/null; do sleep 60; done
say "T200 ended: $(grep -E '=== T200 (FINISHED|NOT RUN)' logs/t200_launch.log | tail -1)"
# T201: T200's cap rides only if T200 CONFIRMED its bar 1 (registered before any arm)
V1=$(grep -E "^VERDICT \(1\) the rule follows the drive back" logs/t200_launch.log 2>/dev/null | tail -1)
if echo "$V1" | grep -q ": CONFIRMS$"; then export RLKV_T201_T0MAX="RLKV_SCHED_READ_T0_MAX=0.1"; else export RLKV_T201_T0MAX=""; fi
say "T200's verdict (1) ${V1##*: } -> T200's 0.1 s cap in T201's rule arms: ${RLKV_T201_T0MAX:-off}"
AC=$(.venv/bin/python3 -c "import sys; sys.path.insert(0, 'tools'); import t175_analysis as T; print(T.answer_check()[0])" 2>>"$LOG")   # T178's: loaded KV answers right
[ "$AC" = CORRECT ] || stop "T175's answer check on Llama-3 reads ${AC:-nothing}, not CORRECT -- no Llama-3 arm runs"
say "T175's answer check on Llama-3: CORRECT"
HELD=0
while [ -f logs/T201_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T201_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T201 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800 mcconv1500l hiloc4800L hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for C in busyq trace sharedl shared3; do [ -f "scripts/t201_one_rule_$C.sh" ] || stop "scripts/t201_one_rule_$C.sh is not on the tree"; done
[ -f tools/t201_analysis.py ] || stop "tools/t201_analysis.py is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
grep -q "RLKV_SCHED_READ_AFFINE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "T195's read fix is not on the tree"
for K in RLKV_SCHED_CPU_BEYOND_GPU RLKV_SCHED_READ_AFFINE RLKV_SCHED_READ_T0_MAX RLKV_SCHED_PROBE_LAST; do grep -q "$K" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "$K is not on the tree"; done
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_c6qn_s8b4 lm_c6qz_s8b4 lm_c6qa_s8b4 lm_d6qn_s8b4 lm_d6qz_s8b4 lm_d6qa_s8b4 lm_v5ln_mc lm_v5lz_mc lm_v5la_mc lm_w5ln_mc lm_w5lz_mc lm_w5la_mc lm_x5ln_s8b4 lm_x5lz_s8b4 lm_y5ln_s8b4 lm_y5lz_s8b4 lm_a6tn_s8b4 lm_a6ta_s8b4 lm_a6tz_s8b4 lm_b6tn_s8b4 lm_b6ta_s8b4 lm_b6tz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T201_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T201_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T201 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t201 one rule, every fix on (four cells)" > logs/ARM_ALERT
  echo "=== T201 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t201_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; one rule, every fix on: busyq c6 / d6, trace v5 / w5, sharedl x5 / y5, shared3 a6 / b6"
RC_ALL=0
for SESSION in "busyq qwen c6 forward" "busyq qwen d6 reverse" "trace llama v5 forward" "trace llama w5 reverse" "sharedl llama x5 forward" "sharedl llama y5 reverse" "shared3 llama3 a6 forward" "shared3 llama3 b6 reverse"; do
  set -- $SESSION; CELL=$1; PHASE=$2; SFX=$3; ORDER=$4; RUNNER=scripts/t201_one_rule_$CELL.sh
  [ -f logs/T201_HOLD ] && { say "logs/T201_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "every cell: tools/t201_analysis.py --all"
.venv/bin/python3 tools/t201_analysis.py --all >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T201 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
