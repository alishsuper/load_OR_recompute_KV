#!/bin/bash
# T22 — DRIVE-ONLY REPLAY of the tier's I/O pattern on the Kingston, no vLLM, no GPU (08-28 23:30).
#
# WHY. Risk 1's slow substrate state is the SSD's per-request service latency under the tier's
# saturated queue; T19 shows the drive alternating between ~120-160 ms and ~190-230 ms levels on
# its own under sustained mixed I/O. This is the demonstration: reproduce the pattern with fio and
# nothing else running — ~1,600 outstanding 128 kB requests, reads = writes, ~1.5 GB/s total, over
# a 400 GB file set (the tier's footprint) — for RUNTIME seconds, logging completion latency per
# 10 s window. sar keeps sampling nvme0n1 in parallel, so the readout is the same instrument that
# separated the arms (await), plus fio's own clat.
#
# PRE-REGISTERED 2026-08-28 23:30, before it ran: both levels appear within 90 min — >= 30% of the
# 10 s windows at mean clat >= 180 ms AND >= 20% at <= 165 ms (fast). FALSIFIER: one level only for
# the whole run at the tier's load => the switching needs vLLM's specific pattern (then instrument
# the tier's own per-load latency). Needs the disk to itself: waits for 5 quiet minutes (no engine),
# holds the trim keeper, and removes its 400 GB file set at the end. Never writes a false marker.
set -u
cd "$(dirname "$0")/.."
RUNTIME=${1:-5400}; SIZE_GB=${2:-400}
LOCK=logs/.drive_replay.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate drive_replay, exiting" >> logs/drive_replay_chain.log; exit 0; }
LOG=logs/drive_replay_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
DIR=data/fio_probe
trap 'rm -f logs/TRIM_HOLD; rm -rf "$DIR"; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
[ "$FREE_GB" -gt $((SIZE_GB + 200)) ] || { say "REFUSING: only ${FREE_GB} GB free on /"; echo "=== DRIVE REPLAY FAILED: disk ===" >> $LOG; exit 1; }
command -v fio >/dev/null || { say "REFUSING: fio not installed"; echo "=== DRIVE REPLAY FAILED: no fio ===" >> $LOG; exit 1; }
touch logs/TRIM_HOLD
mkdir -p "$DIR" logs/fio_probe
T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim before the replay: $T"
say "=== REPLAY START runtime=${RUNTIME}s size=${SIZE_GB}G (nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ==="
# 4 jobs x iodepth 400 = 1,600 outstanding; 128k; 50/50 mixed; rate-capped at ~1.5 GB/s total (the arms' level).
fio --name=tier_replay --directory="$DIR" --filename_format='blk.$jobnum' --nrfiles=1 \
    --size=$((SIZE_GB / 4))G --rw=randrw --rwmixread=50 --bs=128k --direct=1 --ioengine=libaio \
    --iodepth=400 --numjobs=4 --group_reporting --time_based --runtime="$RUNTIME" \
    --rate=190m,190m --write_lat_log=logs/fio_probe/replay --log_avg_msec=10000 --log_unix_epoch=1 \
    --output=logs/fio_probe/replay.json --output-format=json > logs/fio_probe/replay.out 2>&1
RC=$?
say "fio exit $RC"
if [ "$RC" = 0 ] && ls logs/fio_probe/replay_clat.*.log >/dev/null 2>&1; then
  .venv/bin/python - >> $LOG 2>&1 <<'PY'
import glob, statistics as st
# fio clat log: time_ms, value_ns (or us with log_avg), direction, bs -- averaged per 10 s window per job
wins = {}
for f in glob.glob("logs/fio_probe/replay_clat.*.log"):
    for line in open(f):
        p = line.strip().split(",")
        if len(p) < 3: continue
        t = int(p[0]) // 10000; v = float(p[1]) / 1e6   # ns -> ms
        wins.setdefault(t, []).append(v)
series = [st.mean(v) for _, v in sorted(wins.items())]
n = len(series); slow = sum(1 for m in series if m >= 180); fast = sum(1 for m in series if m <= 165)
print(f"DRIVE REPLAY: {n} windows of 10 s; mean clat {st.mean(series):.0f} ms; p25 {sorted(series)[n//4]:.0f} p75 {sorted(series)[3*n//4]:.0f}")
print(f"  slow (>=180 ms): {100*slow/n:.0f}%   fast (<=165 ms): {100*fast/n:.0f}%")
runs = []; cur = None; length = 0
for m in series:
    lvl = "S" if m >= 180 else ("F" if m <= 165 else "M")
    if lvl == cur: length += 1
    else:
        if cur: runs.append((cur, length))
        cur, length = lvl, 1
runs.append((cur, length))
print("  level runs (10 s windows): " + " ".join(f"{l}{k}" for l, k in runs[:60]))
both = slow / n >= 0.30 and fast / n >= 0.20
print("  pre-registered: both levels, >=30% slow and >=20% fast.", "CONSISTENT: the drive switches levels with nothing but fio running" if both else "FALSIFIER TRIPPED: one level only -- the switching needs the stack's own pattern")
PY
  echo "=== DRIVE REPLAY COMPLETE ===" >> $LOG
else
  echo "=== DRIVE REPLAY FAILED: fio rc=$RC ===" >> $LOG
  echo "ARM_FAILED drive_replay $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
