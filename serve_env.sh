#!/usr/bin/env bash
# Environment for launching `vllm serve` in this project.
#
# config/hw_scope.pin_gpu() applies these when Python drives the engine, but a
# CLI-launched server never imports it -- so the same fixes have to be exported
# here. Keep the two in sync; see rl-kv-cache-tiering-spec.md Phase 0 findings
# for why each one is needed.
PROJ=/home/alisher/RL_KV

# GPU SCOPING. This was pinned to device 0 when the server was shared, and it
# silently capped us at one of two RTX 3090s -- `--tensor-parallel-size 2`
# aborted with "World size (2) is larger than the number of available GPUs (1)"
# because vLLM never saw the second card. With exclusive access, TP=2 needs
# both. Kept OPT-IN rather than defaulting to both devices: TP=2 halves prefill
# time, which halves the value of a cache hit and therefore the eviction
# headroom this project measures, so it must be a deliberate choice per run.
if [ "${TENSOR_PARALLEL:-1}" = "1" ]; then
  export CUDA_VISIBLE_DEVICES=0
else
  export CUDA_VISIBLE_DEVICES=0,1
fi
export CUDA_HOME="$PROJ/.venv/lib/python3.12/site-packages/nvidia/cu13"
export PATH="$PROJ/.venv/bin:$PATH"                 # ninja lives here
export VLLM_USE_FLASHINFER_SAMPLER=0                # flashinfer/nvcc header mismatch
export PYTHONHASHSEED=0                             # stable cross-process block hashes
