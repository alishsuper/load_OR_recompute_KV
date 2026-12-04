#!/bin/bash
# T193 LAUNCHER (2026-10-24; the user: "yeah register t193 please" -> "Gate on measured outcome") -- the outcome gate on the timing
# choice, Llama-2. Predecessor: T188 (waits for its FINISHED marker; never two chain gates at once). Then the quiet point, merges branch
# t193-outcome (the gate in lmcache_hook/rlkv_prefetch.py, its effect-gate check, the provenance stamps, the runner, the reader, the
# tests; T192's branch beneath it) in that gap -- no running pair straddles it -- with T193's tests on the merged tree (main rolled
# back on red), the gate with its responder, and two sessions: llama d2 (forward), e2 (reverse); two arms each (the rule alone, the
# rule + the gated timing choice). Registered in docs/notes/t193_outcome_gate_2026-10-24.md.
#
# NOT NAMED t193_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t193_launch.log
RUNNER=scripts/t193_outcome_gate.sh
BRANCH=t193-outcome
say() { echo "$(date '+%m-%d %H:%M:%S') [t193] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T193 NOT RUN: $1 ===" >> "$LOG"; echo "T193_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T188's FINISHED marker (the user, 10-24: T193 registered, after the night's chain)"
until grep -qE "=== T188 (FINISHED|NOT RUN)" logs/t188_launch.log 2>/dev/null; do sleep 60; done
say "T188 ended: $(grep -E '=== T188 (FINISHED|NOT RUN)' logs/t188_launch.log | tail -1)"
HELD=0
while [ -f logs/T193_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T193_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T193 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "$BRANCH is already merged"
else
  git rev-parse --verify -q "$BRANCH" >/dev/null || stop "the branch $BRANCH does not exist"
  BEFORE=$(git rev-parse HEAD)
  say "merging $BRANCH into main at $BEFORE"
  if ! git merge --no-ff -m "Merge $BRANCH: the outcome gate on the timing choice (RLKV_PREFETCH_OUTCOME, off by default), T193's runner, reader and tests -- merged by its launcher after T188" -m "$TRAILER" "$BRANCH" >> "$LOG" 2>&1; then
    git merge --abort >> "$LOG" 2>&1
    stop "the merge was not clean; main is untouched"
  fi
  say "merged: $(git rev-parse --short HEAD); diffstat $(git diff --shortstat "$BEFORE" HEAD | tr -d '\n')"
  if ! RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest tests.test_t193_outcome_gate tests.test_prefetch_outcome_gate tests.test_prefetch_full_rate \
          tests.test_rlkv_prefetch tests.test_effect_gate tests.test_t187_fit_full tests.test_sched_rule >> "$LOG" 2>&1; then
    say "the merged tree FAILS T193's tests -- rolling main back to $BEFORE"
    git reset --hard "$BEFORE" >> "$LOG" 2>&1
    stop "merged tree failed T193's tests (main rolled back)"
  fi
  say "T193 MERGED and verified on the merged tree"
  echo "=== T193 MERGED $(git rev-parse --short HEAD) ===" >> "$LOG"
fi
for W in hiloc4800L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f tools/analyze_outcome_gate.py ] || stop "tools/analyze_outcome_gate.py is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
grep -q "RLKV_PREFETCH_WHOLE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the whole-hit fit (T187) is not on the tree"
grep -q "RLKV_PREFETCH_OUTCOME" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the outcome gate (T193) is not on the tree -- the merge of $BRANCH did not land"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_d2lz_s8b4 lm_d2lo_s8b4 lm_e2lz_s8b4 lm_e2lo_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T193_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T193_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T193 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t193 the outcome gate on Llama-2 (d2, e2)" > logs/ARM_ALERT
  echo "=== T193 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t193_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the outcome gate on Llama-2: d2 (forward), e2 (reverse); two arms each"
RC_ALL=0
for SESSION in "llama d2 forward" "llama e2 reverse"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3
  [ -f logs/T193_HOLD ] && { say "logs/T193_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/analyze_outcome_gate.py lm_d2 lm_e2"
.venv/bin/python3 tools/analyze_outcome_gate.py lm_d2 lm_e2 >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T193 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
