# 2026-09-03 internal meeting — the talk, one paragraph per slide

*Ten slides, three parts. The room asked on 08-31 for three things: reproduce LMCache, show
exactly how we improve it, and explain how vLLM is used so the manipulation of a request can be
followed. Slides 1–5 are the explanation, 6–7 the motivation in LMCache's own words, 8–10 the
field and our difference. No result of ours is on the deck; B1 is the backup if someone asks.*

## Part 1 — what LMCache is (slides 1–5)

**1 · Why keep the KV cache at all?** Start from the request, not the system. TTFT is mostly
prefill. The same prompt three times: first seen, every token prefilled; seen again with its KV
still on the GPU, only the new tokens prefilled — that is vLLM's own prefix cache, GPU memory only;
seen again with its KV *outside* the GPU, and now the KV has to be brought back first — the amber
bar. Two facts under it: the GPU holds about ten of these prompts, and a token weighs 512 KiB on
Llama-2 (so one prompt is 3.3 GiB of I/O). *Say the footer:* reuse pays only if bringing the KV
back is cheaper than computing it again — the whole talk is about the amber bar.

**2 · What LMCache is.** A layer between the engine and the storage. Left, the engine (vLLM or
SGLang) with its scheduler and its GPU pages; middle, LMCache's four parts — the connector the
engine talks to, the cache engine that keeps KV in 256-token chunks keyed by a hash of the tokens,
one storage backend per tier, and a control API for operators; right, the tiers below the GPU:
DRAM, local disk, remote. Two uses: context caching across queries and engines, and prefill–decode
disaggregation. It is open source, from Tensormesh and the University of Chicago.

**3 · One request through vLLM and LMCache.** *This is the slide the professors asked for.* Walk
the six steps with the numbered arrows: the prompt arrives at the scheduler (a separate EngineCore
process) · the scheduler asks the connector how many of these tokens it already has —
`get_num_new_matched_tokens`, every step until the request is admitted · LMCache hashes the prompt
in 256-token chunks and looks each up DRAM → disk → remote · the connector answers N tokens, or
None meaning "ask me again later", which puts the request back in the queue while its KV loads ·
the hit chunks are copied into the GPU pages layer by layer while the GPU prefills only the new
tokens · after compute the new KV is stored down. *Land it on the footer:* TTFT is decided at
step 4 — every hit token is one vLLM does not prefill, **if** its KV arrives faster than the
prefill would have run. vLLM never touches a tier itself; everything goes through those seven
functions — which is also why our change later is small.

**4 · What makes LMCache fast.** Their three contributions, one card each. Batched movement:
vLLM's own offloading moves KV a 16-token page at a time, one CUDA copy each; LMCache gathers a
256-token chunk first — their Table 5 says 400 vs 88 Gbps from CPU memory. Overlap: load layer
i+1 under the compute of layer i, and prefetch a queued request's KV during its queue wait; 1.46×.
The standard connector: seven functions are the whole contract, so vLLM can change under it.
*Say the footer:* all three make loading faster; whether to load is not one of the three.

**5 · What the paper measures — and the tier it does not.** The headline is real: 8× H100,
500 GB of DRAM, 1.9–8.1× smaller TTFT at QPS 1, up to 15× throughput. Then the right column:
GPU measured, DRAM measured, the remote store measured once at 15 Gbps — which is SSD-class
bandwidth, between our two drives — and the **local SSD not measured at all**. Be fair with the
bottom band: in production their users *do* win by loading from a ~1 GB/s object store (22–32%),
and truncation halves hit rates. The point is not that loading loses; it is that where the tier is
slow, their own paper stops saying "always load".

## Part 2 — our motivation, in their words (slides 6–7)

**6 · LMCache's own sensitivity study.** The chart is a schematic of their Figure 15 — say so.
Prefill on a B200 grows faster than linearly with context; loading grows linearly at a slope set
by bandwidth. At 32 Gbps loading only wins past 256K tokens; below that, loading is the slower
choice. Then read the two sentences: §8.4, "adaptive decisions between KV cache loading and
prefilling need to be made"; §8.7, "loading should be adaptive … only when the context length
surpasses the crossover point". Third card: what they built for it — nothing. The connector can
say "not now" (return None, requeue); it cannot say "never mind, prefill it". Checked at the repo
yesterday: v0.5.5rc3 has no adaptive loading and no way to decline a hit. *Footer:* the system we
build on names the decision, measures where it flips, and leaves it unbuilt.

