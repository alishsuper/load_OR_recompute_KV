#!/usr/bin/env python3
"""T161: what does LMCache's CPU-tier load really move over the link, and how fast? -- a standalone copy probe, no vLLM.

WHY. For CPU-tier hits our serve logs carry LMCache's own line (lmcache/v1/cache_engine.py:957-970)
    [req_id=..] Retrieved N out of M required tokens (from T total tokens). size: X gb, cost Y ms, throughput: Z GB/s
with Z = 23-26 -- but the GPUs sit on PCIe gen4 x8: 15.75 GB/s raw, and a plain 1 GiB pinned torch copy measured 13.47.
A load cannot beat its link, so one of the three things in that line -- the bytes, the clock, the unit -- is not what it says.
(The unit only goes the other way: the line divides size AND throughput by 1024**3, so its "GB/s" is GiB/s and reads 7 % LOW
against 1e9-byte GB/s. Every GB/s this probe prints is 1e9 bytes/s; fields named *gib* are LMCache's own unit.)

WHAT. One GPU, no vLLM engine. Per model shape and hit length it builds the engine and the GPU connector the vLLM integration
builds (lmcache/integration/vllm/vllm_service_factory.py:67-226), stores a known KV region into the CPU tier, then retrieves it
into a zeroed region of a fake paged KV cache, and times the SAME load four ways:
  ref     a plain pinned host->GPU torch copy of exactly the same bytes (CUDA events; wall clock to torch.cuda.synchronize)
  wall    time.perf_counter() around engine.retrieve()
  event   CUDA events on the connector's load_stream around the real batched_to_gpu (gpu_connectors.py:406-410)
  log     LMCache's own "Retrieved ..." line, captured from its logger and parsed
After EVERY retrieve the destination slots are compared with the source slots (torch.equal per layer, K and V) -- the bytes
arrived -- and once per hit, before the first load, a zeroed destination must FAIL that check (the verifier can say no).
The reference copy and the retrieve alternate rep by rep, so both see the same PCIe link state (an idle GPU parks its link).

    CUDA_VISIBLE_DEVICES=0 PYTHONHASHSEED=0 .venv_lmcache/bin/python tools/t161_copy_probe.py --out results/t161_copy_probe.json [--reps 20]

Each model runs in its own child process (this script re-invoked with --child): LMCache keeps process-wide singletons (stats
monitor, pin monitor, Prometheus metrics) and one pinned CPU pool per engine, so a fresh process per shape is the clean way to
build a second engine. The parent never imports torch and never touches the GPU.

FIDELITY. The fake KV cache is what vLLM 0.27.1 registers with FLASH_ATTN (our serve logs: "Using FLASH_ATTN attention backend",
"Engine KV Format: EngineKVFormat.NL_X_NB_BS_NH_CS"): one tensor per layer, K and V packed in the last dim, allocated physically
[num_blocks, block_size, kv_heads, 2*head_size] and handed over as the permuted view [num_blocks, kv_heads, block_size,
2*head_size] (vllm/v1/attention/backends/flash_attn.py:134-168, vllm/v1/worker/gpu/attn_utils.py:211). --layout split builds the
older [2, num_blocks, block_size, kv_heads, head_size] layout instead. Blocks are a seeded shuffle, as a long-running engine's
free list is. Exit: 0 all verified, 1 a verification failed, 2 an engine could not be built or a child crashed.
"""
import argparse
import json
import logging
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import threading
import time
import traceback

LINK_RAW_GBPS = 15.75          # PCIe gen4 x8: 16 GT/s x 8 lanes x 128/130 encoding / 8 bits
LINK_MEASURED_GBPS = 13.47     # a plain 1 GiB pinned torch copy on this box, measured before T161
GIB = 1024 ** 3
MIB = 1024 ** 2
CHUNK = 256                    # LMCache chunk_size, as served
BLOCK = 16                     # vLLM block_size, as served
SLACK_BLOCKS = 32              # blocks no hit touches, so the two regions never fill the cache edge to edge
HITS = (3328, 6656)            # one document / two documents: 13 / 26 full chunks

CASES = {
    "qwen": {"label": "Qwen2.5-7B", "model_name": "t161-probe/Qwen2.5-7B", "layers": 28, "kv_heads": 4,
             "head_size": 128, "dtype": "bfloat16", "world_size": 1, "bytes_per_token": 57344},
    # One rank of TP=2: 32 KV heads split over two GPUs, each rank loads its own half over its own link.
    "llama": {"label": "Llama-2-7B, one rank of TP=2", "model_name": "t161-probe/Llama-2-7b", "layers": 32, "kv_heads": 16,
              "head_size": 128, "dtype": "float16", "world_size": 2, "bytes_per_token": 262144},
}
EXPECTED_FORMAT = {"fused": "NL_X_NB_BS_NH_CS", "split": "NL_X_TWO_NB_BS_NH_HS",
                   "hnd": "NL_X_NB_NH_BS_CS"}   # 10-15: vLLM's VLLM_KV_CACHE_LAYOUT=HND -- [NB, H, BS, 2D] stored as registered

# LMCache's own lines (cache_engine.py:577-590 and :957-970); never anchored at line start -- the handler sees the bare message.
RETRIEVED_RE = re.compile(
    r"\[req_id=(?P<req_id>[^\]]*)\] Retrieved (?P<retrieved>\d+) out of (?P<required>\d+) required tokens "
    r"\(from (?P<total>\d+) total tokens\)\. size: (?P<size_gib>[0-9.]+) gb, cost (?P<cost_ms>[0-9.]+) ms, "
    r"throughput: (?P<gibps>[0-9.]+) GB/s")
STORED_RE = re.compile(
    r"\[req_id=(?P<req_id>[^\]]*)\] Stored (?P<stored>\d+) out of total (?P<total>\d+) tokens\. "
    r"size: (?P<size_gib>[0-9.]+) GB, cost (?P<cost_ms>[0-9.]+) ms, throughput: (?P<gibps>[0-9.]+) GB/s")
INT_FIELDS = {"retrieved", "required", "total", "stored"}


class ProbeError(RuntimeError):
    """A step the probe depends on failed; the message names the LMCache/torch function that did."""


