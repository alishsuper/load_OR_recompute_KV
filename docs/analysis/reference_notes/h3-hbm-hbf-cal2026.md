# H3: Hybrid Architecture Using High Bandwidth Memory and High Bandwidth Flash for Cost-Efficient LLM Inference (IEEE CAL 2026)

Minho Ha, Euiseok Kim, Hoshik Kim — **SK hynix** · IEEE Computer Architecture Letters 25(1):49–52, Feb 2026, DOI
10.1109/LCA.2026.3660969 · `reference_papers/H3_Hybrid_Architecture_…pdf` (4 pp) · **[read: full text 2026-09-02]**

Hardware letter: HBM + HBF daisy-chained behind the HBM base die; **read-only** objects (weights, the shared pre-computed KV of
cache-augmented generation) live in HBF, generated KV in HBM; a 40 MB SRAM *latency hiding buffer* prefetches on the deterministic
layer order. **Simulated** (in-house analytical model), B200, Llama 3.1 405B at 1 M / 10 M context: batch 2.6× / 18.8× larger,
throughput 1.25× / 6.14×, **2.69× throughput per power**. No SSD, no serving policy, no decision, no bound.

**Why we hold it:** it is the object-split precedent HBF Sucks? argues against — H3 places only read-only state in flash and never
faces the write-heavy transient KV stream. One sentence in the HBF discussion; nothing else. Not a top-10 candidate.
