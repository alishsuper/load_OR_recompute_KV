#!/bin/bash
# T294 LAUNCHER (built 2027-01-01): THE SWEEP OVER HOW BUSY THE SSD IS on LLAMA-3.1-8B -- experiments/ssd_level_sweep/run_ssd_level_sweep.sh,
# one session a level of the reading job (the number of its threads); each session four arms of 2,000 requests at up to 16 clients
# in the order s e a n (both decisions, the offline estimate, always load, never load), on the T500.
# THE SESSIONS HAVE NO DEFAULT: RLKV_T294_SESSIONS="llama31 suffix order threads|..." names them ("llama31 sl064 forward 64"). The
# registration starts at 64 threads and sets each next level from the session before it, so a level is named when it is launched.
# The suffix is sl<threads, three digits>; a letter may follow it (a second session of a level).
# HELD: logs/T294_HOLD unless logs/T294_GO (the user's word). PREDECESSORS: any other experiment launcher -- it waits while one
# runs; then the box must be quiet. A session is not started if logs/T294_HOLD, logs/ARM_ALERT, logs/GPU_HOLD or logs/DRIVE_HOLD
# appeared, nor after a runner that did not exit 0 (a refused start, a hold inside the session: the runner sets logs/T294_HOLD and
# logs/ARM_ALERT and exits 3). AFTER ITS SESSIONS THIS LAUNCHER STARTS NOTHING.
# logs/T294_RESUME lets a session with banked arms resume (banked arms are skipped by the runner).
# REGISTERED in docs/notes/ssd_level_sweep_2027-01-01.md (it must read BINDING). Derived from
# experiments/client_count_sweep/launch_client_count_sweep.sh (T290): its hold, quiet wait, tree, drive, code and gate checks line
# for line, with T294's names, the SSD level in each session in place of the number of clients, no default sessions and the
# registration's status.
#
# NOT NAMED t294_launch.sh: tools/guards/launcher_watchdog.sh matches launchers by their exact script name.
MAIN=$(cd "$(dirname "$0")/../.." && pwd)   # 12-03: the launcher sits in experiments/<what>/
LOG=$MAIN/logs/t294_launch.log
RUNNER=experiments/ssd_level_sweep/run_ssd_level_sweep.sh
NOTE=docs/notes/ssd_level_sweep_2027-01-01.md
say() { echo "$(date '+%m-%d %H:%M:%S') [t294] $*" >> "$LOG"; }
stop() { say "ABORT: $1"; echo "=== T294 NOT RUN: $1 ===" >> "$LOG"; echo "T294_LAUNCH_FAILED $(date '+%m-%d %H:%M') $1" > "$MAIN/logs/ARM_ALERT"; exit 1; }
cd "$MAIN" || exit 1
V='vllm '   # split literal: this file must not read as an engine to any pgrep in the tree
TRAILER="Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
# no default sessions -- refused before anything is armed or written
[ -n "${RLKV_T294_SESSIONS:-}" ] || { echo "REFUSED: RLKV_T294_SESSIONS names the sessions (\"llama31 sl064 forward 64\"); there is no default"; exit 2; }
SESSIONS_STR=$RLKV_T294_SESSIONS
ARMS_STR="s e a n"   # the runner's four arms (it takes no selection)
# the user, 11-11: "be 100% careful" -- the run starts only on the user's word: held from arming unless logs/T294_GO exists
[ -f logs/T294_GO ] || touch logs/T294_HOLD
say "armed; predecessors: any other experiment launcher (waits while one runs); logs/T294_HOLD if present; sessions (model suffix order threads) $SESSIONS_STR"
HELD=0
while [ -f logs/T294_HOLD ]; do
  [ -f logs/T294_GO ] && { rm -f logs/T294_HOLD; say "logs/T294_GO present: the hold is released (the user's word)"; HELD=1; break; }
  [ "$HELD" = 0 ] && say "logs/T294_HOLD present -- waiting; logs/T294_GO (the user's word) lets it proceed"
  HELD=1; sleep 60
done
[ "$HELD" = 1 ] && say "hold released"
[ -f logs/T294_GO ] || stop "logs/T294_GO is absent -- the hold was removed without the user's word"
# another experiment's launcher holds the GPUs: wait for it (its own subshells share this launcher's command line, so it is excluded by name)
others() { pgrep -af 'bash experiments/[a-z0-9_]+/launch_[a-z0-9_]+\.s[h]' | grep -v 'launch_ssd_level_swee[p]' | grep -q .; }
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
  git add $LOOSE >> "$LOG" 2>&1 && git commit -q -m "banked: the last session's remaining arm file(s), at the quiet point before T294 starts" -m "$TRAILER" >> "$LOG" 2>&1 \
    || stop "could not bank the loose arm file(s)"
