# LMCache forward citations — triage (2026-09-02, Semantic Scholar, 129 citing papers)

The instrument that should have been used first (memory: keyword search missed Cake for a year). Pulled 2026-09-02 ~20:30 from
`api.semanticscholar.org/graph/v1/paper/arXiv:2510.09665/citations`. Title-level tags: **ON** = on our axis (offload / tier / disk /
prefetch / warming / restore / characterization / adaptive / idle), **?** = ambiguous, **off** = compression, MoE, routing, energy, surveys, etc.
Abstracts were read for every ON paper not already held. Verdicts feed T40 and the top-10 replacement rule.

## Owed reads (verdict from the abstract)

| arXiv | title | verdict | why |
|---|---|---|---|
| 2608.17826 | Bounded-State Restoration: Decoupling Local Restore Capacity from External LLM S | **READ IN FULL** | restoration working set measured on the pinned upstream LMCache path -- a characterization of OUR system, like IMNS (C1/C9) |
| 2608.14624 | Learning Agent Execution for KV-Cache Management in Agentic Serving | **READ IN FULL (C3 axis)** | CacheScout: LEARNED online execution model driving eviction AND proactive prefetch on vLLM -- the nearest thing yet to a learned serving-side KV policy; C3 says 'none found' |
| 2608.13573 | A Year in LLM Serving: Workload Evolution, Caching and Load-Balancing | **abstract suffices; workload citation** | one-year production trace (Chutes) |
| 2606.21238 | Recency/Frequency Adaptive KV Caching for Large Language Model Serving | **abstract suffices** | recency/frequency adaptive eviction on vLLM, +12.6% TTFT synthetic, +2% real |
| 2606.16135 | SwiftCache: Efficient LLM Serving for Multi-turn Conversations with Heterogeneou | **abstract suffices** | SwiftCache: cross-model GPU-memory donation over NVLink to avoid PCIe reloads |
| 2606.16824 | CacheWise: Understanding Workloads and Optimizing KVCache Management for Efficie | **abstract suffices; workload citation** | CacheWise: coding-agent traces + eviction policy in vLLM |
| 2606.14779 | Unified KV Pooling to Accelerate Long-Context LLM Serving | **READ IN FULL** | SSD KV retrieval spends 84% of its time in the kernel filesystem; pooling across DRAM modules and SSDs (C1/C9, layout-vs-policy) |
| 2606.00866 | Idleness is Relative: Exploiting Tool-Call Idle Windows for Offloading in Agenti | **skim, C7-adjacent** | MORI: tool-call idle windows drive tier placement in agentic serving |
| 2605.22850 | ObjectCache: Layerwise Object-Storage Retrieval for KV Cache Reuse | **abstract suffices** | ObjectCache: KV on S3-compatible object storage, bandwidth-cap scheduler |
| 2604.26557 | Dual-Blade: Dual-Path NVMe-Direct KV-Cache Offloading for Edge LLM Inference | **READ IN FULL, top-10 candidate** | NVMe-direct vs page-cache dual path chosen at runtime on EDGE NVMe -- a runtime path decision on our substrate class; claims file-based designs thrash the page cache |
| 2604.25080 | CacheFlow: Efficient LLM Serving with 3D-Parallel KV Cache Restoration | **READ IN FULL, top-10 candidate** | 'restoration as a per-request tradeoff between recomputation and I/O' -> 3D-parallel overlap of both; the Cake line, newer (risk 7) |
| 2603.13358 | Not All Prefills Are Equal: PPD Disaggregation for Multi-turn LLM Serving | **abstract suffices** | PPD disaggregation for multi-turn; KV transfer congestion under load |
| 2601.19910 | Understanding Bottlenecks for Efficiently Serving LLM Inference With KV Offloadi | **abstract suffices; co-cite for C1** | offloading characterization: 99% of latency in transfers, GPU at 28% TDP (DRAM tier) |
| 2511.02230 | Continuum: Efficient and Robust Multi-Turn LLM Agent Scheduling with KV Cache Ti | **skim** | Continuum: KV TTL scheduling that weighs recompute-or-reload cost after eviction (agentic) |
| 2511.00868 | FlexiCache: Leveraging Temporal Stability of Attention Heads for Efficient KV Ca | **off-axis (head-level offloading)** | FlexiCache |

