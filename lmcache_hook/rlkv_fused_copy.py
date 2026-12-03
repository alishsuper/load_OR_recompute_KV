"""T163 (2026-10-15): a correct CPU<->GPU copy for vLLM 0.27.1's FUSED KV layout in LMCache 0.5.4.

Why. vLLM 0.27.1 registers the fused KV layout in every main attention backend (K and V packed per head in the last axis:
logical [num_blocks, heads, block_size, 2*head_size]); LMCache detects it as NL_X_NB_BS_NH_CS (NHD storage, the default) or
NL_X_NB_NH_BS_CS (VLLM_KV_CACHE_LAYOUT=HND). LMCache 0.5.4's compiled copy into either ran at twice the PCIe link and did not
restore the source KV (T161 step a, results/notes/t161a_copy_probe_2026-10-15.md), and in serving every hit loaded from the CPU
tier produced a garbage answer (T162, results/notes/t162_result_2026-10-15.md). Its PyTorch fallback does not know these formats.

What. VLLMPagedMemGPUConnectorV2.to_gpu / from_gpu are replaced, for those two formats only, by plain torch indexing over
LMCache's own normalized (physical-order) per-layer tensors: the memory object [2, layers, tokens, heads*head_size] (a K plane
and a V plane) <-> each slot's [heads, 2*head_size] row (K the first head_size, V the last). The load runs on the connector's
load_stream (batched_to_gpu synchronizes it, as before); the store on its store_stream, synchronized when the object is on the
CPU, as LMCache's own from_gpu does. Every other format goes to LMCache's original. Installed only with RLKV_FUSED_COPY_FIX=1;
announces itself ("RLKV FUSED COPY FIX ACTIVE") and counts its copies (stats).
"""
import os
import threading
import time

ENABLED = os.environ.get("RLKV_FUSED_COPY_FIX", "0") == "1"
# T276 (step 21, 11-30): time every load from CPU memory to the GPU. slide 56's logs (LMCache's own per-load line) showed loads
# served whole from CPU memory at 9.3-9.8 GB/s a GPU with the CPU quiet but 0.7-0.8 GB/s with the CPU job on, while the rule priced
# them at the link's 13.47 GB/s: its CPU-tier rate was never measured. batched_to_gpu queues each chunk's copy on the load stream
# (CPU work: Python and kernel launches) and then waits on the stream (the transfer): both halves are timed apart, so the run can
# tell CPU time from memory bandwidth. The pair goes to the listener (rlkv_sched_rule sets it: R_CPU) and to one line per load.
# Off (default): batched_to_gpu is not wrapped; every arm before T276 unchanged.
CPU_LIVE = os.environ.get("RLKV_SCHED_CPU_LIVE", "0") == "1"
stats = {"fused_h2d": 0, "fused_d2h": 0, "fused_tokens_h2d": 0, "fused_tokens_d2h": 0, "passthrough": 0,
         "h2d_loads": 0, "h2d_bytes": 0, "h2d_launch_us": 0, "h2d_sync_us": 0}
_lock = threading.Lock()
h2d_listener = None          # T276: called (nbytes, launch_s, sync_s, nchunks) after each timed load; set by rlkv_sched_rule


def obj_bytes(memory_objs):
    """T276: the bytes of the memory objects a load moves (their tensors' sizes); 0 for anything without a tensor."""
    n = 0
    for m in memory_objs or ():
        try:
            t = m.tensor
            n += int(t.numel()) * int(t.element_size())
        except Exception:  # noqa: BLE001 -- accounting must never break a load
            pass
    return n


def timed_batched_to_gpu(self, memory_objs, starts, ends, torch, **kwargs):
    """T276: V2's batched_to_gpu (queue every chunk's to_gpu on the load stream, then wait on it), with both halves timed."""
    t0 = time.perf_counter()
    with torch.cuda.stream(self.load_stream):
        for memory_obj, start, end in zip(memory_objs, starts, ends, strict=False):
            self.to_gpu(memory_obj, start, end, **kwargs)
    t1 = time.perf_counter()
    self.load_stream.synchronize()
    t2 = time.perf_counter()
    note_h2d(obj_bytes(memory_objs), t1 - t0, t2 - t1, len(memory_objs or ()))


def note_h2d(nbytes, launch_s, sync_s, nchunks):
    """T276: count one timed load, print its line, tell the listener. Never raises."""
    try:
        with _lock:
            stats["h2d_loads"] += 1; stats["h2d_bytes"] += nbytes
            stats["h2d_launch_us"] += int(launch_s * 1e6); stats["h2d_sync_us"] += int(sync_s * 1e6)
        tot = launch_s + sync_s
        print("RLKV-H2D bytes=%d chunks=%d launch_ms=%.2f sync_ms=%.2f gbps=%.2f" % (
            nbytes, nchunks, launch_s * 1e3, sync_s * 1e3, (nbytes / tot / 1e9) if tot > 0 else 0.0), flush=True)
        if h2d_listener is not None and nbytes > 0 and tot > 0:
            h2d_listener(nbytes, launch_s, sync_s, nchunks)
    except Exception:  # noqa: BLE001 -- a timer must never break a load
        pass


def _rows(kind, t, blk, off):
    """The selected slots' [n, heads, 2*head_size] rows of one layer (a gather for reads)."""
    return t[blk, off] if kind == "NHD" else t[blk, :, off]


def _geometry(kind, t0):
    """(block_size, heads, head_size) of a normalized per-layer tensor."""
    if kind == "NHD":
        _nb, bs, h, cs = t0.shape
    else:
        _nb, h, bs, cs = t0.shape
    return bs, h, cs // 2


