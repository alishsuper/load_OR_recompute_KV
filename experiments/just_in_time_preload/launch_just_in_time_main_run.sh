#!/bin/bash
# T291 LAUNCHER (built 2026-12-26): THE PRELOAD STARTED JUST IN TIME, IN THE MAIN RUN, on LLAMA-3.1-8B --
# experiments/just_in_time_preload/run_just_in_time_main_run.sh, two sessions: lm_jr1 (forward: s j n) and lm_jr2 (reverse), each
# three arms of 2,000 requests at up to 16 clients (s both decisions with the preload at arrival, j the same with the preload started
# just in time at the margin 4 s, n never load), on the T500 with the reading SSD-busy job. HELD: logs/T291_HOLD unless logs/T291_GO
# (the user's word). PREDECESSORS: any other experiment launcher -- it waits while one runs; then the box must be quiet. A session
# is not started if logs/T291_HOLD, logs/ARM_ALERT or logs/DRIVE_HOLD appeared. AFTER T291 THIS LAUNCHER STARTS NOTHING.
# 12-30 (as the trace launcher, T292): a session is also not started while logs/GPU_HOLD exists, nor after a runner that did not
# exit 0 (a refused start, a hold inside the session: the runner sets logs/T291_HOLD and logs/ARM_ALERT and exits 3).
# RLKV_T291_SESSIONS="llama31 suffix order|..." selects sessions; logs/T291_RESUME lets a session with banked arms resume (banked
# arms are skipped by the runner).
# REGISTERED in docs/notes/just_in_time_main_run_2026-12-26.md (it must read BINDING). Derived from
# experiments/client_count_sweep/launch_client_count_sweep.sh (T290): its hold, quiet wait, tree, drive, code and gate checks line
# for line, with T291's names, no level in a session (the runner's is 16), the registration's status and the just-in-time code checks.
#
# NOT NAMED t291_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # 12-03: the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t291_launch.log
RUNNER=experiments/just_in_time_preload/run_just_in_time_main_run.sh
NOTE=docs/notes/just_in_time_main_run_2026-12-26.md
say() { echo "$(date '+%m-%d %H:%M:%S') [t291] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T291 NOT RUN: $1 ===" >> "$LOG"; echo "T291_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T291_GO exists
[ -f logs/T291_GO ] || touch logs/T291_HOLD
SESSIONS_STR=${RLKV_T291_SESSIONS:-llama31 jr1 forward|llama31 jr2 reverse}   # the two registered sessions
ARMS_STR="s j n"   # the runner's three arms (it takes no selection)
say "armed; predecessors: any other experiment launcher (waits while one runs); logs/T291_HOLD if present; sessions (model suffix order) $SESSIONS_STR"
HELD=0
while [ -f logs/T291_HOLD ]; do
  [ -f logs/T291_GO ] && { rm -f logs/T291_HOLD; say "logs/T291_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T291_HOLD present -- waiting; logs/T291_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T291_GO ] || stop "logs/T291_GO is absent -- the hold was removed without the user's word"
# another experiment's launcher holds the GPUs: wait for it (its own subshells share this launcher's command line, so it is excluded by name)
others() { pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_just_in_time_main_ru[n]' | grep -q .; }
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
# THE T500: this run's drive, by serial
[ "$(tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | sed -n 's/^TIER_DRIVE=//p')" = t500 ] || stop "/mnt/tier is not the T500 (identity is by serial)"
LOOSE=$(git status --porcelain results/prefetch_ceiling | grep '^??' | awk '{print $2}' | grep -E '\.json$' | grep -v partial)
if [ -n "$LOOSE" ]; then
  say "banking the last session's remaining arm file(s) first: $LOOSE"
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T291 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
[ -s "data/workload/hiloc4800T3L/requests.jsonl" ] || stop "data/workload/hiloc4800T3L/requests.jsonl is missing"   # slide 56's workload
for S in stoch_a stoch_a_w4 stoch_a_w8 stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f "$NOTE" ] && grep -q "lm_jr1" "$NOTE" || stop "the registration $NOTE is not on the tree (or does not name the sessions)"
grep -q '^\*\*Status: BINDING' "$NOTE" || stop "the registration $NOTE does not read BINDING"
grep -q "PREFETCH JUST IN TIME ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the just-in-time start (T283) is not on the tree"
grep -q "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the pinned-memory accounting (T283) is not on the tree"
grep -q "PREFETCH JUST IN TIME ACTIVE" tools/guards/effect_gate.py 2>/dev/null || stop "the effect gate does not know the just-in-time start (T283)"
grep -q "^t291_arm_check() {" "$RUNNER" 2>/dev/null || stop "the runner has no per-arm check of its kind (T291-4)"
grep -q "^def few_wait_by_design(" tools/guards/effect_gate.py 2>/dev/null || stop "the effect gate does not read the declared offered load (T290-5)"
grep -q "few_wait_by_design" tools/analysis/arm_verdict.py 2>/dev/null || stop "the arm verdict does not read the declared offered load (T290-5)"
grep -q 'logs/.offered_load_${ARM}' "$RUNNER" 2>/dev/null || stop "the runner does not declare the offered load (T290-5)"
[ -f tools/cotenants/read_cotenant.py ] || stop "the reading job (tools/cotenants/read_cotenant.py, 12-16) is not on the tree"
grep -q "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the no-probe fix (T267) is not on the tree"
[ -x tools/cotenants/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_preload_cpu_room analyze_busy_cpu analyze_changing_load_pilot analyze_changing_load analyze_client_count_sweep analyze_just_in_time_preload analyze_just_in_time_main_run cpu_cotenant cotenant_probe; do ls tools/*/"$T".py >/dev/null 2>&1 || stop "the tool $T.py is not on the tree (tools/*/, 12-04)"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenants/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver no longer takes its writer from RLKV_COTENANT_WRITER"
grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the load-every-hit mode (T165) is not on the tree"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# session names must be unused and each session the registered model; the level is the runner's (16)
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_LEVEL=16
  [ "$S_PHASE" = llama31 ] || stop "session '$SESSION': T291 is registered on llama31 only"
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  [ -z "${4:-}" ] || stop "session '$SESSION': three words (model suffix order); T291 runs at up to 16 clients only"
  for A in $(for K in $ARMS_STR; do echo lm_${SFX}v${K}_s${S_LEVEL}b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T291_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T291_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T291 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t291" > logs/ARM_ALERT
  echo "=== T291 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t291_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions $SESSIONS_STR; the registration: $NOTE"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-forward}
  if [ -f logs/T291_HOLD ]; then say "a hold appeared before $SFX -- stopping here"; RC_ALL=3; break; fi   # the runner's own (another user's work, a refused start) is the same file
  if [ -f logs/DRIVE_HOLD ]; then say "DRIVE_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/DRIVE_HOLD)"; RC_ALL=1; break; fi
  if [ -f logs/GPU_HOLD ]; then say "GPU_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/GPU_HOLD)"; RC_ALL=1; break; fi   # 12-30, as T292
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: up to 16 clients, cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER"; RC=$?
  say "session $SFX: runner exit $RC"
  # 12-30, as T292: a runner that did not exit 0 (a refused start, a hold, a refusal of its arguments) ends the launcher: the sessions after it are not started
  if [ "$RC" != 0 ]; then RC_ALL=$RC; say "the runner did not exit 0 -- the sessions after $SFX are not started; the user decides"; break; fi
done
say "the reading: tools/analysis/analyze_just_in_time_main_run.py"
.venv/bin/python3 tools/analysis/analyze_just_in_time_main_run.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T291 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