fi
DIRT=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRT" = "0" ] || stop "main's tree is dirty ($DIRT modified path(s))"
[ -s "data/workload/hiloc4800T3L/requests.jsonl" ] || stop "data/workload/hiloc4800T3L/requests.jsonl is missing"   # slide 56's workload
for S in stoch_a stoch_a_w16 stoch_a_w32; do [ -f "data/sched/$S.json" ] || stop "data/sched/$S.json is missing"; done
[ -f "$RUNNER" ] || stop "$RUNNER is not on the tree"
[ -f "$NOTE" ] && grep -q "lm_sl064" "$NOTE" || stop "the registration $NOTE is not on the tree (or does not name the sessions)"
grep -q '^\*\*Status: BINDING' "$NOTE" || stop "the registration $NOTE does not read BINDING"
grep -q 'export RLKV_COTENANT_SSD_JOB=reads RLKV_COTENANT_READ_THREADS=$THREADS' "$RUNNER" 2>/dev/null || stop "the runner does not set the reading job's threads from its level (T294-2)"
grep -q 'RTH=${RLKV_COTENANT_READ_THREADS:-128}' tools/cotenants/cotenant_schedule.sh 2>/dev/null || stop "the other-job driver does not take the reading job's threads from RLKV_COTENANT_READ_THREADS"
grep -q 'the reading job ran {m.group(2)} threads, the session' tools/analysis/analyze_changing_load_pilot.py 2>/dev/null || stop "the schedule check does not compare the reading job's threads with the session's level"
grep -q '^READ_MIN_ENV = "RLKV_COTENANT_READ_MIN_MBPS"' tools/analysis/analyze_changing_load_pilot.py 2>/dev/null || stop "the schedule check does not take the reading job's lowest rate from the session (RLKV_COTENANT_READ_MIN_MBPS)"
grep -q '^export RLKV_COTENANT_READ_MIN_MBPS=$READ_MIN$' "$RUNNER" 2>/dev/null || stop "the runner does not export the reading job's lowest rate for its level (T294-2)"
grep -q "^def few_wait_by_design(" tools/guards/effect_gate.py 2>/dev/null || stop "the effect gate does not read the declared offered load (T290-5)"
grep -q "few_wait_by_design" tools/analysis/arm_verdict.py 2>/dev/null || stop "the arm verdict does not read the declared offered load (T290-5)"
grep -q 'logs/.offered_load_${ARM}' "$RUNNER" 2>/dev/null || stop "the runner does not declare the offered load (T290-5)"
[ -f tools/cotenants/read_cotenant.py ] || stop "the reading job (tools/cotenants/read_cotenant.py, 12-16) is not on the tree"
grep -q "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the no-probe fix (T267) is not on the tree"
[ -x tools/cotenants/cotenant_schedule.sh ] || stop "the scheduled driver (T263) is not on the tree"
grep -q "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the quiet-drive pay (T261) is not on the tree"
grep -q "SCHED FAST SPLIT ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the fast split (T260 A) is not on the tree"
grep -q "SCHED DEVICE QUIET PRICING ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the quiet-drive pricing (T260 B) is not on the tree"
for T in analyze_fixed_writer_pilot analyze_decision1_current_rate analyze_heavy_writer_llama31 analyze_heavy_writer_mistral analyze_heavy_writer_second_ssd analyze_preload_cpu_room analyze_busy_cpu analyze_changing_load_pilot analyze_changing_load analyze_client_count_sweep analyze_ssd_level_sweep cpu_cotenant cotenant_probe; do ls tools/*/"$T".py >/dev/null 2>&1 || stop "the tool $T.py is not on the tree (tools/*/, 12-04)"; done
grep -q "SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "decision 1's current rate (T239) is not on the tree"
grep -q 'MODE=${7:-phases}' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver's fixed mode (T239) is not on the tree"
[ -d "$HOME/.cache/huggingface/hub/models--unsloth--Llama-3.1-8B-Instruct/snapshots" ] || stop "Llama-3.1-8B is not in the Hugging Face cache"
grep -q "PREFETCH DRIVE GATE ACTIVE" lmcache_hook/rlkv_prefetch.py 2>/dev/null || stop "the drive gate (T224) is not on the tree"
[ -x tools/cotenants/cotenant_phases.sh ] || stop "the co-tenant driver is not on the tree"
grep -q "SCHED OFFLINE ESTIMATE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the offline-estimate rule (T215) is not on the tree"
grep -q 'WRITER=${RLKV_COTENANT_WRITER:-' tools/cotenants/cotenant_phases.sh 2>/dev/null || stop "the co-tenant driver no longer takes its writer from RLKV_COTENANT_WRITER"
grep -q "SCHED COIN MODE ACTIVE" lmcache_hook/rlkv_sched_rule.py 2>/dev/null || stop "the load-every-hit mode (T165) is not on the tree"
[ "$(nproc)" -ge 12 ] || stop "this box has $(nproc) logical CPUs; the registration is 44 workers of 48"
# session names must be unused, each session the registered model, and each with its SSD level in its fourth word and in its suffix
IFS="|" read -r -a SESSIONS <<< "$SESSIONS_STR"
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_THREADS=${4:-}
  [ "$S_PHASE" = llama31 ] || stop "session '$SESSION': T294 is registered on llama31 only"
  [ -n "$SFX" ] || stop "session '$SESSION' has no suffix"
  case "$S_THREADS" in 4|8|16|32|48|64|80|96|112|128) ;; *) stop "session '$SESSION': the fourth word is the SSD level (4, 8, 16, 32, 48, 64, 80, 96, 112 or 128 reading threads), not '$S_THREADS'";; esac
  case "$SFX" in "$(printf 'sl%03d' "$S_THREADS")"|"$(printf 'sl%03d' "$S_THREADS")"[a-z]) ;; *) stop "session '$SESSION': the suffix of a session at $S_THREADS threads is $(printf 'sl%03d' "$S_THREADS") (a letter may follow), not '$SFX'";; esac
  for A in $(for K in $ARMS_STR; do echo lm_${SFX}v${K}_s16b4; done); do
    [ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T294_RESUME ] && stop "results/prefetch_ceiling/$A.json exists -- the session name is taken (logs/T294_RESUME to resume)"
  done