No arXiv id (find at source): **InKubeator** (ICC 2026, pre-warming in-memory KV from disk — our warming lane), **LLM-Prefetch** (explicit prefetching),
'Understanding and Optimizing KV-cache Management for Long-Context LLM Inference', 'Redefining AI Architecture with NAND Flash'.

## All 129, title-level

| tag | arXiv | year | venue | title | status |
|---|---|---|---|---|---|
| ON | - | 2026 | Proceedings of t | DualPath: Accelerating Agentic LLM Inference by Harvesting Disaggregated KV-Cache Storage I/O | HELD (top-10) |
| ON | - | 2026 | 2026 Internation | Characterizing Predictability–Latency Trade-offs of KV-Cache SSD Offloading in LMCache for LLM  | HELD (top-10) |
| ON | - | 2026 | ICC 2026 - IEEE  | InKubeator: Pre-warming In-Memory KV Caches from Disk for Elastic LLM Serving |  |
| ON | - | 2026 | International Sy | Redefining AI Architecture with NAND Flash |  |
| ON | - | 2026 | 2026 5th Interna | LLM-Prefetch: Accelerating Long-Context LLM Inference via Explicit Prefetching |  |
| ON | - | None |  | Understanding and Optimizing KV-cache Management for Long-Context LLM Inference A |  |
| ON | - | None |  | K AIROX : Adaptive GPU–CPU Hybrid LLM Inference via Online Neuron Balancing |  |
| ON | 2511.00413 | 2025 | arXiv.org | Tree Training: Accelerating Agentic LLMs Training via Shared Prefix Reuse |  |
| ON | 2511.00868 | 2025 | arXiv.org | FlexiCache: Leveraging Temporal Stability of Attention Heads for Efficient KV Cache Management |  |
| ON | 2511.01815 | 2025 | arXiv.org | KV Cache Transform Coding for Compact Storage in LLM Inference |  |
| ON | 2511.02230 | 2025 | arXiv.org | Continuum: Efficient and Robust Multi-Turn LLM Agent Scheduling with KV Cache Time-to-Live |  |
| ON | 2601.19910 | 2025 | arXiv.org | Understanding Bottlenecks for Efficiently Serving LLM Inference With KV Offloading |  |
| ON | 2603.08739 | 2026 | arXiv.org | Adaptive Multi-Objective Tiered Storage Configuration for KV Cache in LLM Service | held |
| ON | 2603.13358 | 2026 | arXiv.org | Not All Prefills Are Equal: PPD Disaggregation for Multi-turn LLM Serving |  |
| ON | 2603.23049 | 2026 | arXiv.org | PCR: A Prefetch-Enhanced Cache Reuse System for Low-Latency RAG Serving | held |
| ON | 2604.25080 | 2026 | arXiv.org | CacheFlow: Efficient LLM Serving with 3D-Parallel KV Cache Restoration |  |
| ON | 2604.26557 | 2026 | IEEE Internation | Dual-Blade: Dual-Path NVMe-Direct KV-Cache Offloading for Edge LLM Inference |  |
| ON | 2604.26837 | 2026 | arXiv.org | Unifying Sparse Attention with Hierarchical Memory for Scalable Long-Context LLM Serving |  |
| ON | 2604.26968 | 2026 | arXiv.org | Predictive Multi-Tier Memory Management for KV Cache in Large-Scale GPU Inference | held |
| ON | 2605.06472 | 2026 | arXiv.org | Efficient Serving for Dynamic Agent Workflows with Prediction-based KV-Cache Management | held |
| ON | 2605.22850 | 2026 | arXiv.org | ObjectCache: Layerwise Object-Storage Retrieval for KV Cache Reuse |  |
| ON | 2605.24022 | 2026 | arXiv.org | Adaptive KV Cache Reuse for Fast Long-Context LLM Serving | held |
| ON | 2605.26297 | 2026 | arXiv.org | Agentic AI Workload Characteristics |  |
| ON | 2606.00866 | 2026 | arXiv.org | Idleness is Relative: Exploiting Tool-Call Idle Windows for Offloading in Agentic Systems with  |  |
| ON | 2606.01065 | 2026 | arXiv.org | Leyline: KV Cache Directives for Agentic Inference |  |
| ON | 2606.01839 | 2026 | arXiv.org | Observation, Not Prediction: Conversation-Level Disaggregated Scheduling for Agentic Serving |  |
| ON | 2606.04908 | 2026 | arXiv.org | GNStor: Design of GPU-Native High-Performance Remote All-Flash Array |  |
| ON | 2606.14779 | 2026 | arXiv.org | Unified KV Pooling to Accelerate Long-Context LLM Serving |  |
| ON | 2606.16135 | 2026 | arXiv.org | SwiftCache: Efficient LLM Serving for Multi-turn Conversations with Heterogeneous KV Cache Shar |  |
| ON | 2606.16824 | 2026 | arXiv.org | CacheWise: Understanding Workloads and Optimizing KVCache Management for Efficiently Serving LL |  |
| ON | 2606.21238 | 2026 | arXiv.org | Recency/Frequency Adaptive KV Caching for Large Language Model Serving |  |
| ON | 2607.22648 | 2026 |  | PTStore (Prefix Tensor Store): Distributed Prefix Caching and Replication for High Throughput I |  |
| ON | 2608.11668 | 2026 |  | HBF Sucks? A Full-Stack Characterization of High-Bandwidth Flash for KV-Centric LLM Serving | held |
| ON | 2608.13573 | 2026 |  | A Year in LLM Serving: Workload Evolution, Caching and Load-Balancing |  |
| ON | 2608.14624 | 2026 |  | Learning Agent Execution for KV-Cache Management in Agentic Serving |  |
| ON | 2608.17826 | 2026 |  | Bounded-State Restoration: Decoupling Local Restore Capacity from External LLM State |  |
| ? | 2512.14946 | 2025 | arXiv.org | EVICPRESS: Joint KV-Cache Compression and Eviction for Efficient LLM Serving |  |
| ? | 2604.09562 | 2026 | arXiv.org | StreamServe: Adaptive Speculative Flows for Low-Latency Disaggregated LLM Serving |  |
| ? | 2606.01502 | 2026 | arXiv.org | Move the Query, Not the Cache: Characterizing Cross-Instance Latent Attention Redistribution Ac |  |
| ? | 2606.01725 | 2026 | arXiv.org | Characterization of Multi-Model Agentic AI Systems on General Tasks via Trace-Driven Simulation |  |
| ? | 2606.12556 | 2026 | arXiv.org | ITME: Inference Tiered Memory Expansion with Disaggregated CXL-Hybrid Memories |  |
| ? | 2606.21842 | 2026 | arXiv.org | Agent-Assisted Side-Channel Attacks on Non-Prefix KV Cache in RAG |  |
| ? | 2607.02574 | 2026 |  | From Tensor Buffer to Distributed Memory Hierarchy: A Survey of KV Cache Management for LLM Ser |  |
| ? | 2607.18141 | 2026 |  | A CXL Memory Rack for Multi-Turn LLM Serving | held |
| ? | 2607.27187 | 2026 |  | A Photonic-CXL Memory Appliance for Scalable KV Cache Management in LLM Inference |  |
| ? | 2608.00101 | 2026 |  | Agentic Coding in the Wild: Characterizing GitHub Copilot Traces at Production Scale |  |
| off | - | 2026 | IEEE Internet of | Co-Optimizing Request Scheduling and KV Caching for Edge LLM Serving |  |
| off | - | 2026 |  | ARK: Avoiding Routing Collisions for KV Cache Transfer in Disaggregated LLM Inference |  |
| off | - | 2026 | Proceedings of t | Memory as a First‑Class Resource in AI‑Factory Simulation |  |
| off | - | 2026 | Fall Joint Compu | UNAS: Urgency- and Fairness-Aware Scheduling for SLO-Oriented LLM Serving |  |
| off | - | 2026 | International Sy | PowerWeave: Unlocking Energy-Efficient ML on GPUs with OS-Level Spatial Power Management |  |
| off | - | 2026 | IEEE Circuits an | Al Compute Architecture and Evolution Trends [Feature] |  |
| off | - | 2026 | arXiv.org | Top-K Retrieval with Fixed-Size Linear-Attention Completion: Backbone- and KV-Format-Preserving |  |
| off | - | 2026 | IEEE Transaction | Power-Aware Orchestration for Geo-Distributed LLM Inference via Quantum Optimization |  |
| off | - | 2025 | arXiv.org | RAGBoost: Efficient Retrieval-Augmented Generation with Accuracy-Preserving Context Reuse |  |
| off | - | None |  | CodecFlow: Codec-Guided End-to-End Optimization for Streaming Video Analytics |  |
| off | - | None |  | OpenTela: Unifying Decentralized Computing Resources for Heterogeneous LLM Serving (Operational |  |
| off | - | None |  | End-to-End Modeling and Optimization of Multi-Stage LLM Serving Across the HW/SW Stack |  |
| off | - | None |  | Reimagining LLM Inference Infrastructure with Memory-Centric KV Cache Servers |  |
| off | 2508.21394 | 2025 | arXiv.org | AI Compute Architecture and Evolution Trends |  |
| off | 2509.02121 | 2025 | arXiv.org | Batch Query Processing and Optimization for Agentic Workflows |  |
| off | 2509.20241 | 2025 | Joule | Energy use of AI inference, efficiency pathways, and test-time scaling |  |
| off | 2510.12872 | 2025 | Advances in Neur | KVCOMM: Online Cross-context KV-cache Communication for Efficient LLM-based Multi-agent Systems |  |
| off | 2511.03475 | 2025 |  | ContextPilot: Fast Long-Context Inference via Context Reuse |  |
| off | 2511.12752 | 2025 | arXiv.org | Whose Narrative is it Anyway? A KV Cache Manipulation Attack |  |
| off | 2511.14510 | 2025 |  | LiteCache: A Query Similarity-Driven, GPU-Centric KVCache Subsystem for Efficient LLM Inference |  |
| off | 2512.03416 | 2025 | arXiv.org | TokenScale: Timely and Accurate Autoscaling for Disaggregated LLM Serving with Token Velocity |  |
| off | 2512.12615 | 2025 | arXiv.org | gpu_ext: Extensible OS Policies for GPUs via eBPF |  |
| off | 2512.16056 | 2025 |  | MultiPath Memory Access: Breaking Host-GPU Bandwidth Bottlenecks in LLM Services |  |
| off | 2512.16822 | 2025 | arXiv.org | MEPIC: Memory Efficient Position Independent Caching for LLM Serving |  |
| off | 2512.18337 | 2025 | arXiv.org | Towards Efficient Agents: A Co-Design of Inference Architecture and System |  |
| off | 2512.24637 | 2025 | arXiv.org | Towards Fully-fledged GPU Multitasking via Proactive Memory Scheduling |  |
| off | 2601.00397 | 2026 | arXiv.org | Revati: Transparent GPU-Free Time-Warp Emulation for LLM Serving |  |
| off | 2601.05109 | 2026 | arXiv.org | Nalar: An agent serving framework |  |
| off | 2601.06007 | 2026 | arXiv.org | Don't Break the Cache: An Evaluation of Prompt Caching for Long-Horizon Agentic Tasks |  |
| off | 2601.08670 | 2026 | Annual Meeting o | Parallel Context-of-Experts Decoding for Retrieval Augmented Generation |  |
| off | 2601.11822 | 2026 | arXiv.org | RAPID-Serve: Resource-efficient and Accelerated P/D Intra-GPU Disaggregation |  |
| off | 2601.12967 | 2026 | arXiv.org | Sutradhara: An Intelligent Orchestrator-Engine Co-design for Tool-based Agentic Inference |  |
| off | 2601.19139 | 2026 | arXiv.org | Native LLM and MLLM Inference at Scale on Apple Silicon |  |
| off | 2601.19311 | 2026 | arXiv.org | Balancing Sustainability And Performance: The Role Of Small-Scale Llms In Agentic Artificial In |  |
| off | 2602.10377 | 2026 | arXiv.org | Hardware Co-Design Scaling Laws via Roofline Modelling for On-Device LLMs |  |
| off | 2602.12029 | 2026 | arXiv.org | PrefillShare: A Shared Prefill Module for KV Reuse in Multi-LLM Disaggregated Serving |  |
| off | 2602.13692 | 2026 | arXiv.org | ThunderAgent: A Simple, Fast and Program-Aware Agentic Inference System |  |
| off | 2602.23036 | 2026 | IEEE Internation | LLMServingSim 2.0: A Unified Simulator for Heterogeneous and Disaggregated LLM Serving Infrastr |  |
| off | 2603.04428 | 2026 | arXiv.org | Agent Memory Below the Prompt: Persistent Q4 KV Cache for Multi-Agent LLM Inference on Edge Dev |  |
| off | 2603.04716 | 2026 | arXiv.org | SLO-Aware Compute Resource Allocation for Prefill-Decode Disaggregated LLM Inference |  |
| off | 2604.00368 | 2026 | arXiv.org | TENT: A Declarative Slice Spraying Engine for Performant and Resilient Data Movement in Disaggr |  |
| off | 2604.05438 | 2026 |  | Residual-Mass Accounting for Partial-KV Decoding |  |
| off | 2604.06036 | 2026 | arXiv.org | CodecSight: Leveraging Video Codec Signals for Efficient Streaming VLM Inference |  |
| off | 2604.13226 | 2026 | arXiv.org | KV Packet: Recomputation-Free Context-Independent KV Caching for LLMs |  |
| off | 2604.16682 | 2026 | arXiv.org | KAIROS: Stateful, Context-Aware Power-Efficient Agentic Inference Serving |  |
| off | 2604.24971 | 2026 | arXiv.org | PolyKV: A Shared Asymmetrically-Compressed KV Cache Pool for Multi-Agent LLM Inference |  |
| off | 2604.25899 | 2026 |  | Pythia: Exploiting Workflow Predictability for Efficient Agent-Native LLM Serving |  |
| off | 2605.06534 | 2026 | arXiv.org | ROSE: Rollout On Serving GPUs via Cooperative Elasticity for Agentic RL |  |
| off | 2605.07719 | 2026 | arXiv.org | An Efficient Hybrid Sparse Attention with CPU-GPU Parallelism for Long-Context Inference |  |
| off | 2605.09735 | 2026 | arXiv.org | KV-RM: Regularizing KV-Cache Movement for Static-Graph LLM Serving |  |
| off | 2605.13734 | 2026 | Proceedings of t | KVServe: Service-Aware KV Cache Compression for Communication-Efficient Disaggregated LLM Servi |  |
| off | 2605.17613 | 2026 | arXiv.org | VeriCache: Turning Lossy KV Cache into Lossless LLM Inference |  |
| off | 2605.19775 | 2026 | International Sy | Understanding Inference Scaling for LLMS: Bottlenecks, Trade-Offs, and Performance Principles |  |
| off | 2605.23914 | 2026 | arXiv.org | VineLM: Trie-Based Fine-Grained Control for Agentic Workflows |  |
| off | 2605.27494 | 2026 | arXiv.org | Grounded Cache Routing for Retrieval-Augmented Generation: When Is It Safe to Reuse an Answer? |  |
| off | 2605.27744 | 2026 | arXiv.org | A Policy-Driven Runtime Layer for Agentic LLM Serving |  |
| off | 2606.00050 | 2026 | arXiv.org | Grokers: Bottom-Up Inductive Comprehension and Write-Time Intelligence over Typed Knowledge Gra |  |
| off | 2606.00946 | 2026 | arXiv.org | Lodestar: An Online-Learning LLM Inference Router |  |
| off | 2606.03910 | 2026 | arXiv.org | NetKV: Network-Aware Decode Instance Selection for Disaggregated LLM Inference |  |
| off | 2606.05875 | 2026 | arXiv.org | QCFuse: Query-Aware Cache Fusion via Compressed View for Efficient RAG Serving |  |
| off | 2606.09441 | 2026 | arXiv.org | SIFT: Selective-Index For Fast Compute of RAG Prefill by Exploiting Attention Invariance | held |
| off | 2606.11690 | 2026 | arXiv.org | Beyond Per-Token Pricing: A Concurrency-Aware Methodology for LLM Infrastructure Cost Estimatio |  |
| off | 2606.13126 | 2026 | arXiv.org | MiniPIC: Flexible Position-Independent Caching in <100LOC |  |
| off | 2606.16352 | 2026 | arXiv.org | Communication-Efficient Verifiable Attention for LLM Inference |  |
| off | 2606.17059 | 2026 | arXiv.org | Towards Distributed Inference of LLMs on a P2P Network |  |
| off | 2606.21633 | 2026 | arXiv.org | HERALD: High-Throughput Block Diffusion LLM Serving via CPU-GPU Cooperative KV Cache Retrieval |  |
| off | 2606.22983 | 2026 | arXiv.org | LiveServe: Interaction-Aware Serving for Real-Time Omni-Modal LLMs |  |
| off | 2606.24506 | 2026 | arXiv.org | CrossPool: Efficient Multi-LLM Serving for Cold MoE Models through KV-Cache and Weight Disaggre |  |
| off | 2606.29708 | 2026 | arXiv.org | Demystifying the Design Space and Best Practices for Heterogeneous LLM Inference and Serving |  |
| off | 2606.31519 | 2026 | arXiv.org | RaBitQCache: Rotated Binary Quantization for KVCache in Long Context LLM Inference |  |
| off | 2607.00151 | 2026 |  | SmoothAgent: Efficient Long-Horizon LLM-Based Agent Serving with Lookahead Context Engineering |  |
| off | 2607.01831 | 2026 |  | Lynx: Progressive Speculative Quantization for accelerating KV Transfer in Long-Context Inferen |  |
| off | 2607.08057 | 2026 | Annual Meeting o | Towards Efficient Large Language Model Serving: A Survey on System-Aware KV Cache Optimization |  |
| off | 2607.17181 | 2026 |  | Talaria: Session-Aware Serverless Serving of Hundred-Billion-Parameter LLMs |  |
| off | 2607.22578 | 2026 |  | HeraSys: Collaborative Serving of Multiple LLM Workflows via Fine-Grained End-to-End Optimizati |  |
| off | 2607.26633 | 2026 |  | NELSSA: A GPU-PNM Heterogeneous System for Mixed-Length LLM Serving via Length-based Request Pl |  |
| off | 2607.27090 | 2026 |  | InferScale: GPU-Native KV Injection for Personalized LLM Serving |  |
| off | 2608.01526 | 2026 |  | An Internet for the KV Cache: Rethinking Classical Infrastructure Boundaries in the LLM Inferen |  |
| off | 2608.01891 | 2026 |  | Energy-Efficient LLM Serving via Disaggregated Attention--FFN and Flexible Frequency Scaling |  |
| off | 2608.06007 | 2026 |  | TensorCast: The Missing Tensor Management Layer in Large Language Model Infrastructure |  |
| off | 2608.06557 | 2026 |  | Cascade: Exploiting SLO-Aware latency budget for fair and high goodput LLM inference serving |  |
| off | 2608.15303 | 2026 |  | Divergent-Convergent Reasoning: Scaling Test-Time Compute through Structured Solution Synthesis |  |
| off | 2608.23834 | 2026 |  | Minima-KV: Retention-Preserving KV Cache Compression with Mixed-Format Paged Attention |  |
