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

ENABLED = os.environ.get("RLKV_FUSED_COPY_FIX", "0") == "1"
stats = {"fused_h2d": 0, "fused_d2h": 0, "fused_tokens_h2d": 0, "fused_tokens_d2h": 0, "passthrough": 0}
_lock = threading.Lock()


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
    return True
