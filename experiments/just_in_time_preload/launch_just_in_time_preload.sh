#!/bin/bash
# T283 LAUNCHER (step 26b, built 2026-12-09): THE PRELOAD STARTED JUST IN TIME at two sizes of the CPU tier, LLAMA-3.1-8B --
# experiments/just_in_time_preload/run_just_in_time_preload.sh. HELD: logs/T283_HOLD unless logs/T283_GO (the user's word).
#   RLKV_T283_MODE=pilot  session lm_jtp1: arms h2 and j2 (the tight tier), 600 requests each, the schedule q,c,q
#   RLKV_T283_MODE=full   sessions lm_jt1 (forward) and lm_jt2 (reverse): arms h4 j4 h2 j2, 2,000 requests each, the schedule
#                         q,c,q,c,q,c,q,c,q,c -- only once the registration docs/notes/just_in_time_preload_2026-12-09.md reads BINDING
# RLKV_T283_SESSIONS="llama31 suffix order|..." selects sessions; RLKV_T283_ARMS="h4 j4 h2 j2" selects arms (passed to the runner: an
# arm never runs without its pair at the same tier); logs/T283_RESUME lets a session with banked arms resume (banked arms are skipped
# by the runner). PREDECESSORS: any other experiment launcher -- it waits while one runs; then the box must be quiet. The run writes
# the local SSD tier through LMCache: logs/DRIVE_HOLD stops it (here, before every session and before every arm), and the launch
# gate's room and drive checks apply. A session is not started if logs/T283_HOLD, logs/ARM_ALERT or logs/DRIVE_HOLD appeared.
# AFTER T283 THIS LAUNCHER STARTS NOTHING. Derived from experiments/real_data_loader/launch_real_data_loader.sh (T278).
#
# NOT NAMED t283_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t283_launch.log
RUNNER=experiments/just_in_time_preload/run_just_in_time_preload.sh
NOTE=docs/notes/just_in_time_preload_2026-12-09.md
MODE=${RLKV_T283_MODE:-full}
say() { echo "$(date '+%m-%d %H:%M:%S') [t283] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T283 NOT RUN: $1 ===" >> "$LOG"; echo "T283_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
case "$MODE" in pilot) DEF="llama31 jtp1 forward"; DEF_ARMS="h2 j2";; full) DEF="llama31 jt1 forward|llama31 jt2 reverse"; DEF_ARMS="h4 j4 h2 j2";; *) echo "RLKV_T283_MODE must be pilot or full"; exit 2;; esac
SESSIONS_STR=${RLKV_T283_SESSIONS:-$DEF}
ARMS_STR=${RLKV_T283_ARMS:-$DEF_ARMS}
for K in $ARMS_STR; do case $K in h4|j4|h2|j2|k4) ;; *) echo "RLKV_T283_ARMS takes h4 j4 h2 j2 k4, not '$K'"; exit 2;; esac; done
NOTE6=docs/notes/just_in_time_margin_6s_2026-12-15.md   # T283-7 (12-15): the arm k4 (margin 6 s) runs only on this registration
K4=0; case " $ARMS_STR " in *" k4 "*) K4=1;; esac
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T283_GO exists
[ -f logs/T283_GO ] || touch logs/T283_HOLD
say "armed (mode $MODE); predecessors: any other experiment launcher (waits while one runs); logs/T283_HOLD if present; sessions $SESSIONS_STR; arms $ARMS_STR"
HELD=0
while [ -f logs/T283_HOLD ]; do
  [ -f logs/T283_GO ] && { rm -f logs/T283_HOLD; say "logs/T283_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T283_HOLD present -- waiting; logs/T283_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T283_GO ] || stop "logs/T283_GO is absent -- the hold was removed without the user's word"
if [ "$MODE" = full ]; then
  # the registered sessions run only on a BINDING registration (the pilot's findings written into it first)
  head -5 "$NOTE" 2>/dev/null | grep -q "Status: BINDING" || stop "$NOTE does not read 'Status: BINDING' -- the pilot comes first, then the registration is made binding"
fi
if [ "$K4" = 1 ]; then   # T283-7: the margin 6 s, a full session's arm on its own binding registration
  [ "$MODE" = full ] || stop "the arm k4 (margin 6 s) is not run in the pilot"
  head -5 "$NOTE6" 2>/dev/null | grep -q "Status: BINDING" || stop "$NOTE6 does not read 'Status: BINDING' -- the arm k4 runs only on it"
fi
# another experiment's launcher holds the GPUs: wait for it (its own subshells share this launcher's command line, so it is excluded by name)
others() { pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_just_in_time_preloa[d]' | grep -q .; }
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
# this experiment writes the local SSD tier: a drive hold stops it, as it stops every SSD run
[ -f logs/DRIVE_HOLD ] && stop "logs/DRIVE_HOLD present (the drive keeper stopped an arm, or a probe failed) -- the user decides: $(head -c 160 logs/DRIVE_HOLD)"
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || stop "main is not checked out here"
# THE CRUCIAL: this run's drive, by serial
[ "$(tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = crucial ] || stop "/mnt/tier is not the Crucial (identity is by serial)"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T283 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
[ -s "data/workload/hiloc4800T3L/requests.jsonl" ] || stop "data/workload/hiloc4800T3L/requests.jsonl is missing"   # the published table's request set
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f "$NOTE" ] || stop "the registration $NOTE is not on the tree"
[ -f tools/analysis/analyze_just_in_time_preload.py ] || stop "the reader (T283) is not on the tree"
grep -q "^def starts(" tools/analysis/analyze_changing_load_pilot.py 2>/dev/null || stop "the effect check does not take a schedule (T278)"
# read only the quoted VALUES of the runner's schedules (12-05: a line's comment once refused a clean schedule)
! grep -qE 'COTENANT_SCHEDULE="[^"]*[sb][^"]*"' "$RUNNER" || stop "the runner's schedule has an SSD phase (T283: none)"
grep -q "PREFETCH JUST IN TIME ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the just-in-time start (RLKV_PREFETCH_JIT, T283) is not on the tree"
grep -q "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the pinned-memory accounting (RLKV_PREFETCH_PIN_ACCT, T283) is not on the tree"
grep -q "PREFETCH JUST IN TIME ACTIVE" tools/guards/effect_gate.py 2>/dev/null || stop "the effect gate does not judge the just-in-time start (T283)"
grep -q "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the no-probe fix (T267) is not on the tree"
[ -x tools/cotenants/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_busy_cpu analyze_changing_load_pilot analyze_just_in_time_preload cpu_cotenant cotenant_probe; do ls tools/*/"$T".py >/dev/null 2>&1 || stop "the tool $T.py is not on the tree (tools/*/, 12-04)"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q "PREFETCH RATE RULE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "decision 2's throughput rule (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
[ -x tools/cotenants/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver no longer takes its writer from RLKV_COTENANT_WRITER"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# session names must be unused, and each session the registered model
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2
  [ "$S_PHASE" = llama31 ] || stop "session '$SESSION': T283 is registered on llama31 only"
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  for K in h4 j4 h2 j2 k4; do
    A=lm_${SFX}v${K}_s16b4
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T283_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T283_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T283 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t283" > logs/ARM_ALERT
  echo "=== T283 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t283_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; mode $MODE; sessions $SESSIONS_STR; arms $ARMS_STR; the registration: $NOTE"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-forward}
  if [ -f logs/T283_HOLD ]; then say "a hold appeared before $SFX -- stopping here"; break; fi
  if [ -f logs/DRIVE_HOLD ]; then say "DRIVE_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/DRIVE_HOLD)"; RC_ALL=1; break; fi
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: cells $S_ORDER"
  RLKV_T283_MODE=$MODE RLKV_T283_ARMS="$ARMS_STR" bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC=$?
  say "session $SFX: runner exit $RC"; [ "$RC" = 0 ] || RC_ALL=$RC
done
if [ "$MODE" = full ]; then
  say "the reading: tools/analysis/analyze_just_in_time_preload.py"
  .venv/bin/python3 tools/analysis/analyze_just_in_time_preload.py >> "$LOG" 2>&1 || say "the analysis did not complete"
  if [ "$K4" = 1 ]; then   # T283-7: k4 - j4 over the sessions just run
    PRE=""; for SESSION in "${SESSIONS[@]}"; do set -- $SESSION; PRE="$PRE lm_$2"; done
    .venv/bin/python3 tools/analysis/analyze_just_in_time_preload.py --margin $PRE >> "$LOG" 2>&1 || say "the margin analysis did not complete"
  fi
fi
echo "=== T283 FINISHED (mode $MODE, worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
