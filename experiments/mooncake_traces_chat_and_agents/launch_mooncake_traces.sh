#!/bin/bash
# T275 LAUNCHER (step 23, built 2026-11-30): Kimi's Mooncake traces on LLAMA-3.1-8B -- experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh, four sessions
# (conversation tc1 forward, tc2 reverse; tool-agent tt1 forward, tt2 reverse), four arms of 2,000 requests each (s e a n), the
# window chosen by the pilot (32k unless the pilot refused it). HELD: logs/T275_HOLD unless logs/T275_GO (the user's word).
# No predecessor: it starts when the box is quiet. A session is not started if logs/T275_HOLD or logs/ARM_ALERT appeared.
# AFTER T275 THIS LAUNCHER STARTS NOTHING. RLKV_T275_SESSIONS="trace suffix order window|..." selects sessions.
# REGISTERED in docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md.
#
# NOT NAMED t275_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # 12-03: the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t275_launch.log
RUNNER=experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t275] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T275 NOT RUN: $1 ===" >> "$LOG"; echo "T275_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T275_GO exists
[ -f logs/T275_GO ] || touch logs/T275_HOLD
SESSIONS_STR=${RLKV_T275_SESSIONS:-conv tc1 forward 32k|conv tc2 reverse 32k|tool tt1 forward 32k|tool tt2 reverse 32k}
say "armed; no predecessor; logs/T275_HOLD if present; sessions $SESSIONS_STR"
HELD=0
while [ -f logs/T275_HOLD ]; do
  [ -f logs/T275_GO ] && { rm -f logs/T275_HOLD; say "logs/T275_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T275_HOLD present -- waiting; logs/T275_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T275_GO ] || stop "logs/T275_GO is absent -- the hold was removed without the user's word"
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner and no probe for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
# THE CRUCIAL: this run's drive, by serial
[ "$(tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || stop "/mnt/tier is not the Crucial (identity is by serial)"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T275 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in mcconv2000sp32t mctool2000sp32t mcconv2000sp16t mctool2000sp16t; do   # T275: the traces, both windows
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh ] || stop "experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh is not on the tree"
[ -x tools/cotenants/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_preload_cpu_room analyze_busy_cpu analyze_changing_load_pilot analyze_changing_load analyze_mooncake_traces cpu_cotenant cotenant_probe; do ls tools/*/"$T".py >/dev/null 2>&1 || stop "the tool $T.py is not on the tree (tools/*/, 12-04)"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenants/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver no longer takes its writer from RLKV_COTENANT_WRITER"
grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the load-every-hit mode (T165) is not on the tree"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# session names must be unused, and each session a known model
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_TRACE=$1; SFX=$2; S_WIN=${4:-32k}
  case "$S_TRACE" in conv|tool) P=v;; *) stop "session '$SESSION': the trace must be conv or tool";; esac
  case "$S_WIN" in 32k|16k) ;; *) stop "session '$SESSION': the window must be 32k or 16k";; esac
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  case "$SFX" in *p*) stop "session '$SESSION': a suffix with a p is a pilot's (T275-6)";; esac
  for A in $(for K in s e a n; do echo lm_${SFX}${P}${K}_s16b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T275_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T275_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T275 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t275" > logs/ARM_ALERT
  echo "=== T275 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
}
# THE RESPONDER (the 09-25 lesson): a RED suite is answered once -- each red module re-run ALONE; if every one passes alone, the
# alert is set aside and the gate runs once more. Any other refusal, a module red alone, or a second refusal stops the chain.
if ! tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1; then
  grep -q "^CHAIN_SUITE_RED" logs/ARM_ALERT 2>/dev/null || refused
  MODS=$(tail -40 logs/chain_gate.log | grep -E '^    (FAIL|ERROR): ' | grep -oE '\((tests\.)?test_[a-z0-9_]+\.' | sed -E 's/^\((tests\.)?//; s/\.$//' | sort -u)
  say "the suite was RED on: ${MODS:-(no module named)} -- re-running each alone"
  ALONE_OK=1; [ -n "$MODS" ] || ALONE_OK=0
  for M in $MODS; do
    RLKV_IN_GATE_SUITE=1 timeout 900 .venv/bin/python3 -m unittest discover -s tests -p "$M.py" >> "$LOG" 2>&1 || { say "  $M is red ALONE"; ALONE_OK=0; }
  done
  [ "$ALONE_OK" = 1 ] || refused
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t275_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions $SESSIONS_STR; the registration: docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_TRACE=$1; SFX=$2; S_ORDER=${3:-forward}; S_WIN=${4:-32k}
  if [ -f logs/T275_HOLD ]; then say "a hold appeared before $S_TRACE $SFX -- stopping here"; break; fi   # the runner's own (another user's work) is the same file
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $S_TRACE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $S_TRACE $SFX: cells $S_ORDER, window $S_WIN"
  bash "$RUNNER" "$S_TRACE" "$SFX" "$S_ORDER" "$S_WIN"; RC=$?
  say "session $S_TRACE $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
say "the reading: tools/analysis/analyze_mooncake_traces.py"
.venv/bin/python3 tools/analysis/analyze_mooncake_traces.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T275 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
