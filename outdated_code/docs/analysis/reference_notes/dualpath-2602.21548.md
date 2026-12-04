# DualPath — Breaking the Storage Bandwidth Bottleneck in Agentic LLM Inference

arXiv **2602.21548v2** · Wu, Chen, Zhong, … Xin Jin, Panpan Huang · 2026-02-25 ·
**[read: abstract 2026-09-02]** · **LOW RELEVANCE — cite only if disaggregation comes up**

| axis | answer |
|---|---|
| problem | In disaggregated prefill/decode, storage NICs on prefill engines saturate while decode NICs idle |
| mechanism | A second **storage-to-decode** load path, then RDMA to prefill, plus a global scheduler |
| tiers | "external storage" — **no SSD tier characterization**, not a multi-tier cache study |
| decision | **No fetch-vs-recompute.** It only optimises the loading path |
| result | 1.87× offline / 1.96× online throughput, in-house system, production agentic traces |
| code | not mentioned |
| bound | none |

**Verdict:** cluster-scale disaggregation, not our regime (single box, GPU→DRAM→SSD). It is another
instance of "make the load faster" rather than "decide whether to load", so it belongs with Cake in the
risk-7 pipelining family, but it is weaker for that purpose than Cake because it never claims the
decision is unnecessary.
