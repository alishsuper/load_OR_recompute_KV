# The GPU-only eviction / compression line — consolidated note

Eight papers in `reference_papers/` belong to one line: **drop or shrink tokens inside a single
sequence's KV cache, on the GPU, to fit long contexts.** None has a storage tier, none decides
fetch-vs-recompute, all are lossy. They matter to us for exactly one reason — they are the control
group for the advisor's question, *why doesn't a learned policy work in our setting?*

| paper | file | idea | source-verified result |
|---|---|---|---|
| **H2O** (2306.14048) | `[18]` | "Heavy Hitters": a small set of tokens carries most attention value; retain a balance of recent + H2 tokens. **Formulates eviction as a dynamic submodular problem and proves a theoretical guarantee** | at **20% heavy hitters**: up to **29×/29×/3×** throughput over DeepSpeed Zero-Inference / HF Accelerate / FlexGen (OPT-6.7B, OPT-30B); **1.9×** lower latency at equal batch. Code released |
| **StreamingLLM** (2309.17453, **ICLR'24**) | `[20]` | **attention sinks** — initial tokens absorb attention mass *"even if they are not semantically important"*; keep sinks + rolling window. Adding a dedicated sink token at pre-training helps further | stable LM to **4M+ tokens** (Llama-2, MPT, Falcon, Pythia); **22.2× over the sliding-window *recomputation* baseline**. Code released |
| **SnapKV** (2404.14469) | `[19]` | each head attends to consistent prompt features; that pattern is readable from an **observation window at the end of the prompt**; compress per head by clustered important positions. Fine-tuning-free | **3.6×** generation speed, **8.2×** memory efficiency at 16K input; **380K** context on one A100-80GB; 16 long-sequence datasets |
| **LOOK-M** (2406.18139) | `[17]` | multimodal: during prefill the model *"prioritizes more textual attention over image features"* → a **text-prior** compression, plus **KV-merging** compensation to limit image-context loss | up to **80%** KV cache reduction, **1.5×** faster decoding |
| **LaProx** (2605.07234) | `[14]` | reframes eviction as an **output-aware, layer-wise matrix-multiplication approximation**; models the interaction of attention maps with projected value states; first **globally comparable** (model-wide, not head-wise) importance score | performance at **5%** of the cache; up to **2× less accuracy loss** at extreme compression; 19 datasets (LongBench, NIAH) |
| **AnDPro** (27280, anon.) | `[15]` | scores tokens by projection onto an **"Anchor Direction"** — the direction of the pre-eviction output — in value space | **96.07%** of full-cache accuracy at a **3.44%** budget; −46.0% budget vs prior SOTA; 16 LongBench datasets |
| **VASE** (2606.03928) | `[22]` | for **reasoning models**: protect abnormally large-magnitude value states, and inject **stochasticity** for cache diversity | beats the strongest eviction baseline by **>4%** at 4× compression; beats SOTA *selection* at equal sparsity; Qwen3; supports FlashAttention-2 |
| **ChunkAttention** (2402.15220) | `[26]` | prefix-aware attention kernel: chunked K/V in a **prefix tree**, two-phase partition, shared across multi-tenant requests | kernel-level; the structural ancestor of radix-tree prefix caching |

## What this line tells us — the argument the advisor asked for

The advisor wants **proof** that RL/learned policy cannot work for our problem, not an assertion.
This line, read together with SAE-Cache and KVP, supplies the structural version of that argument:

**Learned token-importance works here because a quality gradient exists.** AnDPro at 3.44% budget,
LaProx at 5%, VASE at 4× compression — every one of these gets its signal from *how much the output
changes*, a dense, differentiable, per-token quantity available offline. That is why supervised and
RL-style scoring is productive in this line, and KVP (`[13]`, per-head RL agents) is the pure case.

**Our setting has no such gradient.** The KV we fetch is bit-identical to the KV we would recompute.
Output is invariant to the decision. The *only* signal is latency, which is (i) scalar, (ii) noisy —
our own capture noise floor is ±2–2.5 pp — (iii) delayed, and (iv) contaminated by queueing from
other requests. That is the argument to write down: **not "RL is bad" but "the reward channel that
makes learned eviction work is definitionally absent from a lossless tier decision, and the only
channel left has a measured noise floor comparable to the effect size."** VASE is the nicest
supporting detail — it finds that *adding stochasticity helps* in the lossy setting, which is the
opposite of what a latency-only objective can tolerate.

Two of these also carry usable facts:
- **VASE**: a small fraction of value states have abnormally large magnitudes and evicting them causes
  "catastrophic failure where models enter repetitive reasoning loops" — good evidence that lossy
  methods have failure modes lossless tiering structurally cannot have.
- The I/O survey's framing for this whole line: eviction's failure mode is *"not degradation but
  amnesia."*

**Citation posture:** cite H2O, StreamingLLM, SnapKV as the established line (one sentence, one
citation cluster). Cite AnDPro/LaProx/VASE only if a reviewer asks whether the line has moved on —
it has, and none of the movement is toward our problem.

---

# ADDENDUM — full read from source, 2026-08-27

All eight are now read from their own PDFs; the table above carries source-verified numbers. Three
things the full read added:

**1. H2O has a theoretical guarantee, and that sharpens the RL argument rather than weakening it.**
H2O *"formulate[s] the KV cache eviction as a **dynamic submodular problem** and prove[s] (under mild
assumptions) a theoretical guarantee."* So the eviction problem is not merely empirically tractable —
it has **exploitable structure** (submodularity → greedy approximation bounds). Our fetch-or-recompute
decision under congestion has no comparable structure established, and the honest version of the
advisor's argument is now three-part, not one:
  - *reward channel*: eviction has a dense per-token quality gradient; ours has a scalar, delayed,
    contended latency signal with a ±2–2.5 pp noise floor;
  - *problem structure*: eviction is submodular with proven greedy bounds (H2O); tier admission with a
    recompute alternative allows **negative** item value, which breaks the standard submodular setup;
  - *counterfactual availability*: eviction can be scored offline against recorded attention (KVP does
    exactly this); our decision changes the queue, so counterfactuals need a live A/B.

**2. Two of them use a "recomputation baseline" as the thing to beat** — StreamingLLM's 22.2× is
explicitly *over sliding-window recomputation*, and H2O's comparators include FlexGen. The
recompute-as-baseline framing is standard in this line; what is absent everywhere is recompute as a
**runtime choice**.

**3. SnapKV's observation window is the mechanism KVDrive repurposed.** SnapKV reads importance from
the last 16–64 prompt tokens' attention; KVDrive uses the same signal to decide **HBM/DRAM/SSD
placement** instead of deletion (see `kvdrive-2605.18071.md`). That is the one bridge in the corpus
from this GPU-only line into tiering, and it is worth a sentence — it shows the line's signal *can*
be repurposed for placement, which is the obvious "why not learn the fetch decision too?" question a
reviewer will ask. The answer is that placement is still not a **cost** decision: KVDrive never
compares against recomputing.
