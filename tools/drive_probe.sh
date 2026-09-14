#!/bin/bash
# DRIVE PROBE (T105, 2026-09-14): the tier's own I/O pattern at the tier's own footprint, no engine.
#
# The purchase case (docs/notes/ssd_purchase_case.md) found the Kingston's collapse only at the 400 GB working
# footprint -- every 20-100 GB probe measured the SLC cache and said the drive was fine. This runs tools/tier_replay.py
# (32-thread 8 MB O_DIRECT create/read/unlink, the pattern of bounded_fs_tier.py) to a FOOTPRINT of 400 GB and then
# DURATION seconds of mixed steady state, and asks tools/drive_gate.py to judge the csv against this SERIAL's baseline.
# The first probe on a drive becomes its baseline. ~20 minutes and ~0.7 TB of writes; refuses while any engine or GPU
# tenant runs; holds the trim keeper for its duration; clears the two scratch tier directories (what every runner
# clears before its own engine) if the footprint would not fit, and never touches /mnt/tier/models.
# Usage: drive_probe.sh [duration_s=600] [footprint_gb=400]     exit 0 PASS, 1 FAIL / could not run
cd "$(dirname "$0")/.." || exit 1
DUR=${1:-600}; FOOT=${2:-400}; LOG=logs/drive_probe.log
say() { echo "$(date '+%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
pgrep -f "vll[m] serv[e]" >/dev/null 2>&1 && { say "engine running -- refusing to probe"; exit 1; }
[ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | grep -c .)" = 0 ] || { say "GPU busy -- refusing to probe"; exit 1; }
eval "$(bash tools/tier_ident.sh /mnt/tier/ssd_tier | grep -E '^TIER_(DEVICE|SERIAL|DRIVE)=')"
SERIAL=${TIER_SERIAL:-unknown}
mkdir -p logs/drive_probe
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
if [ "${FREE:-0}" -lt $((FOOT + 30)) ]; then
  say "tier has ${FREE}G free, the probe needs $((FOOT + 30))G: clearing the two scratch directories (no engine is alive)"
  rm -rf /mnt/tier/ssd_tier/* /mnt/tier/lmcache_disk/* 2>/dev/null || true
  FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9)
  [ "${FREE:-0}" -ge $((FOOT + 30)) ] || { say "still only ${FREE}G free -- cannot probe at the working footprint"; exit 1; }
fi
CSV=logs/drive_probe/${SERIAL}_$(date +%s).csv
say "probe start: ${TIER_DRIVE:-UNREGISTERED} serial $SERIAL on ${TIER_DEVICE:-?}, footprint ${FOOT} GB, steady ${DUR} s -> $CSV"
touch logs/TRIM_HOLD
mkdir -p /mnt/tier/drive_probe
.venv/bin/python3 tools/tier_replay.py --dir /mnt/tier/drive_probe --footprint-gb "$FOOT" --duration-s "$DUR" --csv "$CSV" >> "$LOG" 2>&1; RC=$?
rm -rf /mnt/tier/drive_probe; rm -f logs/TRIM_HOLD
[ "$RC" = 0 ] || { say "probe run failed (rc=$RC) -- see $LOG"; exit 1; }
.venv/bin/python3 tools/drive_gate.py --probe-verdict "$CSV" --serial "$SERIAL" | tee -a "$LOG"
exit "${PIPESTATUS[0]}"