def _call(what, fn, *args, **kwargs):
    """Run a version-specific call; on failure say WHICH function broke, not just the exception."""
    try:
        return fn(*args, **kwargs)
    except ProbeError:
        raise
    except Exception as exc:  # noqa: BLE001 -- re-raised with the function's name, the point of the wrapper
        raise ProbeError(f"{what} failed: {type(exc).__name__}: {exc}") from exc


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=1, default=str)
    os.replace(tmp, path)


def _gbps(nbytes, ms):
    return nbytes / (ms / 1e3) / 1e9 if ms and ms > 0 else None


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _summ(ms_list, nbytes):
    """Median-first summary of one timer; GB/s at the median and at the best rep (the link's ceiling shows in the best)."""
    vals = sorted(v for v in ms_list if v is not None)
    if not vals:
        return None
    med = statistics.median(vals)
    return {"n": len(vals), "median_ms": med, "p10_ms": _quantile(vals, 0.1), "p90_ms": _quantile(vals, 0.9),
            "min_ms": vals[0], "max_ms": vals[-1], "gbps_at_median": _gbps(nbytes, med), "gbps_best": _gbps(nbytes, vals[0])}


# ----------------------------------------------------------------------------------------------------------- child side

class LogCapture(logging.Handler):
    """Keeps LMCache's own per-request store/retrieve lines, keyed by req_id -- the numbers the serve logs report."""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.retrieved, self.stored = {}, {}

    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001 -- a line we cannot format is not one of ours
            return
        for rx, into in ((RETRIEVED_RE, self.retrieved), (STORED_RE, self.stored)):
            m = rx.search(msg)
            if m:
                d = {k: (v if k == "req_id" else int(v) if k in INT_FIELDS else float(v)) for k, v in m.groupdict().items()}
                d["raw"] = msg
                into[d["req_id"]] = d
                return


class ToGpuTimer:
    """Stands in for connector.batched_to_gpu: CUDA events on the connector's load_stream around the REAL call.

    The original (gpu_connectors.py:406-410) launches one H2D kernel per chunk on load_stream and then synchronizes it, so the
    end event recorded after it returns closes on the last kernel. Object flags (device, page-locked) are read only on the
    first call of a hit: cudaPointerGetAttributes per object would otherwise sit inside LMCache's own timer.
    """

    def __init__(self, connector):
        self.connector = connector
        self.orig = connector.batched_to_gpu
        self.calls = []
        self.inspect = False
        self.inspected = None

    def begin(self, inspect):
        self.calls = []
        self.inspect = inspect

    def __call__(self, memory_objs, starts, ends, **kwargs):
        import torch
        objs = list(memory_objs)
        nbytes = sum(int(m.get_size()) for m in objs)
        if self.inspect:
            tens = [m.tensor for m in objs]
            self.inspected = {
                "n_objs": len(objs), "object_class": type(objs[0]).__name__ if objs else None,
                "devices": sorted({str(t.device) for t in tens if t is not None}),
                "page_locked_all": all(bool(t.is_pinned()) for t in tens if t is not None and t.device.type == "cpu"),
                "page_locked_any": any(bool(t.is_pinned()) for t in tens if t is not None and t.device.type == "cpu"),
            }
            self.inspect = False
        stream = self.connector.load_stream
        e0 = torch.cuda.Event(enable_timing=True)
        e1 = torch.cuda.Event(enable_timing=True)
        e0.record(stream)
        t0 = time.perf_counter()
        try:
            return self.orig(objs, starts, ends, **kwargs)
        finally:
            wall_ms = (time.perf_counter() - t0) * 1e3
            e1.record(stream)
            self.calls.append({"e0": e0, "e1": e1, "wall_ms": wall_ms, "bytes": nbytes, "n_objs": len(objs),
                               "tokens": int(sum(e - s for s, e in zip(starts, ends)))})


def _pcie_link():
    """The GPU's PCIe link from sysfs (no NVML, no driver call beyond torch's device properties)."""
    import torch
    try:
        p = torch.cuda.get_device_properties(0)
        bus, dev, dom = getattr(p, "pci_bus_id", None), getattr(p, "pci_device_id", None), getattr(p, "pci_domain_id", 0) or 0
        if bus is None or dev is None:
            return {"note": "this torch exposes no PCI ids on the device properties"}
        path = f"/sys/bus/pci/devices/{int(dom):04x}:{int(bus):02x}:{int(dev):02x}.0"
        out = {"sysfs": path}
        for name in ("current_link_speed", "current_link_width", "max_link_speed", "max_link_width"):
            try:
                with open(os.path.join(path, name)) as fh:
                    out[name] = fh.read().strip()
            except OSError as exc:
                out[name] = f"unreadable: {exc}"
        return out
    except Exception as exc:  # noqa: BLE001 -- link info is context, never a reason to fail the probe
        return {"error": repr(exc)}


def _transfer_fn_info():
    """Which multi_layer_kv_transfer the connector calls: the compiled lmcache.cuda_ops kernel or the torch fallback."""
    try:
        from lmcache import device_ops
        fn = device_ops.multi_layer_kv_transfer
        return {"type": type(fn).__name__, "module": getattr(fn, "__module__", None),
                "qualname": getattr(fn, "__qualname__", None), "device_ops_class": type(device_ops).__name__,
                "native_bound": getattr(device_ops, "_native_bound", None),
                "is_compiled": type(fn).__name__ == "builtin_function_or_method"}
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)}


def _make_kv_caches(layout, layers, num_blocks, heads, head_size, dtype, device, gen):
    """Returns (physical tensors we index for checks, the tensors registered with LMCache -- vLLM's views)."""
    import torch
    phys, regs = [], []
    for _ in range(layers):
        if layout == "fused":
            p = torch.empty((num_blocks, BLOCK, heads, 2 * head_size), dtype=dtype, device=device)
            reg = p.permute(0, 2, 1, 3)   # logical [NB, H, BS, 2D] over NHD storage, as vLLM 0.27.1 FLASH_ATTN hands it over
        elif layout == "hnd":
            # VLLM_KV_CACHE_LAYOUT=HND: stride order (0, 1, 2, 3) (flash_attn.py get_kv_cache_stride_order), so the logical
            # [NB, H, BS, 2D] IS the storage and is registered as is
            p = torch.empty((num_blocks, heads, BLOCK, 2 * head_size), dtype=dtype, device=device)
            reg = p
        else:
            p = torch.empty((2, num_blocks, BLOCK, heads, head_size), dtype=dtype, device=device)
            reg = p
        p.normal_(generator=gen)          # random everywhere: a zeroed destination can never equal its source by accident
        phys.append(p)
        regs.append(reg)
    return phys, regs


