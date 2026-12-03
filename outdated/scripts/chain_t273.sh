#!/bin/bash
# T273 CHAIN (the user, 11-27: "if qwen is succesful and results better than before, we go for llama next and if llama is also good we
# go for mistral"; "sunday 3pm is also fine"; slide 56 stays the main slide for Monday -- these results are for the next discussion).
#   1. Qwen3-8B: scripts/gated_t273_launch.sh with sessions ab1 forward / ab2 reverse, the sessions not before 23:00 (the user: the main
#      experiment after 11 pm; the launcher's gate -- the full suite -- runs first, and at 23:00 checks that no code changed since).
#   2. If tools/t273_analysis.py --model qwen3 --better says YES (F1 HELPS and F2 HOLDS, pooled over the two sessions, nothing NOT READ):
#      the same on Llama-3.1-8B, sessions ab3 / ab4 (the launcher's own gate first).
#   3. If Llama's says YES: Mistral-7B-v0.3, sessions ab5 / ab6.
# A NO, a model not read, a launcher that did not run, logs/T273_HOLD or logs/ARM_ALERT stop the chain; each stop is written to
# logs/t273_chain.log with its reason. Nothing here decides a result: the reader's registered bars do.
# NAMED chain_t273.sh, not t273_chain.sh: the launcher waits for two minutes with no "bash scripts/t<digits>...sh" process (a runner),
# and the chain itself would match it -- the launcher waited forever (11-27 09:55-10:00).
#   usage: setsid nohup bash scripts/chain_t273.sh &        (RLKV_T273_CHAIN_FIRST_NOT_BEFORE overrides the 23:00 of step 1)
MAIN=$(cd "$(dirname "$0")/../.." && pwd); cd "$MAIN" || exit 1
LOG=logs/t273_chain.log
say() { echo "$(date '+%m-%d %H:%M:%S') [t273 chain] $*" >> "$LOG"; }
FIRST_NB=${RLKV_T273_CHAIN_FIRST_NOT_BEFORE:-2026-11-27 23:00}
marks() { local n; n=$(grep -cE "=== T273 (FINISHED|NOT RUN)" logs/t273_launch.log 2>/dev/null); echo "${n:-0}"; }
run_model() {   # phase sfx1 sfx2 not-before
  local before; before=$(marks)
  say "$1: launching (sessions $2 forward, $3 reverse${4:+; the sessions not before $4})"
  env RLKV_T273_SESSIONS="$1 $2 forward|$1 $3 reverse" RLKV_T273_SESSIONS_NOT_BEFORE="$4" bash scripts/gated_t273_launch.sh
  local rc=$?
  local last; last=$(grep -E "=== T273 (FINISHED|NOT RUN)" logs/t273_launch.log | tail -1)
  [ "$(marks)" -gt "$before" ] || { say "$1: the launcher ended without its marker (exit $rc) -- the chain stops"; return 1; }
  say "$1: $last (exit $rc)"
  case "$last" in *"NOT RUN"*) say "$1: not run -- the chain stops"; return 1;; esac
  return 0
}
better() {
  .venv/bin/python3 tools/t273_analysis.py --model "$1" --better >> "$LOG" 2>&1; local v=$?
  case $v in 0) say "$1: BETTER RESULTS: YES (F1 HELPS and F2 HOLDS)"; return 0;;
             1) say "$1: BETTER RESULTS: NO -- the chain stops here (the registered bars)"; return 1;;
             *) say "$1: not complete or NOT READ (reader exit $v) -- the chain stops; the user decides"; return 1;; esac
}
gate_ok() { [ -f logs/T273_HOLD ] && { say "logs/T273_HOLD present -- the chain stops before $1"; return 1; }
            [ -f logs/ARM_ALERT ] && { say "logs/ARM_ALERT present before $1: $(head -c 160 logs/ARM_ALERT) -- the chain stops"; return 1; }; return 0; }
say "armed: qwen3 (sessions after $FIRST_NB), then llama31 if better, then mistral if better"
gate_ok qwen3 && run_model qwen3 ab1 ab2 "$FIRST_NB" && better qwen3 \
  && gate_ok llama31 && run_model llama31 ab3 ab4 "" && better llama31 \
  && gate_ok mistral && run_model mistral ab5 ab6 "" && better mistral
say "done"; echo "=== T273 CHAIN DONE ===" >> "$LOG"