**7 · What we want to build.** The missing branch. On a hit in the disk tier: is fetching
cheaper than recomputing *right now* — from bytes already in flight on the disk path, the drive's
current read rate, this hit's size, the prefill speed. Yes: report the hit, LMCache loads it as
today. No: report a miss *for now*; vLLM prefills those tokens and the KV stays on disk untouched
— lossless either way. In vLLM terms the only thing that changes is the connector's answer to
`get_num_new_matched_tokens`; inside LMCache it is one branch in the disk backend's lookup. Three
versions in order: a fixed cap, an adaptive cap that follows the measured drive, and a learner on
top of the rule that is kept only if it beats the rule alone. *Footer:* per hit, at serving time,
from a measurement — not once per request from a formula in size and bandwidth (that sentence is
the difference from MTDS, next slide).

## Part 3 — who has been here, and what we do differently (slides 8–10)

**8 · The three closest works** — the top three of our ranked list, ranked by closeness to the
decision, not by fame. **Cake** (ICML'25) is built on LMCache + vLLM and asks our question in its
title, then never answers it: it computes and loads at the same time from both ends and meets in
the middle; when the sequence is short it loses to compute-only, and its own future work is "fall
back to a single-resource mode" — our rule. Its disk is a delay simulator. **MTDS** is the one
work that declines a hit — Full / Partial / No Load — but from a per-request estimate, bytes over
nominal bandwidth, on the DRAM→GPU hop; the SSD never enters its cost model, and the same hit gets
the same answer on a quiet path and a jammed one. **IMPRESS** (FAST'25) publishes the effect —
"reusing them does not always reduce TTFT", SSD I/O is 51–98% of TTFT — and answers with a diet:
load fewer tokens, lossy, measured single-stream on a pre-warmed cache. None of the three ships
code.

**9 · What we do differently.** Read the matrix by column: *decides?* — only MTDS and us; *signal*
— an estimate versus a measurement; *the tier it prices* — a real SSD under load, inside LMCache's
own disk backend, versus DRAM (LMCache, MTDS), a simulated link (Cake), a pre-warmed SSD (IMPRESS);
lossless everywhere but IMPRESS; public code only LMCache's, which is what we build on. Then the
two things none of them has: a rule that adapts to the drive it runs on, and a bound — a
clairvoyant gate — so we can say how much of the possible gain the rule captures. *Footer:* we do
not make loading faster; we ask, per hit, whether to load at all, on the tier where the answer
flips.

**10 · How we get there.** Five steps: reproduce LMCache on our box on both models · install the
decision in their disk backend (about twenty lines; nothing else changes) · make the rule adaptive
· learn on top of the rule, kept only if it wins · price every version against always-fetch,
never-fetch and the clairvoyant gate. What we report: TTFT mean and tail, per model, per drive
state, with the fail condition written before each run. What we do not do: make loading faster,
change what KV is served, or claim a speed-up before the control has run beside it. SGLang only if
the vLLM result asks for it.

## If asked

- *"Have you actually run LMCache?"* — **B1**: steps 1 and 2 have run once with the fixed rule,
  three 1,000-request arms in one session on their disk tier; the numbers on it are computed from
  the result files. Say the scope out loud: a portability check on LMCache 0.5.3, not a headline;
  steps 3–5 have not run on LMCache.
- *"Why not just make the disk faster / pipeline it?"* — slide 4's footer: that is what LMCache
  already does, and we keep all of it. The decision is on top of it, not instead of it.
- *"Isn't MTDS the same idea?"* — slide 7's footer versus slide 8: once per request from an
  estimate on the DRAM hop, against per hit from a measurement on the disk hop. The same hit gets
  the same answer from MTDS whether the path is quiet or jammed.
- *"Why RL / why not RL?"* — slide 7 and 10: the rule is the deliverable; a learner is kept only
  if it beats the rule alone. Both outcomes are results.
- *"Where exactly in the code?"* — slide 7 right: the connector's answer to
  `get_num_new_matched_tokens`; inside LMCache, one branch in the disk backend's lookup
  (`LocalDiskBackend.contains` → report a miss while the in-flight bytes are over the cap).
