#!/bin/bash
# Black-box recorder: on a 10-min zero-progress stall (before the sweep's
# 15-min watchdog kills the arm), capture (1) a /metrics snapshot and
# (2) SIGUSR1 thread dumps from every engine process -- but ONLY if this
# engine has the dump handler (arm 1's engine predates it; USR1 without a
# handler would TERMINATE the process). Observational only.
set -u
cd "$(dirname "$0")/.."
LAST=-1; STRIKES=0; CAPTURED=0
for i in $(seq 1 600); do
  sleep 300
  SLOG=$(ls -t logs/serve_standard_lru_4a_*.log 2>/dev/null | head -1)
  [ -z "$SLOG" ] && continue
  N=$(grep -c "200 OK" "$SLOG" 2>/dev/null || echo 0)
  B='bench_cl'; V='vllm '
  if pgrep -f "${B}ient.py" >/dev/null 2>&1 \
     && pgrep -f "${V}serve" >/dev/null 2>&1 \
     && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
    STRIKES=$((STRIKES+1))
    if [ "$STRIKES" -ge 2 ] && [ "$CAPTURED" = 0 ]; then
      TS=$(date +%m%d_%H%M%S)
      curl -s -m 5 localhost:8055/metrics > "logs/blackbox_${TS}_metrics.txt" 2>/dev/null
      if grep -q "SIGUSR1 thread-dump handler installed" "$SLOG" 2>/dev/null; then
        K='VLLM'
        for PID in $(pgrep -f "${K}::"); do kill -USR1 "$PID" 2>/dev/null; done
        echo "$TS stall in $SLOG at N=$N: USR1 dumps requested + metrics" \
          >> logs/blackbox_log.txt
      else
        echo "$TS stall in $SLOG at N=$N: metrics only (engine has no USR1 handler)" \
          >> logs/blackbox_log.txt
      fi
      CAPTURED=1
    fi
  else
    STRIKES=0; CAPTURED=0
  fi
  LAST=$N
done
