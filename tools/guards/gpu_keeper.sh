#!/bin/bash
# GPU KEEPER (2026-09-19): the in-arm half of the GPU gate, from OUTSIDE any runner. Twin of tools/guards/drive_keeper.sh.
#
# WHY. `carina` has systemd linger enabled and a Gradio face-swap app ("Group Photo Face Swap", app.py
# --include-video --port 7860) that is rebuilt at every boot and listens on 0.0.0.0 with no auth. Measured 09-19: it
# holds ZERO GPU memory while idle, so its models are lazy-loaded -- the GPU cost appears the moment a stranger opens
# the page, needs no ssh login, and leaves no trace in `last`. The launch gate cannot see the future; only something
# watching DURING the arm can catch it. Nothing did: gpu_mem_trace.sh sampled gpu0 alone and no keeper read the file.
#
# Every 60 s, while an engine AND a client are alive, it asks tools/guards/gpu_gate.py --arm whether a process belonging to
# another uid is on either GPU. On ABORT it ends the client BY PID (never a pattern kill carrying the engine's or the
# client's name -- the split-literal rule of 09-06), and writes logs/ARM_ALERT, logs/GPU_HOLD (the launch gate
# refuses while it exists; a human removes it after looking), logs/.effect_fail_<arm> (the runners' no-retry marker)
# and logs/.substrate_void_<arm> -- VOID BY SUBSTRATE, not FAIL by treatment. The arm never got a quiet machine, so
# it is not evidence about the rule in either direction.
#
# It never touches the foreign process: that is someone else's job on a shared box. It never judges an arm it has
# already voided. It stands down entirely while logs/GPU_KEEPER_HOLD exists, for the deliberate case where the box is
# knowingly shared (the hold rule of 08-28: a keeper that cannot be held gets killed instead, and then stays dead).
# Detached like the other keepers; armed by scripts/keepers_up.sh with an anchored pattern.
# Usage: gpu_keeper.sh [interval_s]
cd "$(dirname "$0")/../.." || exit 1
IV=${1:-30}; LOG=logs/gpu_keeper.log; V='vllm '; B='bench_cl'
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> "$LOG"; }
say "gpu keeper started (pid $$) judging every 60 s while an arm is live"
declare -A SEEN; LASTJ=0
while true; do
  NOW=$(date +%s)
  if [ $((NOW - LASTJ)) -ge 60 ] && [ ! -f logs/GPU_KEEPER_HOLD ]; then
    LASTJ=$NOW
    S=$(ls -t logs/serve_*.log 2>/dev/null | head -1)
    if [ -n "$S" ] && pgrep -f "${V}serve" >/dev/null 2>&1 && pgrep -f "${B}ient.py" >/dev/null 2>&1; then
      A=$(basename "$S" .log | sed -E 's/^serve_(standard_lru|lmcache)_//')
      if [ -z "${SEEN[$A]}" ]; then SEEN[$A]=$NOW; say "watching $A (client seen $(date -d @"$NOW" '+%H:%M:%S'))"; fi
      if [ ! -f "logs/.substrate_void_${A}" ]; then
        OUT=$(.venv/bin/python3 tools/guards/gpu_gate.py --arm "$A" 2>&1); RC=$?
        if [ "$RC" = 2 ]; then
          say "GPU ABORT on $A: $OUT"
          echo "GPU_ABORT $A $(date '+%m-%d %H:%M') -- $OUT (see logs/gpu_keeper.log)" > logs/ARM_ALERT
          { echo "GPU_ABORT $A $(date '+%m-%d %H:%M')"; echo "$OUT"; \
            echo "another user was computing on the GPU during this arm. Do not kill their job. Remove this file"; \
            echo "once the GPU is quiet again (tools/guards/gpu_gate.py --launch says LAUNCH)."; } > logs/GPU_HOLD
          touch "logs/.effect_fail_${A}" "logs/.substrate_void_${A}"
          for p in $(pgrep -f "${B}ient.py"); do kill -TERM "$p" 2>/dev/null && say "ended client pid $p"; done
        elif [ "$RC" != 0 ]; then
          say "judge error rc=$RC on $A: $OUT"
        else
          case "$OUT" in WATCH*) say "$OUT";; esac
        fi
      fi
    fi
  fi
  sleep "$IV"
done
