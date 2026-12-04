#!/bin/bash
# DRIVE KEEPER (T105, 2026-09-14): the in-arm half of the drive gate, from OUTSIDE any runner.
#
# Every INTERVAL seconds it appends one /proc/diskstats row for the tier device (resolved by SERIAL through
# tools/drive/tier_ident.sh, never by kernel name -- the names swapped on 09-08 and again on 09-14) to logs/tier_await.csv,
# so the trailing await of the drive is on disk at 30-second resolution whether or not an arm is running. Every 60 s,
# while an engine AND a client are alive, it asks tools/guards/drive_gate.py --arm to judge the live arm's trailing ten
# minutes against the ten before. On ABORT it ends the client BY PID (never a pattern kill with the engine's or the
# client's name in it -- the split-literal rule of 09-06), writes logs/ARM_ALERT, logs/DRIVE_HOLD (the launch gate
# refuses while it exists; a human removes it after looking), logs/.effect_fail_<arm> (the runners' no-retry marker)
# and logs/.substrate_void_<arm> (the arm is VOID by substrate, not FAIL by treatment).
#
# It never judges an arm it has already aborted, and it never kills anything but the client. Detached like the other
# keepers; armed by scripts/keepers_up.sh with an anchored pattern. Usage: drive_keeper.sh [interval_s] [csv]
cd "$(dirname "$0")/../.." || exit 1
IV=${1:-30}; CSV=${2:-logs/tier_await.csv}; LOG=logs/drive_keeper.log; V='vllm '; B='bench_cl'
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> "$LOG"; }
eval "$(bash tools/drive/tier_ident.sh /mnt/tier/ssd_tier 2>/dev/null | grep -E '^TIER_(DEVICE|DRIVE|SERIAL)=')"
DEV=$(basename "${TIER_DEVICE:-}")
[ -n "$DEV" ] || { say "no tier device resolved from /mnt/tier/ssd_tier -- exiting"; exit 1; }
say "drive keeper started (pid $$) dev=$DEV drive=${TIER_DRIVE:-UNREGISTERED} serial=${TIER_SERIAL:-?} every ${IV}s -> $CSV"
[ -s "$CSV" ] || echo "t,dev,rd_ios,wr_ios,rd_sec,wr_sec,rd_ticks,wr_ticks,io_ticks" > "$CSV"
declare -A SEEN; LASTJ=0
while true; do
  NOW=$(date +%s)
  # /proc/diskstats: $3 name, $4 rd_ios, $6 rd_sectors, $7 rd_ticks(ms), $8 wr_ios, $10 wr_sectors, $11 wr_ticks(ms),
  # $13 io_ticks (ms the device had I/O in flight -- the utilisation the stall rule needs)
  awk -v d="$DEV" -v t="$NOW" '$3==d {printf("%d,%s,%s,%s,%s,%s,%s,%s,%s\n", t, d, $4, $8, $6, $10, $7, $11, $13)}' /proc/diskstats >> "$CSV"
  if [ $((NOW - LASTJ)) -ge 60 ]; then
    LASTJ=$NOW
    S=$(ls -t logs/serve_*.log 2>/dev/null | head -1)
    if [ -n "$S" ] && pgrep -f "${V}serve" >/dev/null 2>&1 && pgrep -f "${B}ient.py" >/dev/null 2>&1; then
      A=$(basename "$S" .log | sed -E 's/^serve_(standard_lru|lmcache)_//')
      if [ -z "${SEEN[$A]}" ]; then SEEN[$A]=$NOW; say "watching $A (client seen $(date -d @"$NOW" '+%H:%M:%S'); warm-up 600 s)"; fi
      if [ ! -f "logs/.substrate_void_${A}" ]; then
        OUT=$(.venv/bin/python3 tools/guards/drive_gate.py --arm "$A" --since "${SEEN[$A]}" --csv "$CSV" 2>&1); RC=$?
        if [ "$RC" = 2 ]; then
          say "DRIVE ABORT on $A: $OUT"
          echo "DRIVE_ABORT $A $(date '+%m-%d %H:%M') -- $OUT (see logs/drive_keeper.log)" > logs/ARM_ALERT
          { echo "DRIVE_ABORT $A $(date '+%m-%d %H:%M')"; echo "$OUT"; echo "remove this file after looking at the drive (tools/drive/drain_check.py, tools/drive/drive_health.py)"; } > logs/DRIVE_HOLD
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
