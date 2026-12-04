#!/bin/bash
# REAP A DEAD OR WEDGED ENGINE — the teardown every runner used to inline.
#
# Order matters and was learned the hard way (08-26): end the CLIENT first so no runner can
# mistake a still-writing partial for progress, then the API server, then the engine core and
# TP workers. TERM first, KILL after a grace period, because a KILLed vLLM leaks its 65 GB
# /dev/shm region (tools/run/reap_shm.sh cleans that up before the next preflight).
#
# Patterns are split so this script's own command line never matches itself (three runners
# self-killed with exit 144 on 08-25 from a bare `pkill -f`).
set -u
V='vllm '; B='bench_cl'
for pat in "${B}ient.py" "${V}serve" 'VLLM::EngineCore' 'VLLM::Worker'; do
  pkill -TERM -f "$pat" 2>/dev/null
done
sleep 8
left=0
for pat in "${B}ient.py" "${V}serve" 'VLLM::EngineCore' 'VLLM::Worker'; do
  if pgrep -f "$pat" >/dev/null 2>&1; then pkill -KILL -f "$pat" 2>/dev/null; left=$((left+1)); fi
done
sleep 2
echo "$(date +%H:%M:%S) reap_engine: done ($left pattern(s) needed KILL); engines left: $(pgrep -fc "${V}serve")"
