#!/bin/bash
# HOST-STATE SAMPLER — the trace that was missing when the slow state came back (08-28 11:35).
#
# belady_rec_g9 (08:40–11:33) ran at 15.6 s per SSD lookup with the CPU profile pinned to
# `performance` (keeper log clean), identical config to belady_rec_v9 12 h earlier at 7.9 s.
# The A/B reproduced the slow state with `power-saver`, but this recurrence had another
# trigger. /proc/vmstat showed 2.7 GB swapped out and 1.2 GB swapped in since boot and kswapd
# with 15 min of CPU; nothing tells us WHEN. This logs, every POLL seconds, the host signals
# that could carry the slow state so the next occurrence can be matched to its trigger:
#   load1 · PSI (cpu/memory/io, "some" and "full" totals, us) · swap in/out pages ·
#   mean CPU MHz across cores · CPU Tctl (k10temp) · EPP · power profile · swap used MB
# Reads /proc and sysfs only. No sudo, no perturbation. One row per POLL.
#
# Usage: host_state_sampler.sh [poll_s=10] [out=logs/host_state.csv]
set -u
POLL=${1:-10}; OUT=${2:-logs/host_state.csv}
cd "$(dirname "$0")/../.."
psi() { awk -v k="$1" '$1==k {for(i=1;i<=NF;i++) if($i ~ /^total=/){sub("total=","",$i); print $i}}' /proc/pressure/$2 2>/dev/null; }
tctl() { for h in /sys/class/hwmon/hwmon*; do [ "$(cat $h/name 2>/dev/null)" = "k10temp" ] && { cat $h/temp1_input 2>/dev/null; return; }; done; echo ""; }
[ -s "$OUT" ] || echo "t,load1,psi_cpu_some,psi_cpu_full,psi_mem_some,psi_mem_full,psi_io_some,psi_io_full,pswpin,pswpout,cpu_mhz_mean,cpu_tctl_c,epp,profile,swap_used_mb" > "$OUT"
while true; do
  L1=$(cut -d' ' -f1 /proc/loadavg)
  MHZ=$(awk '/MHz/ {s+=$4; n++} END {if(n) printf "%.0f", s/n}' /proc/cpuinfo)
  T=$(tctl); T=${T:+$((T/1000))}
  SW=$(awk '/SwapTotal/ {t=$2} /SwapFree/ {f=$2} END {print int((t-f)/1024)}' /proc/meminfo)
  echo "$(date +%s),$L1,$(psi some cpu),$(psi full cpu),$(psi some memory),$(psi full memory),$(psi some io),$(psi full io),$(awk '$1=="pswpin"{print $2}' /proc/vmstat),$(awk '$1=="pswpout"{print $2}' /proc/vmstat),${MHZ},${T},$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference 2>/dev/null),$(powerprofilesctl get 2>/dev/null),$SW" >> "$OUT"
  sleep "$POLL"
done
