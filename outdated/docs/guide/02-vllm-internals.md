# 2. vLLM internals — the parts we touch

We run **vLLM 0.26.0**, installed in `.venv/`. You can read the source directly:

```
.venv/lib/python3.12/site-packages/vllm/
```

Every file path in this guide is relative to that directory unless it starts with a
project filename. Reading along in the real source is strongly recommended — this
document tells you *which* 2,000 of vLLM's ~400,000 lines matter here.

---

## 2.1 The process split (this determines everything about our integration)

When you run `vllm serve`, you get **more than one OS process**:

```mermaid
flowchart TB
    subgraph P1["Process 1 — API server"]
        API["FastAPI / OpenAI-compatible HTTP<br/>/v1/completions"]
    end
    subgraph P2["Process 2 — EngineCore"]
        SCHED["Scheduler<br/>(v1/core/sched/scheduler.py)"]
        CONN["OffloadingConnectorScheduler<br/>(connector, scheduler side)"]
        MGR["TieringOffloadingManager<br/>(owns the DRAM + SSD tiers)"]
    end
    subgraph P3["Processes 3..N — model workers (one per GPU, TP=2 here)"]
        MODEL["model execution + KV cache tensors"]
        WRK["OffloadingConnectorWorker<br/>(does the actual byte transfers)"]
    end
    API -->|IPC| SCHED
    SCHED --> CONN --> MGR
    SCHED -->|SchedulerOutput| MODEL
    MODEL --> WRK
    WRK -->|completed job ids| CONN
```

`EngineCore` (`v1/engine/core.py:98`) is instantiated inside `EngineCoreProc`
(`:995`), which is **always a subprocess**. It runs a tight loop: ask the scheduler
what to run, send that to the workers, collect outputs, repeat.

**Why this matters more than anything else in this guide:** any code that wants to
influence scheduling or caching must run *inside process 2*. You cannot do it from a
script that launched the server, you cannot do it over HTTP, and you cannot do it by
importing vLLM in your own program. There is exactly one supported way in, and section
2.5 covers it.

## 2.2 The scheduler

`v1/core/sched/scheduler.py`. Two lists you need to know:

- `self.waiting` — requests admitted to the engine but not yet running.
- `self.running` — requests currently being prefilled or decoded.

`Scheduler.schedule(throttle_prefills: bool = False)` runs once per **engine step** and
decides which requests get GPU tokens this step. It returns a `SchedulerOutput` the
workers execute.

Two facts we exploit:

