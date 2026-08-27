# The position-independent / reuse-generation line — consolidated note

These papers all answer: *how do I reuse a chunk's KV when it is not at the position it was computed
at?* Every one of them changes the model's output. RELATED_WORK §4 already separates this axis from
ours; these are the remaining members found in `reference_papers/`.

| paper | file | idea | lossless? | tier? |
|---|---|---|---|---|
| **PromptCache** (2311.04934) | `[12]` | a **schema** defines reusable "prompt modules"; attention states precomputed per module and reused wherever the module appears; the schema *"ensures positional accuracy"* | claims *"maintaining output accuracy"* — a claim, not bit-identity | no |
| **TurboRAG** (2410.07590) | `[5]` | Moore Threads AI. Precompute and store document KV **offline**, retrieve directly for prefill so *"online computation of KV caches is eliminated"*; insights into mask matrix + positional embeddings | no — and it **fine-tunes the model** to hold accuracy | no |
| **KVLink** (2502.16002) | `[9]` | per-document KV precomputed independently, concatenated at inference; fixes position embeddings + **trainable special tokens** to restore cross-document attention | no (**and it requires training**) | no |
| **Native PIC encoder** (2602.01519) | `[24]` | Nanjing Univ + PKU. *"The KV cache of LLMs is prefix-based, making it highly inefficient for processing contexts retrieved in arbitrary order"* → a dedicated encoder plus a **KVLib** store/load library, with compile/link stages over chunk KVs | no (architectural change) | no |
| **REFRAG** (2509.01092) | `[11]` | **Meta Superintelligence Labs**. Exploits *block-diagonal* attention in RAG contexts: most computation over retrieved passages is unnecessary. Compress–sense–expand decoding | claims no perplexity loss | no |
| **CacheGen** (2310.07240) | `[16]` | **UChicago + Microsoft + Stanford — Junchen Jiang's group, i.e. the LMCache authors.** A custom tensor encoder exploiting the KV cache's distributional properties to encode it into compact bitstreams for **network** transfer; explicitly motivated by *"fetching the KV cache, which contains large tensors, over the network can cause high extra network delays"* | no (lossy compression) | network |
| **CAG / "Don't Do RAG"** (2412.15605) | — | preload the whole (small) knowledge base into an extended context and cache the runtime state; **bypass retrieval entirely** | n/a | no |

## Notes that matter

- **REFRAG's headline is 30.85× TTFT** (3.75× over previous work). If anyone benchmarks "TTFT
  speedups in RAG" by headline number, this is the number they will quote, and it is from Meta. Same
  discipline as the PEEK rule in memory: **never race a TTFT headline.** REFRAG changes what the model
  computes; we change where bytes come from. Different denominators.
- **KVLink requires training** — trainable special tokens. That places it outside the "no model
  retraining" constraint that the HSE thesis proposal (`[8]`) and our own work both hold to. Useful
  for showing the axis splits into "needs retraining" and "drop-in", and we are drop-in.
- **CAG is the honest adversary of the whole RAG-caching field**: if the knowledge base is small,
  don't retrieve or cache at all — put it in the context window. Worth one sentence acknowledging the
  scope condition (our corpus is far larger than a context window), because a reviewer may raise it.
- **Native PIC encoder (2602.01519)** is the "do it properly at the architecture level" position, with
  a compile/link metaphor over chunk KVs. Cite when arguing that the PIC line's endpoint is a model
  change, which is precisely what a serving-layer contribution must avoid.

---

# ADDENDUM — 2026-08-27: all four re-extracted with `pdftotext -layout` and read

The earlier extraction failures were a **tooling problem, not a content problem** — the default
`pdftotext` reading order scrambled these four first pages. `-layout` recovers all of them cleanly.
**Lesson for future passes: when a first page yields a reference list or a bare "Abstract 1", retry
with `-layout` before marking anything unread.** Substantive corrections from the real text:

- **PromptCache is stronger than the earlier row implied**: **8× TTFT on GPU, 60× on CPU** inference,
  *"all while maintaining output accuracy and without the need for model parameter modifications."*
  It is the drop-in, no-retraining member of this line — the closest to our own "no engine or model
  change" constraint. Do not lump it with KVLink/TurboRAG, which both require training.
- **TurboRAG requires fine-tuning** (*"fine-tune a pretrained language model to maintain model
  accuracy"*). So the retraining split in this line is: **needs training** — KVLink, TurboRAG;
  **drop-in** — PromptCache, CacheBlend line, CacheGen.
- **CacheGen is by the LMCache authors** (Liu, Cheng, Yao, Du, Jiang — UChicago, with Microsoft and
  Stanford). That matters for how we cite the pair: CacheGen is the *compression/streaming* answer to
  transfer cost and LMCache is the *systems* answer, from one group, and **neither declines a
  transfer** — LMCache's own paper instead asks for the adaptive rule (§8.4). Citing them together
  makes the gap look deliberate rather than overlooked.
