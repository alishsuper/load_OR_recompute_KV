#!/bin/bash
# T274 LAUNCHER (the user, 11-28: "let's run qwen first, after the meeting we can try llama and mistral"): decision 1 sees each rank's
# chunks, on QWEN3-8B -- scripts/t274_every_rank_qwen3.sh, two sessions (ec1 forward s y n, ec2 reverse n y s), three arms of 2,000
# requests each. HELD: logs/T274_HOLD unless logs/T274_GO (the user's word). No predecessor, no chain (Llama-3.1 and Mistral after the
# 11-30 meeting, on the user's word). RLKV_T274_NOT_BEFORE="YYYY-mm-dd HH:MM" holds the start until then. The chain gate runs
# unchanged. A session is not started if logs/T274_HOLD or logs/ARM_ALERT appeared. AFTER T274 THIS LAUNCHER STARTS NOTHING.
# RLKV_T274_SESSIONS="phase suffix order|..." selects sessions. (Copied from scripts/gated_t273_launch.sh with these changes: the
# runner, names, sessions, arms s y n, the fix's on-tree checks.)
#
# NOT NAMED t274_launch.sh: tools/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)
LOG=$MAIN/logs/t274_launch.log
RUNNER=scripts/t274_every_rank_qwen3.sh
say() { echo "$(date '+%m-%d %H:%M:%S') [t274] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T274 NOT RUN: $1 ===" >> "$LOG"; echo "T274_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0153om8DbkNipmfzb6F1w27E"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T274_GO exists
[ -f logs/T274_GO ] || touch logs/T274_HOLD
SESSIONS_STR=${RLKV_T274_SESSIONS:-qwen3 ec1 forward|qwen3 ec2 reverse}   # two sessions (the rule); a third only on a trigger and the user's word
NOT_BEFORE=${RLKV_T274_NOT_BEFORE:-}
say "armed; no predecessor; sessions $SESSIONS_STR${NOT_BEFORE:+; not before $NOT_BEFORE}"
if [ -n "$NOT_BEFORE" ]; then T_NB=$(date -d "$NOT_BEFORE" +%s) || stop "RLKV_T274_NOT_BEFORE='$NOT_BEFORE' is not a time"; while [ "$(date +%s)" -lt "$T_NB" ]; do sleep 30; done; say "not-before time reached"; fi
HELD=0
while [ -f logs/T274_HOLD ]; do
  [ -f logs/T274_GO ] && { rm -f logs/T274_HOLD; say "logs/T274_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T274_HOLD present -- waiting; logs/T274_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T274_GO ] || stop "logs/T274_GO is absent -- the hold was removed without the user's word"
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T274 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for W in hiloc4800T3L hiloc4800 hiloc4800MiL; do
  [ -s "data/workload/$W/requests.jsonl" ] || stop "data/workload/$W/requests.jsonl is missing"
done
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f scripts/t274_every_rank_qwen3.sh ] || stop "scripts/t274_every_rank_qwen3.sh is not on the tree"
grep -q "RLKV: SCHED CPU PART COUNTED ON EVERY RANK" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the every-rank split (T274) is not on the tree"
grep -q 'bg += " hCb=%d hSb=%d"' lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "T194's log fix (T274 a1) is not on the tree"
grep -q "def dec_fields" tools/effect_gate.py 2>/dev/null || stop "the effect gate's per-line field reader (T274) is not on the tree"
[ -f tools/t274_analysis.py ] || stop "the reader tools/t274_analysis.py is not on the tree"
[ -f docs/notes/t274_every_rank_qwen3_2026-11-28.md ] || stop "the registration is not on the tree"
[ -x tools/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_preload_cpu_room analyze_busy_cpu t260_analysis t261_analysis analyze_changing_load_pilot analyze_changing_load cpu_cotenant cotenant_probe; do [ -f "tools/$T.py" ] || stop "the reader tools/$T.py is not on the tree"; done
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
  for A in $(for K in s y n; do echo lm_${SFX}${P}${K}_s16b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T274_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T274_RESUME to resume)"
  done
done
for M in "models--Qwen--Qwen3-8B" "models--mistralai--Mistral-7B-Instruct-v0.3"; do [ -d "$HOME/.cache/huggingface/hub/$M/snapshots" ] || stop "$M is not in the Hugging Face cache"; done
refused() {
  say "REFUSED by chain_gate: T274 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t274" > logs/ARM_ALERT
  echo "=== T274 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t274_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions $SESSIONS_STR; the registration: docs/notes/t274_every_rank_qwen3_2026-11-28.md"
# 11-27 (T273; the user: "you can continue the current run since it's only 40 minutes but the main experiment should start after 11pm"):
# RLKV_T274_SESSIONS_NOT_BEFORE holds the SESSIONS (not the gate) until then. The suite's verdict belongs to the code it ran on, so at
# that time no code file may differ from the gated commit, the tree must be clean, and the gate's other checks (host / Xid, drive, GPUs)
# run again without the suite; any failure stops here.
GATED_HEAD=$(git rev-parse HEAD)
SESS_NB=${RLKV_T274_SESSIONS_NOT_BEFORE:-}
if [ -n "$SESS_NB" ]; then
  T_SNB=$(date -d "$SESS_NB" +%s) || stop "RLKV_T274_SESSIONS_NOT_BEFORE='$SESS_NB' is not a time"
  say "the suite passed on $GATED_HEAD; the sessions wait until $SESS_NB"
  while [ "$(date +%s)" -lt "$T_SNB" ]; do [ -f logs/T274_HOLD ] && break; sleep 30; done
  [ -f logs/T274_HOLD ] && { say "logs/T274_HOLD appeared while waiting -- stopping here"; echo "=== T274 NOT RUN: held while waiting for $SESS_NB ===" >> "$LOG"; exit 0; }
  [ -f logs/ARM_ALERT ] && stop "logs/ARM_ALERT present at $SESS_NB: $(head -c 160 logs/ARM_ALERT)"
  CODE_MOVED=$(git diff --name-only "$GATED_HEAD" HEAD -- lmcache_hook scripts tools tests | head -5 | tr '\n' ' ')
  [ -z "$CODE_MOVED" ] || stop "code changed since the suite passed on $GATED_HEAD ($CODE_MOVED) -- relaunch to run the suite again"
  [ "$(git status --porcelain | grep -v '^??' | wc -l)" = 0 ] || stop "main's tree is dirty at $SESS_NB"
  RLKV_GATE_SKIP_SUITE=1 tools/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
  say "at $SESS_NB: no code changed since $GATED_HEAD; the host, drive and GPU checks passed again -- the sessions start"
fi
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-forward}
  [ -f logs/T274_HOLD ] && { say "logs/T274_HOLD appeared before $S_PHASE $SFX -- stopping here"; break; }
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $S_PHASE $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $S_PHASE $SFX: cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC=$?
  say "session $S_PHASE $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
say "the reading: tools/t274_analysis.py"
for PH in $(for SESSION in "${SESSIONS[@]}"; do set -- $SESSION; echo $1; done | sort -u); do   # each model's own reading
  .venv/bin/python3 tools/t274_analysis.py --model "$PH" >> "$LOG" 2>&1 || say "the analysis of $PH did not complete"
done
echo "=== T274 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
