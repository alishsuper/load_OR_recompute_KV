#!/bin/bash
# NVMe TEMPERATURE SAMPLER — the tier's disk runs at its thermal limit and nobody was looking.
#
# 08-27 15:50: sudo nvme smart-log on the tier drive (Kingston SFYRD2000G, Phison E18) read
# composite 75 C / sensor-2 89 C with 237 lifetime minutes above the warning threshold, while
# an open-loop arm was running. The 3,710 ms Era-8a -> 8b drift is confined to the SSD-lookup
# wait (14.5 -> 8.6 s/lookup at identical code, config, bytes and hit count), and a drive that
# throttles under our ~10 TB/arm write load is one of two candidates left. No arm before this
# carried a disk temperature, so the question could not be asked of banked data.
#
# Reads sysfs only (no sudo, no perturbation). One row per interval, all NVMe hwmon sensors.
# Runs across arm boundaries; correlate with per-minute RLKV-SSD loads by wall clock.
#
# Usage:  nvme_temp_sampler.sh [interval_s] [out_csv]      default 5 s, logs/nvme_temp.csv
set -u
IV=${1:-5}; OUT=${2:-logs/nvme_temp.csv}
hw=(); for h in /sys/class/hwmon/hwmon*; do case "$(cat "$h/name" 2>/dev/null)" in nvme*) hw+=("$h");; esac; done
[ ${#hw[@]} -gt 0 ] || { echo "no nvme hwmon under /sys/class/hwmon" >&2; exit 1; }
if [ ! -s "$OUT" ]; then
  hdr="t"; for h in "${hw[@]}"; do d=$(basename "$(readlink -f "$h/device")"); for t in "$h"/temp*_input; do l=$(cat "${t%_input}_label" 2>/dev/null | tr ' ' '_'); hdr="$hdr,${d}_${l:-$(basename "$t")}"; done; done
  echo "$hdr" > "$OUT"
fi
while true; do
  row=$(date +%s)
  for h in "${hw[@]}"; do for t in "$h"/temp*_input; do v=$(cat "$t" 2>/dev/null || echo ""); row="$row,${v:+$((v/1000))}"; done; done
  echo "$row" >> "$OUT"
  sleep "$IV"
done