def h2d(kind, kvcaches, mt, slots, skip=0):
    """Load: memory object mt [2, L, n_chunk, H*D] (host or device) -> the slots of every layer. Returns tokens written."""
    import torch
    t0 = kvcaches[0]
    n = slots.shape[0]
    tok = torch.arange(n, device=slots.device)
    valid = (slots >= 0) & (tok >= skip)
    if not bool(valid.any()):
        return 0
    s = slots[valid].long().to(t0.device)
    pos = tok[valid].to(t0.device)
    bs, h, d = _geometry(kind, t0)
    blk, off = s // bs, s % bs
    g = mt[:, :, :n, :].to(t0.device, non_blocking=True)            # one transfer per object: the whole chunk crosses the link
    if pos.shape[0] != n:
        g = g.index_select(2, pos)
    # K and V interleaved once on the GPU into each slot's fused row [H, K|V], so each layer takes ONE scatter
    kv = g.view(2, len(kvcaches), pos.shape[0], h, d).permute(1, 2, 3, 0, 4).reshape(len(kvcaches), pos.shape[0], h, 2 * d)
    for li, t in enumerate(kvcaches):
        if kind == "NHD":
            t[blk, off] = kv[li]
        else:
            t[blk, :, off] = kv[li]
    return int(pos.shape[0])


def d2h(kind, kvcaches, mt, slots):
    """Store: the slots of every layer -> memory object mt [2, L, n_chunk, H*D]. Returns tokens read."""
    import torch
    t0 = kvcaches[0]
    n = slots.shape[0]
    valid = slots >= 0
    if not bool(valid.any()):
        return 0
    s = slots[valid].long().to(t0.device)
    pos = torch.nonzero(valid).flatten()
    bs, h, d = _geometry(kind, t0)
    blk, off = s // bs, s % bs
    rows = torch.stack([_rows(kind, t, blk, off) for t in kvcaches])      # [L, n, H, 2D]: one gather per layer
    staging = rows.view(len(kvcaches), s.shape[0], h, 2, d).permute(3, 0, 1, 2, 4).reshape(2, len(kvcaches), s.shape[0], h * d)
    if pos.shape[0] == n:
        mt[:, :, :n, :].copy_(staging, non_blocking=True)
    else:
        mt[:, :, pos.to(mt.device), :] = staging.to(mt.device)
    return int(s.shape[0])


def install_fused_copy_fix() -> bool:
    """Patch VLLMPagedMemGPUConnectorV2 in place. Never raises into the host process (the caller wraps it)."""
    if not ENABLED:
        return False
    import torch
    import lmcache.lmcache_native as native
    from lmcache.v1.gpu_connector.gpu_connectors import VLLMPagedMemGPUConnectorV2 as C
    if C.__dict__.get("_rlkv_fused_fixed", False):
        return True
    kinds = {int(native.EngineKVFormat.NL_X_NB_BS_NH_CS): "NHD", int(native.EngineKVFormat.NL_X_NB_NH_BS_CS): "HND"}
    real_to, real_from = C.to_gpu, C.from_gpu

    def _kind(self, kwargs):
        self.initialize_kvcaches_ptr(**kwargs)
        if self.kvcaches is None or "slot_mapping" not in kwargs or getattr(self, "use_mla", False):
            return None
        self._initialize_pointers(self.kvcaches)
        return kinds.get(int(self.engine_kv_format))

    def to_gpu(self, memory_obj, start, end, **kwargs):
        kind = _kind(self, kwargs)
        if kind is None:
            with _lock:
                stats["passthrough"] += 1
            return real_to(self, memory_obj, start, end, **kwargs)
        vllm_cached = kwargs.get("vllm_cached_tokens", 0)
        skip = min(end - start, max(0, vllm_cached - start))
        n = h2d(kind, self.kvcaches, memory_obj.tensor, kwargs["slot_mapping"][start:end], skip)
        with _lock:
            stats["fused_h2d"] += 1
            stats["fused_tokens_h2d"] += n

    def from_gpu(self, memory_obj, start, end, **kwargs):
        kind = _kind(self, kwargs)
        if kind is None:
            with _lock:
                stats["passthrough"] += 1
            return real_from(self, memory_obj, start, end, **kwargs)
        with torch.cuda.stream(self.store_stream):
            n = d2h(kind, self.kvcaches, memory_obj.tensor, kwargs["slot_mapping"][start:end])
        if not memory_obj.tensor.is_cuda:
            self.store_stream.synchronize()
        with _lock:
            stats["fused_d2h"] += 1
            stats["fused_tokens_d2h"] += n

    C.to_gpu, C.from_gpu = to_gpu, from_gpu
    C._rlkv_fused_fixed = True
    print("RLKV FUSED COPY FIX ACTIVE: VLLMPagedMemGPUConnectorV2.to_gpu / from_gpu replaced for NL_X_NB_BS_NH_CS and "
          "NL_X_NB_NH_BS_CS (T163)", flush=True)
    if CPU_LIVE:                                     # T276: every load's two halves timed (queueing on the CPU, the transfer)
        def batched_to_gpu(self, memory_objs, starts, ends, **kwargs):
            return timed_batched_to_gpu(self, memory_objs, starts, ends, torch, **kwargs)
        C.batched_to_gpu = batched_to_gpu
        print("RLKV H2D TIMER ACTIVE: VLLMPagedMemGPUConnectorV2.batched_to_gpu timed (queue, then the load stream's wait) (T276)",
              flush=True)
    return True
