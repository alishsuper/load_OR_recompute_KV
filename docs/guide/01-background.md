# 1. Background — the vocabulary

*No project code in this file. If you already know what a KV cache, a block hash, and
TTFT are, skip to [`02-vllm-internals.md`](02-vllm-internals.md).*

---

## 1.1 What a transformer actually recomputes

When an LLM generates text, it produces one token at a time. To produce token *n* it
attends over every previous token. Naively that means re-running the whole network over
the entire sequence for every single output token — quadratic work.

The standard fix is the **KV cache**. For each token, each attention layer computes two
tensors, a **key** and a **value**. Those depend only on the tokens *before* it, so once
computed they never change. Cache them, and generating token *n* only requires
computing K and V for the one new token, then attending over the cached ones.

So a served request has two phases:

| phase | what happens | cost shape |
|---|---|---|
| **prefill** | process the whole prompt at once, fill the KV cache for every prompt token | O(n²) compute, one big GPU burst |
| **decode** | generate output tokens one at a time, appending to the KV cache | O(n) per token, memory-bandwidth bound |

**Time to first token (TTFT)** is essentially the prefill time plus any queueing. It is
the number this project measures, because prefill is where cache reuse pays off.

**End-to-end latency (E2EL)** is TTFT plus the decode phase. Our workload generates only
16 output tokens, so E2EL is dominated by TTFT.

## 1.2 The KV cache is big

Size of the KV cache for one token:

```
bytes/token = num_layers × num_kv_heads × head_dim × 2 (K and V) × dtype_bytes
```

Two configurations matter in this project:

| model | attention | layers | KV heads | head dim | bytes/token |
|---|---|---|---|---|---|
| Llama-2-7B | **MHA** (multi-head) | 32 | 32 | 128 | 32·32·128·2·2 = **512 KiB** |
| Qwen2.5-7B | **GQA** (grouped-query) | 28 | 4 | 128 | 28·4·128·2·2 = **56 KiB** |

GQA shares one key/value pair across several query heads, which is why Qwen's cache is
roughly 9× smaller per token. **This ratio is load-bearing for our results.** Our
central claim about fetching-versus-recomputing depends on how many bytes a cache hit
has to move, so it holds on MHA and reverses on GQA. Whenever you see a number in this
repo, check which model produced it.

For scale: our prompts average ~6,800 tokens. On Llama-2-7B that is ~3.4 GiB of KV
cache **for a single request**.

## 1.3 Blocks

vLLM does not manage KV cache per token — that would fragment memory hopelessly.
It uses **paged attention**: the cache is chopped into fixed-size **blocks** of 16
tokens each, allocated from a pool, exactly like OS memory pages.

One block on Llama-2-7B is 16 × 512 KiB = **8 MiB**. On Qwen2.5-7B it is 917,504 bytes
(~0.9 MiB) — that literal number appears in `bounded_fs_tier.py`, verified against the
on-disk file size.

A 6,800-token prompt is therefore about **425 blocks**. You will see "~420 blocks per
request" all over the code comments; that is where it comes from.

## 1.4 Prefix caching — why any of this is worth doing

Here is the key observation. Two prompts that **start with the same text** produce
**identical KV cache** for that shared prefix. Not similar — bit-identical, because
attention is causal: a token's K and V depend only on the tokens before it.

So if request A is

```
[system prompt][document 7][document 3][question A]
```

and request B is

```
[system prompt][document 7][document 3][question B]
```

then every block of the shared part can be reused, and B's prefill only has to compute
the tail. This is **prefix caching**, and it is why RAG workloads are interesting: many
queries retrieve the same documents.

Two consequences you must internalise, because a lot of code exists to protect them:

- **Reuse is prefix-only.** If B retrieves the same two documents in the *other order*,
  the token sequence diverges at the very first document, and there is no reuse at all.
  This is why `rag_workload.py` sorts retrieved documents by ID before building the
  prompt.
- **Position in the prompt matters.** A block at index 0 can be reused by anything
  sharing the system prompt. A block at index 400 can only be reused by a request
  sharing the entire preceding 6,400 tokens. Early blocks are worth far more. This is
  the `block_pos` feature in our policy code, and the reason `queue_inspector.py`
  goes to some trouble to get a block's *true* position rather than a convenient one.

## 1.5 Block hashes

To answer "do I already have this prefix?", vLLM hashes each block. The hash of block
*i* chains in the hash of block *i−1*, so a block hash identifies **the entire prefix up
to and including that block**, not just its own 16 tokens. Two requests share block
hash *h* if and only if their first *16·(i+1)* tokens are identical.

These hashes are the identity vocabulary of everything downstream. vLLM's GPU prefix
cache, the offload tiers, our policies, and our Belady oracle all key on them.

> **Trap that has cost this project three null results:** the hash chain is seeded from
> a value vLLM draws from `os.urandom(32)` unless `PYTHONHASHSEED` is set. Two engine
> processes without that setting produce *completely disjoint* hash spaces. Nothing
> errors — every lookup just misses. `serve_env.sh` sets `PYTHONHASHSEED=0` for exactly
> this reason. See [`08-failure-modes.md`](08-failure-modes.md).

## 1.6 The memory hierarchy and the actual question

GPU memory holds maybe tens of thousands of tokens' worth of KV cache. A busy server's
working set is far larger. vLLM 0.26 can spill blocks downward:

```
GPU HBM   ~16 GiB in our config   fast, tiny
   ↓ ↑
host DRAM ~65 GiB                 ~µs–ms, medium
   ↓ ↑
NVMe SSD  ~400 GiB                ~ms, large
```

That creates a set of decisions:

1. **Eviction** — GPU/DRAM/SSD are full. Which block gets thrown out?
2. **Selection** — which prefixes are worth having cached at all?
3. **Timing** — *when* should we do speculative cache work?
4. **Placement** — a block is on SSD and we need it. Fetch it, or just recompute it?
5. **Store admission** — should we even write this block down to a slower tier?

Classical caching says #1 is the interesting one, and that a perfect policy (Belady's
MIN: evict whatever is used furthest in the future) is the ceiling.

**This project's finding is that #1 is worth almost nothing here, and #3 and #4 are
where the money is.** Decision #4 is unusual and is worth stating clearly:

> A cache miss in a normal cache means "go fetch the bytes". Here it means "recompute
> the bytes on the GPU". Recomputing 6,800 tokens of Llama-2 prefill takes ~2.1 s.
> Fetching them off SSD means moving ~3.4 GiB. **Which is cheaper is not obvious**, and
> it flips depending on the model's attention shape and the context length. Ordinary
> cache theory has no equivalent of this because in ordinary caches recomputation is not
> an option.

That asymmetry is the thing that makes this problem its own problem, and most of the
measurement machinery in this repository exists to price it honestly.
