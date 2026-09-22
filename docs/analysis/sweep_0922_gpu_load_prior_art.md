# Prior-art sweep, 2026-09-22 (T121) — who already uses GPU (or host-CPU) load to decide whether to LOAD a cached KV prefix or RECOMPUTE it?

**Task:** T121 (`data/task_queue.json`), P1, risks 10 + 21. Spec: `docs/notes/handoff_2026-09-21_five_term_plan.md` §8.
**Trigger:** the professors (09-21) asked us to put GPU load into the recompute term. The obvious repair —
"compute the time for GPU / CPU / SSD / recompute *under load*, take the minimum" — is a **published structure**
(Mooncake Algorithm 1). This sweep asks how far that structure already goes, so we do not claim a taken novelty
for the third time.

**Method / discipline.** Every PDF was extracted with `pdftotext` (both `-layout` and reading-order) into a scratch
dir and **every quotation below was grepped in the extracted text before it was written here**. Shipped-code claims
(SGLang HiCache, py-kvcache, LMCache PR) were read in the source files, not in a search summary. No search-engine
summary is used as evidence anywhere in this file. Nothing in `data/` was edited; §(d) lists the corrections owed.

**Scope note:** this file answers one question — *does GPU/CPU state enter a load-vs-recompute (or load-vs-abandon)
decision, and is that state measured while serving?* It is not a general related-work update.

---

## (a) The table — one row per work

