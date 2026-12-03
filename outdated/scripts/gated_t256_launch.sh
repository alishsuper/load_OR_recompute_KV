#!/bin/bash
# T256 LAUNCHER (2026-11-15; BC: a busy CPU in place of the busy SSD, Llama-3.1-8B: seven arms n a h e x q j in T241's setting on
# the Crucial, the other job loading 44 of 48 logical CPUs with memory copies from completion 250 to 500 and from 750 to the end,
# writing nothing) -- scripts/t256_busy_cpu_llama31.sh. No serving-path change. The user, 11-15: "the one that we really need now is
# the one when we make cpu busy instead of making ssd busy"; "just make it the task 7, and task 6 will be busy CPU task".
# Predecessor: a NEW T254 FINISHED / NOT RUN marker in logs/t254_launch.log, counted from arming (T254 is running when this is armed;
# its NOT RUN line of 17:21 does not count). Then a quiet box. HELD: it sets logs/T256_HOLD at arming unless logs/T256_GO exists,
# and does not start while logs/T256_HOLD exists unless logs/T256_GO exists (the user's word).
# The chain gate runs unchanged (the Crucial's space, drive gate and the full suite), with the responder for a red suite.
# OTHER USERS: the runner looks for 60 s before every arm; another user's process above 50 % of a CPU sets logs/T256_HOLD and
# logs/ARM_ALERT and ends the session (the CPU job would slow their work; the user's rule: stop and tell).
# AFTER T256 THIS LAUNCHER STARTS NOTHING: it ends with its own marker, touches no other task's hold or go file (T247 stays held),
# starts no other script. T255's launcher (if the user arms it) waits for this marker and its own go file.
# ONE session: lm_b1 (RLKV_T256_SESSION="llama31 b1 forward"). Started by hand only; not in the watchdog's list.
#
# NOT NAMED t256_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t256_launch.log
RUNNER=scripts/t256_busy_cpu_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t256] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T256 NOT RUN: $1 ===" >> "$LOG"; echo "T256_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T256_GO exists
[ -f logs/T256_GO ] || touch logs/T256_HOLD
PRED=T254; PREDLOG=logs/t254_launch.log
marks() { local n; n=$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null); echo "${n:-0}"; }   # a missing file: zero markers
N0=$(marks)
SESSION=${RLKV_T256_SESSION:-llama31 b1 forward}
say "armed; waiting for a NEW $PRED FINISHED / NOT RUN marker ($N0 at arming), then logs/T256_HOLD if present; session $SESSION"
until [ "$(marks)" -gt "$N0" ]; do sleep 60; done
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T256_HOLD ]; do
  [ -f logs/T256_GO ] && { rm -f logs/T256_HOLD; say "logs/T256_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T256_HOLD present -- waiting; logs/T256_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T256_GO ] || stop "logs/T256_GO is absent -- the hold was removed without the user's word"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T256 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t256_busy_cpu_llama31.sh ] || stop "scripts/t256_busy_cpu_llama31.sh is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_preload_cpu_room analyze_busy_cpu cpu_cotenant; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver no longer takes its writer from RLKV_COTENANT_WRITER"
grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the load-every-hit mode (T165) is not on the tree"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# session names must be unused
set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-forward}
[ "$S_PHASE" = llama31 ] && [ -n "$SFX" ] || stop "RLKV_T256_SESSION='$SESSION' is not 'llama31 <suffix> [forward|reverse]'"
for A in $(for K in n a h e x q j; do echo lm_${SFX}v${K}_s16b4; done); do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T256_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T256_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T256 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t256" > logs/ARM_ALERT
  echo "=== T256 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t256_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; session $SESSION; the registration: docs/notes/busy_cpu_2026-11-15.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
if [ -f logs/T256_HOLD ]; then say "logs/T256_HOLD appeared before the session -- not started"
elif [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before the session -- not started: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1
else
  say "session $S_PHASE $SFX: cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC_ALL=$?
  say "session $S_PHASE $SFX: runner exit $RC_ALL"
fi
say "the reading: tools/analyze_busy_cpu.py"
.venv/bin/python3 tools/analyze_busy_cpu.py "lm_$SFX" >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T256 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
