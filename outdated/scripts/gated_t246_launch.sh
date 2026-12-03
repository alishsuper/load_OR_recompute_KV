#!/bin/bash
# T246 LAUNCHER (2026-11-12; Mistral-7B-v0.3 in the heavy-writer setting) -- scripts/t246_heavy_writer_mistral.sh.
# No serving-path change. Started by hand; it ALWAYS holds itself (logs/T246_HOLD at arming unless logs/T246_GO exists): the user,
# 11-12, "don't run those three sessions yet, we should discuss tomorrow morning first" -- the pilot arm included.
#   the pilot (decision 1 alone, one arm):  RLKV_T246_SESSIONS="mistral n3 forward" RLKV_T246_KINDS=x bash scripts/gated_t246_launch.sh
#   the run (six arms, three sessions):     bash scripts/gated_t246_launch.sh      -- it fits the estimate's constants from the pilot
# (tools/analyze_heavy_writer_mistral.py --offc) and refuses to start the estimate arm without them. Not in the watchdog's list.
#
# NOT NAMED t246_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t246_launch.log
RUNNER=scripts/t246_heavy_writer_mistral.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t246] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T246 NOT RUN: $1 ===" >> "$LOG"; echo "T246_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T246_GO exists
[ -f logs/T246_GO ] || touch logs/T246_HOLD
say "armed; waiting on logs/T246_HOLD if present; sessions ${RLKV_T246_SESSIONS:-the default}"
HELD=0
while [ -f logs/T246_HOLD ]; do
  [ "$HELD" = 0 ] && say "logs/T246_HOLD present -- waiting; remove the hold to proceed"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T246 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800MiL; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t246_heavy_writer_mistral.sh ] || stop "scripts/t246_heavy_writer_mistral.sh is not on the tree"
[ -f tools/analyze_heavy_writer_mistral.py ] || stop "the reader is not on the tree"
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q "PREFETCH RATE RULE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the throughput rule (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ "$(ls $HOME/.cache/huggingface/hub/models--mistralai--Mistral-7B-Instruct-v0.3/snapshots/*/model-0000[123]-of-00003.safetensors 2>/dev/null | wc -l)" = 3 ] || stop "Mistral-7B-v0.3's three weight shards are not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q "PREFETCH CPU ROOM ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the CPU-room check (T212) is not on the tree"
# session names must be unused ON THIS DRIVE: tools/arm_banked.sh skips a cell whose file exists (T150's p1/p2 hit T97's, 10-11)
IFS="|" read -r -a SESSIONS0 <<< "${RLKV_T246_SESSIONS:-mistral f3 forward|mistral k3 reverse|mistral m3 forward}"
for A in $(for S in "${SESSIONS0[@]}"; do set -- $S; for K in ${RLKV_T246_KINDS:-n a e x q j}; do echo lm_${2}m${K}_s16b4; done; done); do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T246_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T246_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T246 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t246" > logs/ARM_ALERT
  echo "=== T246 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t246_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions ${RLKV_T246_SESSIONS:-mistral f3 forward|mistral k3 reverse|mistral m3 forward}; the registration: docs/notes/t246_heavy_writer_mistral_2026-11-12.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
case " ${RLKV_T246_KINDS:-n a e x q j} " in *" e "*)      # the estimate arm runs only on constants fitted from the pilot (registered)
  if [ -z "${RLKV_T246_OFF_C:-}" ]; then
    OFFC=$(.venv/bin/python3 tools/analyze_heavy_writer_mistral.py --offc 2>> "$LOG" | tail -1)
    case "$OFFC" in RLKV_SCHED_OFFLINE_P_US=*) export RLKV_T246_OFF_C="$OFFC"; say "the estimate's constants from the pilot: $OFFC";;
      *) stop "the estimate's constants could not be fitted from the pilot (lm_n3mx_s16b4): run the pilot first";; esac
  fi;; esac
export RLKV_T246_KINDS RLKV_T246_OFF_C
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T246_SESSIONS:-mistral f3 forward|mistral k3 reverse|mistral m3 forward}"; NS=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t246_heavy_writer_mistral.sh
  [ -f logs/T246_HOLD ] && { say "logs/T246_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC"
  [ "$RC" = "0" ] || RC_ALL=$RC
  NS=$((NS+1))
  if [ "$NS" = 1 ] && [ "${#SESSIONS[@]}" -gt 1 ]; then      # the registered futility check, after session one only
    .venv/bin/python3 tools/analyze_heavy_writer_mistral.py --futility "lm_$SFX" >> "$LOG" 2>&1; FU=$?
    [ "$FU" = 3 ] && { say "FUTILITY after $SFX: decision 1 is behind always-recompute beyond the noise -- the run stops here (registered)"; break; }
  fi
done
say "the reading: tools/analyze_heavy_writer_mistral.py"
.venv/bin/python3 tools/analyze_heavy_writer_mistral.py $(for SESSION in "${SESSIONS[@]}"; do set -- $SESSION; echo "lm_$2"; done) >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T246 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