| # | work | the decision it makes | GPU / host-CPU state that enters it | measured while serving? | device | code |
|---|---|---|---|---|---|---|
| 1 | **Mooncake** (arXiv 2407.00079 v4, §6) | (i) which prefill **instance** runs the request; (ii) **transfer the remote prefix vs. recompute it locally** | `Tqueue` = *"aggregating the prefill times of all queued requests"* enters the instance choice. The transfer-vs-recompute rule itself is a **prefix-length ratio against a manual threshold** — **no load term** | **no** — `Tprefill` from *"a predictive model derived from offline test data"*; decision cost *asserted* negligible | cluster DRAM/RDMA between prefill instances (CPU/DRAM/SSD pool exists but the priced hop is the inter-instance transfer) | repo public (Mooncake store); Conductor not the open part |
| 2 | **py-kvcache** (arXiv 2609.11744, VU Amsterdam / IBM Zurich) | **declines an SSD hit and lets vLLM recompute** — the closest published decision to ours | *In the paper:* none. *In the repository:* `load_planner.py` compares `t_load = max(storage_done, gpu_wait) + load_mem_s(...)` against `t_recompute = gpu_wait + recompute_s(...)` — a genuine GPU-wait term, per hit | **no.** §6.6: *"Nothing is measured or fitted while serving."* In the code, `gpu_wait` is re-initialised to `0.0` on every `plan()` call and accumulates only the recompute times **this call itself** just decided; every number comes from offline Pchip curves (`cost_model.py` ← calibration JSON) | real enterprise NVMe (idle, exclusive, read-dominated) | **yes**, `github.com/atlarge-research/py-kvcache` (Apache-2.0) |
| 3 | **SGLang HiCache** (shipped code + docs, `sgl-project/sglang` @ main) | **terminates an in-flight L3 (storage) prefetch and prefills the unfetched remainder** — the closest *shipped* thing to a GPU-gated decline | **yes, directly:** `best_effort` *"Terminates immediately when GPU can execute prefill computation"*; implemented as `can_terminate_prefetch() → True`, polled inside the prefill-batch-formation loop in `scheduler.py` | **the GPU signal is live** (it is "has the scheduler reached this request"), but **nothing about the drive or the recompute is measured**: `grep -iE "bandwidth\|throughput\|rate\|recompute\|estimate"` over `hiradix_cache.py` + `hicache_storage.py` returns only two substring false positives (`separate`, `enumerate`) and **no rate, bandwidth or recompute estimate anywhere**. `timeout` is a static affine function of token count | real storage backends (HF3FS, Mooncake, 3FS, local FS) | **yes**, Apache-2.0 |
| 4 | **Strata** (arXiv 2508.18572, SJTU/CMU/Stanford/NVIDIA) | (i) **abandons an in-flight storage prefetch when the scheduler dispatches**; (ii) defers a request on a *delay hit*; (iii) balanced batch formation by a load:compute ratio | the abandon is triggered by **scheduler dispatch** (a GPU-readiness event); the batch rule uses an aggregated **load-to-compute ratio** with a *"hardware- and model-dependent"* threshold, default 100 | **no measurement of the drive or of recompute.** The dispatch event is live; the batching threshold is profiled | **the storage path is not evaluated**: §5.1 *"Disk storage is not used in all benchmarks"*; disk appears only in the Fig. 12 micro-benchmark | no repo link in the paper |
| 5 | **CacheFlow** (arXiv 2604.25080) | **the split point** between recompute and load, per request, per layer/token/stage — it **never withholds** the fetch | batch state enters only as **I/O-channel priority** (longest remaining recompute first). `Tcomp`/`Tio` are costs, not load-dependent measurements; the token-vs-layer switch `L∆` comes from *"lightweight offline profiling"* | no | **emulated link** (80 / 40 / 10 Gbps; 40 Gbps is *described as* "Lambda Lab SSD read speed"). No SSD, no write stream | no repo stated |
| 6 | **Tutti** (arXiv 2605.03375) | **when and how much I/O to issue**, per layer — never whether to load at all; writes are deferred, reads never are | **yes, GPU SM occupancy** — but from an **offline "slack" lookup table** indexed by input and prefix length | **no**, explicitly: *"without online modeling"* | real NVMe, GPU-direct | not stated |
| 7 | **CacheTune** (arXiv 2605.24022) | the **recomputation ratio** `r*` (fraction of KV recomputed vs. transferred) | none at run time; `T(ℓ)(r) = max(r·N·tc, (1−r)·N·ti + to)` with `tc, ti, to` from *"a one-time hardware-profiling step during deployment initialization"*, `r*` by golden-section search on a calibration set | no | SSD/HDD arms reported | not stated |
| 8 | **IMPRESS** (FAST '25) | **which tokens** of a hit to load (lossy); never whether | none | similarity threshold, per request | real SSD | yes |
| 9 | **MTDS** (*Complex & Intell. Syst.* 12:104) | Full / Partial / **No Load**, per request | none — a nominal-bandwidth cost `V/B_w` (measured load times after cold start; **no congestion or GPU term**) | partially (historical load latencies), **no GPU state** | real SSD | no |
| 10 | **Characterizing Predictability–Latency Trade-offs** (IMNS '26, LMCache SSD) | none — a characterisation | none. Host **memory** pressure is named as the operating condition, not host CPU load | measurement study | real SSD, LMCache 0.3.0 vs 0.3.16 | no |
| 11 | **cheops25 / "An IO Characterizing Study"** | none | none — `grep -iE "CPU (load\|util\|contention)"` returns only thread-count in an fio setup line | measurement study | real NVMe | n/a |
| 12 | **"I/O for LLM Inference" survey** (Oracle) | none | none — no GPU-load-aware load-or-recompute in the survey | n/a | n/a | n/a |
| 13 | **Harvest** (arXiv 2602.00328) | peer-GPU KV placement; recompute named as a **fallback** | none | no | GPU↔GPU P2P | not stated |
| 14 | **LMCache PR #5255** (open, unmerged as of 09-22) | a **fixed wall-clock deadline** on an L2 prefetch, with recompute fallback for the unmet remainder | none — a constant, not a load signal | reactive (wall clock), MP mode only | real disk/remote | open PR, **not merged** |

---

## (b) The quotations — every one grepped at source

### 1. Mooncake (`reference_papers/mooncake-2407.00079.pdf`)

**Algorithm 1 "KVCache-centric Scheduling Algorithm", p. 10, lines 7 and 16–19** — the structure the professors' repair would be matched to:

> ` 7:     Tqueue ← EstimatePrefillQueueTime(instance)`
> `16:          Ttransfer ← EstimateKVCacheTransferTime(instance, best_matched _instance, transfer _len)`
> `17:          Tprefill ← EstimatePrefillExecutionTime(len(R.prompt_tokens), best_prefix _len)`
> `18:          if TTFT > Ttransfer + Tqueue + Tprefill then`
> `19:               TTFT ← Ttransfer + Tqueue + Tprefill`

**§6.1, pp. 10–11** — every term is offline, and the decision cost is *asserted*, never measured:

> "to predict the computation time of the prefill stage for a request, we employ a **predictive model derived from
> offline test data**. This model estimates the prefill duration based on the request's length and prefix cache hit
> length."

> "The queuing time for a request is calculated by **aggregating the prefill times of all queued requests**. In
> practical implementations, TTFTs are computed in parallel, **rendering the processing time negligible compared to
> the inference time**."

> "More difficulty lies in predicting the transfer time because it is determined not only by the size of the
> transferred data but also by the **current network status**, especially whether the sending node is under
> congestion."

**§6.2, p. 11 — ⚠ THE SURPRISE OF THIS SWEEP.** Mooncake *does* have an explicit recompute-instead-of-transfer rule, and it also states a time comparison:

> "requests may not always be directed to the prefill instance with the longest prefix cache length **due to high
> instance load**. In such cases, the conductor forwards the cache's location and the request to an alternative
> instance **if the estimated additional prefill time is shorter than the transfer time**."

> "More importantly, **we prefer to compute the input tokens if the best remote prefix match length is no larger than
> the current local reusable prefix multiplied by a threshold**"

> ⚠ **Extraction note, required by the quotes discipline.** Both §6.2 quotations above sit in a two-column page that
> wraps around Figure 8, so `pdftotext` interleaves the figure's bar values and axis labels into the prose and
> **neither sentence greps as one contiguous string**. They were verified fragment by fragment in the reading-order
> extraction; the raw extracted run is:
> `More importantly, we prefer to compute the in|100 92.07| put tokens if the best remote prefix match length |60.41| is no larger than the current local reusable prefix |50| multiplied by a threshold1`
> and, for the first: `...due to high instance load. In such cases, the conductor forwards the cache’s location |250| and the request to an alternative instance if the |200| estimated additional prefill time is shorter than the transfer time.`
> Greppable fragments: `we prefer to compute the in`, `put tokens if the best remote prefix match length`,
> `is no larger than the current local reusable prefix`, `multiplied by a threshold1`,
> `estimated additional prefill time is shorter than the transfer time`. **Anyone citing these in the paper must
> re-verify against the rendered PDF page, not the extracted text.**

**Footnote 1, p. 11** (the future-work line we already cite):

> "This threshold is currently adjusted manually, but can be adaptively adjusted by an algorithm in the future."

**§2, p. 3** — the premise, in their words:

> "In the prefill stage, the main objective is to reuse the KVCache as much as possible to avoid redundant
> computation. However, **waiting for KVCache stored on lower-tier storage may violate the TTFT SLO.**"

**p. 9** — what prefill scheduling actually looks at:

> "the scheduling of prefill nodes only considers the KVCache distribution and the available DRAM size."

**Reading.** The *time-sum-and-minimise* structure is Mooncake's, with a queue term. But the **recompute branch**
is gated by a **prefix-length ratio against a manually tuned constant** — Mooncake never compares a *load time under
load* against a *recompute time under load* for the decline. The GPU/queue term chooses the **instance**; the
length ratio chooses **transfer vs. compute**. Those are two different decisions in one algorithm, and only the
first one reads load.

### 2. py-kvcache (`reference_papers/py-kvcache-2609.11744.pdf` + `atlarge-research/py-kvcache` @ master)

**§6.6 "Break-even"** — the paper's gate, and the sentence that decides the "offline" column:

> "The Pareto front procedure described in section 4.1 is run **once per node and model as an offline calibration**,
> and produces a small file holding the break-even prefix length for each source tier. **Nothing is measured or
> fitted while serving.** At lookup, the manager compares the reusable prefix with the threshold for its source tier.
> If loading is predicted to cost more than recomputation, the manager declines the load and lets vLLM recompute the
> prefix. The gate therefore protects against a loss rather than producing a gain."

**§6.5 "Preloading"** — live scheduler state *does* enter py-kvcache, but only the prefetch *timing*, never the
decline:

> "py-kvcache therefore uses **scheduler information to preload queued requests**. The manager examines a bounded
> lookahead of waiting requests and sends preload plans to the worker when the storage path has available capacity."

**§8.3 "When External Caching Should Be Used"** — ⚠ **they name our gap and decline to build it**:

> "A static threshold based only on prefix length and device bandwidth **cannot distinguish a demand read from a
> preload that may be hidden by queueing**. Conversely, a preload that appears profitable from transfer time alone
> may be wasteful when the request is unlikely to run soon. **A stronger policy would combine prefix size, source
> tier, current staging capacity, measured transfer rates of each medium, expected queue time.** The bounded policy
> evaluated here is a first step toward a more complex scheduler and cache controller."

**§10.2 (future work)**:

> "**A dynamic serving engine could continuously estimate prefill time, tier bandwidth, queue delay, and promotion
> success**, then update store, load, and defer decisions as the workload changes."

**Their code — `py_kvcache/load_planner.py`, read at source 09-22** (this is not in the paper and is the sharpest
threat in the sweep):

```python
t_load = max(storage_done, gpu_wait) + self._tables.load_mem_s(c.load_blocks)
t_recompute = gpu_wait + self._recompute_s_for_tokens(c.recompute_tokens)

if t_recompute <= t_load:
    decisions[c.req_id] = PlanResult(LoadDecision.DECLINE, 0)
    gpu_wait += self._recompute_s_for_tokens(c.recompute_tokens)
```

with, earlier in the same `plan()` call:

```python
storage_wait = max(
    self._shadow_residual(now), self._jobs_floor(outstanding_load_blocks)
)
gpu_wait = 0.0
```

and `self._tables` built by `cost_model.build_cost_tables()` from Pchip interpolators over the calibration curves —
`# "cost model extrapolates: max_model_len=%d exceeds the last measured curve knot at %d tokens"`.

**Reading.** py-kvcache's *repository* already implements **a per-hit load-vs-recompute comparison carrying both a
storage-queue term and a GPU-wait term, inside one vLLM engine.** That is the shape of our rule. The difference is
not the shape, it is the provenance of the numbers: `gpu_wait` is **re-initialised to `0.0` at the top of every
`plan()` call** and only accumulates the recompute times the planner itself just decided in that same call — it is a
modelled within-call serialisation, never the engine's observed backlog; `storage_wait` is the planner's own shadow
book-keeping priced through an offline service curve, never the drive's delivered rate; and the paper says in as
many words that nothing is fitted while serving.

### 3. SGLang HiCache (shipped; `sgl-project/sglang` @ main, fetched and grepped 09-22)

`docs/docs/advanced_features/hicache_design.mdx`, "Prefetch from L3":

> "**best_effort**: Terminates immediately when GPU can execute prefill computation, with no waiting time, suitable
> for scenarios extremely sensitive to latency."
> "**wait_complete**: Must wait for all prefetch operations to complete, suitable for scenarios requiring high cache
> hit rates."
> "**timeout**: Terminates after specified time or when complete, balancing latency and cache hit rate needs."

> "After prefetching stops, the data already fetched is used together with the local data for the prefill
> computation."

> "If the length of hit cache in L3 exceeds a threshold (default: 256 tokens, configurable), a prefetch operation is
> triggered."

`python/sglang/srt/mem_cache/hiradix_cache.py`:

```python
def can_terminate_prefetch(self, operation: PrefetchOperation) -> bool:
    if self.prefetch_stop_policy == "best_effort":
        return True
    if self.prefetch_stop_policy == "wait_complete":
        return False
    elif self.prefetch_stop_policy == "timeout":
        return self.is_prefetch_timeout(operation)
```

```python
def _prefetch_timeout_check_linear_func(self, operation: PrefetchOperation):
    cfg = self.prefetch_timeout_config
    num_tokens = len(operation.hash_value) * self.page_size
    timeout = min(cfg.max, cfg.base + cfg.per_ki_token * num_tokens / 1024)
    return time.monotonic() - operation.start_time > timeout
```

and the caller, `python/sglang/srt/managers/scheduler.py`, **inside the prefill-batch-formation loop**:

```python
for req in self.waiting_queue:
    ...
    if self.enable_hicache_storage:
        prefetch_done = self.tree_cache.check_prefetch_progress(
            req.cache_request_handle
        )
        if not prefetch_done:
            # skip staging requests that are ongoing prefetch
            continue
```

**Reading.** ⚠ **This is production open-source code in which the GPU's readiness cuts a storage read short and the
remainder is recomputed.** We must never write that nobody uses GPU state to stop a storage load. What it does *not*
do: it never measures the drive, never estimates a recompute time, never compares the two. `best_effort` is a
one-bit event ("has the scheduler reached me?"), `timeout` is a static affine function of token count (i.e. MTDS's
family), and a prefetch is only started above a fixed 256-token hit. Nothing in `hiradix_cache.py` or
`hicache_storage.py` computes a bandwidth, a throughput, a service rate, or a recompute estimate — the only matches
for those terms are the substrings `separate` and `enumerate`.

### 4. Strata (`reference_papers/strata-2508.18572.pdf`)

**§4.2.1 "Data Management Beyond Host Memory", p. 5** — the prefetch-stop policy:

> "When external storage is involved, the cache controller opportunistically prefetches data from storage to host
> memory when a cache hit is detected at the storage layer. **The latency of this prefetch overlaps the request's
> queuing delay. Once the scheduler dispatches the request for execution, the cache controller terminates any
> in-flight prefetch** and leverages the available cache already in host or GPU memory. This best-effort approach is
> motivated by the significantly higher and less predictable latency of the storage layer compared to the data
> transfers between host and GPU memory"

**§5.1** — and it is never evaluated:

> "**Disk storage is not used in all benchmarks due to limited support in baseline systems.**"

**§3.2** — how it reads the literature (worth one sentence in our related work):

> "Existing works either regard KV cache loading from CPU to GPU as negligible [11, 44] ... **or else opt for
> recomputation when the cost is justified [20]**."  (\[20] is Cake, which splits rather than declines.)

**§4.3.2** — the batching threshold, profiled not measured:

> "the scheduler checks whether adding a request would reach the loading-bound limit ('loading_bound' in line 11),
> defined as the ratio of aggregated load to compute. When this ratio exceeds a threshold, the batch is considered
> loading-bound. **This threshold is hardware- and model-dependent and thus can be profiled separately**; in
> practice, Strata uses a default ratio of 100"

### 5. CacheFlow (`reference_papers/cacheflow-2604.25080.pdf`)

**Abstract / §1** — the framing closest to ours:

> "critically **ignore resource contention under batched serving**"

**§3.3** — what the batch-aware scheduler actually decides (a channel allocation, not a withholding):

> "Our key insight is that the benefit of allocating I/O bandwidth to a request depends on how much recomputation it
> can avoid. ... For I/O scheduling, CacheFlow **prioritizes requests with the largest remaining recomputation cost**
> (i.e., longest length to restore)."

**§3.1** — the token/layer switch is offline:

> "we therefore can perform **lightweight offline profiling** across sequence lengths for both strategies and select
> the crossover point as L∆ = min{ N | Ttoken ( N ) ≤ Tlayer ( N )}, which is then used to guide runtime decisions."

**§4.1** — the link is emulated, there is no SSD:

> "we evaluate different practical bandwidth conditions of **80 Gbps, 40 Gbps, and 10 Gbps**, corresponding to
> typical Infiniband (RoCE) speed (Jin et al., 2025), **Lambda Lab SSD read speed**, and Amazon Cloud inter-node
> bandwidth (Liu et al., 2024b), respectively. By default, we use 10 Gbps"

### 6. Tutti (`reference_papers/2605.03375v1.pdf`)

> "Therefore, we **profile each layer offline** and store the resulting slack information in a lookup table indexed
> by input length (𝐿𝑖𝑛𝑝𝑢𝑡 ) and prefix length (𝐿𝑝𝑟𝑒𝑓𝑖𝑥)"

> "records the duration and available SM budget of schedulable slack windows, allowing the runtime to directly look
> up how many IOCBs can be launched **without online modeling**."

> "If no suitable slack window exists, high reuse has made KV retrieval the bottleneck, and **the scheduler
> immediately launches the required reads to avoid stalling computation**."  ← reads are never withheld.

> "During the warm-up, Tutti profiles the per-layer slack windows for a given model and system configuration. **The
> resulting profile only needs to be generated once** and can be reused across inference processes under the same
> deployment setting."

### 7. CacheTune (`reference_papers/[10] 2605.24022v1.pdf`)

> "The quantities 𝑡𝑐 , 𝑡𝑖 , and 𝑡𝑜 can all be measured by a **one-time hardware-profiling step during deployment
> initialization**."

> "𝑇 (ℓ ) (𝑟 ) = max 𝑟 𝑁 · 𝑡𝑐 , (1 − 𝑟 )𝑁 · 𝑡𝑖 + 𝑡𝑜 ."   (Eq. 9 — the same max(compute, transfer) envelope as
> CacheFlow's, solved offline for `r*`.)

### 8. IMPRESS (`reference_papers/fast25-chen-weijian-impress.pdf`)

> "It shows that loading prefix KVs from GPU or CPU results in shorter TTFT compared to recomputation, but **loading
> from SSD leads to longer TTFT**. This is due to the I/O latency from SSD to GPU, which is rarely hidden by query
> computation and accounts for 51%–98% of the total TTFT."

(Extraction note: the en-dash in "51%–98%" drops out of `pdftotext`; grep `51%98%`.)

### 9. Host-CPU load in the characterisation papers — a negative result

Neither NVMe/LMCache characterisation paper makes host-CPU **load** a variable in the load path.

- **Characterizing Predictability–Latency Trade-offs (IMNS '26)** names host **memory** pressure, not CPU load:
  > "If the deployment mostly serves short repeated prompts **on a machine with abundant host RAM and little
  > interference**, buffered I/O remains attractive because the page cache can eliminate warm reads almost
  > completely."
  and its operational lesson is one we should cite:
  > "**a system reporting many hit tokens can still underperform if those hits map to coarse storage objects whose
  > load time exceeds the saved compute.**"
  It also names the hybrid policy as needed and unbuilt:
  > "**Hybrid compute-or-load policies.** Systems like Cake [36] already argue that loading and recomputing should be
  > co-optimized. Our measurements provide a block-level explanation for why that policy is necessary even on local
  > SSDs."
- **cheops25 / "An IO Characterizing Study"**: `grep -iE "CPU (load|util|contention|bound)"` returns only fio
  thread-count setup lines. No host-CPU-load variable.
- **"I/O for LLM Inference" (Oracle survey)**: `grep -iE "GPU load|queue.aware|load-or-recompute|scheduler-aware"`
  returns nothing. No such policy surveyed.

**So: the host-CPU-load term of our five-term model has no prior art to concede to. It also has no prior art to
lean on — nobody has measured it either, which makes it the weakest-supported of the five terms.**

### 10. Fresh search pass (2026), and what it did *not* turn up

Searches run: "GPU-load-aware KV cache load or recompute decision 2026"; "scheduler-aware prefix cache admission
decline hit recompute vLLM LMCache"; "queue-aware KV cache retrieval GPU backlog"; "'load or recompute' KV cache
decision batch/concurrency/GPU queue measured at runtime". Everything that looked relevant was opened at source
(above) or is already in `RELATED_WORK.md`. Nothing new was found that measures GPU load in-run inside a
load-or-recompute decision. Two search hits checked and dismissed at source:

- **Harvest** (arXiv 2602.00328): recompute is a *fallback sentence*, no rule —
  > "If a peer-resident block is revoked, the registered revocation callback invalidates the corresponding table
  > entry, **triggering a fallback to host DRAM or recomputation when more efficient**."
  It is GPU↔GPU P2P, and it cites the premise to someone else.
- **LMCache PR #5255** ("[Feature][MP] Add an optional L2 prefetch load deadline with recompute fallback", opened
  2026-09-19) — re-checked via the GitHub API on 09-22: **state `open`, `merged: false`**. Its own wording:
  > "Today a lookup-mode prefetch waits for the slowest L2 adapter. When a remote/disk tier stalls, the request
  > stalls with it, even though recomputing the missing chunks would be faster."
  It adds `--l2-prefetch-load-timeout <seconds>` — **a constant, reactive deadline, not a load signal.** It is the
  incumbent moving toward our axis and should be watched, but it is not merged and it is not adaptive.

---

## (c) What is left for us

### The sentence we can defend

> **On a single engine, we decide *per hit* whether to load a cached KV prefix or recompute it, by comparing a
> drive-side wait and a recompute cost that are both estimated from the running engine's own measurements in that
> same session — the drive's delivered service rate from finished loads, the queue ahead of the hit, and the GPU-side
> backlog — rather than from a table calibrated before serving. No published system, and no shipped system we could
> read, prices both resources from in-run measurement at the moment of the hit.**

Every clause of that sentence is carrying weight, and each one is what separates us from a specific work:

| clause | what it excludes |
|---|---|
| "per hit ... load or recompute" | CacheFlow, Cake, CacheTune (split, never withhold); Tutti, Strata §4.3 (schedule I/O, never withhold); PEEK, FairCache (reorder the queue) |
| "on a single engine" | Mooncake (the load term lives in *cluster instance selection*, not in the recompute branch) |
| "both the drive's and the GPU's state" | MTDS, IMPRESS, LMCache `min_retrieve_tokens`, py-kvcache's *published* gate (drive/length only); SGLang HiCache `best_effort` (GPU only, no drive term) |
| **"measured in-run, in the same session"** | py-kvcache's *code* — which has the same two terms but from offline curves and a within-call accumulator; Tutti (*"without online modeling"*); CacheTune, CacheFlow, Mooncake (offline profiles) |
| "priced against a same-session control and an in-run oracle ceiling" | everyone: nobody reports the gap between their policy and the best achievable decision on the same trace |

The single strongest supporting citation is now py-kvcache §8.3 — **the closest work states our contribution as its
own open problem**, in its own words: *"A stronger policy would combine prefix size, source tier, current staging
capacity, measured transfer rates of each medium, expected queue time."* Quote it. It converts "we did something
new" into "the closest system named this and did not build it", which is a much better sentence in a review.

### The sentences we must NOT write

1. ❌ **"We are the first to consider GPU load in the fetch decision."** Mooncake Algorithm 1 carries `Tqueue` into a
   TTFT sum and minimises it; py-kvcache's planner carries `gpu_wait` into `t_recompute` and `t_load`.
2. ❌ **"Compute the GPU / CPU / SSD / recompute times under load and take the minimum is our model."** That is
   Mooncake's Algorithm 1 as a structure. Our contribution is **where the numbers come from**, not the argmin.
3. ❌ **"Nobody uses the GPU's state to stop or shorten a storage read."** SGLang HiCache ships exactly that
   (`best_effort`), Strata §4.2.1 describes it, and py-kvcache §6.5 starts reads from the waiting queue. **New on
   09-22 — this is the sentence most likely to be sitting unswept in a draft.**
4. ❌ **"Nobody declines a hit in favour of recompute."** MTDS, py-kvcache, LMCache `min_retrieve_tokens`, and
   (partially) HiCache's `best_effort`/`timeout` all do. Retired on 08-26 and again on 09-20; still true.
5. ❌ **"LMCache ships no rule."** Retired 09-20. `min_retrieve_tokens` exists. Write "ships no *adaptive* rule".
6. ❌ **"Nobody has proposed measuring the tier rate and the queue at serving time."** py-kvcache §8.3 and §10.2
   propose exactly this as future work; Mooncake footnote 1 proposes the adaptive threshold. Say **"named as future
   work by the two closest systems and built by neither"**, never "nobody has thought of it".
7. ❌ **"Our decision time is negligible."** Mooncake *asserts* it (*"rendering the processing time negligible"*)
   and that assertion is precisely what the professors told us not to repeat. We must **measure** it; the assertion
   in the literature is an argument *for* measuring it, not a licence to copy it.
8. ⚠ **"Host-CPU load is a term nobody has considered."** Unswept in the other direction: we found no prior art
   *for* it either, so the claim is unfalsified but also unsupported. Phrase it as *"a term the characterisation
   literature does not vary"*, and make sure T113/T114 actually measure it before it appears in a novelty sentence.

### The narrowing this sweep costs us

The **structure** of the five-term model is not novel and must not be presented as such — Mooncake published the
sum-and-minimise with a queue term in 2024, and py-kvcache's repository implements the two-term
(storage-queue + GPU-wait) load-vs-recompute comparison per hit inside vLLM. What survives is narrower and sharper:
**every term measured in-run, on the running engine, under saturation, with a same-session control and an oracle
ceiling — and the decision time counted as a term rather than asserted away.** That is a methodology claim as much
as a mechanism claim, which fits the professors' request for a completed model better than a "first to X" claim
would have.

---

## (d) Corrections owed to the register

*(Not applied — T121's remit here is the sweep file only. Each item names the exact file, key and replacement.)*

**D1 — `data/claims_context.json` → `claims.C10.improves`: the retired phrase is still in the rendered text.**
The cell opens *"vs LMCache (names 'adaptive loading' in sec 8.4/8.7, **ships no rule**)"* and repeats *"vs LMCache
(names adaptive loading, **ships none**)"* mid-cell. The 09-20 correction is appended at the **end** of the same
cell — so table 3 renders the retired wording first and the correction last. **The leading text must be rewritten in
place** to "ships no *adaptive* rule (it ships `min_retrieve_tokens`, a static token count, default off)", not merely
annotated. Confirmed by the task's prior: **yes, C10's "improves" cell is still wrong.**

**D2 — `data/claims_context.json` → `claims.C10.nearest`: same defect.** It reads *"LMCache 2510.09665 sec 8.4/8.7
(names 'loading should be adaptive', **ships no rule**)"*. Same replacement.

**D3 — `data/related_top10.json` → `works[rank 1] (py-kvcache).delta`: "fixed before serving" understates it and
misses the paper's own wording.** Replace *"Theirs is fixed before serving"* with the source phrasing:
**"theirs is an offline calibration run once per node and model — *'Nothing is measured or fitted while serving'*
(§6.6) — ours is measured in-run."** "Per node and model" matters: it is what makes their threshold non-portable and
ours session-local.

**D4 — `data/related_top10.json` → `works[rank 1] (py-kvcache).why_close`: accurate but should be sharpened with
what was read in the code on 09-22.** Current: *"its code ... adds a load / defer / decline planner over a MODELLED
storage queue and GPU backlog"* — verified correct at source today. Add the decisive detail: **`gpu_wait` is
re-initialised to `0.0` on every `plan()` call and accumulates only the recompute times that same call just decided;
it is never the engine's observed backlog.** Without that detail the row reads as if py-kvcache already does what we
do, and a reviewer who opens `load_planner.py` will think so too.

**D5 — Mooncake in the top 10: NO, keep it out — but strengthen its `_considered` entry.** Under the stated ranking
rule (`_rule`: makes the fetch-vs-recompute decision / real SSD tier / composes with LMCache+vLLM / bounds the
decision) Mooncake scores 1 of 4: it *does* make a recompute-instead-of-transfer decision, but over **cluster DRAM
via RDMA**, not a local drive; it does not compose on one 2×3090 box; and it bounds nothing. It does not displace
any of the current ten. **But** the 09-20 `_considered` verdict was written before §6.2 was read in full and is now
too soft — it should record that Mooncake **states an explicit "prefer to compute" rule** (not merely a queue term),
that the rule's gate is a **prefix-length ratio with a manually tuned constant**, and that its GPU/queue term enters
**instance selection**, not the compute-vs-transfer branch. That distinction is the whole of our answer to
"isn't this just Mooncake?", and it must be one grep away when the question comes.

**D6 — NEW, not in the register at all: SGLang HiCache `--hicache-storage-prefetch-policy`.** Shipped code in which
**GPU readiness terminates a storage read and the remainder is recomputed** is missing from `RELATED_WORK.md` §0 and
from `_considered`. It belongs in §0 beside `min_retrieve_tokens` and Dynamo KVBM as **a shipped baseline, not a
paper** — the same category of finding that retired "LMCache ships no rule" on 09-20. It is also a *runnable*
baseline arm if we ever do the SGLang validation (meeting point 5). **This is the highest-value correction in this
list** because it is the one that can falsify a sentence we might otherwise write on 10-02.

**D7 — `reference_notes/strata-2508.18572.md` is now incomplete.** Its "decision" row says *"no fetch-vs-recompute
policy. It schedules and overlaps."* That is right for the batching, but the note never mentions **§4.2.1**, where
Strata *does* terminate a storage prefetch on scheduler dispatch. The note should carry the §4.2.1 quote next to the
§5.1 quote that shows it was never evaluated with a disk — the two together are the strongest form of the point.
The "not top-10" verdict is unchanged.

**D8 — `data/related_top10.json` → `_considered`: add Tutti's read/write asymmetry.** Tutti is listed as a
near-miss to "promote if it turns out to gate loads". This sweep answers that: **it does not** — it gates *writes*
on offline SM-slack windows and explicitly never withholds a read (*"the scheduler immediately launches the required
reads to avoid stalling computation"*). Close the open question in the entry so nobody re-opens it.

---

## (e) Verdict

**Our novelty survives, narrowed and re-worded.** What does *not* survive is any framing built on the *structure* of
the model: "compute the four times under load and take the minimum" is Mooncake's Algorithm 1 (2024), and — the new
finding of this sweep — py-kvcache's repository already implements the two-term version of our exact decision
(`t_load = max(storage_done, gpu_wait) + load_mem_s` vs `t_recompute = gpu_wait + recompute_s`, decline when
recompute wins) per hit inside one vLLM engine, while SGLang HiCache ships a GPU-readiness signal that terminates an
in-flight storage read and recomputes the remainder. Three separate systems therefore already put GPU state on the
load path, and any sentence of the form "first to consider GPU load", "nobody uses GPU state to stop a storage read",
or "our model is the minimum over the four times" is dead on arrival. What survives is the **provenance of the
numbers and the evidence around them**: py-kvcache's terms come from a Pareto front *"run once per node and model as
an offline calibration"* with *"Nothing ... measured or fitted while serving"*, its `gpu_wait` is a within-call
accumulator that starts at zero rather than the engine's observed backlog; Mooncake's `Tprefill` comes from *"a
predictive model derived from offline test data"*, its decline gate is a prefix-length ratio against a threshold
*"currently adjusted manually"*, and it *asserts* its decision time away as *"negligible"*; HiCache measures neither
the drive nor the recompute at all; Tutti states outright that it works *"without online modeling"*. So the
defensible claim is: **we price a cached-prefix hit against recomputation using the drive's and the GPU's state as
measured by the running engine in the same session, under saturation, with a same-session control, an in-run oracle
ceiling, and the decision's own cost counted as a term rather than asserted to be negligible — which the two closest
systems name as future work (py-kvcache §8.3/§10.2, Mooncake fn. 1) and neither builds.** That is a narrower claim
than the one the professors' repair implied, and it is the one we can defend line by line on 10-02.
