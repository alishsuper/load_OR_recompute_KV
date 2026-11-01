"""
Phase 0 - Environment Verification.

Drives a dummy KV block through GPU -> DRAM -> SSD -> DRAM -> GPU using the
*real* OffloadingConnector / TieringOffloadingManager / FileSystemTierManager
(vLLM 0.26.0), not a synthetic stand-in. OffloadingConnector is scheduler/
worker-integrated (KVConnectorRole.SCHEDULER vs WORKER, async job polling) --
it isn't meant to be driven directly outside the engine, so this exercises it
through a real (tiny) model and forces real eviction across all three tiers
by deliberately undersizing the GPU and DRAM tiers relative to the prompts.

Logs actual transfer latencies (vllm:kv_offload_load_time / store_time,
read directly off llm.get_metrics()) and any failure modes.
"""
import logging
import sys
import time
from pathlib import Path

import config.hw_scope as hw_scope
import hw_etiquette

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase0")

SSD_TIER_ROOT = Path("/home/alisher/RL_KV/data/ssd_tier")
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"  # tiny, real, same family as the Phase 1 target model

# Tier sizing must force real eviction at BOTH levels, or the test silently
# measures nothing. First attempt used gpu_memory_utilization=0.15 with 12x2k
# prompts and vLLM reported "GPU KV cache size: 196,032 tokens" -- ~24k tokens
# of traffic never came close to filling it, so nothing was evicted from GPU,
# the re-request hit GPU prefix cache directly, and CPU_to_GPU transfer bytes
# stayed at 0 (i.e. the promotion path was never exercised).
#
# Fix: shrink GPU KV cache hard via kv_cache_memory_bytes, and push far more
# distinct token traffic through it. vLLM enforces a floor here -- the GPU KV
# cache must hold at least one full max_model_len request, so 24MB was
# rejected ("0.05 GiB needed, 0.02 GiB available"). 64MB clears that floor
# while still holding only ~2 max-length requests, so the flood below
# (24 prompts x ~2k tokens) overflows it many times over.
GPU_KV_CACHE_BYTES = 64 * 1024 * 1024
GPU_MEM_UTIL = 0.30
N_FLOOD_PROMPTS = 24

# Measured: ~30MB of KV per ~2.5k-token prompt for this model.
#
# Testing both tier-pairs at once doesn't work -- with a 64MB DRAM tier, the
# re-requested prompt is evicted from DRAM almost immediately (only ~2 fit),
# and the run showed a genuine miss (re-request 0.340s SLOWER than the 0.146s
# no-cache control, CPU_to_GPU=0). So isolate the pairs:
#
#   "dram" scenario: DRAM tier large enough to hold the whole flood, GPU tiny.
#       GPU evicts -> DRAM retains -> re-request must promote DRAM->GPU.
#       Isolates the GPU<->DRAM pair.
#   "ssd" scenario: DRAM tier small so blocks cascade to SSD, then re-request
#       must promote SSD->DRAM->GPU. Isolates the SSD path.
SCENARIOS = {
    "dram": 4 * 1024 * 1024 * 1024,  # 4GB: holds all ~26 prompts (~780MB)
    "ssd": 128 * 1024 * 1024,  # 128MB: forces cascade to SSD
}


