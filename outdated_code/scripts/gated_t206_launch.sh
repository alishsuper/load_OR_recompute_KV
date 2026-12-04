#!/bin/bash
# T206 LAUNCHER (2026-10-30; the user: "can we launch it tonight? i will let you know when") -- the probe keyed on the drive's own
# counters, every fix and the probe, on the two shared-drive rows: Llama-3 (T195's design) and Llama-2 (T192's design). The rule change
# (lmcache_hook/rlkv_sched_rule.py: RLKV_SCHED_DEVICE and the sampler, the RLKV-DEV line) is on main with the hook's full suite before this
# runs. Predecessor: T205 (waits for its FINISHED marker). Then the quiet point, the gate with its responder, and four sessions: shared3
# llama3 z6 (forward), b7 (reverse); sharedl llama c7 (forward), d7 (reverse). Started on the user's word.
#
# NOT NAMED t206_launch.sh: tools/mid_run_commit_guard.sh reads `bash scripts/t[0-9]...sh` as a live multi-arm runner.
MAIN=$(cd "$(dirname "$0")/.." && pwd)
LOG=$MAIN/logs/t206_launch.log
RUNNER=scripts/t206_dev_probe_shared3.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t206] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T206 NOT RUN: $1 ===" >> "$LOG"; echo "T206_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01N9i2BZ7t1cFk7X94aHY28Q"
say "armed; waiting for T205's FINISHED marker (the user, 10-30: \"can we launch it tonight? i will let you know when\")"
until grep -qE "=== T205 (FINISHED|NOT RUN)" logs/t205_launch.log 2>/dev/null; do sleep 60; done
say "T205 ended: $(grep -E '=== T205 (FINISHED|NOT RUN)' logs/t205_launch.log | tail -1)"
HELD=0
while [ -f logs/T206_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T206_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T206 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for C in shared3 sharedl; do [ -f "scripts/t206_dev_probe_$C.sh" ] || stop "scripts/t206_dev_probe_$C.sh is not on the tree"; done
[ -f tools/t206_analysis.py ] || stop "tools/t206_analysis.py is not on the tree"
grep -q "nvme1n1" /proc/diskstats || stop "/proc/diskstats does not list nvme1n1 (the tier device the sampler reads)"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
[ -f lmcache_hook/rlkv_fused_copy.py ] || stop "the fused-copy fix (T163) is not on the tree"
for K in RLKV_SCHED_CPU_BEYOND_GPU RLKV_SCHED_READ_AFFINE RLKV_SCHED_READ_SLOPE RLKV_SCHED_READ_AFFINE_N RLKV_SCHED_DEVICE "RLKV-DEV dev=" "KEYED ON THE DEVICE"; do grep -q "$K" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "$K is not on the tree"; done
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in lm_z6tn_s8b4 lm_z6ta_s8b4 lm_z6tz_s8b4 lm_b7tn_s8b4 lm_b7ta_s8b4 lm_b7tz_s8b4 lm_c7ln_s8b4 lm_c7lz_s8b4 lm_d7ln_s8b4 lm_d7lz_s8b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T206_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T206_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T206 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t206 the probe keyed on the device (shared3 z6 / b7, sharedl c7 / d7)" > logs/ARM_ALERT
  echo "=== T206 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t206_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; the probe keyed on the device, every fix and the probe: shared3 z6 (forward), b7 (reverse); sharedl c7 (forward), d7 (reverse)"
RC_ALL=0
for SESSION in "shared3 llama3 z6 forward" "shared3 llama3 b7 reverse" "sharedl llama c7 forward" "sharedl llama d7 reverse"; do
  set -- $SESSION; CELL=$1; PHASE=$2; SFX=$3; ORDER=$4; RUNNER=scripts/t206_dev_probe_$CELL.sh
  [ -f logs/T206_HOLD ] && { say "logs/T206_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "every cell: tools/t206_analysis.py --all"
.venv/bin/python3 tools/t206_analysis.py --all >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T206 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
