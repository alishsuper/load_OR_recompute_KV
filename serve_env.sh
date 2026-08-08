#!/usr/bin/env bash
# Environment for launching `vllm serve` in this project.
#
# config/hw_scope.pin_gpu() applies these when Python drives the engine, but a
# CLI-launched server never imports it -- so the same fixes have to be exported
# here. Keep the two in sync; see rl-kv-cache-tiering-spec.md Phase 0 findings
# for why each one is needed.
PROJ=/home/alisher/RL_KV

export CUDA_VISIBLE_DEVICES=0                       # single-GPU scoping decision
export CUDA_HOME="$PROJ/.venv/lib/python3.12/site-packages/nvidia/cu13"
export PATH="$PROJ/.venv/bin:$PATH"                 # ninja lives here
export VLLM_USE_FLASHINFER_SAMPLER=0                # flashinfer/nvcc header mismatch
export PYTHONHASHSEED=0                             # stable cross-process block hashes
