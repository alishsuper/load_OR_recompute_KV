#!/bin/bash
# T176 LAUNCHER (2026-10-18; the user: "i still want that" -- Llama-3's full five-term table, slide 4.2). Predecessor: T175 (waits
# for its FINISHED marker; never two chain gates at once) -- and T176 runs ONLY if T175's answer check on Llama-3 reads CORRECT.
# The quiet point, the gate with its responder, then six sessions: part A (the SSD cells) e9, f9; part B (the CPU load) e9, f9;
# part C (the GPU hit) e9, f9. Registered in docs/notes/t176_llama3_five_terms_2026-10-18.md.
#
# NOT NAMED t176_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t176_launch.log
RUNNER=scripts/t176_llama3_ssd.sh; RUNNER_T=scripts/t176_llama3_terms.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t176] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T176 NOT RUN: $1 ===" >> "$LOG"; echo "T176_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
say "armed; waiting for T175's FINISHED marker"
until grep -qE "=== T175 (FINISHED|NOT RUN)" logs/t175_launch.log 2>/dev/null; do sleep 60; done
say "T175 ended: $(grep -E '=== T175 (FINISHED|NOT RUN)' logs/t175_launch.log | tail -1)"
AC=$(.venv/bin/python3 -c "import sys; sys.path.insert(0, 'tools'); import t175_analysis as T; print(T.answer_check()[0])" 2>>"$LOG")
[ "$AC" = CORRECT ] || stop "T175's answer check on Llama-3 reads ${AC:-nothing}, not CORRECT -- no Llama-3 arm runs"
say "T175's answer check on Llama-3: CORRECT"
HELD=0
while [ -f logs/T176_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T176_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T176 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800T3G hiloc4800T3Gh50 hiloc4800T3Gh10; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f "$RUNNER_T" ] && bash -n "$RUNNER_T" || stop "$RUNNER_T is not on the tree or does not parse"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in $(for S in e9 f9; do for C in t_s0b4 t_s1b4 t_s32b4 t_s32b8 tc_s0b4 tc_s1b4 tc_s8b4 tc_s32b4 tc_s32b8 tg_s0b4 tg_s1b4 tg_s8b4 tg_s32b4 tg_s32b8; do echo lm_$S$C; done; done); do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T176_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T176_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T176 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t176 Llama-3's five terms (e9, f9)" > logs/ARM_ALERT
  echo "=== T176 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t176_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; Llama-3's five terms: part A (ssd), B (cpu), C (gpu), sessions e9 (661, forward), f9 (662, reverse)"
RC_ALL=0
for SESSION in "ssd e9 661 forward" "ssd f9 662 reverse" "cpu e9 661 forward" "cpu f9 662 reverse" "gpu e9 661 forward" "gpu f9 662 reverse"; do
  set -- $SESSION; PART=$1; SFX=$2; SEED=$3; ORDER=$4; PHASE=llama3
  [ -f logs/T176_HOLD ] && { say "logs/T176_HOLD appeared before $PART $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PART $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PART $SFX: seed $SEED, cells $ORDER"
  if [ "$PART" = ssd ]; then bash "$RUNNER" "$PHASE" "$SFX" "$SEED" "$ORDER"; RC=$?; else bash "$RUNNER_T" "$PHASE" "$PART" "$SFX" "$SEED" "$ORDER"; RC=$?; fi
  say "session $PART $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "all sessions: tools/t176_analysis.py lm_e9 lm_f9"
.venv/bin/python3 tools/t176_analysis.py lm_e9 lm_f9 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T176 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
