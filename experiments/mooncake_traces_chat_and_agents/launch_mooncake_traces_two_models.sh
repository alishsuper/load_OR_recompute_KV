#!/bin/bash
# T292 LAUNCHER (built 2026-12-27): KIMI'S MOONCAKE TRACES ON QWEN3-8B AND MISTRAL-7B (Llama-3.1-8B selectable) IN THE CURRENT SETTING --
# experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh, one runner call a session.
# THE SESSIONS HAVE NO DEFAULT: RLKV_T292_SESSIONS="model trace suffix order|model trace suffix order|..." names them (which arm is
# ours on the traces, the comparator and the number of sessions are the user's open decisions; see the registration). The mode
# (RLKV_T292_MODE=full|pilot|rate, default full) and the arms (RLKV_T292_ARMS, mode full only) are passed through to the runner.
# HELD: logs/T292_HOLD unless logs/T292_GO (the user's word). PREDECESSORS: any other experiment launcher -- it waits while one
# runs; then the box must be quiet. logs/T292_RESUME lets a session with banked arms resume (the runner skips banked arms).
# A SESSION IS NOT STARTED if logs/T292_HOLD, logs/ARM_ALERT, logs/GPU_HOLD or logs/DRIVE_HOLD exists, OR IF THE RUNNER BEFORE IT
# DID NOT EXIT 0 (a start refused for another user's work, GPUs not freed, a hold inside the session: the runner sets
# logs/T292_HOLD and logs/ARM_ALERT and exits 3). AFTER ITS SESSIONS THIS LAUNCHER STARTS NOTHING.
# REGISTERED in docs/notes/mooncake_traces_two_models_2026-12-27.md: mode full needs it to read BINDING; the measuring step (rate)
# and the pilot run while it reads DRAFT (neither is a result). Derived from
# experiments/just_in_time_preload/launch_just_in_time_main_run.sh (T291): its hold, quiet wait, tree, drive and gate checks line
# for line, with T292's names, four words a session and the stop after a runner that did not exit 0.
#
# NOT NAMED t292_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # 12-03: the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t292_launch.log
RUNNER=experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh
NOTE=docs/notes/mooncake_traces_two_models_2026-12-27.md
say() { echo "$(date '+%m-%d %H:%M:%S') [t292] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T292 NOT RUN: $1 ===" >> "$LOG"; echo "T292_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
# no default sessions and a known mode -- refused before anything is armed or written but this line
SESSIONS_STR=${RLKV_T292_SESSIONS:-}
[ -n "$SESSIONS_STR" ] || { echo "REFUSED: RLKV_T292_SESSIONS is not set (\"model trace suffix order|...\"); T292 has no default sessions"; exit 2; }
DMODE=${RLKV_T292_MODE:-full}; case "$DMODE" in full|pilot|rate) ;; *) echo "REFUSED: RLKV_T292_MODE must be full, pilot or rate"; exit 2;; esac
case "$DMODE" in full) ARMS_STR="${RLKV_T292_ARMS:-s b e a n}";; pilot) ARMS_STR="s n";; rate) ARMS_STR="x";; esac
[ "$DMODE" = full ] || [ -z "${RLKV_T292_ARMS:-}" ] || { echo "REFUSED: RLKV_T292_ARMS selects arms in mode full only"; exit 2; }
export RLKV_T292_MODE=$DMODE; [ "$DMODE" = full ] && export RLKV_T292_ARMS="$ARMS_STR"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T292_GO exists
[ -f logs/T292_GO ] || touch logs/T292_HOLD
say "armed; mode $DMODE, arms $ARMS_STR; predecessors: any other experiment launcher (waits while one runs); logs/T292_HOLD if present; sessions (model trace suffix order) $SESSIONS_STR"
HELD=0
while [ -f logs/T292_HOLD ]; do
  [ -f logs/T292_GO ] && { rm -f logs/T292_HOLD; say "logs/T292_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T292_HOLD present -- waiting; logs/T292_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T292_GO ] || stop "logs/T292_GO is absent -- the hold was removed without the user's word"
# another experiment's launcher holds the GPUs: wait for it (its own subshells share this launcher's command line, so it is excluded by name)
others() { pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_mooncake_traces_two_model[s]' | grep -q .; }
if others; then
  say "another experiment's launcher runs -- waiting for it to finish"
  while others; do sleep 60; done
  say "the other launcher has ended"
fi
P_='cotenant_''phases'
Q=0; while [ $Q -lt 12 ]; do
  if pgrep -f "${V}serve" >/dev/null 2>&1 || pgrep -f 'bash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh' >/dev/null 2>&1 || pgrep -f "$P_" >/dev/null 2>&1 || others; then Q=0; else Q=$((Q+1)); fi
  sleep 10
done
say "quiet: no engine, no runner, no probe and no other launcher for two minutes"
[ -f logs/ARM_ALERT ]  && stop "logs/ARM_ALERT present: $(head -c 160 logs/ARM_ALERT)"
[ -f logs/GPU_HOLD ]   && stop "logs/GPU_HOLD present -- the user decides: $(head -c 160 logs/GPU_HOLD)"
# this experiment writes the local SSD tier: a drive hold stops it, as it stops every SSD run
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present -- the user decides: $(head -c 160 logs/DRIVE_HOLD)"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
# THE T500: this run's drive, by serial
[ "$(tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = t500 ] || stop "/mnt/tier is not the T500 (identity is by serial)"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T292 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f "$NOTE" ] || stop "the registration $NOTE is not on the tree"
# mode full is a result: the registration must be BINDING. The measuring step and the pilot are not results: a DRAFT is enough.
if [ "$DMODE" = full ]; then grep -q '^\*\*Status: BINDING' "$NOTE" || stop "the registration $NOTE does not read BINDING (mode full)"
else grep -qE '^\*\*Status: (DRAFT|BINDING)' "$NOTE" || stop "the registration $NOTE carries no status line"; fi
grep -q "SCHED CPU PART COUNTED BEYOND THE GPU PREFIX" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the beyond-GPU count (T194) is not on the tree"
grep -q "SCHED KEEP DECLINE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the kept decline (T277) is not on the tree"
[ -f tools/cotenants/read_cotenant.py ] || stop "the reading job (tools/cotenants/read_cotenant.py, 12-16) is not on the tree"
grep -q "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the no-probe fix (T267) is not on the tree"
[ -x tools/cotenants/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_busy_cpu analyze_changing_load_pilot analyze_changing_load analyze_mooncake_traces analyze_mooncake_traces_fix analyze_mooncake_traces_two_models cpu_cotenant cotenant_probe; do ls tools/*/"$T".py >/dev/null 2>&1 || stop "the tool $T.py is not on the tree (tools/*/, 12-04)"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the current rate (T239) is not on the tree"
[ -x tools/cotenants/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# each session: four words, a known model and trace, its workload and model on the box, measured constants (but for the measuring
# step), and an unused name
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=${1:-}; S_TRACE=${2:-}; SFX=${3:-}; S_ORDER=${4:-}
  [ $# = 4 ] || stop "session '$SESSION': four words (model trace suffix order)"
  case "$S_PHASE" in qwen3) LET=w; WLT=q; WLR=hiloc4800; HF=models--Qwen--Qwen3-8B;; mistral) LET=m; WLT=m; WLR=hiloc4800MiL; HF=models--mistralai--Mistral-7B-Instruct-v0.3;; llama31) LET=v; WLT=t; WLR=hiloc4800T3L; HF=models--unsloth--Llama-3.1-8B-Instruct;; *) stop "session '$SESSION': the model must be qwen3, mistral or llama31";; esac
  case "$S_TRACE" in conv|tool) ;; *) stop "session '$SESSION': the trace must be conv or tool";; esac
  case "$S_ORDER" in forward|reverse) ;; *) stop "session '$SESSION': the order must be forward or reverse";; esac
  if [ "$DMODE" = rate ]; then WLS=$WLR; else WLS=mc${S_TRACE}2000sp32$WLT; fi
  [ -s "data/workload/$WLS/requests.jsonl" ] || stop "data/workload/$WLS/requests.jsonl is missing (session '$SESSION')"
  [ -d "$HOME/.cache/huggingface/hub/$HF/snapshots" ] || stop "the model of session '$SESSION' is not in the Hugging Face cache"
  [ "$DMODE" = rate ] || grep -qE "^  $S_PHASE\) +T292_P_US=[0-9]+; +T292_RS=[0-9]+;;" "$RUNNER" || stop "session '$SESSION': $S_PHASE has no constants measured on this SSD in the runner's table -- run the measuring step (RLKV_T292_MODE=rate) first"
  for A in $(for K in $ARMS_STR; do echo lm_${SFX}${LET}${K}_s16b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T292_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T292_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T292 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t292" > logs/ARM_ALERT
  echo "=== T292 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t292_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; mode $DMODE; sessions $SESSIONS_STR; the registration: $NOTE"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; S_TRACE=$2; SFX=$3; S_ORDER=$4
  if [ -f logs/T292_HOLD ]; then say "a hold appeared before $SFX -- stopping here"; RC_ALL=3; break; fi   # the runner's own (a refused start) is the same file
  if [ -f logs/DRIVE_HOLD ]; then say "DRIVE_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/DRIVE_HOLD)"; RC_ALL=1; break; fi
  if [ -f logs/GPU_HOLD ]; then say "GPU_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/GPU_HOLD)"; RC_ALL=1; break; fi
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: $S_PHASE, the $S_TRACE trace, mode $DMODE, cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$S_TRACE" "$SFX" "$S_ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  # a runner that did not exit 0 (a refused start, a hold, a refusal of its arguments) ends the launcher: the sessions after it are not started
  if [ "$RC" != 0 ]; then RC_ALL=$RC; say "the runner did not exit 0 -- the sessions after $SFX are not started; the user decides"; break; fi
done
echo "=== T292 FINISHED (mode $DMODE; worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
