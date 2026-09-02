#!/bin/bash
# WRITE BUDGET KEEPER — nothing in this system was counting how much we write, and that is the gap
# that cost us the tier drive.
#
# 09-01 13:35: the Kingston's own counter read 612.53 TB written against 440 TB on 08-27 16:45 — 172.5 TB
# in 118 power-on hours = 35 TB/day = 17.5 drive-writes per day on a 2 TB consumer part, 71x the drive's
# own lifetime average rate and 28% of every byte it had ever written, laid down in five days. Its
# sustained-load performance collapsed (p25 3.15 -> 1.22 GB/s, deep stalls 3% -> 21%) while every
# reliability counter stayed clean, so no existing guard saw anything: percentage_used still reads 18%.
# We ran at seventy times the design load for five days and the box never said a word.
#
# This keeper says the word. It samples the kernel's own write counters (no sudo, no perturbation) and
# raises a flag when the PROJECTED daily write rate exceeds a budget. It never kills anything — like
# wait_watch, it reports and lets a human decide.
#
# Budget rationale: 10 TB/day is the rate at which a 3,650 TBW drive lasts a year; the Crucial's remaining
# 595 TB lasts ~2 months. It is a DAILY VOLUME, not an instantaneous rate.
#
# 09-01 15:24, first day in service: it fired during a healthy arm. A 30-minute window at 62 TB/day
# projected "OVER" while the whole T31 pair only used ~13 TB -- 2% of the Crucial's remaining life. A
# monitor that shouts during every arm is a monitor that gets ignored, so the ALERT now triggers on the
# ACTUAL volume written in the trailing 24 h, and the projected rate is reported as context only.
#
# Usage:  write_budget_keeper.sh [interval_s] [out_csv]        loop (default 300 s, logs/write_budget.csv)
#         write_budget_keeper.sh --check [csv] [budget_tb]     one-shot; prints per-device rate, exit 1 if over
#         write_budget_keeper.sh --sample-once [csv]            append one row per device and exit
#
# CSV columns: t,dev,write_sectors,boot_s   (write_sectors is cumulative since boot, 512 B units)
set -u
OUT_DEFAULT=logs/write_budget.csv
# 09-02 (T32): 10 -> 90 TB, set from the MAXIMUM SUSTAINED RATE we actually produce, not from a
# per-arm estimate. Rolling windows over logs/write_budget.csv during back-to-back arms:
#     1 h  95.7 TB/day-equivalent      4 h  83.4      12 h  69.1
# So normal operation sustains ~69 TB/day and bursts near 96. The old 10 TB budget sat below the
# cost of a SINGLE PAIR and fired hourly through every normal night (from 00:36 on 09-02) -- the
# exact 'monitor that shouts during every arm gets ignored' failure this file's header warns about.
# A first pass at 45 TB was ALSO below a normal night and was rejected the same day.
# 90 TB is ~30% above the worst sustained 12 h rate: only something pathological reaches it.
#
# Drive LIFE is a separate question and must not be an alarm -- at 69 TB/day a 535 TB remainder is
# ~8 days of continuous running, so the report prints days-left as information, every time.
BUDGET_TB_DEFAULT=90
WINDOW_S=86400      # look back at most 24 h
MIN_SPAN_S=300      # need a couple of samples before the projection means anything
ALERT=logs/WRITE_BUDGET_ALERT
ALERT_COOLDOWN_S=3600

devs() { for d in /sys/block/nvme*n1; do [ -e "$d/stat" ] && basename "$d"; done; }
boot_s() { awk '/^btime/{print $2}' /proc/stat; }

sample() {  # append one row per device
  local out=$1 now bs
  now=$(date +%s); bs=$(boot_s)
  [ -s "$out" ] || echo "t,dev,write_sectors,boot_s" > "$out"
  local d ws
  for d in $(devs); do
    ws=$(awk '{print $7}' "/sys/block/$d/stat" 2>/dev/null) || continue
    [ -n "$ws" ] && echo "$now,$d,$ws,$bs" >> "$out"
  done
}

check() {  # read csv, print projected TB/day per device, exit 1 if any over budget
  local csv=$1 budget=$2
  [ -s "$csv" ] || { echo "no samples yet: $csv"; return 0; }
  awk -F, -v budget="$budget" -v win="$WINDOW_S" -v minspan="$MIN_SPAN_S" '
    NR==1 { next }
    { t=$1+0; dev=$2; ws=$3+0; bs=$4+0
      if (t > newest_t[dev]) { newest_t[dev]=t; newest_ws[dev]=ws; newest_bs[dev]=bs }
      rows[NR]=$0 }
    END {
      over=0
      for (dev in newest_t) {
        # oldest sample within the window that shares the newest sample s boot epoch
        ot=0; ows=0
        for (i=2; i<=NR; i++) {
          split(rows[i], f, ",")
          if (f[2] != dev) continue
          if (f[4]+0 != newest_bs[dev]) continue          # different boot: counter reset, skip
          if (newest_t[dev] - (f[1]+0) > win) continue    # outside the 24 h window
          if (ot == 0 || (f[1]+0) < ot) { ot=f[1]+0; ows=f[3]+0 }
        }
        span = newest_t[dev] - ot
        if (ot == 0 || span < minspan) {
          printf "%-8s span %5ds  (need %ds before judging)\n", dev, span, minspan
          continue
        }
        tb = (newest_ws[dev] - ows) * 512 / 1e12
        if (tb < 0) { printf "%-8s counter went backwards — skipped\n", dev; continue }
        daily = tb / span * 86400
        # ALERT on the ACTUAL volume in the window, never on the projection: a busy 30 minutes
        # projects to a huge daily rate while spending almost nothing (09-01 false alarm).
        flag = (tb >= budget) ? "OVER" : "ok"
        printf "%-8s %8.2f TB in %5.1f h (rate %7.2f TB/day)  budget %g TB/24h  %s\n", dev, tb, span/3600, daily, budget, flag
        if (tb >= budget) over=1
      }
      exit over
    }' "$csv"
}

case "${1:-}" in
  --check)
    check "${2:-$OUT_DEFAULT}" "${3:-$BUDGET_TB_DEFAULT}"; exit $?;;
  --sample-once)
    sample "${2:-$OUT_DEFAULT}"; exit 0;;
esac

IV=${1:-300}; OUT=${2:-$OUT_DEFAULT}; BUDGET=${RLKV_WRITE_BUDGET_TB:-$BUDGET_TB_DEFAULT}
while true; do
  sample "$OUT"
  if ! REPORT=$(check "$OUT" "$BUDGET"); then
    AGE=$(( $(date +%s) - $(stat -c %Y "$ALERT" 2>/dev/null || echo 0) ))
    if [ "$AGE" -gt "$ALERT_COOLDOWN_S" ]; then
      { echo "$(date +'%F %T') WRITE BUDGET EXCEEDED (budget ${BUDGET} TB/day)"; echo "$REPORT"; } >> "$ALERT"
    fi
  fi
  sleep "$IV"
done
