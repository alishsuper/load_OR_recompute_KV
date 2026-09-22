# Improving LMCache's TTFT by pricing its two decisions in-run — a methodology proposal

*Draft 2026-09-14, revised 2026-09-20 (a prior-art sweep that found the closest work, and three new measurements), written at the
professors' request after the Monday meeting: the method as reasoning from the
published literature, not as an experimental report. §3 states the system model, its assumptions and its trade-offs (the board of 09-14).
Our own measurements appear in §8, boxed and labelled as preliminary evidence — and, where a model needs a value, as the
parameter values of §3 — so the reader can separate the argument from the numbers.*

## 1. The problem, in the incumbent's own words

LMCache (Cheng et al., arXiv 2510.09665) is the deployment standard for KV-cache reuse beyond GPU memory: it keeps KV
chunks in CPU memory and on disk and loads them back on a prefix hit. Its own paper identifies a decision it does not
make. §8.4: *"the loading delay may even surpass the prefill delay, particularly when the input context is short or
model is small … Thus, adaptive decisions between KV cache loading and prefilling need to be made when KV cache resides
in a remote storage server."* §8.7 measures the crossover — at 32 Gbps, loading beats prefill only above 256K tokens —
and concludes: *"LMCACHE's KV cache loading should be adaptive: under low bandwidth, loading should be enabled only
when the context length surpasses the crossover point where loading becomes faster than prefilling."* As shipped
(0.5.4 and 0.5.5, checked at source 09-20), LMCache loads every hit and stores after every prefill by default. Its one way to decline a
hit is a static token count (`min_retrieve_tokens`, since v0.3.14, off by default) that knows nothing about the tier.

So the system has exactly two decisions on the TTFT path and takes neither:

1. **Fetch or recompute** — on a hit, load the chunk from the tier or recompute it on the GPU.
2. **Store or not** — after prefill, write the new KV to the tier or discard it.

The proposal is a method for taking both, with no tuned constants, from quantities the serving system can measure
while it runs. It makes **two technical contributions** — **(1)** an *adaptive token threshold* for fetch-or-recompute: the
professors' token-size condition, with the threshold computed per hit from the measured state of the tier instead of fixed before
serving; **(2)** *store admission driven by that same measurement* and decided once per engine — and it states the system model (§3)
in which every published rule, the token-size condition included, is a special case. A learned policy is out of scope.

## 2. What the literature already has

