# BatchLLM — "Optimizing Large Batched LLM Inference with Global Prefix Sharing and Throughput-oriented Token Batching" (arXiv 2412.03594v3, 22 Apr 2026)

Zhen Zheng, Xin Ji, Taosong Fang, Fanghao Zhou, Chuanjie Liu, Gang Peng — Microsoft (+ ISCAS/UCAS) · 15 pp · code: a vLLM 0.6.4 fork,
"Code is available at https://github.com/microsoft/MixLLM/tree/batchllm_vllm_064" · `reference_papers/top10/batchllm-2412.03594.pdf`
(shelf) · **[read: abstract, introduction, design overview and related work 2026-09-27; FULL TEXT 2026-09-28 (see the appended section); every quotation grepped in the `pdftotext` output]**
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

## Full read, 2026-09-28 (design 3.2-3.4, evaluation 4.1-4.4, related work; every quotation grepped)

The note above was written from the abstract, introduction, design overview and related work; the full read confirms it and adds
four things.

1. **What the mechanisms are, precisely.** (i) A dynamic programme over the compact prefix tree that ENLARGES the first-level prefix
   (fork a child and merge it with a grandchild when `(leaves(gchild) - 1) x tokens(gchild) > tokens(child)`), so one shared prefix per
   group replaces multi-level sharing at ~1 % loss of reuse; vLLM's LRU keeps managing the remainder. (ii) Scheduling in prefix-sharing
   GROUPS from "three queues of the to-be-batched tokens: common prefix queue, distinct prompt queue, and decoding queue", decode first,
   so a group's prefix KV lives exactly as long as its group. (iii) Reordering groups by R = L_decode / L_prefill with L_decode normalised
   to 1 (output lengths are narrow per task), so long-prompt groups come later and mix with earlier decodes. (iv) "BatchLLM uses the KV
   memory itself and the predetermined chunk size" as the batching limiter instead of vLLM's request count. (v) A horizontally fused
   prefix-shared attention kernel in Triton. All of it is upstream of, and orthogonal to, a load-vs-recompute decision.
2. **The numbers that show why they needed it.** On their industry workload (snippet generation, a fine-tuned Qwen-2.5-7B; "The
   average share-degree" about 3, prefix "about 1570 tokens", distinct prompt about 30) the LRU cache reaches 35.8 % token saving against
   an optimal 58.1 % ("The optimal token saving ratio by prefix reusing is 58.1%" ... "only achieves 35.8%"); at a 16K prefix shared 16
   ways "the token reusing ratio of vLLM and SGLang are 6.3% and 5.2%, while the reusing ratio of BatchLLM is 92.6 %". The global
   identification costs "1.51 seconds" for 8,000 requests against "919.54 seconds" of processing. Against a January-2026 vLLM: "Its
   throughput on A100 is 6.57 for this workload with its latest prefix-caching optimization, while BatchLLM achieves 8.67".
3. **Its own limitation is the boundary with us (section 4.4).** "the system’s design may adversely affect individual request latency,
   rendering it less suitable for latency-critical workloads"; "the advantages of BatchLLM are diminished in environments lacking common
   prefixes". Their proposed remedy is a MODE SWITCH: "when the system encounters a backlog of tasks" and it "identifies a high global
   prefix sharing ratio, it could employ BatchLLM techniques to maximize throughput and reduce queue depth" -- future work. That is a
   binary, batch-level reaction to load; our rule is a per-hit, priced one. Worth one sentence if the professors ask how the two relate
   under load: BatchLLM would switch modes on a backlog; we would price each hit against it.
4. **The ordering trick and our P3.** BatchLLM improves everyone's throughput by ordering (a batch-level optimum) at the cost of
   individual latency (their 4.4). Our P3 is the same tension for the fetch decision: the request's fastest path versus the engine's.
   Their answer is offline knowledge of the whole batch; ours would be a priced externality at the hit. Both say the request's optimum
   is not the system's; neither of us has the online, priced version yet.

Still not admitted (1.0 of 4). Read marker updated: full text 2026-09-28.
