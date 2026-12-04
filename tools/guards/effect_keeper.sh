#!/bin/bash
# EFFECT KEEPER (2026-09-06): the effect gate from OUTSIDE any runner. Every 2 min it finds the live arm (newest serve log +
# an engine + a client), and at the 300 and 1,500 request marks runs tools/guards/effect_gate.py once each; a FAIL is written to
# logs/ARM_ALERT and logs/effect_keeper.log (the hourly report and tools/analysis/status_snapshot.sh surface it). It never kills:
# the runners carry the gate themselves (abort + no retry) -- this is the safety net for a runner that predates the gate
# (T43 on 09-06) and for sessions that disconnect. Detached like the other keepers; split literals throughout.
cd "$(dirname "$0")/../.." || exit 1
LOG=logs/effect_keeper.log; V='vllm '; B='bench_cl'
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
say "effect keeper started (pid $$)"
declare -A DONE
while true; do
  S=$(ls -t logs/serve_*.log 2>/dev/null | head -1)
  if [ -n "$S" ] && pgrep -f "${V}serve" >/dev/null 2>&1 && pgrep -f "${B}ient.py" >/dev/null 2>&1; then
    A=$(basename "$S" .log | sed -E 's/^serve_(standard_lru|lmcache)_//'); N=$(grep -c '200 OK' "$S" 2>/dev/null || echo 0)
    for E in 300 1500; do
      [ "${N:-0}" -ge "$E" ] || continue
      [ -n "${DONE[$A:$E]}" ] && continue
      DONE[$A:$E]=1
      if OUT=$(.venv/bin/python3 tools/guards/effect_gate.py "$A" --at "$E" 2>&1); then
        say "$A at $E: PASS"
      else
        say "$A at $E: FAIL"; echo "$OUT" | grep -E 'FAIL' >> $LOG
        echo "EFFECT_FAIL $A at $E requests $(date '+%m-%d %H:%M') -- see logs/effect_keeper.log" > logs/ARM_ALERT
      fi
    done
  fi
  sleep 120
done