def make_prompt(seed: int, n_tokens_approx: int = 2000) -> str:
    # Repeat a seed-unique sentence to build a long, cache-block-spanning,
    # deterministic prompt without needing an external dataset for Phase 0.
    unit = f"Document {seed}: the quick brown fox jumps over the lazy dog. "
    reps = max(1, n_tokens_approx // 12)
    return unit * reps + "\nSummarize the above in one word."


def main() -> None:
    scenario = sys.argv[1] if len(sys.argv) > 1 else "dram"
    if scenario not in SCENARIOS:
        raise SystemExit(f"usage: {sys.argv[0]} [{'|'.join(SCENARIOS)}]")
    cpu_tier_bytes = SCENARIOS[scenario]
    log.info("=== scenario %r: DRAM tier = %.0fMB ===",
             scenario, cpu_tier_bytes / 1e6)

    report = hw_etiquette.preflight(gpu_index=hw_scope.GPU_INDEX, raise_on_abort=True)
    log.info("preflight OK, dram_budget=%.1fGB", report.dram_budget_bytes / 1e9)

    hw_scope.pin_gpu()
    SSD_TIER_ROOT.mkdir(parents=True, exist_ok=True)

    from vllm import LLM, SamplingParams
    from vllm.config import KVTransferConfig

    kv_transfer_config = KVTransferConfig(
        kv_connector="OffloadingConnector",
        kv_role="kv_both",
        kv_connector_extra_config={
            "spec_name": "TieringOffloadingSpec",
            "cpu_bytes_to_use": cpu_tier_bytes,
            "eviction_policy": "lru",
            "secondary_tiers": [
                {"type": "fs", "root_dir": str(SSD_TIER_ROOT)},
            ],
        },
    )

    log.info("loading %s with kv_transfer_config=%s", MODEL, kv_transfer_config)
    t0 = time.perf_counter()
    llm = LLM(
        model=MODEL,
        kv_transfer_config=kv_transfer_config,
        gpu_memory_utilization=GPU_MEM_UTIL,
        # Hard cap on GPU KV cache so the flood below actually evicts.
        kv_cache_memory_bytes=GPU_KV_CACHE_BYTES,
        enforce_eager=True,
        max_model_len=4096,
        # Offline LLM API disables stat logging by default, which makes
        # get_metrics() assert. We need the kv_offload_* transfer metrics.
        disable_log_stats=False,
    )
    log.info("engine ready in %.1fs", time.perf_counter() - t0)

    sampling = SamplingParams(max_tokens=8, temperature=0.0)

    # 1. Cold prompt: pure compute, establishes a block in GPU + triggers
    #    store into the DRAM (primary) tier.
    cold_prompt = make_prompt(seed=0)
    t0 = time.perf_counter()
    llm.generate([cold_prompt], sampling, use_tqdm=False)
    cold_ttft_proxy = time.perf_counter() - t0
    log.info("cold prompt 0: %.3fs (GPU compute + store to DRAM tier)", cold_ttft_proxy)

    # 2. Flood with enough distinct large prompts to overflow the 200MB DRAM
    #    tier, forcing cascade DEMOTE: DRAM -> SSD for the earliest entries.
    for seed in range(1, N_FLOOD_PROMPTS + 1):
        llm.generate([make_prompt(seed=seed)], sampling, use_tqdm=False)
    log.info(
        "flooded with %d additional distinct prompts to force GPU eviction "
        "and DRAM->SSD cascade", N_FLOOD_PROMPTS
    )

    # 3. Re-request the original prompt. By now it should have been evicted
    #    from GPU and, if the DRAM tier itself filled, cascaded to SSD --
    #    this forces the SSD->DRAM->GPU promotion path (PROMOTE).
    t0 = time.perf_counter()
    llm.generate([cold_prompt], sampling, use_tqdm=False)
    warm_ttft_proxy = time.perf_counter() - t0
    log.info("re-request prompt 0: %.3fs (expected promotion path)", warm_ttft_proxy)

    # 4. A genuinely fresh unique prompt, for a no-cache control point.
    control_prompt = make_prompt(seed=999)
    t0 = time.perf_counter()
    llm.generate([control_prompt], sampling, use_tqdm=False)
    control_ttft_proxy = time.perf_counter() - t0
    log.info("fresh control prompt: %.3fs (no cache, pure compute)", control_ttft_proxy)

    # Real internal transfer-time/byte metrics, not estimates.
    log.info("---- vllm:kv_offload_* metrics ----")
    found_any = False
    store_bytes = load_bytes = 0
    for metric in llm.get_metrics():
        # Prefix-cache metrics disambiguate a GPU prefix-cache hit from a real
        # tier promotion -- both look like "fast re-request" in wall clock.
        if "prefix_cache" in metric.name:
            log.info("[prefix-cache] %s", metric)
        if "kv_offload" not in metric.name:
            continue
        found_any = True
        log.info("%s", metric)
        if metric.name == "vllm:kv_offload_total_bytes":
            direction = metric.labels.get("transfer_type")
            if direction == "GPU_to_CPU":
                store_bytes = metric.value
            elif direction == "CPU_to_GPU":
                load_bytes = metric.value
    if not found_any:
        log.warning("no kv_offload_* metrics found -- check metric names/registration")

    log.info("---- summary (wall-clock proxy, not internal hop latency) ----")
    log.info("cold (compute+store):   %.3fs", cold_ttft_proxy)
    log.info("warm (promote path):    %.3fs", warm_ttft_proxy)
    log.info("control (no cache):     %.3fs", control_ttft_proxy)

    # Exit criterion is "transfers succeed ... for ALL tier-pair directions".
    # A run where only the store path fires still produces plausible-looking
    # timings and SSD files, so assert on the load direction explicitly rather
    # than eyeballing the log -- this is exactly the failure that made the
    # first passing run misleading.
    log.info("---- tier-pair direction check ----")
    log.info("GPU->CPU (demote/store): %.1f MB", store_bytes / 1e6)
    log.info("CPU->GPU (promote/load): %.1f MB", load_bytes / 1e6)
    if store_bytes == 0:
        raise SystemExit("FAIL: no GPU->CPU transfer occurred; store path untested")
    if load_bytes == 0:
        raise SystemExit(
            "FAIL: no CPU->GPU transfer occurred. The promotion path was never "
            "exercised -- GPU KV cache is likely still large enough to serve the "
            "re-request from prefix cache. Shrink GPU_KV_CACHE_BYTES or raise "
            "N_FLOOD_PROMPTS."
        )

    ssd_files = list(SSD_TIER_ROOT.rglob("*.bin"))
    log.info("SSD tier root %s contains %d block file(s) after run", SSD_TIER_ROOT, len(ssd_files))


if __name__ == "__main__":
    main()
