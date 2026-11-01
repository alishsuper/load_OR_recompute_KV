# The PI's proposal — what our KV work is an instance of (project context, not related work)

**Files** `Some Related Thinking from A Proposal that PI Shared with Me.pdf` (3 pp, the summary) and
`Unified_Distributed_Tensor_Runtime.pdf` (13 pp, **a bilingual zh/en slide deck of the same proposal**
— image-only PDF, read visually). **[read: both, in full]**

**The proposal:** *"Building a Flexible and Scalable Distributed ML Runtime — A Unified Tensor
Architecture to Break LLM Scaling Bottlenecks."* A distributed tensor runtime with a programming
language (**DAFT**) for expressing ML flexibly and a controller for running it across a cluster.
Framing: current ML systems are stuck in a "rigidity trap" — tightly coupled to one parallelism
strategy (TP or DP), static, unable to adapt to run-time events like load imbalance or failures, and
notably **unable to serve mixed training+inference workloads such as reinforcement learning**.

**Our summary note says it plainly:** *"The scope of the proposal is much wider than we are thinking …
It does not just consider KV cache as we plan to do."*

## The part that is ours

The proposal's **Core Engine I: Unified Distributed Tensor Memory Manager** asks for exactly our
subsystem, one level of generality up:

- *"**Pluggable memory hierarchy.** The system will support a pluggable memory hierarchy with layers
  including **GPU DRAM, host CPU memory, and NVMe storage** among others … The system will
  automatically generate a schedule for data transfers across memory tiers at run time. For compiled
  execution, the system can further hide data movement overheads by applying optimizations such as
  **prefetching**."*
- *"**Online scheduling and adaptation.** … The scheduler must reason about distributed memory
  availability, **bandwidth availability**, and task dependencies, all with only partial knowledge of
  the computation graph."*
- Challenge stated: *"Many use cases demand specialized memory management. The system must be
  extensible enough to incorporate these optimizations without hard-coding them into the core
  infrastructure. We plan to support this via **pluggable memory tiers and caching policies**."*

**So the PI's runtime needs a caching policy for a GPU/DRAM/NVMe hierarchy, chosen online under
partial knowledge, with bandwidth-aware prefetching — and explicitly wants those policies pluggable
rather than hard-coded. That is a one-sentence description of our contribution.**

## Why this is worth acting on

1. **It gives our work a home in the PI's framing.** Our fetch-vs-recompute rule and idle-gated
   warming are *one pluggable caching policy* for the pluggable hierarchy, and our measured ceiling is
   the evidence for how much such a policy can be worth. Pitching it that way costs nothing and lands
   the work inside the proposal's Core Engine I rather than beside it.
2. **It explains the "background" PDFs in this folder.** Alpa, Beyond Data and Model Parallelism,
   MGPUSim, TrioSim, Maya, Towards ML System Extensibility are the proposal's context — parallelism
   strategies and simulators — not KV-cache related work. See `background-infra.md`.
3. **Note the RL sentence.** The proposal names RL workloads as the motivating *hard case for the
   runtime* (mixing training and inference), which is a different thing from using RL as a *policy*
   inside the cache. Worth keeping these straight when discussing the advisor's "prove RL can't work"
   goal — the proposal's interest in RL is as a workload, not as a controller.
4. **Rematerialization is in the proposal's vocabulary already.** It lists "eviction and
   re-computation" as a memory-saving family (citing Checkmate, PagedAttention) and describes
   distributed "re-materialize before use … re-shard after". Our recompute-instead-of-fetch decision
   is the inference-side, tier-crossing member of that family — a framing the PI will already accept.
