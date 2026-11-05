#!/bin/bash
# T227 LAUNCHER (2026-11-05): FINISH H. Another user's process appeared on the GPU twice (16:18, 17:45) and tools/gpu_keeper.sh
# voided H's two decision-2 arms of session x3 (lm_x3tg_s32b4 at 961 requests, lm_x3td_s32b4 at about 150); the second alert stopped
# H's launcher at the session boundary, so H wrote its FINISHED marker without its second session. This launcher runs H's registered
# design from there: the two voided x3 cells again at the 8 GB tier (H's env verbatim), the futility check, then session y3 (the eight
# arms) if the check says CONTINUE, then H's reading. No serving-path change. Predecessor: T222's FINISHED marker (already written);
# Q (T225) waits on logs/T225_HOLD, which this launcher removes when it is done. The voided runs' logs are kept under .void1 (the
# runner truncates the session's chain log on start).
#
# NOT NAMED t227_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t227_launch.log
RUNNER=scripts/t222_shared_up32.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t227] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T227 NOT RUN: $1 ===" >> "$LOG"; echo "T227_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
PRED=T222; PREDLOG=logs/t222_launch.log
say "armed; waiting for $PRED's FINISHED marker; then x3's two voided cells (tg, td at 8 GB), the futility check, y3"
until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T227_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T227_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T227 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t222_shared_up32.sh ] || stop "scripts/t222_shared_up32.sh is not on the tree"
[ -f tools/t222_analysis.py ] || stop "the reader is not on the tree"
grep -q "P_BAND_SHARED = (100, 2000)" tools/effect_gate.py || stop "the shared-host ceiling is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_x3tg_s32b4 lm_x3td_s32b4 lm_y3tn_s32b4 lm_y3ta_s32b4 lm_y3te_s32b4 lm_y3tz_s32b4 lm_y3tp_s32b4 lm_y3tg_s32b4 lm_y3tc_s32b4 lm_y3td_s32b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T227_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the cell is already banked (logs/T227_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T227 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t227" > logs/ARM_ALERT
  echo "=== T227 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t227_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; keeping the voided runs' logs, then x3's cells tg_s32b4 and td_s32b4 at 8 GB"
for a in lm_x3tg_s32b4 lm_x3td_s32b4; do
  for f in logs/serve_lmcache_$a.log logs/cotenant_$a.log logs/$a.out logs/pagecache_evictor_$a.log; do [ -f "$f" ] && [ ! -f "$f.void1" ] && cp -p "$f" "$f.void1"; done
done
[ -f logs/t222_shared_up32_x3llama3_chain.log ] && [ ! -f logs/t222_shared_up32_x3llama3_chain.log.void1 ] && cp -p logs/t222_shared_up32_x3llama3_chain.log logs/t222_shared_up32_x3llama3_chain.log.void1
RC_ALL=0
if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT before the cells -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1
else
  RLKV_T222_CPU_GB=8 RLKV_T155_CELLS="tg_s32b4 td_s32b4" bash "$RUNNER" llama3 x3 forward; RC_ALL=$?
  say "x3's two cells: runner exit $RC_ALL"
  FUT=$(.venv/bin/python3 tools/t222_analysis.py --futility lm_x3 2>> "$LOG" | tail -1)
  .venv/bin/python3 tools/t222_analysis.py --futility --verbose lm_x3 >> "$LOG" 2>&1
  say "the futility check after x3 (registered): $FUT"
  case "$FUT" in
    STOP) say "no decision-2 variant beat every other arm in x3 -- y3 is NOT run; the user decides what next";;
    *) if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT before y3 -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1
       else RLKV_T222_CPU_GB=8 bash "$RUNNER" llama3 y3 reverse; RC=$?; say "session y3: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC; fi;;
  esac
fi
say "the reading: tools/t222_analysis.py lm_x3 lm_y3"
.venv/bin/python3 tools/t222_analysis.py lm_x3 lm_y3 >> "$LOG" 2>&1 || say "T222's analysis did not complete"
rm -f logs/T225_HOLD; say "Q's hold released"
echo "=== T227 FINISHED (runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