def _kv_views(p, layout, num_blocks, heads, head_size):
    """(K, V) as [slots, heads, head_size] views of one layer's physical tensor."""
    if layout == "fused":
        flat = p.view(num_blocks * BLOCK, heads, 2 * head_size)
        return flat[..., :head_size], flat[..., head_size:]
    if layout == "hnd":                   # a copy in slot order, for reading only
        flat = p.permute(0, 2, 1, 3).reshape(num_blocks * BLOCK, heads, 2 * head_size)
        return flat[..., :head_size], flat[..., head_size:]
    flat = p.view(2, num_blocks * BLOCK, heads, head_size)
    return flat[0], flat[1]


def _zero_blocks(phys, layout, blocks):
    for p in phys:
        p.index_fill_(1 if layout == "split" else 0, blocks, 0)


def _verify(phys, layout, num_blocks, heads, head_size, src_idx, dst_idx):
    import torch
    bad = 0
    for p in phys:
        k, v = _kv_views(p, layout, num_blocks, heads, head_size)
        if not (torch.equal(k[dst_idx], k[src_idx]) and torch.equal(v[dst_idx], v[src_idx])):
            bad += 1
    return bad == 0, bad


def _diagnose(phys, layout, num_blocks, heads, head_size, src_idx, dst_idx, out):
    """10-15 (T161 step a failed verification on every layer): WHAT the destination holds after one retrieve -- per K and V the
    share equal to the source, the share still zero, per head and per token; and WHERE the source's first rows landed in the
    whole cache. Two layers (the first and a middle one)."""
    import torch
    rep = {}
    for li in sorted({0, len(phys) // 2}):
        k, v = _kv_views(phys[li], layout, num_blocks, heads, head_size)
        d = {}
        for name, t in (("K", k), ("V", v)):
            src, dst = t[src_idx].float(), t[dst_idx].float()
            eq = (dst == src)
            d[name] = {"equal": round(eq.float().mean().item(), 4), "zero": round((dst == 0).float().mean().item(), 4),
                       "equal_per_head": [round(x, 3) for x in eq.float().mean(dim=(0, 2)).tolist()],
                       "equal_tokens_first_256": round(eq[:256].float().mean().item(), 4),
                       "equal_tokens_last_256": round(eq[-256:].float().mean().item(), 4)}
        d["dstK_eq_srcV"] = round((k[dst_idx] == v[src_idx]).float().mean().item(), 4)
        d["dstV_eq_srcK"] = round((v[dst_idx] == k[src_idx]).float().mean().item(), 4)
        # where did the source's token rows land? search the whole layer for exact copies of three source rows
        flat = phys[li].reshape(num_blocks * BLOCK, -1)
        where = {}
        for j in (0, 1, 300):
            row = flat[src_idx[j]]
            hits = torch.nonzero((flat == row).all(dim=1)).flatten().tolist()
            where[f"src_token_{j}"] = {"src_slot": int(src_idx[j]), "dst_slot": int(dst_idx[j]), "found_at": hits[:6]}
        d["rows_found"] = where
        rep[f"layer_{li}"] = d
    print(json.dumps(rep, indent=1), flush=True)
    out["diagnose"] = rep


def _slots(blocks, n_tokens):
    import torch
    b = blocks[: n_tokens // BLOCK]
    return (b[:, None] * BLOCK + torch.arange(BLOCK, dtype=torch.int64)[None, :]).reshape(-1)


def _tokens(n, seed):
    rng = random.Random(seed * 100003 + n)
    toks = [rng.randrange(1, 32000) for _ in range(n)]
    toks[0] = 32000 + n                   # distinct first chunk per hit length: no shared prefix between the two hits
    return toks


def _cpu_objects(engine, tokens):
    """What the CPU tier holds for these tokens, read straight out of LocalCPUBackend.hot_cache (no ref-count change)."""
    sm = engine.storage_manager
    backend = getattr(sm, "local_cpu_backend", None) or sm.storage_backends.get("LocalCPUBackend")
    if backend is None:
        return {"error": "no LocalCPUBackend in the storage manager"}
    keys = [key for _s, _e, key in engine.token_database.process_tokens(tokens=tokens)]
    with backend.cpu_lock:
        objs = [backend.hot_cache.get(k) for k in keys]
    present = [o for o in objs if o is not None]
    tens = [o.tensor for o in present]
    first = present[0] if present else None
    return {
        "chunks": len(keys), "present": len(present),
        "object_class": type(first).__name__ if first else None,
        "devices": sorted({str(t.device) for t in tens if t is not None}),
        "page_locked_all": all(bool(t.is_pinned()) for t in tens if t is not None and t.device.type == "cpu"),
        "page_locked_any": any(bool(t.is_pinned()) for t in tens if t is not None and t.device.type == "cpu"),
        "lmcache_pin_counts": sorted({int(o.metadata.pin_count) for o in present}),
        "ref_counts": sorted({int(o.get_ref_count()) for o in present}),
        "shape": list(first.get_shape()) if first else None,
        "dtype": str(first.get_dtype()) if first else None,
        "fmt": str(first.get_memory_format()) if first else None,
        "bytes_each": int(first.get_size()) if first else None,
        "bytes_total": int(sum(o.get_size() for o in present)),
    }


def _ref_copy(src, dst, nbytes, stream):
    """Reference A: one pinned host->GPU copy of nbytes on its own stream (CUDA events + wall clock to synchronize)."""
    import torch
    e0 = torch.cuda.Event(enable_timing=True)
    e1 = torch.cuda.Event(enable_timing=True)
    torch.cuda.synchronize()
    t0 = time.perf_counter()
    with torch.cuda.stream(stream):
        e0.record(stream)
        dst[:nbytes].copy_(src[:nbytes], non_blocking=True)
        e1.record(stream)
    torch.cuda.synchronize()
    wall_ms = (time.perf_counter() - t0) * 1e3
    return e0.elapsed_time(e1), wall_ms


def _round_up(x, step):
    return step * -(-x // step)


def _build_engine(args, case, spec, cpu_gib, part, teardown):
    """Config + metadata + connector + engine, the way VllmServiceFactory builds them for a worker -- minus vLLM."""
    import torch
    os.environ.setdefault("LMCACHE_TRACK_USAGE", "false")    # a probe has no business reporting usage (usage_telemetry/identity.py:38)
    try:
        import lmcache
        from lmcache.utils import EngineType
        from lmcache.v1.cache_engine import LMCacheEngineBuilder
        from lmcache.v1.config import LMCacheEngineConfig
        from lmcache.v1.gpu_connector import CreateGPUConnector
        from lmcache.v1.metadata import LMCacheMetadata
    except Exception as exc:  # noqa: BLE001
        raise ProbeError(f"importing LMCache 0.5.4's engine modules failed: {type(exc).__name__}: {exc}") from exc

    # Our serving hooks (lmcache_hook/, pcie_hook/ sitecustomize) wrap LMCacheEngine.retrieve when PYTHONPATH carries them;
    # the probe is meant to time STOCK LMCache, so say so loudly if they rode in.
    site = getattr(sys.modules.get("sitecustomize"), "__file__", "") or ""
    hooks = sorted(m for m in sys.modules if m.startswith("rlkv")) + ([site] if "hook" in site else [])
    if hooks:
        print(f"[{case}] WARNING: repo hooks loaded in the probe process ({hooks}) -- unset PYTHONPATH for a stock run",
              file=sys.stderr, flush=True)

    # init_logger() clears handlers at import, so attach AFTER the import. INFO is forced on the logger (the line is INFO);
    # its own console handler is raised to WARNING unless asked, so the table is not buried under 100 per-request lines.
    cap = LogCapture()
    lg = logging.getLogger("lmcache.v1.cache_engine")
    if not args.verbose_lmcache:
        for h in lg.handlers:
            if isinstance(h, logging.StreamHandler):
                h.setLevel(max(h.level, logging.WARNING))
    lg.addHandler(cap)
    lg.setLevel(logging.INFO)

    L, H, D = spec["layers"], spec["kv_heads"], spec["head_size"]
    dtype = getattr(torch, spec["dtype"])
    instance_id = f"t161_probe_{case}"
    # The served CPU-tier configuration: local CPU only, 256-token chunks, synchronous non-layerwise loads through the
    # V2 paged connector (config.py:88-1000; anything not named here keeps LMCache's default, as in the serve runs).
    cfg_kwargs = {
        "chunk_size": CHUNK, "local_cpu": True, "max_local_cpu_size": float(cpu_gib), "local_disk": None,
        "max_local_disk_size": 0.0, "remote_url": None, "use_layerwise": False, "enable_blending": False,
        "enable_async_loading": False, "use_gpu_connector_v3": False, "enable_p2p": False, "enable_pd": False,
        "enable_controller": False, "enable_kv_events": False, "save_unfull_chunk": False,
        "lmcache_instance_id": instance_id,
    }
    known = getattr(LMCacheEngineConfig, "_config_definitions", None)
    if known is not None:
        unknown = sorted(k for k in cfg_kwargs if k not in known)
        if unknown:
            raise ProbeError(f"LMCacheEngineConfig has no field(s) {unknown} -- this is not the LMCache 0.5.4 the probe was written for")
    config = _call("LMCacheEngineConfig.from_defaults", LMCacheEngineConfig.from_defaults, **cfg_kwargs)
    _call("LMCacheEngineConfig.validate", config.validate)

    # kv_shape (num_layer, 2, chunk_size, num_kv_head, head_size): vllm_service_factory.py:132-138, built at :145.
    metadata = _call("LMCacheMetadata(...)", LMCacheMetadata,
                     model_name=spec["model_name"], world_size=spec["world_size"], local_world_size=spec["world_size"],
                     worker_id=0, local_worker_id=0, kv_dtype=dtype, kv_shape=(L, 2, CHUNK, H, D), use_mla=False,
                     role="worker", served_model_name=None, chunk_size=CHUNK)
    # vLLM passes layout_hints=vllm_layout_hints() (integration/vllm/utils.py:39); NHD is what FLASH_ATTN runs with by default.
    connector = _call("lmcache.v1.gpu_connector.CreateGPUConnector", CreateGPUConnector, config, metadata, EngineType.VLLM,
                      layout_hints={"kv_layout": "HND" if args.layout == "hnd" else "NHD"})   # as vllm_layout_hints() reports it
    if not hasattr(connector, "load_stream") or not hasattr(connector, "batched_to_gpu"):
        raise ProbeError(f"CreateGPUConnector returned {type(connector).__name__} with no load_stream/batched_to_gpu")
    # vLLM's TP group broadcasts are only used with save_only_first_rank (MLA); identities stand in, as for the scheduler.
    engine = _call("LMCacheEngineBuilder.get_or_create", LMCacheEngineBuilder.get_or_create, instance_id, config, metadata,
                   connector, lambda tensor, src: tensor, lambda obj, src: obj)
    teardown.append(lambda: LMCacheEngineBuilder.destroy(instance_id))
    # vLLM reaches this through LMCacheManager.post_init() on register_kv_caches; it builds the StorageManager + CPU pool.
    _call("LMCacheEngine.post_init", engine.post_init)
    if getattr(engine, "storage_manager", None) is None:
        raise ProbeError("LMCacheEngine.post_init built no storage_manager")
    if engine.gpu_connector is not connector:
        raise ProbeError("engine.gpu_connector is not the connector the probe built -- the timer would wrap the wrong object")

    part["engine"] = {
        "lmcache_version": getattr(lmcache, "__version__", "unknown"),
        "torch_version": torch.__version__, "torch_cuda": torch.version.cuda,
        "config": cfg_kwargs, "connector_class": type(connector).__name__,
        "connector_use_gpu_buffer": getattr(connector, "gpu_buffer", None) is not None,
        "storage_backends": list(engine.storage_manager.storage_backends.keys()),
        "metadata_kv_shape": list(metadata.kv_shape), "metadata_world_size": metadata.world_size,
        "hooks_loaded": hooks,
    }
    if type(connector).__name__ != "VLLMPagedMemGPUConnectorV2":
        print(f"[{case}] WARNING: connector is {type(connector).__name__}, not VLLMPagedMemGPUConnectorV2 (the served path)",
              file=sys.stderr, flush=True)
    return engine, connector, cap


def _run_hit(args, case, spec, n, ctx):
    """Store one hit into the CPU tier, then load it back warmup+reps times, alternating with the reference copy."""
    import torch
    engine, connector, cap, timer = ctx["engine"], ctx["connector"], ctx["cap"], ctx["timer"]
    phys, regs, layout, nb = ctx["phys"], ctx["regs"], args.layout, ctx["num_blocks"]
    H, D, bpt, dev = spec["kv_heads"], spec["head_size"], ctx["bpt"], ctx["device"]
    nbytes = n * bpt
    tokens = _tokens(n, args.seed)
    src_slots = _slots(ctx["src_blocks"], n).to(dev)
    dst_slots = _slots(ctx["dst_blocks"], n).to(dev)
    dst_blocks = ctx["dst_blocks"][: n // BLOCK].to(dev)
    hit = {"tokens": n, "chunks": n // CHUNK, "bytes": nbytes, "mb": nbytes / 1e6, "rows": []}

    # --- store: the source region goes GPU -> CPU tier, then it must be found there and only there
    torch.cuda.synchronize()
    t0 = time.perf_counter()
    _call("LMCacheEngine.store", engine.store, tokens, kvcaches=regs, slot_mapping=src_slots, req_id=f"t161-store-{case}-{n}")
    torch.cuda.synchronize()
    hit["store_wall_ms"] = (time.perf_counter() - t0) * 1e3
    hit["store_log"] = cap.stored.pop(f"t161-store-{case}-{n}", None)
    hit["lookup_cpu_tokens"] = int(_call("LMCacheEngine.lookup", engine.lookup, tokens=tokens, search_range=["LocalCPUBackend"]))
    hit["lookup_any_tokens"] = int(_call("LMCacheEngine.lookup", engine.lookup, tokens=tokens))
    if hit["lookup_cpu_tokens"] != n:
        raise ProbeError(f"after LMCacheEngine.store the CPU tier holds {hit['lookup_cpu_tokens']} of {n} tokens "
                         f"(raise --cpu-gib, now {ctx['cpu_gib']})")
    hit["cpu_objects"] = _call("reading LocalCPUBackend.hot_cache", _cpu_objects, engine, tokens)
    hit["engine_kv_format"] = str(getattr(connector, "engine_kv_format", None))
    if EXPECTED_FORMAT[layout] not in hit["engine_kv_format"]:
        hit["format_warning"] = f"expected {EXPECTED_FORMAT[layout]}, LMCache discovered {hit['engine_kv_format']}"
        print(f"[{case}] WARNING: {hit['format_warning']}", file=sys.stderr, flush=True)
    ctx["part"]["engine"].setdefault("kv_transfer_fn", _transfer_fn_info())

    # --- negative control: a zeroed destination must fail the check, or a pass below proves nothing
    _zero_blocks(phys, layout, dst_blocks)
    torch.cuda.synchronize()
    neg_ok, neg_bad = _verify(phys, layout, nb, H, D, src_slots, dst_slots)
    hit["negative_control_ok"] = (not neg_ok) and neg_bad == len(phys)

    mask = torch.ones(n, dtype=torch.bool)      # the whole hit comes from LMCache: vllm_cached_tokens = 0
    for i in range(args.warmup + args.reps):
        ref_ev, ref_wall = _ref_copy(ctx["ref_src"], ctx["ref_dst"], nbytes, ctx["ref_stream"])
        _zero_blocks(phys, layout, dst_blocks)
        torch.cuda.synchronize()                # zeroing done and the GPU idle before the clock starts
        req = f"t161-{case}-{n}-{i}"
        timer.begin(inspect=(i == 0))
        t0 = time.perf_counter()
        ret = _call("LMCacheEngine.retrieve", engine.retrieve, tokens, mask, kvcaches=regs, slot_mapping=dst_slots,
                    req_id=req, vllm_cached_tokens=0)
        wall_ms = (time.perf_counter() - t0) * 1e3
        torch.cuda.synchronize()
        calls = list(timer.calls)
        ok, bad = _verify(phys, layout, nb, H, D, src_slots, dst_slots)
        if getattr(args, "diagnose", False) and i == 0:
            _diagnose(phys, layout, nb, H, D, src_slots, dst_slots, hit)
        log = cap.retrieved.pop(req, None)
        hit["rows"].append({
            "rep": i, "warmup": i < args.warmup, "ref_event_ms": ref_ev, "ref_wall_ms": ref_wall,
            "retrieve_wall_ms": wall_ms, "retrieved_tokens": int(ret.sum()),
            "to_gpu_calls": len(calls),
            "to_gpu_event_ms": calls[0]["e0"].elapsed_time(calls[0]["e1"]) if len(calls) == 1 else None,
            "to_gpu_wall_ms": calls[0]["wall_ms"] if len(calls) == 1 else None,
            "to_gpu_bytes": sum(c["bytes"] for c in calls), "to_gpu_objs": sum(c["n_objs"] for c in calls),
            "to_gpu_tokens": sum(c["tokens"] for c in calls),
            "verify_ok": ok, "verify_bad_layers": bad, "log": log,
        })
        if i == 0:
            hit["loaded_objects"] = timer.inspected
            hit["pcie_link_after_first_load"] = _pcie_link()
        if not ok:
            print(f"[{case}] VERIFY FAILED: hit {n}, rep {i}: {bad}/{len(phys)} layers differ", file=sys.stderr, flush=True)

    # the reference copy's bytes, sampled (a full compare would be a second transfer)
    idx = torch.arange(0, nbytes, 4099, dtype=torch.int64)
    hit["ref_sample_ok"] = bool(torch.equal(ctx["ref_dst"][idx.to(dev)].cpu(), ctx["ref_src"][idx]))

    timed = [r for r in hit["rows"] if not r["warmup"]]
    logs = [r["log"] for r in timed if r["log"]]
    hit["summary"] = {
        "ref_event": _summ([r["ref_event_ms"] for r in timed], nbytes),
        "ref_wall": _summ([r["ref_wall_ms"] for r in timed], nbytes),
        "retrieve_wall": _summ([r["retrieve_wall_ms"] for r in timed], nbytes),
        "to_gpu_event": _summ([r["to_gpu_event_ms"] for r in timed], nbytes),
        "to_gpu_wall": _summ([r["to_gpu_wall_ms"] for r in timed], nbytes),
        "log_cost": _summ([lg["cost_ms"] for lg in logs], nbytes),
        "log_lines": len(logs),
        "log_gibps_as_printed_median": statistics.median([lg["gibps"] for lg in logs]) if logs else None,
        "log_gbps_1e9_median": statistics.median([lg["gibps"] * GIB / 1e9 for lg in logs]) if logs else None,
        "log_bytes_counted_median": statistics.median([lg["size_gib"] * GIB for lg in logs]) if logs else None,
        "to_gpu_bytes_median": statistics.median([r["to_gpu_bytes"] for r in timed]) if timed else None,
        "retrieved_all_tokens": all(r["retrieved_tokens"] == n for r in hit["rows"]),
        "verify_ok": sum(r["verify_ok"] for r in timed), "verify_n": len(timed),
        "verify_ok_warmup": sum(r["verify_ok"] for r in hit["rows"] if r["warmup"]), "warmup_n": args.warmup,
    }
    s = hit["summary"]
    print(f"[{case}] hit {n}: verified {s['verify_ok']}/{s['verify_n']} (+{s['verify_ok_warmup']}/{args.warmup} warm-up); "
          f"retrieve() median {s['retrieve_wall']['median_ms']:.2f} ms", flush=True)
    return hit


def _child_body(args, case, spec, part, teardown):
    import torch
    if not torch.cuda.is_available():
        raise ProbeError("torch.cuda.is_available() is False -- run it with CUDA_VISIBLE_DEVICES naming one idle GPU")
    dev = torch.device("cuda:0")
    torch.cuda.set_device(dev)
    dtype = getattr(torch, spec["dtype"])
    L, H, D = spec["layers"], spec["kv_heads"], spec["head_size"]
    itemsize = torch.empty((), dtype=dtype).element_size()
    bpt = 2 * L * H * D * itemsize
    if bpt != spec["bytes_per_token"]:
        raise ProbeError(f"shape gives {bpt} bytes/token, expected {spec['bytes_per_token']}")
    hits = sorted(set(args.hits))
    if any(h % CHUNK for h in hits):
        raise ProbeError(f"hit lengths {hits} must be whole {CHUNK}-token chunks (save_unfull_chunk=False drops a partial tail)")
    max_hit = hits[-1]
    max_blocks = max_hit // BLOCK
    num_blocks = 2 * max_blocks + SLACK_BLOCKS
    kv_bytes = L * num_blocks * BLOCK * H * 2 * D * itemsize
    gpu_need = kv_bytes + max_hit * bpt + CHUNK * bpt + 4 * max_hit * H * D * itemsize
    free_b, total_b = torch.cuda.mem_get_info(dev)
    props = torch.cuda.get_device_properties(dev)
    part["device"] = {"name": props.name, "total_gib": total_b / GIB, "free_gib_at_start": free_b / GIB,
                      "need_gib": gpu_need / GIB, "visible_devices": torch.cuda.device_count(),
                      "capability": f"{props.major}.{props.minor}", "pcie_link_at_start": _pcie_link()}
    if torch.cuda.device_count() != 1:
        print(f"[{case}] WARNING: {torch.cuda.device_count()} GPUs visible; the probe uses cuda:0 only", file=sys.stderr)
    if free_b < gpu_need + GIB:
        raise ProbeError(f"needs ~{gpu_need / GIB:.1f} GiB free on the GPU (+1 GiB margin), has {free_b / GIB:.1f} GiB "
                         "-- is an engine still on it?")
    cpu_gib = args.cpu_gib or _round_up(sum(hits) * bpt * 1.25 / GIB + 0.5, 0.5)
    part["cpu_tier_gib"] = cpu_gib
    part["kv_cache"] = {"layout": args.layout, "num_blocks": num_blocks, "block_size": BLOCK, "bytes": kv_bytes,
                        "bytes_per_token": bpt}

    engine, connector, cap = _build_engine(args, case, spec, cpu_gib, part, teardown)
    timer = ToGpuTimer(connector)
    connector.batched_to_gpu = timer           # instance attribute: engine.retrieve calls self.gpu_connector.batched_to_gpu

    gen = torch.Generator(device=dev)
    gen.manual_seed(args.seed)
    phys, regs = _call("allocating the fake paged KV cache", _make_kv_caches, args.layout, L, num_blocks, H, D, dtype, dev, gen)
    perm = torch.randperm(num_blocks, generator=torch.Generator().manual_seed(args.seed))
    src_blocks, dst_blocks = perm[:max_blocks], perm[max_blocks:2 * max_blocks]

    # Reference A buffers: page-locked host source, filled with a 1 MiB random pattern; a plain GPU destination.
    ref_bytes = max_hit * bpt
    ref_src = torch.empty(ref_bytes, dtype=torch.uint8, pin_memory=True)
    pattern = torch.randint(0, 256, (MIB,), dtype=torch.uint8, generator=torch.Generator().manual_seed(args.seed))
    whole = ref_bytes // MIB * MIB
    if whole:
        ref_src[:whole].view(-1, MIB).copy_(pattern.expand(whole // MIB, MIB))
    if ref_bytes > whole:
        ref_src[whole:].copy_(pattern[: ref_bytes - whole])
    ref_dst = torch.empty(ref_bytes, dtype=torch.uint8, device=dev)
    part["reference"] = {"src_page_locked": bool(ref_src.is_pinned()), "bytes": ref_bytes}

    ctx = {"engine": engine, "connector": connector, "cap": cap, "timer": timer, "phys": phys, "regs": regs,
           "num_blocks": num_blocks, "bpt": bpt, "device": dev, "src_blocks": src_blocks, "dst_blocks": dst_blocks,
           "ref_src": ref_src, "ref_dst": ref_dst, "ref_stream": torch.cuda.Stream(device=dev), "cpu_gib": cpu_gib,
           "part": part}
    code = 0
    for n in hits:
        hit = _run_hit(args, case, spec, n, ctx)
        part["hits"].append(hit)
        _write_json(args.part_out, part)       # a later crash keeps the hits already measured
        s = hit["summary"]
        if s["verify_ok"] != s["verify_n"] or s["verify_ok_warmup"] != s["warmup_n"] or not s["retrieved_all_tokens"] \
                or not hit["negative_control_ok"] or not hit["ref_sample_ok"]:
            code = 1
    part["device"]["pcie_link_at_end"] = _pcie_link()
    return code


def run_child(args):
    case = args.child
    spec = CASES[case]
    part = {"case": case, "spec": spec, "status": "starting", "layout": args.layout, "reps": args.reps, "warmup": args.warmup,
            "hits": [], "errors": [], "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "env": {k: os.environ.get(k) for k in ("CUDA_VISIBLE_DEVICES", "PYTHONHASHSEED", "LMCACHE_LOG_LEVEL")}}
    if os.environ.get("PYTHONHASHSEED") is None:
        print(f"[{case}] note: PYTHONHASHSEED unset (keys only need to agree within this process, so it is not fatal)",
              file=sys.stderr)
    teardown = []
    code = 2
    try:
        code = _child_body(args, case, spec, part, teardown)
        part["status"] = "ok" if code == 0 else "verify-failed"
    except ProbeError as exc:
        part["status"] = "failed"
        part["errors"].append(str(exc))
        print(f"[{case}] PROBE FAILED: {exc}", file=sys.stderr, flush=True)
        traceback.print_exc()
        code = 2
    except Exception:  # noqa: BLE001 -- the child must always leave a part file behind for the parent
        part["status"] = "crashed"
        part["errors"].append(traceback.format_exc())
        traceback.print_exc()
        code = 2
    part["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    try:
        _write_json(args.part_out, part)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        code = 2

    # LMCache's storage manager runs a non-daemon event-loop thread: tear down in a bounded daemon thread, then hard-exit.
    def _teardown():
        for fn in reversed(teardown):
            try:
                fn()
            except Exception as exc:  # noqa: BLE001
                print(f"[{case}] teardown: {exc!r}", file=sys.stderr)
    t = threading.Thread(target=_teardown, daemon=True)
    t.start()
    t.join(60)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


# ---------------------------------------------------------------------------------------------------------- parent side

def _f(x, spec=".2f", width=7):
    return f"{x:{width}{spec}}" if isinstance(x, (int, float)) else f"{'-':>{width}}"


def _pct(x, of):
    return f"{100 * x / of:.0f}%" if isinstance(x, (int, float)) else "-"


def print_report(res):
    print()
    print(f"T161 copy probe -- link: {LINK_RAW_GBPS} GB/s raw (PCIe gen4 x8), {LINK_MEASURED_GBPS} GB/s measured (1 GiB pinned copy)")
    print("All GB/s are 1e9 bytes/s. LMCache's own line divides by 1024**3 (cache_engine.py:965-968): its printed 'GB/s' is GiB/s.")
    for c in res["cases"]:
        spec = c.get("spec") or CASES.get(c.get("case"), {})
        eng, devinfo = c.get("engine", {}), c.get("device", {})
        print()
        print(f"== {spec.get('label', c.get('case'))}: {spec.get('layers')} layers x {spec.get('kv_heads')} KV heads x "
              f"{spec.get('head_size')}, {spec.get('dtype')}, {spec.get('bytes_per_token', 0):,} B/token -- status {c.get('status')}")
        print(f"   GPU {devinfo.get('name', '?')}; connector {eng.get('connector_class', '?')}; layout {c.get('layout')}; "
              f"transfer fn {(eng.get('kv_transfer_fn') or {}).get('module', '?')} "
              f"(compiled={(eng.get('kv_transfer_fn') or {}).get('is_compiled', '?')}); CPU tier {c.get('cpu_tier_gib')} GiB")
        for err in c.get("errors", []):
            print(f"   ERROR: {err.strip()}")
        hits = [h for h in c.get("hits", []) if h.get("summary")]
        if not hits:
            continue
        print("   tokens chunks  MB moved | ref copy GB/s   | retrieve() wall  | to_gpu CUDA event | LMCache's own line          "
              "| verified")
        print("                           |  event    wall  |     ms    GB/s   |     ms    GB/s    |     ms  GB/s(1e9)  printed  |")
        for h in hits:
            s = h["summary"]
            rw, ev, lc = s["retrieve_wall"] or {}, s["to_gpu_event"] or {}, s["log_cost"] or {}
            print(f"   {h['tokens']:6d} {h['chunks']:6d} {h['mb']:9.2f} |"
                  f"{_f((s['ref_event'] or {}).get('gbps_at_median'))} {_f((s['ref_wall'] or {}).get('gbps_at_median'))}  |"
                  f"{_f(rw.get('median_ms'))} {_f(rw.get('gbps_at_median'))}  |"
                  f"{_f(ev.get('median_ms'))} {_f(ev.get('gbps_at_median'))}   |"
                  f"{_f(lc.get('median_ms'))} {_f(s.get('log_gbps_1e9_median'))} {_f(s.get('log_gibps_as_printed_median'), width=8)}  |"
                  f" {s['verify_ok']}/{s['verify_n']} (+{s['verify_ok_warmup']}/{s['warmup_n']} warm-up)")
        for h in hits:
            s, co, lo = h["summary"], h.get("cpu_objects") or {}, h.get("loaded_objects") or {}
            print(f"   {h['tokens']} tok, CPU tier: {co.get('present')}/{co.get('chunks')} chunks x {(co.get('bytes_each') or 0) / 1e6:.3f} MB "
                  f"{co.get('fmt')} on {co.get('devices')}, page-locked all={co.get('page_locked_all')}, LMCache pin counts "
                  f"{co.get('lmcache_pin_counts')}; loaded objs on {lo.get('devices')}, page-locked all={lo.get('page_locked_all')}; "
                  f"KV format {h.get('engine_kv_format')}; negative control {'ok' if h.get('negative_control_ok') else 'FAILED'}")
            counted, moved = s.get("log_bytes_counted_median"), s.get("to_gpu_bytes_median")
            if isinstance(counted, (int, float)) and abs(counted - h["bytes"]) > 0.001 * h["bytes"] + 2e5:
                print(f"   {h['tokens']} tok: LMCache's line counts {counted / 1e6:.2f} MB, the hit is {h['mb']:.2f} MB")
            if isinstance(moved, (int, float)) and moved != h["bytes"]:
                print(f"   {h['tokens']} tok: batched_to_gpu was handed {moved / 1e6:.2f} MB of objects, the hit is {h['mb']:.2f} MB")
            vals = [("ref event", (s["ref_event"] or {}).get("gbps_at_median")),
                    ("retrieve() wall", (s["retrieve_wall"] or {}).get("gbps_at_median")),
                    ("to_gpu event", (s["to_gpu_event"] or {}).get("gbps_at_median")),
                    ("LMCache line", s.get("log_gbps_1e9_median"))]
            over = [name for name, v in vals if isinstance(v, (int, float)) and v > LINK_RAW_GBPS]
            print(f"   vs the link, {h['tokens']} tok: " + "; ".join(
                f"{name} {_pct(v, LINK_RAW_GBPS)} of raw / {_pct(v, LINK_MEASURED_GBPS)} of measured" for name, v in vals)
                + (f"  -- EXCEEDS THE RAW LINK: {', '.join(over)}" if over else ""))
    print()
    print(f"exit code {res.get('exit_code')}; raw numbers in {res.get('out')}")


def run_parent(args):
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    res = {"probe": "t161_copy_probe", "script": os.path.abspath(__file__), "out": out, "argv": sys.argv,
           "host": platform.node(), "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "link": {"raw_gbps": LINK_RAW_GBPS, "measured_1gib_pinned_gbps": LINK_MEASURED_GBPS},
           "units": "GB/s = 1e9 bytes/s everywhere; fields named *gib* are LMCache's 1024**3 unit", "cases": []}
    rc = 0
    for case in args.cases:
        part_path = f"{out}.{case}.part.json"
        if os.path.exists(part_path):
            os.remove(part_path)
        cmd = [sys.executable, os.path.abspath(__file__), "--child", case, "--part-out", part_path,
               "--reps", str(args.reps), "--warmup", str(args.warmup), "--hits", ",".join(map(str, args.hits)),
               "--layout", args.layout, "--seed", str(args.seed)]
        if args.cpu_gib:
            cmd += ["--cpu-gib", str(args.cpu_gib)]
        if args.verbose_lmcache:
            cmd.append("--verbose-lmcache")
        if args.diagnose:
            cmd.append("--diagnose")
        print(f"== {case}: child process", flush=True)
        try:
            child_rc = subprocess.run(cmd, timeout=args.child_timeout).returncode
        except subprocess.TimeoutExpired:
            child_rc = "timeout"
        part = None
        if os.path.exists(part_path):
            try:
                with open(part_path) as fh:
                    part = json.load(fh)
                os.remove(part_path)
            except (OSError, ValueError) as exc:
                part = {"case": case, "status": "unreadable-part", "errors": [repr(exc)]}
        if part is None:
            part = {"case": case, "status": "no-output", "errors": [f"child exited {child_rc} without writing {part_path}"]}
        part["child_rc"] = child_rc
        if child_rc not in (0, 1) and part.get("status") in ("ok", "verify-failed"):
            part["errors"].append(f"child exit code {child_rc} after a {part['status']} part (crash in teardown?)")
        res["cases"].append(part)
        if part.get("status") == "verify-failed" or child_rc == 1:
            rc = max(rc, 1)
        if part.get("status") not in ("ok", "verify-failed") or child_rc not in (0, 1):
            rc = 2
    res["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    res["exit_code"] = rc
    _write_json(out, res)
    print_report(res)
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="JSON file for every raw number (required unless --child)")
    ap.add_argument("--reps", type=int, default=20, help="timed repetitions per hit (default 20)")
    ap.add_argument("--warmup", type=int, default=2, help="untimed warm-up repetitions per hit (default 2)")
    ap.add_argument("--hits", type=lambda s: [int(x) for x in s.split(",") if x], default=list(HITS),
                    help="hit lengths in tokens, whole 256-token chunks (default 3328,6656)")
    ap.add_argument("--cases", type=lambda s: [x for x in s.split(",") if x], default=list(CASES),
                    help="model shapes to run, from: " + ",".join(CASES))
    ap.add_argument("--layout", choices=sorted(EXPECTED_FORMAT), default="fused",
                    help="fake KV cache layout: fused = vLLM 0.27.1 FLASH_ATTN as served (default); split = [2, NB, BS, H, D]")
    ap.add_argument("--seed", type=int, default=161)
    ap.add_argument("--cpu-gib", type=float, default=None, help="LMCache max_local_cpu_size (default: sized to the hits)")
    ap.add_argument("--child-timeout", type=int, default=1800, help="seconds per model child before it is killed")
    ap.add_argument("--verbose-lmcache", action="store_true", help="keep LMCache's INFO lines on the console")
    ap.add_argument("--diagnose", action="store_true", help="after the first retrieve of each hit, print what the destination holds")
    ap.add_argument("--child", choices=sorted(CASES), help=argparse.SUPPRESS)
    ap.add_argument("--part-out", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.child:
        if not args.part_out:
            ap.error("--child needs --part-out")
        run_child(args)                         # never returns: hard-exits after teardown
    if not args.out:
        ap.error("--out is required")
    bad = [c for c in args.cases if c not in CASES]
    if bad:
        ap.error(f"unknown case(s) {bad}; choose from {list(CASES)}")
    if args.reps < 1 or args.warmup < 0:
        ap.error("--reps must be >= 1 and --warmup >= 0")
    sys.exit(run_parent(args))


if __name__ == "__main__":
    main()