done
refused() {
  say "REFUSED by chain_gate: T294 is NOT started"
  [ -f logs/ARM_ALERT ] || echo "CHAIN_GATE_REFUSED $(date '+%m-%d %H:%M') t294" > logs/ARM_ALERT
  echo "=== T294 NOT RUN: the chain gate refused ===" >> "$LOG"; exit 1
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
  mv logs/ARM_ALERT "logs/ARM_ALERT.handled_t294_$(date +%m%d_%H%M)"
  say "every red module passes alone (a flaky test) -- the alert is set aside and the gate runs once more"
  tools/guards/chain_gate.sh "$RUNNER" >> "$LOG" 2>&1 || refused
fi
say "gate passed; sessions $SESSIONS_STR; the registration: $NOTE"
systemctl --user reset-failed 2>/dev/null   # a stopped arm's leftover scope blocks the same arm's next start (11-11)
RC_ALL=0
for SESSION in "${SESSIONS[@]}"; do
  set -- $SESSION; S_PHASE=$1; SFX=$2; S_ORDER=${3:-forward}; S_THREADS=$4
  if [ -f logs/T294_HOLD ]; then say "a hold appeared before $SFX -- stopping here"; RC_ALL=3; break; fi   # the runner's own (another user's work, a refused start) is the same file
  if [ -f logs/DRIVE_HOLD ]; then say "DRIVE_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/DRIVE_HOLD)"; RC_ALL=1; break; fi
  if [ -f logs/GPU_HOLD ]; then say "GPU_HOLD appeared before $SFX -- stopping: $(head -c 160 logs/GPU_HOLD)"; RC_ALL=1; break; fi   # 12-30, as T292
  if [ -f logs/ARM_ALERT ]; then say "ARM_ALERT appeared before $SFX -- stopping: $(head -c 160 logs/ARM_ALERT)"; RC_ALL=1; break; fi
  say "session $SFX: the reading job at $S_THREADS threads, cells $S_ORDER"
  bash "$RUNNER" "$S_PHASE" "$SFX" "$S_ORDER" "$S_THREADS"; RC=$?
  say "session $SFX: runner exit $RC"
  # 12-30, as T292: a runner that did not exit 0 (a refused start, a hold, a refusal of its arguments) ends the launcher: the sessions after it are not started
  if [ "$RC" != 0 ]; then RC_ALL=$RC; say "the runner did not exit 0 -- the sessions after $SFX are not started; the user decides"; break; fi
done
say "the reading: tools/analysis/analyze_ssd_level_sweep.py"
.venv/bin/python3 tools/analysis/analyze_ssd_level_sweep.py >> "$LOG" 2>&1 || say "the analysis did not complete"
echo "=== T294 FINISHED (worst runner exit $RC_ALL) ===" >> "$LOG"
exit $RC_ALL
