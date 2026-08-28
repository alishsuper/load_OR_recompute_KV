#!/bin/bash
# TRIM KEEPER — periodic fstrim of the tier's filesystem while arms run.
#
# WHY (08-28 13:00). sar's 10-minute disk trace, kept all week by sysstat, shows the SSD tier
# saturating the Kingston at ~1,600 queued 127 kB requests in every Llama arm, and the two
# substrate states differ only in the drive's service latency at that depth: fast arms 121-165 ms
# await (10-12k IOPS, 1.5 GB/s mixed), slow arms 187-227 ms (7-8k IOPS, 0.9 GB/s), the lookup wait
# following it 7-10 s vs 13-16 s. The slow state arrives hours into sustained tier churn
# (belady_rec_v8b flipped at 01:40 on 08-27; belady_rec_g9 was slow from its start after 10 h of
# arms) and lifts after idle time or a trim (the 08-27 22:16 fstrim reclaimed 1.2 TiB; v9 an hour
# later was fast). / is mounted without discard and fstrim.timer is weekly, while each arm fills a
# 400 GB tier and then evicts continuously -- every unlinked block file is stale to the drive until
# a trim, so the drive's spare pool is consumed within hours and garbage collection competes with
# host I/O (the drive sits in thermal state T1 throughout, either way).
#
# HYPOTHESIS UNDER TEST: with fstrim every INTERVAL seconds, no arm enters the slow state
# (sar await stays < 170 ms, lookup wait < 11 s/lookup). FALSIFIER: an arm flips to await > 190 ms
# / wait > 12.8 s while trimmed -> untrimmed churn is not the trigger. The bytes each pass reclaims
# measure the churn directly. The A/B's "fstrim moved the wait 1.04x" (drift C) was measured in the
# FAST state and says nothing about recovery from the slow one.
#
# Sudo: /etc/sudoers.d/rlkv-ssd allows /usr/sbin/fstrim. One pass over 1.2 TiB took < 1 min.
# Usage: trim_keeper.sh [interval_s=1800] [mount=/] [log=logs/trim_keeper.log]
set -u
INTERVAL=${1:-1800}; MNT=${2:-/}; LOG=${3:-logs/trim_keeper.log}
cd /home/alisher/RL_KV
while true; do
  T0=$(date +%s)
  OUT=$(sudo -n /usr/sbin/fstrim -v "$MNT" 2>&1); RC=$?
  echo "$(date '+%m-%d %H:%M:%S') rc=$RC took=$(( $(date +%s) - T0 ))s $OUT" >> "$LOG"
  sleep "$INTERVAL"
done
