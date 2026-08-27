#!/bin/bash
# STALL PROFILER — is the host BUSY or WAITING while the GPU does nothing?
#
# WHY. On matched same-day pairs the tier arm's GPU is STALLED (sm 0 AND mem-controller 0)
# 36.9% of the time against its bypass twin's 9.9% — a 4.2x larger tier-induced stall on Llama
# than on Qwen, in the same direction as the TTFT sign flip. First quantity in six experiments
# to discriminate the models. But it is a SYMPTOM: we know the device is blocked, not on what.
#
# THE DISCRIMINATOR THIS ADDS. Two very different causes produce an identical idle GPU:
#   * host BUSY   — CPU burning while the GPU waits: Python overhead, scheduling, connector
#                   bookkeeping. Fixable in software, and it would explain why five dose and
#                   parallelism tests came back null (they change transfer volume, not host work).
#   * host WAITING — CPU idle too: something external gates the batch (lock, IPC, peer worker).
# Sampling CPU-time deltas beside the GPU duty cycle separates them.
#
# WHY NOT py-spy. It would give Python stacks directly, but this box has
# kernel.yama.ptrace_scope=1 and no passwordless sudo, so py-spy returns "Permission Denied".
# Raising ptrace_scope is a system-wide security change on a SHARED machine and is not ours to
# make. Everything here reads /proc and needs no privileges.
#
# COST. Reads /proc and one nvidia-smi per interval. Default 1 s: the engine is never paused,
# so the profiler cannot manufacture the stall it measures — the same reason the idle sampler
# runs at 250 ms rather than faster.
#
# Usage:  stall_profiler.sh <arm_tag> [interval_sec]   ->  logs/stall_<arm>.csv
set -u
ARM=${1:?usage: stall_profiler.sh <arm_tag> [interval_sec]}
IV=${2:-1}
OUT="logs/stall_${ARM}.csv"
echo "t,sm,mem,proc,threads_R,threads_S,threads_D,utime_d,stime_d" > "$OUT"

declare -A PREV_U PREV_S
while true; do
  UTIL=$(nvidia-smi --query-gpu=utilization.gpu,utilization.memory \
         --format=csv,noheader,nounits 2>/dev/null | head -1)
  SM=$(echo "$UTIL" | cut -d, -f1 | tr -d ' '); MEM=$(echo "$UTIL" | cut -d, -f2 | tr -d ' ')
  NOW=$(date +%s.%N)
  for pat in 'VLLM::EngineCore' 'VLLM::Worker_TP0' 'VLLM::Worker_TP1'; do
    P=$(pgrep -f "$pat" 2>/dev/null | head -1)
    [ -n "$P" ] && [ -r "/proc/$P/stat" ] || continue
    # thread-state census: R = on CPU, S = sleeping, D = uninterruptible (usually I/O)
    R=0; S=0; D=0
    for t in /proc/$P/task/*/stat; do
      st=$(awk '{print $3}' "$t" 2>/dev/null) || continue
      case "$st" in R) R=$((R+1));; S) S=$((S+1));; D) D=$((D+1));; esac
    done
    read -r U SY < <(awk '{print $14, $15}' "/proc/$P/stat" 2>/dev/null)
    key="${pat##*::}"
    UD=$(( ${U:-0} - ${PREV_U[$key]:-${U:-0}} )); SD=$(( ${SY:-0} - ${PREV_S[$key]:-${SY:-0}} ))
    PREV_U[$key]=${U:-0}; PREV_S[$key]=${SY:-0}
    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
      "$NOW" "${SM:-0}" "${MEM:-0}" "$key" "$R" "$S" "$D" "$UD" "$SD" >> "$OUT"
  done
  sleep "$IV"
done
