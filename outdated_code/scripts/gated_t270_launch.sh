#!/bin/bash
# T270 LAUNCHER (step 12b; registered 11-19, BUILT, NOT QUEUED -- the user: "add recommended task but don't queue it yet"): the rate
# sweep again for decision 1 and the full system with the current code, n x s at 0.35, 0.50 and 0.65 requests/s, open loop --
# scripts/t270_rate_sweep_current_llama31.sh. No serving-path change. Armed by hand on the user's word; held (logs/T270_HOLD) unless
# logs/T270_GO. Sessions: r1 (0.35, forward), r2 (0.50, reverse), r3 (0.65, forward). AFTER T270 THIS LAUNCHER STARTS NOTHING.
#
# NOT NAMED t270_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t270_launch.log
RUNNER=scripts/t270_rate_sweep_current_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t270] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T270 NOT RUN: $1 ===" >> "$LOG"; echo "T270_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8DbkNipmfzb6F1w27E"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T248_GO exists
[ -f logs/T270_GO ] || touch logs/T270_HOLD
PRED=T265; PREDLOG=logs/t265_launch.log; N0=$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null)   # 11-19: the chain T262 -> T265 -> T270 (the user)
say "armed; waiting for a $PRED FINISHED / NOT RUN marker ($N0 at arming; one is enough), then logs/T270_HOLD if present; sessions ${RLKV_T270_SESSIONS:-the default}"
until [ "$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null)" -ge 1 ]; do sleep 60; done   # the chain: after T265 (Mistral) ended
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T270_HOLD ]; do
  [ -f logs/T270_GO ] && { rm -f logs/T270_HOLD; say "logs/T270_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T270_HOLD present -- waiting; logs/T270_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T270_GO ] || stop "logs/T270_GO is absent -- the hold was removed without the user's word"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T270 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t270_rate_sweep_current_llama31.sh ] || stop "scripts/t270_rate_sweep_current_llama31.sh is not on the tree"
grep -q "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the no-probe switch (T267) is not on the tree"
[ -f tools/t270_analysis.py ] || stop "the reader is not on the tree"
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q "PREFETCH RATE RULE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the throughput rule (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
for A in $(for K in n x s; do echo lm_r1v${K}_s16b4 lm_r2v${K}_s16b4 lm_r3v${K}_s16b4; done); do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T270_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T270_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T270 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t270" > logs/ARM_ALERT
  echo "=== T270 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t270_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions ${RLKV_T270_SESSIONS:-llama31 r1 forward 0.35|llama31 r2 reverse 0.50|llama31 r3 forward 0.65}; the registration: docs/notes/t270_rate_sweep_current_2026-11-19.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T270_SESSIONS:-llama31 r1 forward 0.35|llama31 r2 reverse 0.50|llama31 r3 forward 0.65}"; NS=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RATE=$4; RUNNER=scripts/t270_rate_sweep_current_llama31.sh
  [ -f logs/T270_HOLD ] && { say "logs/T270_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER, $RATE requests/s (open loop)"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER" "$RATE"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
done
say "the reading: tools/t270_analysis.py"
.venv/bin/python3 tools/t270_analysis.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T270 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
