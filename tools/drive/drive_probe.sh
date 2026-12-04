#!/bin/bash
# DRIVE PROBE (T105, 2026-09-14): the tier's own I/O pattern at the tier's own footprint, no engine.
#
# The purchase case (docs/notes/ssd_purchase_case.md) found the Kingston's collapse only at the 400 GB working
# footprint -- every 20-100 GB probe measured the SLC cache and said the drive was fine. This runs tools/drive/tier_replay.py
# (32-thread 8 MB O_DIRECT create/read/unlink, the pattern of bounded_fs_tier.py) to a FOOTPRINT of 400 GB and then
# DURATION seconds of mixed steady state, and asks tools/guards/drive_gate.py to judge the csv against this SERIAL's baseline.
# The first probe on a drive becomes its baseline. ~20 minutes and ~0.7 TB of writes; refuses while any engine or GPU
# tenant runs; holds the trim keeper for its duration; ALWAYS clears the two scratch tier directories first (what every
# runner clears before its own engine), and never touches /mnt/tier/models.
# 10-05 (the user's word): until now the residue was cleared only when the footprint would not fit. On 10-04 22:08 it did
# fit -- on top of 361 GB of LMCache files -- so the probe ran with the drive 85 % full and failed (p25 0.88 against 1.24
# GB/s, 57 % slow windows); the same drive passed at its registered footprint thirteen hours later. A probe measures the
# drive at 400 GB, not at whatever the last arm left behind plus 400.
# Usage: drive_probe.sh [duration_s=600] [footprint_gb=400]     exit 0 PASS, 1 FAIL / could not run
cd "$(dirname "$0")/../.." || exit 1
DUR=${1:-600}; FOOT=${2:-400}; LOG=logs/drive_probe.log
say() { echo "$(date '+%m-%d %H:%M:%S') $*" | tee -a "$LOG"; }
pgrep -f "vll[m] serv[e]" >/dev/null 2>&1 && { say "engine running -- refusing to probe"; exit 1; }
[ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | grep -c .)" = 0 ] || { say "GPU busy -- refusing to probe"; exit 1; }
eval "$(bash tools/drive/tier_ident.sh /mnt/tier/ssd_tier | grep -E '^TIER_(DEVICE|SERIAL|DRIVE)=')"
SERIAL=${TIER_SERIAL:-unknown}
mkdir -p logs/drive_probe
RES=$(du -sBG /mnt/tier/ssd_tier /mnt/tier/lmcache_disk 2>/dev/null | awk '{s += $1} END {print s + 0}')
if [ "${RES:-0}" -gt 1 ]; then
  say "clearing ${RES}G of scratch residue first (no engine is alive): the probe's footprint is its own, never the residue plus it"
  # 10-06: `rm -rf dir/*` failed silently on 23,868 files (argument list too long) and this probe started on top of 373 GB
  # under a line that said "(scratch cleared)". tools/drive/clear_dir.sh deletes without an argument list and looks afterwards.
  bash tools/drive/clear_dir.sh /mnt/tier/ssd_tier /mnt/tier/lmcache_disk 2>&1 | tee -a "$LOG"
  [ "${PIPESTATUS[0]}" = 0 ] || { say "the scratch directories could NOT be emptied -- refusing to probe on top of residue"; exit 1; }
fi
FREE=$(df -BG --output=avail /mnt/tier | tail -1 | tr -dc 0-9); USED=$(df -BG --output=used /mnt/tier | tail -1 | tr -dc 0-9)
[ "${FREE:-0}" -ge $((FOOT + 30)) ] || { say "only ${FREE}G free after clearing the scratch directories -- cannot probe at the working footprint"; exit 1; }
say "tier before the probe: ${USED}G used, ${FREE}G free (scratch cleared)"
CSV=logs/drive_probe/${SERIAL}_$(date +%s).csv
say "probe start: ${TIER_DRIVE:-UNREGISTERED} serial $SERIAL on ${TIER_DEVICE:-?}, footprint ${FOOT} GB, steady ${DUR} s -> $CSV"
touch logs/TRIM_HOLD
mkdir -p /mnt/tier/drive_probe
.venv/bin/python3 tools/drive/tier_replay.py --dir /mnt/tier/drive_probe --footprint-gb "$FOOT" --duration-s "$DUR" --csv "$CSV" >> "$LOG" 2>&1; RC=$?
rm -rf /mnt/tier/drive_probe; rm -f logs/TRIM_HOLD
[ "$RC" = 0 ] || { say "probe run failed (rc=$RC) -- see $LOG"; exit 1; }
.venv/bin/python3 tools/guards/drive_gate.py --probe-verdict "$CSV" --serial "$SERIAL" | tee -a "$LOG"
exit "${PIPESTATUS[0]}"
