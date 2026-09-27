# BatchLLM — "Optimizing Large Batched LLM Inference with Global Prefix Sharing and Throughput-oriented Token Batching" (arXiv 2412.03594v3, 22 Apr 2026)

Zhen Zheng, Xin Ji, Taosong Fang, Fanghao Zhou, Chuanjie Liu, Gang Peng — Microsoft (+ ISCAS/UCAS) · 15 pp · code: a vLLM 0.6.4 fork,
"Code is available at https://github.com/microsoft/MixLLM/tree/batchllm_vllm_064" · `reference_papers/top10/batchllm-2412.03594.pdf`
(shelf) · **[read: abstract, introduction, design overview and related work 2026-09-27; every quotation grepped in the `pdftotext` output]**
· shared by the professors on 09-27 as "related to my work but taking different aspects" — read to answer what they see in it.

> ### Verdict for the ten: **not admitted (1.0 of 4)** — GPU-only, offline batches, throughput as the objective; no slower tier, no
> fetch-vs-recompute decision, no decision cost ("it does not have KV swaps/recomputations in BatchLLM when processing the industry
> workload above"). It decides WHICH REQUESTS RUN TOGETHER so that a shared prefix's KV is computed once and reused while it is still
> on the GPU. That is the decision UPSTREAM of ours: it raises the number of hits; ours starts where a hit already sits off the GPU.

| axis | answer |
|---|---|
| problem | "Many of these tasks are performed in large batches or even offline, and the performance indicator for which is throughput"; streaming engines with an LRU prefix cache lose shared KV under load: "The KV context that are about to be reused may be prematurely evicted with the implicit cache management" |
| what it decides | (1) the shared prefixes, found once over the whole batch: "BatchLLM explicitly identifies the common prefixes globally"; (2) the order and grouping of requests: "The requests sharing the same prefix will be scheduled together to reuse the KV context the best" and "BatchLLM reorders the requests and schedules the requests with larger ratio of decoding first"; (3) the token batch: "applies memory-centric token batching to enlarge the token-batch sizes"; plus a horizontally fused attention kernel |
| what it never decides | whether to load a stored prefix or recompute it; nothing leaves the GPU ("offload" appears once, in related work) |
| tiers | GPU HBM only |
| objective | throughput of an offline/batched job, not TTFT of an online request |
| result | "outperforms vLLM and SGLang by 1.3" to 10.8x on microbenchmarks and an industry workload |

## Relation to ours, in one paragraph (for the deck's related-work slide and for the professors)

BatchLLM and our rule sit on the same axis -- prefix KV reuse under load -- at two different points of the pipeline. BatchLLM knows
the whole batch in advance and ORDERS it so shared prefixes are computed once and stay resident; the KV never leaves the GPU and
nothing is ever fetched or recomputed by choice. Our decision begins where BatchLLM's ends: the KV of a hit already lives on a slower
tier (CPU memory or a drive) because the GPU could not keep it, and the question is whether bringing it back or redoing it is faster
under the queues of that moment. Orthogonal and composable: their ordering raises the hit rate; ours decides what to do with a hit
that is not resident. Their objective is offline throughput with the batch known; ours is online TTFT with only the current state known.
What the two share is the diagnosis -- a streaming engine with an implicit LRU wastes shared KV under load -- and the cure differs:
they add batch-level knowledge before serving; we add state-level knowledge at the hit.

## What the professors' choice of this paper says (09-27)

Twice now they have matched our work to a paper about ORDERING requests to exploit KV reuse under load (FairCache 09-14: which tenant
runs next; BatchLLM 09-27: which requests run together), both GPU-only. They have absorbed "prefix KV reuse under load" and "the
engine's order matters"; they have not yet absorbed that our KV sits OFF the GPU and that the decision is fetch-vs-recompute per hit.
Consequence for slide 1 of the 09-30 deck: anchor the object of the decision first -- the KV exists, on a slower tier; bring it or redo
it -- with the where/when figure, before any word about load or order. Their phrase "different aspects" is accurate from their side.
