#!/bin/bash
# COOL-DOWN before an arm starts (08-30 22:05, user's idea): give every arm the SAME recovery before it runs,
# so a pair's two arms start from the same state. Any running engine heats the drive (the GPUs' heat in the
# case, plus the tier's writes): the first arm of a pair starts cold and warms to ~68 C; the second used to
# start where the first ended, and the relative guard tripped on the drift (llama3_adaptive_n1, 20:57).
#
# 09-01: the temperature field was hard-coded to 2 = nvme0 (the Kingston). When the tier moved to the other
# drive the cool-down watched the WRONG DISK -- the 09-01 02:05 Crucial arm waited on the Kingston.
#
# 09-02 (T32), TWO CHANGES after measuring what this actually did:
#   (1) MINIMUM IDLE FLOOR. The old contract exited the moment the drive read <= MAXC, so an arm following a
#       long idle exited in 30 s while an arm following a run waited the full 1200 s. T27's pair: control
#       780 s / 45 C, treatment 1200 s / 49 C. That is 7 minutes' difference in SLC-fold and GC recovery --
#       a bigger confound than the 4 C -- and it is EXACTLY what this mechanism exists to prevent. Every arm
#       now waits MINWAIT (default: the full MAXWAIT) no matter how fast it cools. Temperature is only a
#       CEILING condition: still hot at MINWAIT => keep waiting, up to MAXWAIT.
#   (2) The ceiling is DERIVED from the tier drive, not passed in. 6 of 6 post-arm Crucial cool-downs failed
#       to reach the Kingston-era 45 C; that drive settles at 48-50. A caller passing a ceiling BELOW the
#       drive's registered floor is overridden and told so -- 20 runners still carry the Kingston's numbers.
#
# Usage: tools/cool_down.sh [MAXC|auto] [MAXWAIT] [LOG] [MINWAIT]
#   env: NVME_TEMP_CSV / NVME_TEMP_FIELD (tests), COOL_POLL, COOL_MINWAIT, RLKV_SSD_DIR (drive derivation)
set -u
MAXC_IN=${1:-auto}; MAXWAIT=${2:-1200}; LOG=${3:-/dev/stdout}
CSV=${NVME_TEMP_CSV:-logs/nvme_temp.csv}
HERE=$(dirname "$0")

# Resolve the drive ALWAYS, not only when the caller left things blank: 19 runners pass BOTH
# an explicit NVME_TEMP_FIELD and the Kingston's 45, which used to skip this block entirely and
# silently bypass the floor correction below (found 09-02 while launching T38's re-run).
FIELD=${NVME_TEMP_FIELD:-}
eval "$("$HERE/tier_ident.sh" "${TIER_DIR:-${RLKV_SSD_DIR:-data/ssd_tier}}" 2>/dev/null)" || true
FIELD=${FIELD:-${TIER_TEMP_FIELD:-}}
FLOOR=${TIER_COOL_C:-}
FIELD=${FIELD:-2}
if [ "$MAXC_IN" = auto ]; then
  MAXC=${FLOOR:-45}
else
  MAXC=$MAXC_IN
  # a caller carrying another drive's ceiling would wait the full budget every time and call it a cool drive
  if [ -n "$FLOOR" ] && [ "$MAXC" -lt "$FLOOR" ] 2>/dev/null; then
    echo "$(date +%H:%M:%S) cool-down: caller asked for ${MAXC} C but ${TIER_DRIVE:-this drive} floors at ${FLOOR} C — using ${FLOOR}" >> "$LOG"
    MAXC=$FLOOR
  fi
fi
MINWAIT=${4:-${COOL_MINWAIT:-$MAXWAIT}}
[ "$MINWAIT" -gt "$MAXWAIT" ] 2>/dev/null && MINWAIT=$MAXWAIT

T0=$(date +%s)
while true; do
  T=$(tail -1 "$CSV" 2>/dev/null | cut -d, -f"$FIELD"); T=${T:-0}
  EL=$(( $(date +%s) - T0 ))
  if [ "$EL" -ge "$MINWAIT" ] && [ "$T" -le "$MAXC" ] 2>/dev/null; then
    echo "$(date +%H:%M:%S) cool-down: drive(field $FIELD) ${T} C <= ${MAXC} after ${EL}s (idle floor ${MINWAIT}s)" >> "$LOG"; exit 0
  fi
  if [ "$EL" -ge "$MAXWAIT" ]; then
    echo "$(date +%H:%M:%S) cool-down: drive(field $FIELD) still ${T} C after ${MAXWAIT}s — starting anyway" >> "$LOG"; exit 0
  fi
  sleep "${COOL_POLL:-30}"
done