| work | decides fetch-vs-recompute? | on what signal | tier | code |
|---|---|---|---|---|
| LMCache (2510.09665) §8.4/§8.7 | names it; ships one static knob (`min_retrieve_tokens`: skip the load below a token count; default off) and no rule that looks at the tier | a constant token count; the paper recommends context length at a fixed bandwidth | CPU + disk + remote | yes |
| py-kvcache (arXiv 2609.11744, Sep 2026) | yes — declines a DRAM/SSD hit below a break-even prefix LENGTH; its code (not its paper) adds a load / defer / decline planner | an **offline calibration** per node and model (*"Nothing is measured or fitted while serving"*); the planner uses a modelled queue and GPU backlog | GPU + DRAM + real enterprise NVMe, idle and read-dominated | yes |
| MTDS (Complex & Intell. Syst. 12:104, 2026) | yes — Policy #3 *No Load* when *"the transfer time for the match exceeds the recomputation time"* | nominal PCIe bandwidth, `bytes / B_w` vs recompute (Eq. 9) | GPU+DRAM+SSD; the loader prices the DRAM→GPU hop | no |
| Cake (ICML 2025) / CacheFlow (2604.25080) | no — they **split** each fetch between compute and I/O and never withhold it | analytical: harmonic-mean optimum under a known link; CacheFlow adds batch-level I/O allocation | emulated link, no device | no |
| IMPRESS (FAST'25) | yes, lossily — drops tokens to shrink the load | importance scores | SSD | — |
| FairCache (TPDS 2026) | no — schedules **which tenant** runs next and **which block** is evicted; loads every hit | a Combined Price Index with an I/O coefficient γ *"obtain[ed] … via one-time offline profiling"*, γ ≈ 0.07 α | host memory | yes |
| Flashield / CacheLib / Baleen (flash caching) | store side: admit by predicted reuse | reuse prediction | flash | partly |
| NVIDIA Dynamo KVBM (default since 2025-10) / SGLang HiCache (option) | store side: write a KV block to disk only on its second sighting, *"to extend SSD lifespan"* | a sighting count ≥ 2 | DRAM → SSD | yes |

Two observations organise the table. **(a)** Every rule that decides prices the tier from something fixed before serving — a
token count (LMCache's knob), a nominal bandwidth (MTDS), a profiled coefficient (FairCache), a known link (Cake/CacheFlow), a
break-even calibrated offline (py-kvcache, whose unpublished-in-paper planner adds a *modelled* queue). None reads the rate the
device is delivering now. py-kvcache says why that matters in its own discussion: *"A static threshold based only on prefix
length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing."* **(b)** On the
store side, second-sighting admission is shipped practice (Dynamo, HiCache), adopted for drive endurance, and py-kvcache withholds
a store below its static break-even. Nobody conditions the write on the *measured* price of reading it back, and nobody reports
what the stored bytes were causally worth; flash-cache admission assumes a miss must be fetched, which is false for KV.

## 3. System model, assumptions and trade-offs

*This section answers the board of 09-14 ("Modeling: is there any formal model? Assumptions. Trade-offs.") in the letters used on
it, and the five questions of 09-21, which asked for the model to be completed: why the comparison names only the SSD's time and
not the GPU's or CPU memory's; whether a load time is a worst case or an average; whether the recompute time accounts for the load
on the GPU; what it costs to decide; and where and when exactly the decision is taken. Every parameter value below is read from our
engine's own start-up log, from the installed source, or from a banked arm, not recalled.*

**The rule this section works under, and the reason it is worth stating.** No term is dropped because it is small. A term that is
microseconds on an idle machine is not thereby negligible: the quantity that matters is its value under load, and until that has
been measured we write the symbol, not a zero. Three phrasings in the 09-14 draft are retired by this rule and do not appear below:
that a hit served by the GPU is "free", that the directory check is "≈ 0", and that the CPU level is far from break-even. Each is
now a quantity with a symbol, a measurement or a stated plan to measure it, and an estimator.

### 3.1 The serving system as two queues

vLLM is a waiting queue feeding a running queue. Four parameters fix it — the board's four:

| symbol | meaning (the board's wording) | in vLLM | in our runs |
|---|---|---|---|
| **B** | batch size: the running queue holds at most B requests | `max_num_seqs` | 4 (the client keeps up to 8 requests outstanding, so a waiting queue forms) |
| **L** | length of prefill, in tokens | the prompt | 6,770 on average in the Llama-2 workload, at most 8,192 |
| **S** | tokens per step: the upper bound on prefill work in one step | `max_num_batched_tokens`, chunked prefill on | 2,048 — vLLM 0.27.1's default for an API server on a GPU under 70 GB; we do not set it and the log does not print it (the board's example was 5,000) |
| **G** | GPU memory allocated to inference | the KV block pool | 65,536 tokens on both models (vLLM's own line: "GPU KV cache size: 65,536 tokens"; set in bytes per rank, so TP=2 on Llama-2 and TP=1 on Qwen2.5 arrive at the same number) |

One step of the engine: the scheduler first gives every RUNNING request its tokens (one each while decoding), then admits WAITING
requests while fewer than B are running, G has blocks for them and the step's budget S is not spent. A prefill of `n` tokens
therefore takes `⌈n / S⌉` steps when it has the budget to itself, and its cost is `T_pre(n) = p·n + a·n²` (`p`: prefill seconds per
token; `a`: the attention term). **`p` is not a constant of the machine.** It is the rate at which this request's prefill actually
advances, and it falls when the step budget S is shared with other prefills and with every decoding request in the running queue.
The rule as it stands today uses a fixed `p` measured offline (§4); making it a measured quantity is the first thing the 09-21
questions require.

### 3.2 What a cache hit is: a prefix that spans the levels, and the five times

A hit is a reduction of L. If the first `h` tokens of the prompt are found below the GPU, the request enters the running queue with
`L − h` tokens left to prefill. But "found" is not one place. The prefix is looked for in three stores, in order, and each may hold
a longer run of it than the one above:

- `h_G` tokens found in the GPU's own block pool (vLLM's prefix cache, inside G),
- a further `h_C` found in CPU memory (LMCache's `LocalCPUBackend`),
- a further `h_S` found on the SSD (LMCache's `LocalDiskBackend`).

So the decision is not "load or recompute". It is **where to stop loading**: take the GPU part only, or also the CPU part, or also
the SSD part, and recompute the rest. Writing `cut` for that choice and `loaded(cut)` for the tokens it brings up, time to first
token is

    TTFT(cut) = W(g) + t_dec(g) + T_GPU(h_G; g) + [cut ≥ C]·T_CPU(h_C; g) + [cut = S]·T_SSD(h_S; g, d) + T_rec(L − loaded(cut); g)

    the decision:  cut* = argmin over cut ∈ { GPU only, GPU+CPU, GPU+CPU+SSD } of TTFT(cut)

with `g` the load on the GPU (running requests, waiting requests, tokens already committed to the step) and `d` the load on the
drive. The five terms the professors named, and the symbols this proposal uses for them:

| # | term | what it is | how it is paid |
|---|---|---|---|
| 1 | `T_GPU(h_G; g)` | serving the part of the prefix the GPU already holds: matching the blocks and pointing the request at them | once per request, inside the scheduler step |
| 2 | `T_CPU(h_C; g)` | moving `h_C·k` bytes from host memory into the GPU over PCIe | inside the first forward step |
| 3 | `T_SSD(h_S; g, d)` | `t_set + (Q + h_S·k) / R`: the fixed cost of starting a load, plus the bytes, plus the wait behind everything already on the device | inside the first forward step |
| 4 | `T_rec(n; g)` | `p(g)·n + a·n²`: prefilling the tokens no level supplied | over `⌈n/S⌉` scheduler steps, sharing S and the GPU with everyone else |
| 5 | `t_dec(g)` | deciding: the lookup across the levels plus the arithmetic of the rule | once per request, on the scheduler's critical path (§3.4) |

`W(g)` is the wait for a slot, which the request owes whether or not anything is loaded; it matters because a load that runs inside
that wait costs nothing extra (§3.3, third line).

**A level can only pay if it holds a longer prefix than the level above it.** That is not a remark but the reason our comparison has
named the SSD: it is measured, and it is the answer to "why only the SSD's time?".

| | tokens the level holds | loads it actually served, per 1,000 requests |
|---|---|---|
| Llama-2-7B, TP=2 | GPU 65,536 · CPU tier ≈ 61,000 (16 GB at 256 KB per token per rank) · SSD 2 × 200 GB ≈ 800,000 | **CPU: 0** — in the banked cpu-only arm (`lm_k1l_cpuonly`) LMCache found a hit in all 1,000 requests and had to load in **none** of them: the GPU already held at least as much. SSD: hundreds |
| Qwen2.5-7B, TP=1 | GPU 65,536 · CPU tier ≈ 279,000 (16 GB at 56 KB per token) · SSD 400 GB ≈ 7,000,000 | **CPU: 228** of 1,000 (`lm_qn1_cpuonly`), each taking 0.02–0.05 s against 0.8–1.6 s to recompute the same tokens |

**The split is already computed — it is simply not carried to the decision.** A model whose decision is *where to stop loading*
needs `h_G`, `h_C` and `h_S` separately, and it would be a fair objection that discovering them costs an extra walk of the
directories. It does not. LMCache's storage manager already walks the levels in order and returns, beside the total,
a **`block_mapping` keyed by backend name** — which chunks came from `LocalCPUBackend` and which from `LocalDiskBackend`
(`lmcache/v1/storage_backend/storage_manager.py`, `batched_contains` → `(total_hit_chunks, block_mapping)`). The cache engine
receives both, keeps the mapping under the request's own lookup id for pinning (`self.lookup_pins[lookup_id] = block_mapping` in
`cache_engine.py`), and then returns a single number: the end of the longest prefix found anywhere. The per-level split is
therefore produced, indexed by the very id the scheduler uses, and discarded on the way out.

Two consequences, and both are good news for the method. First, the five-term decision needs **no new lookup and no second walk**:
the information is already in the process, and what is missing is that it is not returned — plumbing, not machinery, and `t_dec`
does not grow. Second, it tells us where the change belongs: at the decision point of §3.5, on the scheduler side, which is where
the mapping would have to arrive anyway. Stated as a limit: we have read this in LMCache 0.5.4's source and have not yet carried
it through; until we have, the model's `h_C` and `h_S` are quantities the system knows and our prototype does not.

On Llama-2 the CPU tier holds about what the GPU holds, so it never has anything the GPU has not already got, and its term is not
merely small — it never arises. On Qwen it holds four to five times the GPU and therefore serves a fifth of the hits, fast. In
neither case does the CPU level pose the question this proposal is about, and on both models the SSD does. That is now a
measurement rather than an assumption, and it is stated as a property of *this* configuration: raise the CPU tier above G on
Llama-2 and the same question will arise one level higher, which is why the model keeps the term.

### 3.3 Q1 — which part of the prompt becomes a prefix?

In LMCache the answer is mechanical and we inherit it (A2 below): the prompt is cut into fixed chunks of `c = 256` tokens from its
first token; chunk `i`'s key is a hash **chained** over chunks `1 … i`, so a chunk is reusable only if everything before it is
identical; the trailing partial chunk is not stored (`save_unfull_chunk: False`), and only prompt KV is stored, not decoded tokens
(`save_decode_cache: False`). A "prefix" is therefore the longest run of whole chunks, from the start, that some earlier request also
had. For a RAG prompt — system text, then retrieved documents, then the question — that is the shared system text plus however many
leading documents arrive in the same order. We do not change this. Works that do (Cache-Craft: reuse a chunk at a new position and
repair it) trade exactness for coverage; our decisions are about a hit once it exists, whatever produced it.

Three ways the load can be placed against the request's own wait, which is why `W` earns a symbol:

    hit declined:                        TTFT = W + t_dec + T_rec(L)
    hit loaded, synchronously:           TTFT = W + t_dec + T_load + T_rec(L − h)
    hit loaded, started on arrival:      TTFT = max(W, T_load) + t_dec + T_rec(L − h)

LMCache as we run it is the second line (`enable_async_loading: False` in the run's own config line). The third is LMCache's async
mode, vLLM's native offload and py-kvcache's preload, and it is where a load that finishes inside the wait costs nothing.

### 3.4 "How do you efficiently check?" — the directory, and what deciding costs

There are three directories, one per level, and the lookup walks them in order, each returning how many leading chunks it holds:

1. **GPU** — vLLM's own block table (its prefix cache inside G), consulted by the scheduler in its own process.
2. **CPU memory** — LMCache's `LocalCPUBackend`: a dictionary, chunk key → pinned buffer.
3. **SSD** — LMCache's `LocalDiskBackend`: a dictionary, chunk key → file metadata. **The directory of the SSD level lives in DRAM**;
   only the KV bytes are on the device. Checking never touches the SSD.

So "where is the directory?" — in host memory, one per level and, under tensor parallelism, one per GPU worker: the scheduler asks
every worker and takes the **minimum** (`min(results)` in LMCache's lookup client), because a chunk can be served only if every
worker holds its shard.

**What the check costs, and why it is not `≈ 0` until it has been measured under load.** The dictionary walk itself — one probe per
chunk from the start of the prompt to the first miss — was measured offline on LMCache's own class with a 200,000-entry index:
about **6 µs** for a one-document hit (13 chunks), **11 µs** for two documents and **14 µs** for a full 8,192-token prompt, p99
under 30 µs (`results/notes/system_model_parameters_2026-09-20.md`). That number is the walk and nothing else. The decision as the
engine actually pays for it is larger by construction, in three ways we have not yet measured and T113/T114 will:

- it is a **blocking round trip**: the scheduler calls `lookup()`, which does `send_and_recv_all` to every worker and waits
  (`lmcache/v1/lookup_client/lmcache_lookup_client.py`);
- the answer comes from a **thread inside each worker process** — the process that is at that moment driving the GPU — so the
  reply time is a function of `g`, not a constant;
- while the scheduler waits, **no running request advances**, so `t_dec` is charged once to this request and again, as delay, to
  everyone in the running queue.

This is why `t_dec` is a term of the model and carries `g`. Mooncake, which computes the same kind of comparison across a cluster,
disposes of it by assertion — *"TTFTs are computed in parallel, rendering the processing time negligible compared to the inference
time"* (§6.1) — and that is exactly the assertion the 09-21 questions decline to accept without a measurement.

**The rule's own arithmetic** is the other half of `t_dec`: one dictionary read per hit chunk plus a handful of multiplications,
under a lock, inside each worker. It has never been timed. Its expected size is tens of microseconds against 77 ms to recompute a
single 256-token chunk, but "expected" is not "measured", and there is one banked observation that says the hook's path is not
free: on Qwen, where the rule declines nothing at all, the arm carrying it is **+42 ± 14 ms slower than the arm without it**
(T122, t = +3.0, 0 of 627 hits declined). With no decision changed, that difference can only be the cost of deciding — or drift —
and separating the two is a registered experiment (T113's timers, T114's timers-on/timers-off pair), not a matter of opinion.

A third cost belongs here, because it is the real price of deciding well and it is not arithmetic: the rule learns `R` only from
loads it allows, so a rule that declines everything goes blind. The bounded probe (§5.4) buys one possibly-losing load per window
to keep measuring; under full writes such a probe costs 5–7 s. That is a decision cost too, and it is reported with the others.

### 3.5 Where and when the decision is taken

Once per request, at the scheduler step that first takes it out of the waiting queue:

- **when:** inside the connector's `get_num_new_matched_tokens` (`lmcache/integration/vllm/vllm_v1_adapter.py`), **after** vLLM's
  own GPU prefix match has fixed `h_G` (`num_computed_tokens`) and **before** KV blocks are allocated — that is, before any byte
  moves. The load itself runs later, in `start_load_kv`, inside the first forward step.
- **where, in the prototype:** in every tensor-parallel worker, at `LocalDiskBackend.batched_contains`; a decline returns zero hit
  chunks, which reads to the caller as a miss, and the scheduler takes the minimum over workers.
- **where, proposed:** on the scheduler side, at the line where LMCache already compares the hit against its own
  `min_retrieve_tokens` threshold — the same place the per-level `block_mapping` of §3.2 would have to arrive, since a decision
  about *where to stop loading* needs the split and the scheduler is the only process that also holds B, S, G and the waiting
  queue. The same decision is taken there once per engine rather than once per worker, the hit count is
  kept (so a declined chunk is not recomputed and written again — the prototype's declines cost +36 to +40 % in device writes), and
  B, S, G and the waiting queue are all visible to it, which is what the recompute term needs. The drive's state, which is measured
  in the workers, has to be carried to the scheduler for this; the lookup reply and the shared-memory file the admission latch
  already uses are the two candidates.

Nothing in this is scheduling. The decision changes how one already-chosen request obtains its prefix; no request is reordered,
delayed or dropped. It reads the scheduler's state and does not alter it.

### 3.6 The symbols, their estimators, and "worst or average?"

The tier adds the symbols the board did not need (we rename our old `B`, the tier's bandwidth, so it no longer collides with the
batch size). The third column is the 09-21 question: for each quantity, what statistic stands in for it at decision time.

| symbol | meaning | estimator used today, and what it is |
|---|---|---|
| `h` | hit length below the GPU, `0 ≤ h ≤ L`, a multiple of `c` | exact, from the lookup |
| `c` | chunk size, 256 tokens | fixed |
| `k` | KV bytes per token: 0.5 MB Llama-2-7B, 56 KB Qwen2.5-7B (per rank: `k/TP`) | fixed by the model |
| `R` | the rate the tier is **delivering now**, bytes/s | **a recent average**: an exponential moving average (0.9 / 0.1) over completed reads. Not a worst case, not a long-run mean |
| `Q` | the wait loads suffer on the tier **now**, as bytes (`Q = wait × R`); not the request queue | **a recent average**: an EMA over the wait that finished whole loads actually suffered |
| `p` | prefill seconds per token | **a constant, measured offline** (300 µs Llama-2, 240 µs Qwen2.5) — the gap the 09-21 questions name; it should be the engine's recent rate under the load at the hit |
| `a` | the quadratic attention term | not estimated; assumed small at our lengths (A7) |
| `W` | the wait for a GPU slot this request owes anyway | not estimated in the prototype (A8); visible to the scheduler-side decision |
| `t_set` | fixed cost of starting a load | measured 0.2–0.8 ms (T104, 15,000 loads) |
| `t_dec` | cost of deciding | §3.4: the walk measured offline, the round trip and the rule's arithmetic not yet measured |

So the answer to "is the load time the worst one or the average one?" is: **neither extreme — a recent average**, and we report mean
TTFT. That is a choice with a visible cost, and the banked arms show it. Against LMCache's fixed threshold our rule moves the
median the wrong way and the tail the right way, in both replicated sessions: P50 +327 / +542 ms, P95 **−3,027 / −3,312** ms, P99
**−3,333 / −1,568** ms (T122 / T110). A mean alone would hide that the rule earns its keep on slow requests. Two consequences for
the method: every number in this proposal's evaluation is reported as mean *and* P50 / P95 / P99 (§7), and a risk-averse variant of
the rule — price at an upper quantile of the measured wait rather than at its mean — is named as an option to test, not as a claim.

### 3.7 Assumptions

| # | assumption | where it could fail |
|---|---|---|
| A1 | **Lossless.** A loaded hit is bit-identical to recomputing it; a decision changes latency, never the output. | compressed or position-repaired KV (CacheGen, Cache-Craft) |
| A2 | **Chunked, chained prefix** (§3.3): `h` is a multiple of 256 and starts at token 1. | position-independent reuse |
| A3 | **The directory is in DRAM and the walk is short** (§3.4): the dictionary walk is 6–14 µs, four orders of magnitude under one chunk's recompute. It does **not** follow that `t_dec ≈ 0`: the round trip to a loaded worker and the rule's arithmetic are unmeasured, and one banked pair suggests tens of milliseconds. | under load; and a directory that did not fit in DRAM (a remote or shared multi-node tier) would make the walk itself a first-class term |
| A4 | **All workers or none.** Under tensor parallelism a chunk is a hit only if every worker holds its shard; therefore every decision about a chunk must be the same on every worker. | we violated this ourselves on 09-20 (the admission latch closed on one of two workers) and fixed it: one decision per engine |
| A5 | **One shared device.** Loads and stores share the tier's bandwidth, so `R` is *endogenous*: it depends on the store policy and on the loads already admitted. | — this is the assumption a constant-bandwidth rule drops |
| A6 | **Short-horizon stationarity.** The rate delivered to the last few loads predicts the next one. | a rule that declines everything stops measuring (§5.3: the bounded probe) |
| A7 | **Near-linear recompute at our lengths.** Up to 8,192 tokens the quadratic term is small: we see it only as a shift from 50 % to 56 % in how often a load wins when the hit doubles. The saving from a hit is ≈ `p·h`. | long contexts, where the crossover becomes a length |
| A8 | **W is observable** where it matters (early-started loads). | inside LMCache's hook it is not visible; there the load is synchronous, `W` drops out of Proposition 1, and the rule omits it and says so. The scheduler-side decision (§3.5) restores it |
| A9 | **The GPU's own hit is already fixed when we decide.** `h_G` is settled by vLLM's prefix match before the connector is asked, so `T_GPU` is not a choice of ours; it is measured, not decided. | a design that re-plans the GPU part, or eviction between the match and the step |

### 3.8 The two rules as propositions over the model

**Proposition 1 (where to stop loading).** Under A1–A2 and A9, extending the load from the GPU part to the SSD part lowers this
request's TTFT iff

    synchronous load:      t_set + (Q + h·k) / R             <   p(g)·h + a·h²
    load started early:    max(0, t_set + (Q + h·k)/R − W)   <   p(g)·h + a·h²

(the saving is the prefill of the first `h` tokens only: the rest of the prompt attends to the prefix either way). The same
inequality with `T_CPU` in place of `T_SSD` governs the CPU level; §3.2 shows it does not bind in our configuration.

*Corollary 1a — the token-size rule is silent at our lengths.* With `Q = 0`, `t_set` small and A7, the condition is `k / R < p`: `h`
has cancelled. For a given model and device the rule answers the same for every request.
*Corollary 1b — where length decides.* When `k / R > p`, loading wins only above `h* = (k/R − p) / a`. That is the regime of LMCache
§8.7 and of py-kvcache; with a fixed `R` it is a constant of the machine, which is why it can be calibrated offline there.
*Corollary 1c — what is left when neither holds.* `Q / R` and `R` itself: the queue on the device and the rate it delivers, both of
which change with every request under A5. A rule must read them at decision time.
*Corollary 1d — the rule IS a token-size condition, with a measured threshold.* Under A7 and with `t_set` small, Proposition 1 solved
for the hit length reads: **load iff `h > h* = Q / (R·p − k)` when `R·p > k`, and never when `R·p ≤ k`.** The token-size condition
proposed on 09-14 is therefore inside the rule; LMCache ships it with `h*` fixed by hand (`min_retrieve_tokens`), MTDS and
py-kvcache fix it from a nominal or an offline-calibrated rate. What is new is that `h*` is computed at every hit from the measured
`R` and `Q`. A worked example from the formula, not a measurement (Llama-2-7B, `k` = 524,288 bytes, `p` = 300 µs): with the drive
delivering 3 GB/s, 1 GB queued gives `h*` ≈ 2,700 tokens and 3 GB queued gives ≈ 8,000; at the 0.88 GB/s measured under full writes,
no length wins. It is the queue that brings length back into the decision — a longer hit spreads the wait over more tokens — which
is the direction the professors expected and the one T104 observes (a two-document hit wins 56 % of the time, a one-document hit
50 %).
*Corollary 1e — `p(g)` moves the threshold the other way.* `h*` falls as `p` rises: the busier the GPU, the more a load is worth,
because the recompute it saves costs more. Today `p` is a constant, so this half of the picture is missing from the rule; the two
resources push in opposite directions and only one of them is being read. Closing that is what the 09-21 questions ask for, and it
is the measurement T114 registers. The banked hint that it matters: the step-level prefill cost T30 measured on this GPU pair
ranges 244–313 µs/token on Llama-2 and 208–405 on Qwen2.5 — a factor of two, across conditions we did not vary deliberately.

**Proposition 2 (store or not).** A chunk of `c` tokens is worth storing iff
`P(reuse) · [ p·c − (c·k)/R′ ]⁺  >  the delay its write imposes on concurrent loads`, where `R′` is the rate at the future read. Two
consequences: where Proposition 1 fails for the typical hit (`k/R > p`), the bracket is zero and **no** write pays; where it holds,
`P(reuse)` is the whole question and a second sighting is its cheapest lossless estimator. Because of A5 the right-hand side is not
zero: every write lowers `R` for the loads beside it.

### 3.9 Trade-offs

| decision | what it buys | what it costs | who pays |
|---|---|---|---|
| **extend the load** one level down | `p(g)·h` of GPU time for this request | that level's time, and a longer `Q` for every load behind it | this request, and the ones queued behind it |
| **store** a chunk | a possible future hit | write bandwidth now (a lower `R` for concurrent loads) and drive endurance | the requests loading now; the drive |
| **measure** `R`, `Q`, `p` in-run instead of using constants | the right answer when the machine's state changes | the cost of deciding (§3.4), and blindness where the rule declines — a probe costs at most one losing load per window | this request; one request per window |
| **decide in the scheduler** rather than in each worker | one decision per engine; the GPU's state visible; declined chunks not re-written | the drive's state must be carried out of the workers | an added message on the lookup path |
| a larger step budget **S** | fewer steps per prefill, lower TTFT for long prompts | longer steps, so every running request's next token waits longer | decoding requests |
| a larger batch **B** | less waiting (`W`) | more requests share each step and G, so `p(g)` falls | each running request |
| more GPU memory **G** for KV | more of the prefix served at level 1, where no decision arises | less room for weights and activations; and a larger G makes the CPU level redundant, as §3.2 shows on Llama-2 | — |
| a smaller chunk **c** | finer prefix reuse | a larger directory, more probes and more, smaller I/Os | lookup and device |

The first four rows are this proposal. The others are the engine's and LMCache's own knobs; we hold them fixed and state their
values (§3.1), so that a result is attributable to the decision and not to a knob — with one exception, deliberate: B and the
offered load are swept in the experiment that measures how the five terms move (§7), because a term's value under load is the
question.

## 4. Why a constant price cannot decide on a real tier

Proposition 1 (§3.8) has four kinds of term: the hit's own size (`h·k`), the device's state (`R`, `Q`), the GPU's speed (`p`, `a`)
and fixed costs (`t_set`, `t_chk`). Every published rule is that inequality with some of them frozen.

LMCache §8.7, MTDS and LMCache's shipped `min_retrieve_tokens` take `t_set = 0`, `Q = 0` and `R` **fixed**. At RAG lengths
(`a·h ≪ p`) the hit length then **cancels** (Corollary 1a) and the rule collapses to `k / R ≥ p` — a constant per (model, device)
that returns the same answer for every request in a run. The crossover LMCache measured is real, but it lives in the long-context
regime where `a·h²` binds (Corollary 1b), over a link whose bandwidth really is fixed; py-kvcache's calibrated break-even is the same
corollary on an idle drive. On a local disk tier under load none of that holds (assumption A5): `R` is whatever the queue leaves
after the store stream and the other loads, and it moves within a run by large factors (§8 gives one: five-fold in four minutes). A
rule with a constant `R` therefore selects always-fetch or never-fetch for the whole deployment and cannot be right for both halves
of the run.

Two measurements bound the other terms (T104, 15,000 completed loads read from LMCache's own per-load lines). The fixed cost
`t_set` is 0.2–0.8 ms, so the length below which a load cannot win is at most 11 tokens — under the 256-token chunk that is the
smallest hit the system can serve. And the several hundred milliseconds in a Llama load that do not scale with its bytes are a wait,
not a setup cost: +1,078 ms where every KV block is written, +270 ms where writes are admitted sparingly. Length does re-enter, in
the direction the professors expected and by a small amount — a two-document hit beats recompute 56 % of the time against 50 % for
one document — which is the `a·h²` term beginning to show. Where prompts run to tens of thousands of tokens on an idle drive, as in
py-kvcache's study, that term dominates and the crossover really is a length (6,203 tokens for their 4B model). At our lengths, on a
saturated drive, it is the queue.

The method follows from the proposition: **measure `R` and `Q` at decision time, take `p` from the engine's
recent prefill rate, and decide per request.** No constant is fitted; every term is read from the system. The
professors' length rule, MTDS's nominal rule and ours are the same inequality with progressively fewer terms held
constant, and the proposal evaluates them as a ladder (§7).

## 5. The method

**TWO contributions are proposed, and a third is reported as ready but not pitched** (decided 2026-09-23, after the ten closest
works were re-read at source against the 09-21 questions). The first is the rule, and what is new in it is not its form but the
PROVENANCE of its terms. The second follows from the five-term model of §3: it changes the SHAPE of the decision from a binary on
one hop to a choice of where to stop loading. The third, store admission on the measured sign (§5.3), is evidenced and untouched
by that re-read, but it is a different axis and is presented as what comes next rather than as a headline — three claims of
unequal weight is a worse meeting than two of equal weight.

**What none of them may claim.** A sweep of the literature on 2026-09-22 (`docs/analysis/sweep_0922_gpu_load_prior_art.md`, 53
quotations checked at source) and a targeted re-read of the ten closest works on 09-23
(`docs/analysis/top10_three_questions_2026-09-23.md`) found that **putting a storage term and a GPU term in one inequality is
older than this project**. CachedAttention (ATC'24) writes `Tload · Lhist > Tpref · Lnew` and sizes its buffer from the
difference; Cache-Craft divides one by the other. So we never write "first to compare a load time with a prefill time" — that
sentence is dead, and by two years. GPU state is also already on the KV load path in three shipped or published systems: SGLang
HiCache terminates an in-flight storage read when the GPU is ready to run the request and prefills the remainder
(`--hicache-storage-prefetch-policy=best_effort`); py-kvcache's repository compares a load time against a recompute time per hit
with a `gpu_wait` term; Mooncake states an explicit "prefer to compute" rule (though its gate is a prefix-LENGTH ratio against a manually set
constant, so it never prices a load against a recompute for the same hit — see below). So this proposal never writes *"first to consider
GPU load"*, *"nobody uses the GPU's state to stop or shorten a storage read"*, or *"our model is the minimum over the four
times"*. What distinguishes the work is **where the numbers come from**: py-kvcache calibrates offline per node and model
(*"Nothing is measured or fitted while serving"*) and re-zeroes its `gpu_wait` on every planning call; Mooncake fits its
estimates offline and adjusts its threshold by hand — and its compute-or-fetch branch is decided by a prefix-length ratio,
so **the two options are never priced for the same hit**, which is the precise answer to "isn't this Mooncake?" (full text read
2026-09-22: there is also no SSD in its evaluation — the word appears six times in 23 pages, the text contains no storage
bandwidth figure at all, and the pool is CPU memory over RDMA); HiCache does measure its storage tier — its backends compute achieved bandwidth per operation and export it as a
Prometheus histogram — but **no policy reads it back**: the stop is a binary edge (with `best_effort`, the read is cut the
moment the prefill loop reaches the request with a free slot), its timeout budget is a hard-coded `2.0 s + 0.1 s per 1,024
tokens`, and it models no recompute at all. So the sentence is **"no one uses a measured tier rate in the decision"**, never
"no one measures the tier", which is false and checkable in a minute. Each sentence below is written to survive that comparison.

### 5.1 Contribution 1 — a threshold priced from BOTH resources, measured while serving

At the decision point of §3.5 — today LMCache's lookup inside each worker (`LocalDiskBackend.batched_contains` and its async
twin), and on the scheduler side once the move of §3.5 is made, which is where `p` and `W` become visible at all — for each
chunk hit:

- `R` — the delivered rate of the tier, from a trailing window of completed loads (bytes / wall time), held at the
  last value when the window is empty;
- `Q` — the wait that loads are suffering on the tier right now, expressed as bytes (`Q = wait × R`). It is measured from the loads
  that just finished (their wall time minus `bytes / R`), so it includes waiting behind writes and behind the other workers' reads.
  The bytes of loads issued and not yet complete are only a part of it: priced that way, a load that took 2.0 s against 1.0 s to
  recompute was called a win (T108, §8);
- `p` — the prefill cost per token **at the load this request will actually meet**, not a constant;
- `W` — the **backlog term**: the GPU time this request would wait for anyway (queued prefills), subtracted from the load
  side where the load can start early, since a load that finishes inside that wait costs nothing.

Decline the hit iff `t_set + (Q + h·k) / R − W ≥ p·h` (Proposition 1 with A7). A declined chunk reads as absent, so the engine
recomputes it through its normal path — the rule adds no code to vLLM. Where the tier is fast enough that the
inequality never holds (small-KV models, idle tiers), the rule is silent and costs nothing; that is the intended behaviour of a
rule whose terms are **read from the machine rather than fitted to it**. (Earlier drafts called this "a rule with no constant".
That framing is retired: every competitor can also say it has no tuned cap, and it is not what separates this work — §5.1's own
`p` is a constant in the prototype today. What separates it is that no term comes from a calibration.)

**What the 09-21 questions change, and why it is not cosmetic.** In the prototype `p` is a constant measured offline (300 µs/token
on Llama-2, 240 on Qwen2.5), so the rule reads the drive and is blind to the GPU. Solved for the hit length the rule is
`h* = Q / (R·p − k)`, which means **the two resources move the threshold in opposite directions**: a busier drive raises `h*`
(loading gets worse), while a busier GPU raises `p` and therefore lowers `h*` (loading gets better, because the recompute it saves
now costs more). A rule that reads only one of them is biased in a known direction whenever the other moves — and the bias is not
small. Measured (`tools/prefill_under_load.py` over T123's arms): the prefill a request experiences per token it must prefill rises
from 260 to 343 µs on Llama-2 and 233 to 305 µs on Qwen2.5 as the machine fills — **+31 % on both** — then flattens once the step
budget is saturated. Against the constants the rule prices with, the experienced rate is 1.13–1.14× on Llama and 1.27× on Qwen at
the operating point, and past 2× at the 95th percentile. Under-estimating `p` makes the rule decline hits it should have loaded.

The change is therefore: **take `p` from the engine's own recent prefills instead of from a constant**, which requires the decision
to be taken where the engine's state is visible (§3.5, and contribution 2 below). Nothing else in the inequality moves.

### 5.2 Contribution 2 — decide WHERE TO STOP LOADING, level by level

This follows from the model of §3.2 and is the part the professors' own question produced. A hit is not one thing: it is a prefix
that may be held in the GPU's block pool, then in CPU memory, then on the SSD. The decision is therefore not *load or recompute*
but *where to cut* — take what the GPU has, then decide the CPU boundary, then the SSD boundary, and recompute the remainder:

    cut* = argmin over cut ∈ { GPU only, GPU+CPU, GPU+CPU+SSD } of TTFT(cut)

with each boundary priced by the same inequality as §5.1, using that level's own rate and queue. The levels are not
interchangeable and the difference is measured, not assumed: the CPU level serves a one-document hit in **7.8 ms against 799 ms to
recompute it**, and that figure does not move with GPU load (7.8 / 7.8 / 7.9 ms across three load levels), while the SSD level sits
near break-even and moves with everything. So in our configuration the CPU boundary is never the binding one and the SSD boundary
always is — which is the answer to "why does your comparison name only the SSD?", stated as an output of the model rather than as
its scope.

**Why this is buildable rather than aspirational.** The objection to a per-level decision is that discovering the split costs an
extra walk of the directories, which would inflate the decision time the same proposal is trying to bound. It does not: LMCache
already computes the split at lookup and stores it under the request's own id (§3.2, `block_mapping`), then returns a single
number. The contribution is to price the boundaries it already knows about — plumbing at the decision point of §3.5, not new
machinery, and `t_dec` does not grow.

**The observation is not ours, and the honest thing is to say so first.** The IMNS characterisation — rank 9 in our own list,
measured on **our exact stack** (vLLM + LMCache + a local NVMe) and read by us on 09-02 for a different question — states it
plainly: *"whether loading wins depends on object granularity and the boundary between GPU-resident and storage-resident reuse.
If the remaining unmatched suffix is tiny, retrieving a whole partial chunk may be worse than recomputation."* They quantify it:
a warm request reads a full ~12 MB chunk *"even though only the tail remains logically useful after GPU prefix matching"*, about
a **6.7× read amplification**. So contribution 2's founding observation was published before we made it, on the machine
configuration we run. What they do not do is act on it: *"We do not propose a new serving engine or a new KV policy"*, and their
stated direction is layout — *"Finer-grained persistence for partial tails"*. **We claim the mechanism, not the observation**: the
cut chosen by price, per level, from rates and queues measured in-run. IMNS is cited as the measurement that motivates it.

**Position against the neighbours.** MTDS prices one hop (DRAM over PCIe) and treats the SSD as an eviction sink; py-kvcache
prices a single offline break-even length; HiCache stops a storage read when the GPU is ready and keeps whatever arrived, which is
stopping by accident rather than by price. Three works do already reason per level and must be named rather than folded into
"prior work decides one hop", which is false as a blanket: **IMPRESS** and **Cache-Craft** both treat the prefix as spanning
levels, and **IMNS** analyses exactly this boundary. None of them chooses the cut by a price computed from the machine's measured
state. py-kvcache's own §8.3 names this combination — prefix size, **source tier**, staging capacity, measured transfer rates of
each medium, expected queue time — as the stronger policy it did not build.

### 5.3 Reported, not pitched — store admission driven by the measured sign, decided once per engine

*Not offered as a contribution (09-23). Admitting a chunk on its SECOND SIGHTING is classical in flash caching (Flashield,
CacheLib, Baleen) and — the part that settles it — **already shipped for KV**: NVIDIA Dynamo's KVBM offloads CPU→disk only at
frequency ≥ 2 and has had it **on by default since 2025-10-10**, "to extend SSD lifespan"; SGLang HiCache ships a selective
write-through on a hit count. So "store it only if it is hit more than once" is not ours and must never be written as ours. What
remains is the CONDITION: gating that counter on the measured sign of read-versus-recompute, which no flash cache can do because
in flash caching a miss cannot be recomputed. That is real but narrow, it is on the write side rather than the read side, and it
is reported below for completeness.*

A KV write is worth `P(reuse) · (t_recompute − t_load) − t_write`. Two consequences: **(i)** where `t_recompute <
t_load` (contribution 1's own quantity is negative) no write can pay, and the tier should admit nothing; **(ii)** where it is
positive, `P(reuse)` is the whole question, and its cheapest lossless estimator is a reuse count — admit a chunk on its
second sighting. The mechanism is classical (Flashield, CacheLib, Baleen); what is new is conditioning it on the
measured sign, which no flash-cache system can do because in flash caching a miss cannot be recomputed. Hook:
`submit_put_task`. Expected effect: most writes never pay back on a reuse-structured workload, so the write stream —
which is what saturates the device and lowers `R` for everyone — shrinks by a large factor, and contribution 1 has less to
decline.

Two design rules follow from the first gated run (T102, 09-20), and both belong to the method rather than to the code.
**One decision per engine.** Under tensor parallelism every rank prices its own reads, and a chunk is served only when every
rank holds it; ranks whose measured rates sit either side of the break-even (882 and 847 MB/s against 873, in that run) reach
opposite conclusions, so the sign must be decided once and shared — a rank that concludes "reads lose" publishes it and its
peers adopt it. **A measured rule must keep measuring.** The rate is sampled by the reads the rule allows, so "decline" is an
absorbing state: once the held rate falls below the break-even nothing refreshes it, even if the device later recovers. The
remedy is known and is not claimed here (§5.4).

### 5.4 Open, and not claimed

Two problems follow from the model and are left as future work; neither is proposed as a contribution.

- **Keeping the measurement alive.** `R` is sampled only by the loads the rule allows (A6), so a rule that declines everything stops
  measuring. A bounded probe — fetch one priced hit when the held rate is older than a staleness window — costs at most one
  possibly-losing load per window and lets the rule follow a drive that recovers. It is also what an evaluation with alternating light
  and heavy load (§7) needs in order to be fair to the rule.
- **Deciding for the system, not for one request.** Proposition 1 is the best choice for a single request. On a shared device (A5) a load
  lengthens the queue for every load behind it, and a decline lengthens the GPU queue for every request behind it; neither delay appears in
  the request's own inequality. Pricing them is the individual-versus-system optimum of queueing theory applied to this decision.

A learned policy over the rule is out of scope of this proposal.

## 6. How this differs from each neighbour

- **LMCache**: they SHIP a static decline knob (`min_retrieve_tokens`, a token count, default off) and their §8.4/§8.7 asks for
  the adaptive version; we supply one with the rate and queue measured in-run, and show their length rule as its
  fixed-bandwidth special case. Never "ships no rule" (retired 09-20).
- **MTDS**: same decision, nominal bandwidth; on a saturated device their Eq. 9 never fires. Ours adds the measured `R`,
  `Q` and the backlog term `W`. Their SSD is the eviction sink and never enters the loader's price.
- **py-kvcache**: the closest work. Same decision, lossless, on a real NVMe, with public code — priced by a break-even length
  calibrated offline, evaluated on an idle read-dominated enterprise drive, where by their own account the gate *"protects
  against a loss rather than producing a gain"*. Ours measures the rate and the queue while serving, on a saturated drive with a
  competing write stream, where the decision is worth seconds. They name that version as future work; the two regimes are
  complementary, and their calibrated gate is a baseline arm we can run (it is LMCache's `min_retrieve_tokens` with a measured value).
- **Cake / CacheFlow**: they split, we choose; a split is right when the two resources are balanced, a choice when
  one dominates — Cake's own tables lose to compute-only at short sequences and its future work names the fallback.
  The two compose (choose first, split what is fetched).
- **FairCache**: a scheduler above the load path, for fairness across tenants, with the I/O price as a profiled
  constant used to charge. Ours is inside the load path, for TTFT, with the price measured to choose. Composable; and
  on a saturated tier their constant under-charges a hit by more than an order of magnitude, which makes the unfairness
  they study worse — a measured price would serve them too.
- **Flash-cache admission, Dynamo KVBM, SGLang HiCache**: mechanism inherited — second-sighting admission is shipped for KV
  caches already, for endurance. The recompute asymmetry (a miss can be recomputed, and often cheaper than the read) is the
  condition none of them expresses, and the measured sign is what our gate latches on.

## 7. Evaluation plan

- **Baseline**: LMCache 0.5.4 as shipped (CPU backend + `LocalDiskBackend`), anchored to native vLLM (GPU prefix cache
  only) so the tier's value is stated against the configuration a reader actually runs.
- **The ladder of fetch rules, same session, same requests**: always-fetch (LMCache) → a static length threshold, run with
  LMCache's own `min_retrieve_tokens` at a break-even calibrated offline the way py-kvcache does → the length rule at nominal
  bandwidth (LMCache §8.7 / MTDS Eq. 9) → the same at the measured rate → the full rule (contribution 1). Then admission alone, gated admission
  (contribution 3), and both.
- **The experiment contribution 1 needs most**: one model, one deployment, a load that alternates light and heavy phases. Under light load a read
  beats recompute; under heavy load it loses. Any threshold fixed before serving — a token count, or a per-model calibration — is wrong in one
  of the two phases; a threshold computed per hit should follow the change.
- **Metrics**: mean and p99 TTFT; bytes written to the device (endurance); hit tokens served; the rule's decline share.
- **Models**: one MHA (Llama-2-7B, 0.5 MB/token) and one GQA (Qwen2.5-7B, 56 KB/token), because `k` is the largest
  term in the inequality and the tier's sign is expected to flip between them.
- **Workloads**: RAG-shaped with three reuse structures; one production-shaped trace (ATC'25 Aliyun statistics).
- **Hardware**: a power-capped consumer pair now; an A100 server when available, to separate the GPU-class term (`p`)
  from the device term (`R`).
- **Discipline**: control and treatment in one session, control first; 1,000 requests per arm; an effect gate at
  300 requests that aborts an arm whose own counters do not move; three sessions for any headline; device bytes read
  from the NVMe counters, not from the cache's hit counters.

## 8. Preliminary evidence (boxed: motivation, not results)

> On LMCache 0.5.4, Llama-2-7B, a 400 GB disk tier on a consumer NVMe, 1,000 requests per arm, one session (T76):
> the tier as shipped costs **+3,373 ± 105 ms** per request over LMCache's CPU-only configuration; declining its hits recovers
> **2,859 ± 107** of it (read with the T108 correction at the end of this box: that arm stopped loading early, so this is what
> *never load* recovers, not the adaptive threshold at work); contribution 3's mechanism, ungated, reaches parity (−58 ± 64) with **73 % fewer device writes**; both, parity in
> three sessions (+20 / −44 / −291). On Qwen2.5-7B (T53) the tier *helps* as shipped (−2,388 ± 60), contribution 1 is inert
> (0 % declines) and ungated admission hurts (+1,033) — the sign condition in §5.3 is why it is stated as gated.
> The length rule at nominal bandwidth, run inside LMCache (T82): **0 of 575 hits declined** — always-fetch under
> another name; at the measured rate, 84 % declined and a tie with contribution 1 (+54 ± 30).
> One earlier measurement motivates the second open problem of §5.4 (T89): near the rule's operating point each extra declined hit
> cost the other requests about 1 s of queue time, and about 4.4 s further from it.
> Gated admission, first run (T102, 09-20): on Qwen the gate stayed open for the whole run and cost **+14 ± 11 ms** (ungated: +1,033). On
> Llama-2 the latch closed on one of two tensor-parallel workers, the other kept writing every block, and the arm cost +680 ± 50 ms — a
> defect of the build (now one decision per engine), reported as the registered FAIL it is; the re-run is T107.
> New since 09-14. With the page cache bounded so that 82 % of the disk tier's loads came off the device (T96), the tier still helps
> on Qwen2.5-7B: **−2,340 ± 56 ms** (−2,388 with the cache unbounded) — the sign is the model's KV size, not the host's RAM. And a
> fit on 15,000 completed loads (T104) puts the fixed per-load cost at 0.2–0.8 ms: no length threshold reaches a served hit.
> The token-size rule, run live (T108, 09-20 night): LMCache's own `min_retrieve_tokens = 4,096` **helps Llama-2 (−2,561 ± 111 ms) and
> hurts Qwen (+1,625 ± 39 ms)** — one fixed token count cannot be right on both, which is contribution 1's premise. The same session went
> against our rule *as built*: the fixed threshold beat it on Llama-2 by 2,248 ± 122 ms. Two defects of the estimator, not of the
> inequality: its rate is fed only by the loads it allows, so once it declines it never measures again (the earlier sessions froze
> just under the 873 MB/s break-even and were never-load arms); and it under-measures the wait (a one-document load took 2.0 s
> against 1.0 s to recompute while being priced as a win). §5.1 therefore defines `Q` from finished loads; keeping the measurement
> alive is the first open problem of §5.4 (a bounded probe, under test in T109); the alternating-load experiment of §7 is the test.
> The correction, run the same night (T110, one session): with the wait measured from finished loads and the probe, the rule **ties the
> fixed threshold on Llama-2 (−90 ± 91 ms)** — it declined 221 of 258 priced hits where the uncorrected rule declined 8 of 569 — and is
> **silent on Qwen (+8 ± 12 ms, 0 of 630 declined)**, where that same threshold cost +1,625 ms. A tie, not a win; it wrote 40 % more
> than LMCache's own threshold because a declined hit is re-stored (the argument for integrating at LMCache's threshold point). The probe
> (T109) un-froze the rule twice from under the break-even; gated admission with it met parity (+141 ± 67) at 61 % of store-all's writes —
> short of the registered 30 %, because ~70 % of that budget is written before the gate can latch.
> The rate the rule measures is not a constant of the drive: inside one arm (T102, 09-20) the per-read service rate fell from
> 4.65 to 0.88 GB/s in four minutes as the store stream built up.

## 9. Risks, and what each novelty fails on

- **LMCache ships an adaptive rule.** Then contribution 1 becomes "the measured version of what they shipped"; the length
  rule's silence on a local tier (§4) remains the finding.
- **On enterprise NVMe the queue never forms.** Contribution 1 is silent by design; contribution 3 carries the endurance result; the
  claim narrows to write-dominated tiers. The A100 arm tests this.
- **`t_set` is large on LMCache's disk path.** CLOSED by T104: 0.2–0.8 ms, a threshold of at most 11 tokens. What remains of the
  length effect (56 % vs 50 %) is reported and credited; it is the quadratic term, and py-kvcache's long-prompt regime is where it rules.
- **LMCache moves under us.** v0.5.5 (09-12) rewrote the store function our admission hook wraps and made the disk path faster again;
  every number here is 0.5.4. The hook's contract test runs on the real class before any 0.5.5 arm, and the margin is expected to shrink.
- **The rule's estimator starves itself.** Seen on 09-20: after the latch the rule declined 183 of 183 priced hits on a rate
  last measured ten minutes earlier. On Llama-2 this costs nothing (the tier's best outcome there is parity with no tier), but
  on a model between the two regimes it would hide a recovered device. The probe of §5.4 is the remedy; it fails if its cost
  under sustained saturation exceeds what it recovers after a regime change — a three-arm test (rule, rule + probe, each under
  store-all and under admission) that needs the second drive.
- **A fixed token threshold is enough.** If LMCache's own `min_retrieve_tokens` at one value serves both models (T108, running 09-20),
  contribution 1's advantage over a threshold is not shown by this workload, and the alternating-load experiment of §7 carries the claim alone.

## 10. What the next step needs, and what it buys

Everything in §8 was measured on one machine with one consumer NVMe as the tier. That drive has now written 562 TB
against a 600 TBW rating (55 % of its own life counter), and the final evaluation in §7 — both models, three
workloads, three sessions per headline — writes an estimated 50–100 TB more. Two resources turn the preliminary
evidence into the study:

| resource | what it buys | cost |
|---|---|---|
| a 2 TB NVMe for the tier (consumer part, e.g. Crucial T500) | the final runs on a drive with known headroom; the current drive becomes the **second substrate** for the cross-drive replicate a reviewer will ask for | one drive |
| an A100 server, on loan for ~1 week | separates the GPU-class term (`p`, prefill speed) from the device term (`R`): whether the tier's sign is a property of the model's KV size or of consumer hardware | lead time |

Without them the study is a single-machine, single-drive result; with them it has two substrates and two GPU classes,
which is the minimum a systems venue expects for a claim about a decision rule.
