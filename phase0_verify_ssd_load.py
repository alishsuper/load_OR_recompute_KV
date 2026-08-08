"""
Phase 0 - decisive test of the LOAD (promotion) direction.

The combined test in phase0_verify_tiering.py could not prove the load path:
within a single process, a fast re-request is ambiguous (GPU prefix cache vs.
DRAM promotion vs. SSD promotion), and vLLM 0.26.0's offline LLM API reports
prefix_cache_queries=0 and never registers vllm:kv_offload_load_bytes, so the
metrics cannot disambiguate it either.

This test removes the ambiguity structurally:
  populate : fresh engine, generate prompt -> blocks cascade to the SSD tier.
             Process exits; GPU and DRAM tiers die with it.
  reuse    : brand-new process, brand-new engine, same SSD root_dir. GPU and
             DRAM start EMPTY, so a hit can only come from SSD->DRAM->GPU.

Requires a fixed PYTHONHASHSEED (set in config.hw_scope.pin_gpu) or the block
hashes differ between processes and the warm SSD tier is unreachable by design.

Usage: phase0_verify_ssd_load.py [populate|reuse]
"""
import logging
import sys
import time
from pathlib import Path

import config.hw_scope as hw_scope
import hw_etiquette

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase0-ssd")

SSD_TIER_ROOT = Path("/home/alisher/RL_KV/data/ssd_tier")
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"

# Small DRAM tier so blocks cascade to SSD promptly; small GPU cache so the
# GPU tier can't hold the working set either.
CPU_TIER_BYTES = 128 * 1024 * 1024
GPU_KV_CACHE_BYTES = 64 * 1024 * 1024
GPU_MEM_UTIL = 0.30


def make_prompt(seed: int, n_tokens_approx: int = 2000) -> str:
    unit = f"Document {seed}: the quick brown fox jumps over the lazy dog. "
    reps = max(1, n_tokens_approx // 12)
    return unit * reps + "\nSummarize the above in one word."


def build_engine():
    from vllm import LLM
    from vllm.config import KVTransferConfig

    kv_transfer_config = KVTransferConfig(
        kv_connector="OffloadingConnector",
        kv_role="kv_both",
        kv_connector_extra_config={
            "spec_name": "TieringOffloadingSpec",
            "cpu_bytes_to_use": CPU_TIER_BYTES,
            "eviction_policy": "lru",
            "secondary_tiers": [{"type": "fs", "root_dir": str(SSD_TIER_ROOT)}],
        },
    )
    return LLM(
        model=MODEL,
        kv_transfer_config=kv_transfer_config,
        gpu_memory_utilization=GPU_MEM_UTIL,
        kv_cache_memory_bytes=GPU_KV_CACHE_BYTES,
        enforce_eager=True,
        max_model_len=4096,
        disable_log_stats=False,
    )


def ssd_block_count() -> int:
    return len(list(SSD_TIER_ROOT.rglob("*.bin")))


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "populate"
    if mode not in ("populate", "reuse"):
        raise SystemExit(f"usage: {sys.argv[0]} [populate|reuse]")

    hw_etiquette.preflight(gpu_index=hw_scope.GPU_INDEX, raise_on_abort=True)
    hw_scope.pin_gpu()
    SSD_TIER_ROOT.mkdir(parents=True, exist_ok=True)

    from vllm import SamplingParams

    log.info("=== mode=%s, SSD blocks before: %d ===", mode, ssd_block_count())
    llm = build_engine()
    sampling = SamplingParams(max_tokens=8, temperature=0.0)
    prompt = make_prompt(seed=0)

    if mode == "populate":
        # Generate, then flood so the target prompt is pushed out of GPU and
        # DRAM and down onto SSD before the process exits.
        llm.generate([prompt], sampling, use_tqdm=False)
        for seed in range(1, 13):
            llm.generate([make_prompt(seed=seed)], sampling, use_tqdm=False)
        log.info("populated; SSD blocks after: %d", ssd_block_count())
        log.info("now run: phase0_verify_ssd_load.py reuse")
        return

    # mode == "reuse": fresh process. GPU + DRAM are empty. Time the request.
    t0 = time.perf_counter()
    llm.generate([prompt], sampling, use_tqdm=False)
    warm = time.perf_counter() - t0

    # Control: a prompt this SSD tier has never seen.
    control_prompt = make_prompt(seed=4242)
    t0 = time.perf_counter()
    llm.generate([control_prompt], sampling, use_tqdm=False)
    control = time.perf_counter() - t0

    load_bytes = store_bytes = 0
    log.info("---- kv_offload metrics ----")
    for metric in llm.get_metrics():
        if "kv_offload" in metric.name:
            log.info("%s", metric)
            if metric.name == "vllm:kv_offload_total_bytes":
                if metric.labels.get("transfer_type") == "CPU_to_GPU":
                    load_bytes = metric.value
                elif metric.labels.get("transfer_type") == "GPU_to_CPU":
                    store_bytes = metric.value

    log.info("---- result ----")
    log.info("SSD-warm prompt : %.3fs", warm)
    log.info("never-seen ctrl : %.3fs", control)
    log.info("CPU->GPU bytes  : %.1f MB", load_bytes / 1e6)
    log.info("GPU->CPU bytes  : %.1f MB", store_bytes / 1e6)

    if load_bytes > 0:
        log.info("PASS: load path exercised (CPU->GPU transfer observed)")
    elif warm < control * 0.75:
        log.info(
            "PASS (timing-only): SSD-warm request was %.0f%% faster than an "
            "unseen prompt with empty GPU+DRAM tiers, so the data came from "
            "SSD. Byte counter stayed 0 -- vLLM 0.26.0 does not appear to "
            "register kv_offload load metrics on this path.", (1 - warm / control) * 100,
        )
    else:
        raise SystemExit(
            f"FAIL: no evidence of SSD load (warm={warm:.3f}s vs "
            f"control={control:.3f}s, load_bytes=0)"
        )


if __name__ == "__main__":
    main()
