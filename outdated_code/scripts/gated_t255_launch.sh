#!/bin/bash
# T255 LAUNCHER (2026-11-15; PR: more CPU memory for preloads, Llama-3.1-8B: x and j at 4 GB of CPU tier a rank, then x and j at
# 8 GB a rank, T241's heavy-writer setting on the Crucial) -- scripts/t255_preload_room_llama31.sh. No serving-path change.
# BUILT AND HELD. The user, 11-15: "please add it after the task 5"; then "just make it the task 7, and task 6 will be busy CPU
# task" -- so its predecessor is the busy-CPU run (T256): a NEW T256 FINISHED / NOT RUN marker in logs/t256_launch.log, counted from
# arming (a missing file counts as zero markers). Then a quiet box. HELD: it sets logs/T255_HOLD at arming unless logs/T255_GO
# exists, and does not start while logs/T255_HOLD exists unless logs/T255_GO exists (the user's word).
# The chain gate runs unchanged (the Crucial's space, drive gate and the full suite), with the responder for a red suite.
# AFTER T255 NOTHING STARTS: this launcher ends with its own marker, touches no other task's hold or go file, starts no other
# script, and no other launcher waits for its marker.
# ONE session: the 4 GB arms are lm_t1, the 8 GB arms lm_t2 (RLKV_T255_SESSION="llama31 t1 t2 forward"). Started by hand only; not in
# the watchdog's list.
#
# NOT NAMED t255_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t255_launch.log
RUNNER=scripts/t255_preload_room_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t255] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T255 NOT RUN: $1 ===" >> "$LOG"; echo "T255_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T255_GO exists
[ -f logs/T255_GO ] || touch logs/T255_HOLD
PRED=T256; PREDLOG=logs/t256_launch.log
marks() { local n; n=$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null); echo "${n:-0}"; }   # a missing file: zero markers
N0=$(marks)
SESSION=${RLKV_T255_SESSION:-llama31 t1 t2 forward}
say "armed; waiting for a NEW $PRED FINISHED / NOT RUN marker ($N0 at arming), then logs/T255_HOLD if present; session $SESSION"
until [ "$(marks)" -ge 1 ]; do sleep 60; done   # 11-16 21:45: T256 ended at 07:18; a marker already there counts (started by hand, the user)
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T255_HOLD ]; do
  [ -f logs/T255_GO ] && { rm -f logs/T255_HOLD; say "logs/T255_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T255_HOLD present -- waiting; logs/T255_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T255_GO ] || stop "logs/T255_GO is absent -- the hold was removed without the user's word"
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner and no probe for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
# THE CRUCIAL: this run's drive, by serial
[ "$(tools/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || stop "/mnt/tier is not the Crucial (identity is by serial)"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T255 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t255_preload_room_llama31.sh ] || stop "scripts/t255_preload_room_llama31.sh is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_preload_cpu_room; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "pinned at most %.1f GB of the %.0f GB tier" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the preload banner no longer states the pinned cap (the runner's preflight and the reader ask for it)"
# session names must be unused
set -- $SESSION; S_PHASE=$1; S4=$2; S8=$3; S_ORDER=${4:-forward}
[ "$S_PHASE" = llama31 ] && [ -n "$S4" ] && [ -n "$S8" ] && [ "$S4" != "$S8" ] || stop "RLKV_T255_SESSION='$SESSION' is not 'llama31 <suffix of the 4 GB arms> <suffix of the 8 GB arms> [forward|reverse]'"
for A in lm_${S4}vx_s16b4 lm_${S4}vj_s16b4 lm_${S8}vx_s16b4 lm_${S8}vj_s16b4; do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T255_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T255_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T255 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t255" > logs/ARM_ALERT
  echo "=== T255 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t255_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; session $SESSION; the registration: docs/notes/t255_preload_room_2026-11-15.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
if [ -f logs/T255_HOLD ]; then say "logs/T255_HOLD appeared before the session -- not started"
elif [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before the session -- not started: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1
else
  say "session $S_PHASE $S4 (4 GB a rank) $S8 (8 GB a rank): cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$S4" "$S8" "$S_ORDER"; RC_ALL=$?
  say "session $S_PHASE $S4 $S8: runner exit $RC_ALL"
fi
say "the reading: tools/analyze_preload_cpu_room.py"
.venv/bin/python3 tools/analyze_preload_cpu_room.py "lm_$S4" "lm_$S8" >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T255 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
