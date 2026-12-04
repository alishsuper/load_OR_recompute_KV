#!/bin/bash
# T258 LAUNCHER (2026-11-16; LS: the load sweep on one SSD, Llama-3.1-8B on the Crucial: four arms n a x s at each of four load levels,
# 0, 1, 2 and 3 other jobs writing 430 GB a start, not paced) -- scripts/t258_load_sweep_llama31.sh. No serving-path change.
# The user, 11-16: "step 13 can be queued after step 9 for Tuesday night run. even we use old SSD, it's allright. so we have the data
# to compare with when we get a new SSD"; "step 10 must be queued, but you can build it anytime you get a chance without impacting
# the current run".
# The user, 11-16 ~09:20: "yeah, let's run step 10 first" -- chose "After 6b, before 8 and 9" (amendment, section 7 of the registration).
# Predecessor (amended 11-16 21:50, section 8): T261's FINISHED / NOT RUN marker in logs/t261_launch.log (one already there counts). WAS: a NEW T260 marker, counted from arming (a missing file counts as zero
# markers) -- so it is armed while T260 has not ended. Then a quiet box. HELD: it sets logs/T258_HOLD at arming unless logs/T258_GO
# exists, and does not start while logs/T258_HOLD exists unless logs/T258_GO exists (the user's word).
# The chain gate runs unchanged (the Crucial's space, drive gate and the full suite), with the responder for a red suite.
# FOUR LEVEL BLOCKS, one session: RLKV_T258_SESSIONS="llama31 ls0 forward 0|llama31 ls1 forward 1|llama31 ls2 forward 2|llama31 ls3
# forward 3" (suffix, order, level); a block is not started if logs/T258_HOLD or logs/ARM_ALERT appeared.
# AFTER T258 THIS LAUNCHER STARTS NOTHING: it ends with its own marker, touches no other task's hold or go file, starts no other
# script. Started by hand only; not in the watchdog's list.
#
# NOT NAMED t258_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t258_launch.log
RUNNER=scripts/t258_load_sweep_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t258] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T258 NOT RUN: $1 ===" >> "$LOG"; echo "T258_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T258_GO exists
[ -f logs/T258_GO ] || touch logs/T258_HOLD
PRED=T261; PREDLOG=logs/t261_launch.log
marks() { local n; n=$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null); echo "${n:-0}"; }   # a missing file: zero markers
N0=$(marks)
SESSIONS_STR=${RLKV_T258_SESSIONS:-llama31 ls0 forward 0|llama31 ls1 forward 1|llama31 ls2 forward 2|llama31 ls3 forward 3}
say "armed; waiting for a NEW $PRED FINISHED / NOT RUN marker ($N0 at arming), then logs/T258_HOLD if present; sessions $SESSIONS_STR"
until [ "$(marks)" -ge 1 ]; do sleep 60; done   # 11-16 21:50: T261 has ended; a marker already there counts
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T258_HOLD ]; do
  [ -f logs/T258_GO ] && { rm -f logs/T258_HOLD; say "logs/T258_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T258_HOLD present -- waiting; logs/T258_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T258_GO ] || stop "logs/T258_GO is absent -- the hold was removed without the user's word"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T258 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t258_load_sweep_llama31.sh ] || stop "scripts/t258_load_sweep_llama31.sh is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 t258_analysis; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH RATE RULE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "decision 2's rate variant (T239) is not on the tree"
# session names must be unused (every arm of every level block)
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-}; S_LEVEL=${4:-}
  [ "$S_PHASE" = llama31 ] && [ -n "$SFX" ] && case "$S_ORDER" in forward|reverse) true;; *) false;; esac && case "$S_LEVEL" in 0|1|2|3) true;; *) false;; esac \
    || stop "a session '$SESSION' is not 'llama31 <suffix> <forward|reverse> <level 0-3>'"
  for A in $(for K in n a x s; do echo lm_${SFX}v${K}_s16b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T258_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T258_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T258 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t258" > logs/ARM_ALERT
  echo "=== T258 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t258_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions $SESSIONS_STR; the registration: docs/notes/t258_load_sweep_2026-11-16.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=$3; S_LEVEL=$4
  if [ -f logs/T258_HOLD ]; then say "logs/T258_HOLD appeared before level $S_LEVEL ($SFX) -- stopping here"; break; fi
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before level $S_LEVEL ($SFX) -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "level $S_LEVEL, session $S_PHASE $SFX: cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER" "$S_LEVEL"; RC=$?
  say "level $S_LEVEL, session $S_PHASE $SFX: runner exit $RC"
  [ "$RC" = 0 ] || RC_ALL=$RC
  systemctl --user reset-failed 2>/dev/null
done
say "the reading: tools/t258_analysis.py"
.venv/bin/python3 tools/t258_analysis.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T258 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
