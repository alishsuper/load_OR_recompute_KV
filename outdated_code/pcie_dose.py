"""PCIe-LEG BYTE DOSE (RLKV_PCIE_PAD_FACTOR=N).

WHY THIS EXISTS. The disk-leg instrument (RLKV_TIER_PAD_FACTOR in bounded_fs_tier.py)
was built to make bytes-per-block a knob on one model, so the Llama/Qwen crossover could
be measured rather than inferred. It did not do that. Measured 2026-08-26 from the engine's
own counters:

    q_none  (pad 1x)   CPU->GPU 0.641 TB in 56 s
    q_pad8  (pad 8x)   CPU->GPU 0.664 TB in 58 s      <-- 1.04x, not 8x

The whole 8x dose landed on the disk->host leg, because padding inflates the on-disk
object and the engine is handed only the real block. Host->GPU was unchanged BY
CONSTRUCTION. So that sweep proved something real -- disk I/O is not the bottleneck, 8x
the disk bytes cost 0.8% of throughput -- but it never tested the byte hypothesis, which
lives on the leg it could not reach.

WHERE THE CANDIDATE ACTUALLY LIVES. Loads are on the critical path (a request waits for
its KV before prefill); stores are not. Llama moves 1,311 MB/request over CPU->GPU and
Qwen 133 MB/request -- 9.9x, matching the 8.39/0.92 MB MHA-vs-GQA block ratio -- at
near-identical fetch counts (143 vs 130 blocks/request). That 9.9x is the untested term.

WHAT THIS DOES. vLLM's CPU->GPU transfer is a batch of (src_ptr, dst_ptr, size)
descriptors handed to swap_blocks_batch. This appends (N-1) x real_bytes worth of FILLER
descriptors to the same batch: pinned host memory -> a GPU scratch buffer, on the same
stream, in the same call, contending for the same link at the same instant. The real
descriptors are untouched, so the KV delivered to the engine is bit-for-bit identical and
the run stays lossless. Only the PCIe transfer term moves.

Stores (GPU->CPU) are deliberately NOT dosed: they are off the critical path, and dosing
them would confound the very asymmetry under test.

VERIFYING BY EFFECT (trap #7). vLLM's own kv_offload_total_bytes_total counts the REAL
descriptors only, so -- exactly as with the disk instrument -- it will NOT show the dose.
Verify with TIME instead: kv_offload_total_time_total{CPU_to_GPU} must scale roughly with
N (Qwen 1x = 56 s, so 8x should be ~450 s). A flat time means the dose was inert, and the
arm is void. install_pcie_dose() also exports STATS for a direct byte count.
"""
import os
import threading

_FACTOR = int(os.environ.get("RLKV_PCIE_PAD_FACTOR", "1"))
_CHUNK = int(os.environ.get("RLKV_PCIE_CHUNK_BYTES", str(1 << 20)))   # 1 MiB per filler op
_SLOTS = int(os.environ.get("RLKV_PCIE_SLOTS", "32"))                 # distinct filler regions
_MAX_EXTRA_OPS = int(os.environ.get("RLKV_PCIE_MAX_OPS", "8192"))     # ~8 GiB per transfer

STATS = {"calls": 0, "real_bytes": 0, "filler_bytes": 0, "clamped": 0}
_installed = False


def _cpu_i64(n):
    """A CPU int64 descriptor buffer, pinned when that is possible.

    swap_blocks_batch uploads the descriptors itself (`.to("cuda")`), so pinning
    is a throughput optimisation, not a requirement. Falling back keeps the
    module importable and unit-testable on a box whose GPUs are busy -- forcing
    a CUDA context just to allocate host memory could OOM a running arm.
    """
    import torch
    try:
        return torch.empty(n, dtype=torch.int64, pin_memory=True)
    except Exception:
        return torch.empty(n, dtype=torch.int64)


