# vllm -- the serving stack

Our rule does not fork vLLM or LMCache: it attaches to the installed packages at start-up (`lmcache_hook/sitecustomize.py`, found
through `PYTHONPATH=$PWD/lmcache_hook`).

## Versions (pinned)
Two virtual environments, both at the repo root and not tracked:

| venv | used by | key packages | full lock |
|---|---|---|---|
| `.venv_lmcache` | the serving engine | vllm 0.27.1, lmcache 0.5.4, torch 2.13.0, transformers 5.15.0 | `requirements-lock-serving.txt` |
| `.venv` | the client (`bench_client.py`), tools, tests | vllm 0.26.0, torch 2.11.0, transformers 5.14.1 | `requirements-lock-tools.txt` |

`requirements-serving.txt` / `requirements-tools.txt` are the install lists (`pip install -r`); the `requirements-lock-*.txt`
files are `pip freeze` of the venvs as they ran on 12-03. (The result files' `provenance.vllm` field reads the client venv's
vllm, 0.26.0; the engine serving them is 0.27.1.)

## How the engine is started (the TTFT-under-changing-load runner, `experiments/ttft_under_changing_load/run_changing_load_three_models.sh`)
```
env PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=4 VLLM_USE_FLASHINFER_SAMPLER=0 \
    PYTHONPATH="$PWD/lmcache_hook" RLKV_SCHED_KEY=<arm> <the arm's environment: config/arms_ttft_under_changing_load.md> \
    LMCACHE_LOCAL_DISK=file:///mnt/tier/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=200 \
  systemd-run --user --scope --unit=rlkv-t262-<arm> -p MemoryMax=120G -p MemorySwapMax=0 \
    .venv_lmcache/bin/vllm serve <model> --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
      --max-num-seqs 4 --kv-cache-memory-bytes 4294967296 --tensor-parallel-size 2 --scheduling-policy priority \
      --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}'
```
Models: `unsloth/Llama-3.1-8B-Instruct`, `Qwen/Qwen3-8B`, `mistralai/Mistral-7B-Instruct-v0.3` (with `serve --tokenizer-mode hf`).
Tiers per GPU: 4 GB of LMCache CPU memory, 200 GB on the Crucial P5 Plus at `/mnt/tier` (both per rank: TP 2 = two of each).
`PYTHONHASHSEED=0` keeps LMCache's chunk keys stable across processes. The step 23 runner differs only in `--max-model-len 32768`.

## How our code attaches (`lmcache_hook/`)
- `sitecustomize.py` -- runs in every engine process at start-up and installs the pieces below, each only when its switch is set.
- `rlkv_fused_copy.py` -- our CPU<->GPU copy for vLLM 0.27.1's fused KV layout (LMCache 0.5.4's own did not restore the KV: T163);
  on in every arm (`RLKV_FUSED_COPY_FIX=1`).
- `rlkv_sched_rule.py` -- decision 1: wraps vLLM's scheduler at LMCache's lookup, prices the three cuts, sets how many tokens load.
- `rlkv_prefetch.py` -- decision 2: the lookup at arrival, the pays / fits / headroom tests, the promotion into pinned CPU memory.
- `rlkv_lmcache_gate.py` -- the LMCache-side hook (in the slide 56 runs, measure mode only: it times loads, the rule decides).
- `rlkv_defer.py` (T170, the measured defer), `rlkv_abandon.py` (T273, stop an SSD load half-way) -- mechanisms of earlier
  experiments; off unless their switches are set, and not set in the slide 56 runs.

Machine: 2 x RTX 3090 24 GB (PCIe gen4 x8), AMD Threadripper 3960X (24 cores / 48 threads), 188 GB RAM, the tier on a Crucial P5
Plus 1 TB NVMe; Ubuntu 24.04. GPU clocks are locked after a reboot (`sudo nvidia-smi -pm 1; sudo nvidia-smi -lgc 1800,1800`).
