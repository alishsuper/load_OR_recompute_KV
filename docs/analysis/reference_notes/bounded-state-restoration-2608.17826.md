# Bounded-State Restoration: Decoupling Local Restore Capacity from External LLM State (arXiv 2608.17826, Aug 2026)

Zixuan Li — China Academy of Railway Sciences (single author; AI-assisted, repository-anchored evidence) ·
`reference_papers/bounded-state-restoration-2608.17826.pdf` (16 pp) · **[read: full text 2026-09-02; quotes grepped]** ·
**pinned upstream LMCache + vLLM**, DeepSeek-V4-Flash TP=2 on two DGX Spark, Mooncake remote store over 100 Gb/s RDMA, local SSD
as the lower tier

> ### A capacity-contract paper about LMCache's own restore path: the upstream "whole-plan" path stages the entire hit in host
> memory before installing it (peak L1 = the whole selected state), and its filesystem adapter loaded objects serially. BSR
> bounds the staging to W chunks. No decision, one request at a time. Two facts about the incumbent's path are what we keep.

| axis | answer |
|---|---|
| the resource | *restoration working set* (RWS): peak local staging live while external state is made executable; distinct from retention capacity and execution headroom |
| upstream measurement | whole-plan LMCache: 32K / 128K / 256K prefixes (1.956 / 7.823 / 15.646 GiB per rank) first succeed at 2 / 8 / 16 GiB L1 — **peak staging tracks the whole hit** |
| protocol | probe-only lookup (knowledge without residency) → windowed install of ≤ W chunks (RWS = O(W); measured exactly W × 16,408,576 B/rank) → request-level commit (fail-closed: any invalid rank/group collapses the advertised prefix to zero; fallback *"lower valid tier or deterministic recomputation"*; force-local marker prevents re-faulting) |
| results | external state 1.956 → 31.277 GiB/rank with RWS fixed at 500.75 MiB/rank (63.96×); Mooncake restore TTFT 2.17 → 16.41 s from 32K to 524K (latency still grows with state) |
| the SSD finding | *"The filesystem adapter originally loaded objects serially"*; a within-window load-concurrency knob (1 → 4) *"reduces restore TTFT from 43.1 to 17.6 seconds"* at 512K, RWS unchanged — *"restoration capacity and restore throughput can be controlled separately"* |
| concurrency | *"serializes bounded restores with a dedicated lock"*; a global admission budget is future work |
| decision | none. Claims: *"We make no 'first' claim."* |

## What it means for us
- **C9 / the LMCache-path witnesses**: third published deficiency of LMCache's disk path — (i) buffered I/O with the page cache
  in play (IMNS; our R5 log), (ii) 84 % of retrieval time above the device (Unified KV Pooling), (iii) **serial object loads**
  (BSR). Each inflates the price of a fetch on the path our numbers are measured on; none touches the decision.
- **Meeting point 3 (request-lifecycle walkthrough)**: the whole-hit staging fact — LMCache's default restore needs host memory
  equal to the hit before install — belongs in the walkthrough's memory-footprint step. Verify against 0.5.4 before quoting it
  as current.
- **Fallback-to-recompute exists in LMCache's ecosystem only as a failure path**, not a cost decision — supports the gap sentence.

**Verdict for the ten:** not admitted (capacity protocol, single request, no decision). Recorded in `_considered`. Co-cite on C9.
