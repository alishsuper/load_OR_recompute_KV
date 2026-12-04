#!/bin/bash
# ARCHIVE THE DRIVE'S OWN COUNTERS, DAILY, BY SERIAL (T120, 2026-09-22).
#
# WHY. Replacing the tier drive needs one thing the user cannot get any other way: PROOF for the advisor that the old one cannot
# be used any more (user, 09-21: "we don't have a blocker to buy a new crucial. but I must prove to my advisor that we can't use
# the old one anymore"). A proof of decline is a TREND, and on 09-22 we had one SMART snapshot in the whole project -- a single
# file from 08-27. logs/write_budget.csv keeps sectors written, which is one line of the story; wear, spare, media errors,
# unsafe shutdowns and the thermal counters are the rest, and none of them was being kept.
#
# The same lesson arrived twice this week from the other direction: sysstat keeps seven days, and the 09-22 rotation deleted the
# disk-activity history that a drive-guard test calibrated on, which refused a launch. Anything that rotates is not evidence.
#
# WHAT IT DOES. Once per PERIOD (default 6 h, so a missed day still leaves points), for each NVMe device it can see: read
# `nvme smart-log`, key the file by the drive's SERIAL -- never by nvme0/nvme1, which the kernel swaps between boots (it did on
# 09-08 and again on 09-14) -- and append one row to logs/nvme_smart/<serial>.csv. The full text of each reading is kept once a
# day under logs/nvme_smart/raw/, so a counter nobody thought to parse is still recoverable later.
#
# WHAT IT IS NOT EVIDENCE OF. A LEVEL read once proves nothing here, and one level on this drive is visibly untrustworthy: the
# Crucial reports 595.50 TB written against 242 power_on_hours, which would be 683 MB/s sustained for every hour it has ever been
# powered. Either the hour counter or the unit counter is wrong on this model, so the drive case is built on the SLOPE of counters
# sampled by this file over days -- percentage_used, available_spare, media_errors -- and never on a ratio taken at one instant.
#
# Usage: tools/drive/smart_archiver.sh [period_s] [logfile]     (started by scripts/keepers_up.sh)
set -u
cd "$(dirname "$0")/../.." || exit 1
PERIOD=${1:-21600}; LOG=${2:-logs/smart_archiver.log}
DIR=${RLKV_SMART_DIR:-logs/nvme_smart}; RAW=$DIR/raw
mkdir -p "$RAW"
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> "$LOG"; }
# Every path the reading comes through is a variable, so the parser can be exercised against canned `nvme smart-log` text on a
# machine with no drive at all. The defaults are the real ones; the tests override them. This is not scaffolding for its own
# sake -- the first snapshot silently emptied three of sixteen columns, and nothing but a test on known text catches that.
NVME=${RLKV_NVME_BIN:-$(command -v nvme || echo /usr/sbin/nvme)}
DEVGLOB=${RLKV_NVME_DEVGLOB:-/dev/nvme[0-9]n1}
BYID=${RLKV_NVME_BYID:-/dev/disk/by-id}
SUDO=${RLKV_NVME_SUDO-sudo -n}

snapshot() {
  local dev serial line f out today
  for dev in $DEVGLOB; do
    [ -e "$dev" ] || continue
    out=$($SUDO "$NVME" smart-log "$dev" 2>/dev/null) || out=$("$NVME" smart-log "$dev" 2>/dev/null) || continue
    [ -n "$out" ] || continue
    # THE SERIAL, from /dev/disk/by-id -- `nvme id-ctrl` needs a password here, and keying by nvme0/nvme1 is exactly what this
    # tool exists to avoid: the kernel swapped those names on 09-08 and again on 09-14, so two drives would share one file.
    serial=$(for l in "$BYID"/nvme-*; do
               case "$l" in *-part*|*eui*) continue;; esac
               [ "$(readlink -f "$l")" = "$dev" ] && { basename "$l" | sed 's/.*_//'; break; }
             done)
    [ -n "$serial" ] || { say "REFUSING $dev: no serial in $BYID -- a row keyed by device name is not evidence"; continue; }
    f=$DIR/$serial.csv
    [ -s "$f" ] || echo "t,iso,dev,serial,pct_used,spare,spare_thresh,media_errors,critical_warning,unsafe_shutdowns,power_on_hours,data_units_written,tb_written,temp_c,t1_total,t2_total" > "$f"
    # one field per key, taken from the value BEFORE any parenthetical: "Data Units Written : 1163093281 (595.50 TB)" must not
    # become 1163093281595.50 -- the first snapshot did exactly that and reported 120,797,081,161,848 units.
    # The KEY is padded with tabs ("available_spare\t\t\t\t: 99%"), so it must be trimmed before matching -- an untrimmed
    # anchored pattern silently returns nothing, which is how the first snapshot lost spare, temperature and the TB figure.
    read_field() { echo "$out" | awk -F: -v k="$1" 'BEGIN{IGNORECASE=1}
        { key=$1; gsub(/^[ \t]+|[ \t]+$/,"",key) }
        tolower(key) ~ k { v=$2; sub(/\(.*/,"",v); gsub(/[^0-9-]/,"",v); print v; exit }'; }
    local units tb
    units=$(read_field '^data units written$')
    # TB is COMPUTED, not parsed: a data unit is 1,000 x 512 B, so TB = units x 512000 / 1e12. The drive prints the same figure
    # in a parenthetical, but reading it needs awk's 3-argument match(), which is a GNU extension this box's awk does not have.
    tb=$(awk -v u="${units:-0}" 'BEGIN{ if (u+0 > 0) printf "%.2f", u * 512000 / 1e12 }')
    line="$(date +%s),$(date -Iseconds),$(basename "$dev"),$serial"
    line="$line,$(read_field '^percentage_used$'),$(read_field '^available_spare$'),$(read_field '^available_spare_threshold$')"
    line="$line,$(read_field '^media_errors$'),$(read_field '^critical_warning$'),$(read_field '^unsafe_shutdowns$')"
    line="$line,$(read_field '^power_on_hours$'),${units},${tb},$(read_field '^temperature$')"
    line="$line,$(read_field 'thermal management t1 total time'),$(read_field 'thermal management t2 total time')"
    echo "$line" >> "$f"
    today=$RAW/${serial}_$(date +%Y%m%d).txt
    [ -e "$today" ] || { echo "$out" > "$today"; say "raw reading kept: $(basename "$today")"; }
  done
}

say "smart_archiver up (period ${PERIOD}s, by SERIAL not by device name)"
snapshot
say "first snapshot taken: $(cat "$DIR"/*.csv 2>/dev/null | grep -c '^[0-9]') row(s) across $(ls "$DIR"/*.csv 2>/dev/null | wc -l) drive(s)"
while true; do
  sleep "$PERIOD"
  [ -f logs/SMART_ARCHIVER_HOLD ] && continue
  snapshot
done