def _make_dose_state():
    """Lazily allocate the filler buffers and their descriptor arrays.

    Allocation is deferred to the first transfer because at import time there is
    no CUDA context yet on the worker process.
    """
    import torch

    state = {}
    host = torch.empty(_CHUNK * _SLOTS, dtype=torch.uint8, pin_memory=True)
    # Distinct bytes per slot. On the disk leg identical padding could be served
    # from a cache; across PCIe there is no such cache, but distinct content also
    # rules out any compression or dedup in the path, and costs nothing to do.
    for s in range(_SLOTS):
        host[s * _CHUNK:(s + 1) * _CHUNK] = (s * 37 + 11) & 0xFF
    gpu = torch.empty(_CHUNK * _SLOTS, dtype=torch.uint8,
                      device=torch.cuda.current_device())

    hp, gp = host.data_ptr(), gpu.data_ptr()
    # Descriptors are built ONCE and sliced per call: they are constant, and
    # rebuilding thousands of them per transfer in Python would cost more than
    # the transfer we are trying to measure.
    src, dst, siz = _cpu_i64(_MAX_EXTRA_OPS), _cpu_i64(_MAX_EXTRA_OPS), _cpu_i64(_MAX_EXTRA_OPS)
    for i in range(_MAX_EXTRA_OPS):
        slot = i % _SLOTS
        src[i] = hp + slot * _CHUNK
        dst[i] = gp + slot * _CHUNK
        siz[i] = _CHUNK
    state.update(host=host, gpu=gpu, src=src, dst=dst, siz=siz, cat={})
    return state


def _wrap(real_fn):
    """Return a swap_blocks_batch that also moves (N-1) x real_bytes of filler."""
    import torch

    state = {}
    lock = threading.Lock()

    def _buffers(total_len):
        """Cached output descriptor buffers, keyed by length, so the hot path
        allocates nothing after warm-up."""
        buf = state["cat"].get(total_len)
        if buf is None:
            buf = tuple(_cpu_i64(total_len) for _ in range(3))
            state["cat"][total_len] = buf
        return buf

    def wrapped(src_addrs, dst_addrs, sizes, *args, **kwargs):
        n_real = src_addrs.numel()
        if n_real == 0:
            return real_fn(src_addrs, dst_addrs, sizes, *args, **kwargs)

        real_bytes = int(sizes.sum().item())
        extra_bytes = real_bytes * (_FACTOR - 1)
        n_extra = (extra_bytes + _CHUNK - 1) // _CHUNK
        if n_extra <= 0:
            return real_fn(src_addrs, dst_addrs, sizes, *args, **kwargs)

        with lock:
            if not state:
                state.update(_make_dose_state())

        clamped = 0
        if n_extra > _MAX_EXTRA_OPS:
            clamped = n_extra - _MAX_EXTRA_OPS
            n_extra = _MAX_EXTRA_OPS

        total = n_real + n_extra
        out_src, out_dst, out_siz = _buffers(total)
        out_src[:n_real] = src_addrs
        out_dst[:n_real] = dst_addrs
        out_siz[:n_real] = sizes
        out_src[n_real:total] = state["src"][:n_extra]
        out_dst[n_real:total] = state["dst"][:n_extra]
        out_siz[n_real:total] = state["siz"][:n_extra]

        STATS["calls"] += 1
        STATS["real_bytes"] += real_bytes
        STATS["filler_bytes"] += n_extra * _CHUNK
        STATS["clamped"] += clamped

        return real_fn(out_src, out_dst, out_siz, *args, **kwargs)

    return wrapped


def install_pcie_dose() -> None:
    """Multiply CPU->GPU bytes by RLKV_PCIE_PAD_FACTOR, losslessly. Inert at N<=1."""
    global _installed
    if _FACTOR <= 1 or _installed:
        return
    from vllm.v1.kv_offload.cpu import gpu_worker as gw

    real_select = gw._select_swap_blocks_fn

    def select(kv_cache_groups_data_refs, gpu_to_cpu):
        fn = real_select(kv_cache_groups_data_refs, gpu_to_cpu)
        # Dose LOADS only. Stores are off the critical path; dosing them would
        # confound the asymmetry this experiment exists to measure.
        return fn if gpu_to_cpu else _wrap(fn)

    gw._select_swap_blocks_fn = select
    _installed = True
    print(f"*** PCIe BYTE-DOSE ACTIVE: CPU->GPU inflated {_FACTOR}x "
          f"({_CHUNK >> 20} MiB filler ops, loads only) ***", flush=True)
