#!/bin/bash
# COOL-DOWN before an arm starts (08-30 22:05, user's idea): wait until the tier drive's composite temperature is
# <= MAXC (default 45 C) or MAXWAIT seconds have passed (default 1200), so both arms of a pair start from the same
# thermal state. Any running engine heats the drive (the GPUs' heat in the case, plus the tier's writes): the first
# arm of a pair starts cold and warms to ~68 C; the second used to start where the first ended, and the relative
# guard tripped on the drift (llama3_adaptive_n1, 20:57). Reads logs/nvme_temp.csv (composite = 2nd field).
# 09-01: the field was hard-coded to 2 = nvme0 (the Kingston). When the tier moves to the other drive the
# cool-down was watching the WRONG DISK -- the 09-01 02:05 Crucial arm waited on the Kingston's temperature.
# NVME_TEMP_FIELD selects the column (2 = nvme0_Composite, 4 = nvme1_Composite in logs/nvme_temp.csv).
# Usage: tools/cool_down.sh [MAXC] [MAXWAIT] [LOG]   (NVME_TEMP_CSV / NVME_TEMP_FIELD override in tests)
MAXC=${1:-45}; MAXWAIT=${2:-1200}; LOG=${3:-/dev/stdout}
CSV=${NVME_TEMP_CSV:-logs/nvme_temp.csv}
FIELD=${NVME_TEMP_FIELD:-2}
T0=$(date +%s)
while true; do
  T=$(tail -1 "$CSV" 2>/dev/null | cut -d, -f"$FIELD"); T=${T:-0}
  EL=$(( $(date +%s) - T0 ))
  if [ "$T" -le "$MAXC" ] 2>/dev/null; then echo "$(date +%H:%M:%S) cool-down: drive(field $FIELD) ${T} C <= ${MAXC} after ${EL}s" >> "$LOG"; exit 0; fi
  if [ "$EL" -ge "$MAXWAIT" ]; then echo "$(date +%H:%M:%S) cool-down: drive(field $FIELD) still ${T} C after ${MAXWAIT}s — starting anyway" >> "$LOG"; exit 0; fi
  sleep "${COOL_POLL:-30}"
done