1. **`schedule()` has `self.waiting` in scope.** That queue is the only look-ahead
   signal available anywhere in the system — "here are requests that are about to run,
   and here are the blocks they will need". `queue_inspector.py` wraps this method to
   capture it. See [`04-our-engine-extension.md`](04-our-engine-extension.md#41-hook-1--reading-the-queue-queue_inspectorpy).
2. **The queue is usually empty unless you force it.** By default vLLM admits requests
   until GPU KV memory runs out (~18 concurrent at our prompt size), so `waiting` stays
   empty and every queue-aware policy has nothing to read. Our runs set
   `--max-num-seqs 4` specifically to create a queue. Without it, a whole class of
   policy is silently inert — and reports no error. `run_baseline.sh` has a long comment
   about this.

> When wrapping `schedule`, forward `*args, **kwargs`. vLLM 0.26 calls it as
> `schedule(self._should_throttle_prefills())`, and a wrapper that pins the signature
> crashes the engine with a `TypeError`. This is noted in `queue_inspector.py:179`
> because it was learned the hard way.

## 2.3 The GPU prefix cache

Before any of our code is involved, vLLM already does prefix caching **in GPU memory**.
It hashes each 16-token block, keeps a hash→block-id map, and on a new request it walks
the prompt's block hashes to find the longest cached prefix. Those tokens are simply
skipped during prefill.

This matters for interpreting results: **the GPU prefix cache absorbs the hot set before
our tiers ever see it.** In the Qwen configuration, external (DRAM+SSD) hit rate sat at
~14.5% and all policies landed within 0.003 s of each other, because the GPU was already
serving everything that mattered. Shrinking the GPU cache with `--kv-cache-memory-bytes`
is the lever that pushes traffic down into the tiers we actually manage — that is what
`KV_CACHE_BYTES` does in our scripts.

## 2.4 `Request.block_hashes` — the key space

Each `Request` object carries `block_hashes`: the full, ordered list of block hashes for
its prompt, computed incrementally as tokens are known. This is the ground truth for:

- what prefix a request needs,
- where a given block sits within a prompt (its index in this list),
- how long the request is (the list length).

There are **two closely related key spaces**, and confusing them silently breaks
everything:

| space | shape | who uses it |
|---|---|---|
| `BlockHash` | raw hash bytes | `Request.block_hashes`, the GPU prefix cache |
| `OffloadKey` | `block_hash + group_idx.to_bytes(4, "big")` | everything in the offloading subsystem |

`make_offload_key` is in `v1/kv_offload/base.py:33`. The 4-byte suffix is the *KV cache
group index* — models with several attention configurations (e.g. mixed
full/sliding-window attention) have more than one group.

> **This exact mismatch produced one of the project's null results.** Our policies work
> in the `Request.block_hashes` space. An early version of the adapter hashed the whole
> `OffloadKey` including the group suffix, so the two spaces were disjoint: PCR's
> look-ahead set never matched a single cached block and PCR silently degenerated into
> plain LRU. No exception, no warning, just a boring result. The fix is
> `PolicyBackedCachePolicy._k`, which strips the last 4 bytes. Read its docstring —
> `rlkv_engine_ext.py:249`.

## 2.5 How our code gets into the engine

vLLM's KV-transfer layer is configured with a JSON blob passed to `vllm serve`:

```jsonc
--kv-transfer-config '{
  "kv_connector": "OffloadingConnector",
  "kv_role": "kv_both",
  "kv_connector_extra_config": {
    "spec_name":        "RLKVTieringSpec",   // ← class name
    "spec_module_path": "rlkv_engine_ext",   // ← OUR module
    "cpu_bytes_to_use": 69793218560,
    "eviction_policy":  "rlkv",
    "secondary_tiers":  [ {"type": "rlkv_fs", ...} ]
  }
}'
```

The relevant code is `OffloadingSpecFactory.get_spec_cls`
(`v1/kv_offload/factory.py`):

```python
spec_name = extra_config.get("spec_name", "CPUOffloadingSpec")
if spec_name in cls._registry:
    spec_cls = cls._registry[spec_name]()
else:
    spec_module_path = extra_config.get("spec_module_path")
    spec_module = importlib.import_module(spec_module_path)   # ← plain import
    spec_cls = getattr(spec_module, spec_name)
```

So: **vLLM does `importlib.import_module("rlkv_engine_ext")` inside the EngineCore
process.** That import is our entire foothold. Three consequences:

1. `rlkv_engine_ext.py` must be importable by bare module name from the process's
   working directory — hence `PYTHONPATH=$PROJ` in `run_baseline.sh`, and hence all our
   Python living at the repository root rather than in a package.
2. Anything we want installed can be installed at **import time** or in
   `RLKVTieringSpec.__init__`. We use both; the reason for the split is at the very
   bottom of `rlkv_engine_ext.py` (a `classmethod` can run before any instance exists,
   so tier registration must happen at import time or it loses that race).
3. The spec is constructed **independently in every engine process** — EngineCore and
   each worker. Our installers are therefore all idempotent, guarded by
   `_rlkv_*_hooked` class attributes.

## 2.6 The three extension surfaces vLLM actually offers us

We deliberately use documented-ish extension points rather than reaching into private
state where we can. There are three:

| surface | where | what it lets us do |
|---|---|---|
| `spec_module_path` | `v1/kv_offload/factory.py` | run arbitrary code inside EngineCore |
| `_CACHE_POLICIES` registry | `v1/kv_offload/cpu/manager.py:31` | supply our own DRAM eviction policy (`"rlkv"`) |
| `SecondaryTierFactory.register_tier` | `v1/kv_offload/tiering/factory.py` | supply our own SSD tier type (`"rlkv_fs"`) |

Everything beyond these three is a monkeypatch, and every monkeypatch in this codebase
is documented with the bug or limitation it exists for. They are listed in
[`04-our-engine-extension.md`](04-our-engine-extension.md).

---

**Next:** [`03-vllm-offloading.md`](03-vllm-offloading.md) — the offloading subsystem
itself, which is where a request's life actually gets interesting.
