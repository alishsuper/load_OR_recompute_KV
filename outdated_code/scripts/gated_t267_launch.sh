#!/bin/bash
# T267 LAUNCHER (step 17; the user, 11-18: the fix is tested after T266's session 2, nothing else starts before it): no probe while the
# drive reads busy, a test on LLAMA-3.1-8B -- scripts/t267_no_probe_llama31.sh, one session (np1 forward), three arms of 2,000
# requests (t the fix, s the control, n always recompute). HELD: logs/T267_HOLD unless logs/T267_GO (the user's word).
# Predecessor: T266's two session markers in logs/t266_launch.log. The chain gate runs unchanged. A session is not started if
# logs/T267_HOLD (the launcher's and the runner's) or logs/ARM_ALERT appeared. AFTER T267 THIS LAUNCHER STARTS NOTHING.
#
# NOT NAMED t267_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t267_launch.log
RUNNER=scripts/t267_no_probe_llama31.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t267] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T267 NOT RUN: $1 ===" >> "$LOG"; echo "T267_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8DbkNipmfzb6F1w27E"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T267_GO exists
[ -f logs/T267_GO ] || touch logs/T267_HOLD
PRED=T266; PREDLOG=logs/t266_launch.log
marks() { local n; n=$(grep -cE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" 2>/dev/null); echo "${n:-0}"; }   # a missing file: zero markers
N0=$(marks)
SESSIONS_STR=${RLKV_T267_SESSIONS:-llama31 np1 forward}
say "armed; waiting for $PRED's FINISHED / NOT RUN marker ($N0 at arming; one is enough), then logs/T267_HOLD if present; sessions $SESSIONS_STR"
until [ "$(marks)" -ge 1 ]; do sleep 60; done   # armed by hand after T266's session 2 ended (11-18); the quiet check below is the guard
say "$PRED ended: $(grep -E "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG" | tail -1)"
HELD=0
while [ -f logs/T267_HOLD ]; do
  [ -f logs/T267_GO ] && { rm -f logs/T267_HOLD; say "logs/T267_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T267_HOLD present -- waiting; logs/T267_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T267_GO ] || stop "logs/T267_GO is absent -- the hold was removed without the user's word"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T267 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800 hiloc4800MiL; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t267_no_probe_llama31.sh ] || stop "scripts/t267_no_probe_llama31.sh is not on the tree"
grep -q "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the no-probe switch (T267) is not on the tree"
[ -x tools/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_preload_cpu_room analyze_busy_cpu t260_analysis t261_analysis analyze_changing_load_pilot analyze_changing_load analyze_no_probe_busy_drive cpu_cotenant cotenant_probe; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver no longer takes its writer from RLKV_COTENANT_WRITER"
grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the load-every-hit mode (T165) is not on the tree"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# session names must be unused, and each session a known model
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2
  case "$S_PHASE" in llama31) P=v;; qwen3) P=w;; mistral) P=m;; *) stop "session '$SESSION': the model must be llama31, qwen3 or mistral";; esac
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  for A in $(for K in t s n; do echo lm_${SFX}${P}${K}_s16b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T267_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T267_RESUME to resume)"
  done
done
for M in "models--Qwen--Qwen3-8B" "models--mistralai--Mistral-7B-Instruct-v0.3"; do [ -d "$HOME/.cache/huggingface/hub/$M/snapshots" ] || stop "$M is not in the Hugging Face cache"; done
refused() {
  say "REFUSED by chain_gate: T267 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t267" > logs/ARM_ALERT
  echo "=== T267 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t267_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions $SESSIONS_STR; the registration: docs/notes/no_probe_busy_drive_2026-11-18.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-forward}
  if [ -f logs/T267_HOLD ]; then say "a hold appeared before $S_PHASE $SFX -- stopping here"; break; fi   # T262_HOLD is the runner's (another user's work)
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $S_PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $S_PHASE $SFX: cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC=$?
  say "session $S_PHASE $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
say "the reading: tools/analyze_no_probe_busy_drive.py"
.venv/bin/python3 tools/analyze_no_probe_busy_drive.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T267 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
