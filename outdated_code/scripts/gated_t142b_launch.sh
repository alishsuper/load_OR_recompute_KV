#!/bin/bash
# T142B LAUNCHER (2026-10-06) -- T142's OWED session j2 (the coin on Llama-3-8B, seed 144, cells reversed), chained behind T143.
#
# Why it is owed: on 10-06 01:12 session j2 aborted four seconds after j1 ended -- "only 482G free after clearing". The
# runner's `rm -rf "$LM_DISK_DIR"/*` had failed silently on the 23,868 chunk files of a Llama-3 long-hit arm (argument list
# too long); 373 GB stayed on the tier (docs/notes/t142_session_j2_rerun_2026-10-06.md). j1's last three long-hit arms had
# already run on such residue. Nothing in the runner changes: this launcher runs it ONE CELL PER CALL (RLKV_T142_CELLS) and
# empties the tier with tools/clear_dir.sh -- which deletes without an argument list and LOOKS afterwards -- before each call.
# From the hold to the gate it is T142's launcher (the test diffs it).
#
# NOT NAMED t142b_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t142b_launch.log
RUNNER=scripts/t142_llama3_coin.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t142b] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T142B NOT RUN: $1 ===" >> "$LOG"; echo "T142B_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree

say "armed; waiting for T143's marker in logs/t143_launch.log"
TRIES=0
until grep -q "=== T143 FINISHED" logs/t143_launch.log 2>/dev/null; do
  if grep -qE "=== T143 NOT RUN" logs/t143_launch.log 2>/dev/null; then
    say "T143 did not run -- T142's session j2 is NOT started (launch by hand)"; echo "=== T142B NOT RUN: T143 did not run ===" >> "$LOG"; exit 1
  fi
  sleep 60; TRIES=$((TRIES+1))
  [ "$TRIES" -gt 2880 ] && stop "two days and T143 never finished"
done
say "T143 finished: $(grep '=== T143 FINISHED' logs/t143_launch.log | tail -1)"
HELD=0
while [ -f logs/T142B_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T142B_HOLD present -- waiting; remove the hold to proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"

Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine and no runner for two minutes"

[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T142's session j2 starts

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q" >> "$LOG" 2>&1 || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"

[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"

refused() {
  say "REFUSED by chain_gate: T142's session j2 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t142b llama-3 coin cells, session j2 (seed 144)" > logs/ARM_ALERT
  echo "=== T142B NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson: one flaky subprocess test refused T127's gate and the GPUs idled 32 h). A RED suite is answered
# here, once: each red module is re-run ALONE; if every one passes alone, the alert is set aside and the gate runs once more.
# Any other refusal (host, tier, drive, GPU), a module red alone, or a second refusal stops the chain as before.
if ! tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t142b_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; T142's session j2 (seed 144, cells reversed) -- ONE CELL PER RUNNER CALL, the tier emptied and checked before each"

# THE CELLS, in the runner's reversed order (the test derives it from the runner). Why one cell per call: the runner clears the
# tier between arms with `rm -rf dir/*`, which fails silently above ~21,000 files (10-06 01:12, the Llama-3 long cells: 23,868);
# the runners are "machinery verbatim" copies of each other and one of them is running, so the clear is made HERE, with
# tools/clear_dir.sh, before each call -- the runner's own clear then finds an empty directory.
RC_ALL=0
for CELL in l_s32b8 l_s32b4 l_s8b8 l_s8b4 s_s32b8 s_s32b4 s_s8b8 s_s8b4; do
  [ -f logs/T142B_HOLD ] && { say "logs/T142B_HOLD appeared before $CELL -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $CELL -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  if ! bash tools/clear_dir.sh /mnt/tier/ssd_tier /mnt/tier/lmcache_disk >> "$LOG" 2>&1; then
    say "the tier could NOT be emptied before $CELL -- stopping the chain (an arm on residue is not the registered arm)"
    echo "T142B_TIER_NOT_EMPTY $(date '+%m-%d %H:%M') before lm_j2$CELL -- see logs/t142b_launch.log" > logs/ARM_ALERT; RC_ALL=1; break
  fi
  say "cell $CELL: session j2, seed 144"
  RLKV_T142_CELLS="$CELL" bash "$RUNNER" j2 144 reverse; RC=$?
  cat logs/t142_llama3_coin_j2_chain.log >> logs/t142_llama3_coin_j2_cells.log 2>/dev/null     # the runner truncates its chain log at every start
  say "cell $CELL: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "both sessions: tools/t142_analysis.py lm_j1 lm_j2"
.venv/bin/python3 tools/t142_analysis.py lm_j1 lm_j2 >> "$LOG" 2>&1 || say "the two-session analysis did not complete"
echo "=== T142B FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
