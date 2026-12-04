#!/bin/bash
# T226 LAUNCHER (2026-11-05; the re-run of T221's gated arm lm_t8tg_s16b4, ended at 900 requests by the effect gate's 1,000 ceiling;
# the user, 11-05: "Go" to the shared-host ceiling of 2,000 and the re-run) -- scripts/t221_shared_room.sh llama3 t8 reverse with
# RLKV_T155_CELLS="tg_s16b4": the one cell, T221's env verbatim. No serving-path change. Predecessor: T225's FINISHED marker (Q). The
# failed run's serve, co-tenant and chain logs are kept under a .failed1 suffix before the runner rewrites them.
#
# NOT NAMED t226_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t226_launch.log
RUNNER=scripts/t221_shared_room.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t226] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T226 NOT RUN: $1 ===" >> "$LOG"; echo "T226_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T225; PREDLOG=logs/t225_launch.log
say "armed; waiting for $PRED's FINISHED marker (the user, 11-05: re-run T221's gated arm); the cell tg_s16b4 of session t8"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T226_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T226_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T226 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t221_shared_room.sh ] || stop "scripts/t221_shared_room.sh is not on the tree"
[ -f tools/t221_analysis.py ] && [ -f tools/analyze_both_decisions_shared_host.py ] || stop "the readers are not on the tree"
grep -q "P_BAND_SHARED = (100, 2000)" tools/effect_gate.py || stop "the shared-host ceiling is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_t8tg_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T226_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the cell is already banked (logs/T226_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T226 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t226" > logs/ARM_ALERT
  echo "=== T226 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t226_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; keeping the failed run's logs, then the cell tg_s16b4 of session t8"
for f in logs/serve_lmcache_lm_t8tg_s16b4.log logs/cotenant_lm_t8tg_s16b4.log logs/t221_shared_room_t8llama3_chain.log logs/pagecache_evictor_lm_t8tg_s16b4.log; do
  [ -f "$f" ] && [ ! -f "$f.failed1" ] && cp -p "$f" "$f.failed1"
done
RC_ALL=0
if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT before the cell -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1
else
  RLKV_T155_CELLS="tg_s16b4" bash "$RUNNER" llama3 t8 reverse; RC_ALL=$?
  say "the cell: runner exit $RC_ALL"
fi
say "the readings: tools/t221_analysis.py lm_t8, tools/analyze_both_decisions_shared_host.py lm_s8 lm_t8"
.venv/bin/python3 tools/t221_analysis.py lm_t8 >> "$LOG" 2>&1 || say "T221's analysis did not complete"
.venv/bin/python3 tools/analyze_both_decisions_shared_host.py lm_s8 lm_t8 >> "$LOG" 2>&1 || say "T220's analysis did not complete"
echo "=== T226 FINISHED (runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
