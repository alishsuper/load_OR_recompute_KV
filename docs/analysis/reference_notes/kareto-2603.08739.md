# Kareto — Adaptive Multi-Objective Tiered Storage Configuration (arXiv 2603.08739, 02/2026)

**File** `2603.08739v1-Adaptive Multi-Objective Tiered Storage Configuration.pdf` ·
Zheng, Wang et al., **Zhejiang University + Alibaba Group** (19 authors incl. Feifei Li) ·
**[read: abstract, §1 intro]**

| axis | answer |
|---|---|
| question asked | **how much capacity to provision at each tier** (GPU HBM / host DRAM / disk) — a *configuration* problem, not a runtime policy |
| method | high-fidelity end-to-end **simulator** + diminishing-return-guided pruning to approximate a Pareto frontier over (cost, throughput, latency); plus a fine-grained adaptive tuner for per-group eviction |
| tiers | GPU HBM + DRAM + disk |
| decides fetch-vs-recompute? | no |
| evidence type | **simulation over production traces**, not measured serving |
| headline | vs a fixed 1024 GB DRAM setup: +9.3% throughput, **or** −58.3% latency, **or** −20.2% cost, under the respective objective |
| code | not stated |

**The one sentence we want from it:** *"Simply expanding storage does not always yield performance
gains; beyond a certain point, storage cost can outweigh computation savings, leading to inefficient
resource utilization."* — an economic statement of the same diminishing-return shape our ceiling
measures, from an Alibaba production-trace study. Good supporting citation; not a competitor.

**Relation to us:** orthogonal axis (sizing vs policy) and orthogonal evidence type (simulated vs
measured). It also usefully lists the systems it considers state of practice — vLLM, SGLang,
Mooncake, LMCache, MemServe — and characterizes them all as focusing on "cache replacement policies
for a fixed capacity". That framing supports our §7 target list.

**Lead:** **MemServe** — cited as a peer of Mooncake/LMCache, not in reference_papers.

---

# ADDENDUM — full read, 2026-08-27

Position unchanged (sizing, not policy; simulated, not measured). Two things to keep:

- **They prove the problem has no closed form.** *"a Pareto optimization problem, demonstrating its
  lack of closed-form solutions and non-convexity, necessitating simulation-based optimization"* —
  the objective functions are *"non-analytic and exhibit complex variable coupling."* Useful support
  for why an analytical rule (MTDS's `V/B_w`) is the wrong tool for tier decisions, from an Alibaba
  production-trace study.
- **Their evidence type is the weakness to name.** A *"high-fidelity, end-to-end simulator that
  replays historical traces"* — every number is simulated. When we contrast measured-vs-modelled,
  Kareto and the I/O survey (§8.1, below) are both on the modelled side.
