#!/bin/bash
# T257 LAUNCHER (2026-11-15; K3: the rate variant of decision 2 on the second SSD, the Kingston, Llama-3.1-8B: four arms x q j s in
# T254's setting, the other job writing 430 GB a start) -- scripts/t257_kingston_rate_variant_llama31.sh. No serving-path change.
# The user, 11-15, of T254's result on the Kingston (the current decision 2 0.81 s behind preloading every hit): "can we show the
# results if it was drive rate?" -- "yes" to a four-policy Kingston session, held until the user gives a time window.
# NOTHING GOES BEFORE IT: it starts when it is armed -- after logs/T257_HOLD (set at arming unless logs/T257_GO exists; logs/T257_GO
# is the user's word and releases it), the window, a quiet box and the chain gate. Armed BY HAND ONLY, when no other run is going.
#
# THE KINGSTON IS THE BOX'S SYSTEM DISK (/ and every user's home), so beyond the hold:
#   * RLKV_T257_WINDOW="YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM" is the time the OTHER USERS agreed to. Unset or malformed: refused. Not
#     open yet: it waits. Closed, or too short for one arm: refused. The runner starts no arm that cannot end inside it.
#   * / must have 650 GB free once the run's own scratch is counted as reclaimable (550 GB an arm + the 100 GB floor the runner's
#     guard keeps). This launcher deletes nothing.
#   * the Kingston's SMART must show critical warning 0.
# The chain gate runs unchanged: its tier-space step and its drive gate read the CRUCIAL (/mnt/tier), which this run does not use --
# not applicable, kept because a gate that is skipped is a gate that passes.
# AFTER T257 NOTHING STARTS: this launcher ends with its own marker, touches no other task's hold or go file, starts no other
# script, and no other launcher waits for its marker.
# ONE session: o2 (forward: x q j s). Not in the watchdog's list.
#
# NOT NAMED t257_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t257_launch.log
RUNNER=scripts/t257_kingston_rate_variant_llama31.sh
K2_ROOT=/home/alisher/kingston_tier
say() { echo "$(date '+%m-%d %H:%M:%S') [t257] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T257 NOT RUN: $1 ===" >> "$LOG"; echo "T257_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8A5f47E54J4T2zFvgW"
window() { # OPEN, EARLY, CLOSED or BAD -- the runner's k2_window, word for word
  local W=${RLKV_T257_WINDOW:-} A B NOW; [ -n "$W" ] || { echo BAD; return 1; }
  A=$(date -d "${W%%|*}" +%s 2>/dev/null); B=$(date -d "${W##*|}" +%s 2>/dev/null); NOW=${K2_NOW:-$(date +%s)}
  case "$W" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" "[0-9][0-9]:[0-9][0-9]"|"[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]" "[0-9][0-9]:[0-9][0-9]) ;; *) echo BAD; return 1;; esac   # the registered form only: date -d would read almost anything
  [ -n "$A" ] && [ -n "$B" ] && [ "$B" -gt "$A" ] || { echo BAD; return 1; }
  [ "$NOW" -ge "$A" ] || { echo EARLY; return 1; }
  [ $((NOW + ${1:-0} * 60)) -le "$B" ] || { echo CLOSED; return 1; }
  echo OPEN; }
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T257_GO exists
[ -f logs/T257_GO ] || touch logs/T257_HOLD
[ "$(window 60)" = BAD ] && stop "RLKV_T257_WINDOW='${RLKV_T257_WINDOW:-}' is unset or malformed -- the window is the time the other users agreed to (\"YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM\")"
say "armed (nothing goes before it); logs/T257_HOLD if present, then the window ${RLKV_T257_WINDOW}, a quiet box and the chain gate; sessions ${RLKV_T257_SESSIONS:-the default (one: o2)}"
HELD=0
while [ -f logs/T257_HOLD ]; do
  [ -f logs/T257_GO ] && { rm -f logs/T257_HOLD; say "logs/T257_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T257_HOLD present -- waiting; logs/T257_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T257_GO ] || stop "logs/T257_GO is absent -- the hold was removed without the user's word"
SAID=0
while [ "$(window 60)" = EARLY ]; do [ "$SAID" = 0 ] && say "the window ${RLKV_T257_WINDOW} is not open yet -- waiting"; SAID=1; sleep 60; done
[ "$(window 60)" = OPEN ] || stop "the window ${RLKV_T257_WINDOW} is $(window 60) -- not started"
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner and no probe for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
# THE KINGSTON: identity by serial, space, SMART -- nothing is deleted here
[ ! -L "$K2_ROOT" ] || stop "$K2_ROOT is a symlink"
[ "$(tools/tier_ident.sh "$K2_ROOT/ssd_tier" 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = kingston ] || stop "$K2_ROOT is not on the Kingston (identity is by serial)"
KFREE=$(df -BG --output=avail "$(dirname "$K2_ROOT")" | tail -1 | tr -dc 0-9); KRES=$(du -sBG "$K2_ROOT" 2>/dev/null | cut -f1 | tr -dc 0-9)
[ $(( ${KFREE:-0} + ${KRES:-0} )) -ge 650 ] || stop "/ has ${KFREE}G free + ${KRES:-0}G of this run's own scratch = $(( ${KFREE:-0} + ${KRES:-0} ))G, need >= 650G (nothing is deleted here)"
KDEV=$(tools/tier_ident.sh "$K2_ROOT/ssd_tier" 2>/dev/null | sed -n 's/^TIER_DEVICE=//p'); KPK=$(lsblk -no PKNAME "$KDEV" 2>/dev/null | head -1 | tr -d ' ')
KCW=$(sudo -n /usr/sbin/nvme smart-log "/dev/${KPK:-none}" 2>/dev/null | awk -F: '/^critical_warning/{gsub(/[ \t]/,"",$2); print $2}')
[ "$KCW" = 0 ] || stop "the Kingston's SMART critical warning reads '${KCW:-unreadable}' (want 0)"
say "the Kingston: /dev/$KPK, ${KFREE}G free + ${KRES:-0}G own scratch, critical warning 0, window ${RLKV_T257_WINDOW}"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T257 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t257_kingston_rate_variant_llama31.sh ] || stop "scripts/t257_kingston_rate_variant_llama31.sh is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 t242_analysis analyze_heavy_writer_qwen3 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd t257_analysis; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
# session names must be unused ON ANY DRIVE: a Kingston result must never share a name with a Crucial one
for A in $(for K in x q j s; do echo lm_o2v${K}_s16b4; done); do
  [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T257_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T257_RESUME to resume)"
done
refused() {
  say "REFUSED by chain_gate: T257 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t257" > logs/ARM_ALERT
  echo "=== T257 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t257_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
[ "$(window 60)" = OPEN ] || stop "the window ${RLKV_T257_WINDOW} is $(window 60) after the gate -- not started"
say "gate passed; sessions ${RLKV_T257_SESSIONS:-llama31 o2 forward}; the registration: docs/notes/t257_kingston_rate_variant_2026-11-15.md"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
IFS="|" read -r -a SESSIONS <<< "${RLKV_T257_SESSIONS:-llama31 o2 forward}"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; PHASE=$1; SFX=$2; ORDER=$3; RUNNER=scripts/t257_kingston_rate_variant_llama31.sh
  [ -f logs/T257_HOLD ] && { say "logs/T257_HOLD appeared before $PHASE $SFX -- stopping the chain here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  [ "$(window 60)" = OPEN ] || { say "the window ${RLKV_T257_WINDOW} is $(window 60) before $PHASE $SFX -- stopping the chain here"; break; }
  say "session $PHASE $SFX: cells $ORDER"
  bash "$RUNNER" "$PHASE" "$SFX" "$ORDER"; RC=$?
  say "session $PHASE $SFX: runner exit $RC$( [ "$RC" = 5 ] && echo ' (the window closed before every arm ran)' )"
  [ "$RC" = "0" ] || RC_ALL=$RC
  [ "$RC" = 5 ] && break
done
say "the reading: tools/t257_analysis.py"
.venv/bin/python3 tools/t257_analysis.py $(for SESSION in "${SESSIONS[@]}"; do set -- $SESSION; echo "lm_$2"; done) >> "$LOG" 2>&1 || say "the analysis did not complete"
say "the Kingston after the run: $(df -BG --output=avail "$(dirname "$K2_ROOT")" | tail -1 | tr -dc 0-9)G free, $(du -sBG "$K2_ROOT" 2>/dev/null | cut -f1) left in $K2_ROOT"
echo "=== T257 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
