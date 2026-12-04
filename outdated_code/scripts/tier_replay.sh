#!/bin/bash
# T22 v2 — TIER-PATTERN REPLAY on the Kingston, no vLLM, no GPU (08-29 01:35).
#
# v1 (fio, rate-capped random 128 kB on preallocated files) ran the drive at queue depth 3 and ~0 ms:
# the raw device is not the limit at 1.5 GB/s of that pattern. The tier's real pattern is different --
# N threads creating 8 MB files with O_DIRECT writes, reading whole files back with O_DIRECT readv,
# unlinking on eviction, no rate cap (tools/tier_replay.py reproduces it exactly). This run answers:
# does THAT pattern alone, with nothing else on the box, make the drive alternate between its two
# throughput levels (fast ~1.5 GB/s mixed, slow ~0.9 GB/s; sar await 120-160 vs 190-230 ms)?
#
# PRE-REGISTERED 2026-08-29 01:35, before it ran: both levels within RUNTIME -- >= 30% of the 10 s
# windows at <= 1.0 GB/s AND >= 20% at >= 1.3 GB/s; sar await shows both bands. FALSIFIER: one level
# only for the whole run => the switching needs something beyond the I/O pattern (then instrument the
# tier's own per-load latency). Needs the disk to itself; holds the trim keeper; removes its files.
set -u
cd "$(dirname "$0")/.."
RUNTIME=${1:-4500}; SIZE_GB=${2:-400}; THREADS=${3:-32}   # the tier: 16 read + 16 write threads per worker
LOCK=logs/.tier_replay.lock
mkdir "$LOCK" 2>/dev/null || { echo "$(date +%H:%M:%S) duplicate tier_replay, exiting" >> logs/tier_replay_chain.log; exit 0; }
LOG=logs/tier_replay_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
DIR=data/tier_replay
trap 'rm -f logs/TRIM_HOLD; rm -rf "$DIR"; rmdir "$LOCK" 2>/dev/null' EXIT
: > $LOG
V='vllm '; Q=0
say "waiting for 5 quiet minutes (no engine)"
while [ $Q -lt 30 ]; do if pgrep -f "${V}serve" >/dev/null 2>&1; then Q=0; else Q=$((Q+1)); fi; sleep 10; done
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
[ "$FREE_GB" -gt $((SIZE_GB + 200)) ] || { say "REFUSING: only ${FREE_GB} GB free on /"; echo "=== TIER REPLAY FAILED: disk ===" >> $LOG; exit 1; }
touch logs/TRIM_HOLD
mkdir -p "$DIR" logs/tier_replay
T=$(sudo -n /usr/sbin/fstrim -v / 2>>$LOG) && say "fstrim before the replay: $T"
say "=== TIER REPLAY START runtime=${RUNTIME}s footprint=${SIZE_GB}G threads=$THREADS (nvme=$(tail -1 logs/nvme_temp.csv 2>/dev/null)) ==="
.venv/bin/python tools/tier_replay.py --dir "$DIR" --footprint-gb "$SIZE_GB" --block-mb 8 --threads "$THREADS" \
    --read-ratio 0.5 --duration-s "$RUNTIME" --sample-s 10 --csv logs/tier_replay/replay.csv > logs/tier_replay/replay.out 2>&1
RC=$?
say "replay exit $RC"
if [ "$RC" = 0 ] && [ -s logs/tier_replay/replay.csv ]; then
  .venv/bin/python tools/tier_replay.py --analyze logs/tier_replay/replay.csv >> $LOG 2>&1
  echo "=== TIER REPLAY COMPLETE ===" >> $LOG
else
  echo "=== TIER REPLAY FAILED: rc=$RC ===" >> $LOG
  echo "ARM_FAILED tier_replay $(date '+%m-%d %H:%M')" > logs/ARM_ALERT
fi
