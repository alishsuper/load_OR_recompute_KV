#!/bin/bash
# IDLE SAMPLER — records the GPU duty cycle alongside an arm, for free.
#
# WHY. On 2026-08-26 a stray 0% reading during trough_v8 turned out not to be sampling noise:
# 300 samples at 100 ms showed a strongly BIMODAL duty cycle -- 63% of samples at 100%, 26.3%
# at exactly 0%, almost nothing between. Crucially the memory-controller utilisation was 0%
# in the SAME samples, which rules out the benign reading: if the SMs were idle while the copy
# engine moved KV, memory util would be non-zero, because a transfer is memory traffic. During
# that quarter of the time the device is neither computing nor moving data. It is blocked.
#
# That is what a FAILURE TO OVERLAP transfer with compute looks like from outside, and overlap
# failure is exactly the asymmetry the PCIe null exposed: the same ~100 ms/request of transfer
# costs Llama 4,238 ms of TTFT (42.8x) and Qwen 151 ms (2.2x). If a tier-ON arm idles
# materially more than its bypass twin, that asymmetry becomes measured rather than inferred.
#
# COST. One nvidia-smi process at 250 ms. Chosen deliberately: driver queries take a lock, and
# polling faster than ~100 ms can add latency to CUDA calls -- the instrument must not create
# the stall it is looking for. At 250 ms the overhead is a rounding error on 48 threads, and
# the arms it samples are hours long.
#
# Usage:  idle_sampler.sh <arm_tag> [interval_ms]      writes logs/idle_<arm_tag>.csv
#         Runs until killed. Safe to start after an arm begins; records wall time so partial
#         coverage is still comparable.
set -u
ARM=${1:?usage: idle_sampler.sh <arm_tag> [interval_ms]}
MS=${2:-250}
OUT="logs/idle_${ARM}.csv"
echo "t_epoch,gpu,sm_util,mem_util" > "$OUT"
nvidia-smi --query-gpu=index,utilization.gpu,utilization.memory \
           --format=csv,noheader,nounits -lms "$MS" 2>/dev/null |
while IFS=, read -r idx sm mem; do
  printf '%s,%s,%s,%s\n' "$(date +%s.%N)" "${idx// /}" "${sm// /}" "${mem// /}" >> "$OUT"
done
