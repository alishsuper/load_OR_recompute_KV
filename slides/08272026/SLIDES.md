# Deck — meeting of 2026-08-27, 12:00

**Numbers source:** `docs/meetings/meeting_2026-08-31.md` (the brief, current as of 08-26 21:00).
Where anything here and the brief disagree, **the brief wins.** Every figure below is drawn
from substrate v4.1.

*Note: the brief's filename says 08-31; it is the live status document and is current to
tonight. Nothing in this deck depends on which date the file is named after.*

**Three rules for this deck, from the handoff:**

1. The mechanism slide says **unidentified, five candidates eliminated, hunt over**. Do not soften it.
2. **Claim 2 SURVIVED overnight and got stronger.** `trough_v8` first appeared to falsify it,
   but that pair used a stale baseline; the same-day control `belady_rec_v8b` reversed it —
   warming **costs 2,442 ms ± 155, t = +15.8**, nearly 3× Era 7's 863 ms. Claim 2's Llama leg is
   now on a clean same-day pair.
3. **Every TTFT number is spoken with its throughput twin.** 12–14% throughput → 59–64% TTFT
   is one effect amplified ~5× by the closed loop. A slide with only the TTFT half is the one
   a reviewer catches.

**Arc:** setup (1–2) → why RL doesn't work (3–6) → what we improve and how (7–11) →
novelty (12) → what lands when (13).

---

## 1 · The story in one line

*No figure. Say it, then move.*

> We set out to learn the cache policy with RL. Before building the agent we priced the
> decision it would be making, and it turned out to be worth about 45 milliseconds. So we
> went looking for where the time actually was — and found that the tier itself can be a
> **tax** or a **subsidy** depending on one architectural property of the model. That gave us
> a method, and the method improves LMCache.

Three questions this talk answers: **why RL doesn't work here**, **what we're improving and
how**, and **what is actually ours** against the related work.

---

## 1b · The neighbourhood

**Figure:** `png/00_related_intro.png`

> Before anything else, here is the field. Every one of these is a **multi-tier KV cache** —
> a system where a block of cache can live on the GPU, in DRAM, or on disk — except the last.
>
> Two of them are peer-reviewed and recent. **IMPRESS**, at FAST last year, loads only the KVs
> it judges important, and it measured something worth knowing: SSD-to-GPU transfer is 51–98%
> of time-to-first-token, so a disk hit often does not pay for itself. **MTDS** has three load
> policies, and one of them declines to fetch at all when it estimates the transfer will cost
> more than recomputing.
>
> Then the systems that just fetch: **KVDrive**, **LMCache** — LMCache being the one people
> actually deploy. **HCache** trades I/O against compute but fixes that choice at design time.
> **CacheTune** searches for a recompute ratio, offline, before serving starts.
>
> **KVP** is the odd one out and I've included it deliberately. It is single-tier, GPU only —
> but it is **the only paper in this whole area that trains a policy**. And its own future-work
> section names multi-tier as the open question.
>
> Two columns to notice. **Lossless** — three of these change the model's output to get their
> win. And **code** — only LMCache can actually be run.

*Placement note: this slide is written for an introductory audience. For the 08-31 meeting it can
move to sit beside slide 12, or be dropped in favour of `10_related_work`, which is the same
landscape sorted by decision point and includes our position.*

---

## 2 · The setup

**Figure:** `png/01_setup.png`

> One logical cache — the KV cache, which is saved prefill work — physically spread across
> three memories. When the GPU fills, blocks overflow down; when they're needed again they're
> fetched back, or the GPU recomputes them from scratch.
>
> Two models. **Identical block geometry** — 4,096 GPU blocks, 8,320 in DRAM, 51,200 on SSD,
> both models, same numbers. Identical 4,800-request RAG workload, same request sequence.
> The only thing that differs is what a block **weighs**: Llama uses multi-head attention and
> a block is 8.39 MB; Qwen uses grouped-query attention and a block is 0.92 MB. **9.1× apart.**


**If asked:** vLLM 0.26 on 2× RTX 3090, closed loop at 8 concurrent, every pair checked by an
automated pairing gate (alignment, error census, stall census, traversal divergence).

**If asked why the two models run at different TP:** Llama is TP=2 (16 GiB of KV per worker
beside its weights is a full 24 GB card); Qwen fits on one GPU, so its headline arms are TP=1.
**We tested that this is not the explanation** — the worry is that Llama's prefill is ~2× cheaper
across two GPUs, making its fetches look correspondingly worse. A Qwen TP=2 pair moved the tier
value **+1,434 → +1,376 ms, a 4% change** (ledger, 08-26 05:30). Rejected as a candidate mechanism.

---

## 2b · What we're serving

**Figure:** `png/01b_workload.png`

> Every request is a question plus the two Wikipedia articles retrieved to answer it.
> **Documents first, question last** — that ordering is deliberate, and it is the whole reason
> a cache exists here.
>
> Different questions keep pulling the same articles. When they do, the two prompts start with
> **identical tokens**, and that prefix was already computed for an earlier request. Reusing it
> instead of recomputing it is a cache hit. **78% of all tokens in the run are reuse** — so the
> tier gets exercised hard, which is what makes the rest of this talk measurable.
>
> And look at the shape: **6,762 tokens in, 16 out.** This workload is prefill-dominated by
> construction. That is why every number in this talk is time-to-first-token.

**If asked:** 4,800 requests, corpus of 200 articles, retrieval by MiniLM embedding similarity,
top-2 per question. Retrieved documents are sorted into a canonical order — if one request built
`[doc7][doc3]` and another `[doc3][doc7]` they would diverge at token 0 and share nothing, so the
sort is load-bearing, not cosmetic. The same request sequence runs on both models, retokenized
per model (`hiloc4800` / `hiloc4800L`) so token counts are correct in each tokenizer.

**If asked whether the result depends on this workload:** every arm in the deck runs this one
workload. Reuse ratio sets *how often* the tier is exercised; claim 1 is about the **sign** of a
tier hit, which is per-hit. That is an argument, not a measurement — a lower-reuse sweep is
generated but unrun.

---

## 2c · How it fits together

**Figure:** `png/01c_architecture.png`

> A request is a question plus its two retrieved articles — about 6,800 tokens. It goes to
> the GPU, because **prefill runs on the GPU and KV has to be on the GPU to be used.**
>
> But the GPU only holds 65,536 tokens of KV — roughly **ten of these prompts**. So KV spills
> down: to CPU memory over **PCIe**, and from there to SSD over **NVMe**. Three levels, two
> links, and the links are the part that matters.
>
> Now the whole project in one sentence. When a request needs KV that has spilled down, there
> are exactly two ways to get it. **Fetch** — carry it back up the links. Or **recompute** —
> throw it away and redo the prefill on the GPU.
>
> Every system I know of always fetches. We measured which one is actually cheaper, and the
> answer is not the same for both models.

**If asked about the software:** stock vLLM 0.26 end to end — its scheduler, its GPU cache, its
OffloadingConnector. We add a benchmark client and three hooks: the eviction policy, the bounded
SSD tier, and the congestion gate on the read path. We did not build the serving path.

**If asked what broke:** two upstream defects fixed at source — an async tier lookup that forced
~29 timeouts per request, **each discarding a real hit**, and an unbounded store queue behind the
600 s stalls. Both carry regression tests. That is substrate v4.1, the validity layer, not a
contribution.

---

## 3 · What we set out to build

**Figure:** `png/02_rl_plan.png`

> The plan was the obvious one. Every serving stack ships a frozen, hand-written eviction
> rule — vLLM ships LRU. Replace it with a small learned policy, trained in a closed loop:
> serve, measure the real time to first token, price the reward in milliseconds rather than
> hit rate, train, deploy.
>
> It was a reasonable plan. The reward is real latency, not a proxy. The policy only moves
> blocks between levels, so answers never change.
>
> But before building the agent we asked one question: **how much is this decision worth to a
> policy that plays it perfectly?**

---

## 4 · Price the decision before you build the agent

**Figure:** `png/03_five_lanes.png`

> A multi-tier cache makes five decisions. For each one we computed an oracle bound — what
> perfect knowledge of the future would win — and then asked what a one-line rule already gets.
> This costs CPU-hours. Building the agent first costs GPU-weeks.
>
> **Eviction** — the decision RL was actually pointed at. Ceiling 749 ms on Llama, 270 on Qwen,
> both measured live. **Prefetch selection** — perfect foresight, first-come and *random* all
> tie within ±60 ms. **Prefetch timing** — we ran a live clairvoyant arm that knows the entire
> future arrival schedule: **+202 ms ± 200, t=1.0.** Zero. The one-line rule, the oracle and
> doing nothing at all are indistinguishable from each other.
> **Store admission** — the only lane with real room, and it's 6.8 points.
>
> **Three** of the five leave a learner nothing — and lanes 2 and 3 are the strongest closures
> here, because a **live oracle ties a trivial policy**: perfect foresight ties *random*, and the
> clairvoyant arm ties a one-line rule. **Lane 1 is narrower than we used to say.** Its ceiling is
> 749 ms and KVP's own recipe nets +45 ms against a +100 ms bar — that closes **KVP**, not every
> learner, and leaves **704 ms unclaimed by anything we tested**. **Lane 5 is in a different
> currency**: 6.8 pp of *writes*, not seconds; its latency value is bounded near zero because the
> store leg is off the critical path — the bypass arm spends **more** time storing (2,088 s vs
> 1,218 s) and is still faster.
>
> And the fifth — **fetch or recompute** — is where the value is, and we only measured its ceiling
> on **08-27**: a per-request oracle is worth **1,769 ms** over the best constant, our
> hand-written gate captures **665 ms — 38%**, and **1,105 ms remains (t=16.0)**, unclaimed by any
> policy, learned or otherwise. That residual is **larger than lane 1's entire ceiling**.
>
> ⚠️ **Do not say "we priced every lane and a learner has nothing to win."** We priced four and,
> until yesterday, *asserted* the fifth. The honest line is: four lanes measured and closed;
> the fifth has a ceiling we just measured, a rule that takes 38% of it, and the rest is future
> work. That is a better story anyway — we found the lane holding the value and built the first
> rule for it.
>
> It is worth seconds per request, and almost nobody asks it. **Every system we can run fetches every hit**
> — vLLM's OffloadingConnector, LMCache, PCR, Tutti, Mooncake, KVDrive, all verified. **One
> prior system does ask: MTDS**, peer-reviewed, whose Policy #3 declines to fetch when estimated
> transfer time exceeds recompute. Say that before anyone else does — and then say why it does
> not reach our regime: their condition is **never met in our workload** (fetching is 5.9×
> cheaper than recompute here, κ = 0.169) and the tier still costs seconds. See slide 12.

**If challenged on the ceilings:** Belady is optimal for misses, so it is a true bound, not an
estimate. Llama's was measured live on a matched v4.1 pair, +749 ms ± 208, t=3.6, gate-passed.

**Why an oracle bound is meaningful here at all — this is the load-bearing point.** Our problem
is **lossless**: a wrong placement costs a reload, never a worse answer. So total achievable
value is capped at the oracle's miss reduction times the cost per miss, and that cap is
measurable. In a *lossy* cache there is no such cap — quality keeps degrading as the budget
shrinks, which is exactly the unbounded gradient a learner needs. **That is the whole reason RL
works for KVP and not for us**, and it is a property of the problem, not of the algorithm.

**Do not say "more information makes it worse."** An earlier v3 result showed foresight losing
to the one-bit rule by 1,090 ms. It did **not reproduce** on v4.1 — it was a substrate artifact,
retracted in the ledger on 08-24. The surviving claim is the weaker and safer one: foresight is
worth **nothing**, not that it is harmful.

---

## 5 · We ran the learning recipe anyway

**Figure:** `png/04_rl_verdict.png`

> A labmate pushed back with the KVP paper — Apple, ICML 2026, learned KV eviction. So we
> ported KVP's actual recipe: Plackett–Luce ranking, Gumbel-sort sampling, REINFORCE with an
> RLOO baseline. Ran it on both models.
>
> Imitating the oracle captured 21% on Llama and 27–30% on Qwen. **Then RL added nothing on top
> of imitation, on either model.** Priced against the live ceiling: **+45 ms on Llama, +20 on
> Qwen**, against a **+100 ms bar we pre-registered before the ceilings were known.**
>
> KVP's own future-work section names our setting as an open question. We answered it by
> measurement, and the answer is no.

**Why KVP works and this doesn't:** KVP is lossy — it deletes tokens, and the reward is output
quality, which gives a real gradient that steepens as the budget shrinks. Ours is lossless: a
wrong choice costs a reload, not an answer. The signal is latency only, and its total size is
bounded by the oracle.

---

## 6 · The verdict on RL — and the bridge

*No figure. This is the pivot; say it slowly.*

> **This is a result about the problem, not a failure of the method.** We did not fail to train
> a good agent. We measured that a good agent has nowhere to go.
>
> And note what it is *not* saying. It is not saying these decisions don't matter for latency —
> it is saying that in every lane, the gap between a trivial rule and a perfect one is too small
> to be worth learning. Policy value turns out to sit **downstream** of something in the data
> path: warming's only product is tier hits, so warming can only pay where tier hits are worth
> having.
>
> Which is exactly the thing we hadn't questioned. So: **is a tier hit worth having?**

> 🔑 **Deliver this as a hinge, not a summary.** The pricing is not the finding — it is the
> **instrument that pointed at row 4**. If anyone asks "so the RL contribution is that RL
> doesn't work?", the answer is one sentence — *we priced it so nobody else has to* — and then
> go straight to slide 7. Do not defend the negative result; it is not the paper.
>
> This matters because nobody else has run it. A web search on 08-26 found **no RL or trained
> policy in any multi-tier KV cache.** The nearest are statistical, not learned: Bayesian Beta
> priors (arXiv 2604.26968), an online Markov counter (CacheScout, 2608.14624), MTDS's predicted
> hit probability. The one RL paper, KVP, is single-tier and **names multi-tier as its own future
> work.** So the honest framing is: *we ran the experiment the field hasn't run, and the answer
> is negative — which is why we spent the rest of the time on the data path.*

> ⚠️ **Do not extend this slide.** `trough_v8` is running tonight and can change the warming
> numbers. This sentence is phrased so it survives either outcome — the claim being made here
> is directional, not numerical.

---

## 7 · One knob. Both signs.

**Figure:** `png/05_crossover.png`

> One knob: switch SSD reads off, so a hit that would have been fetched gets recomputed instead.
> Same code, same workload, same request sequence, both models.
>
> **On Llama, removing the tier made it 35.4% faster** — 10.92 down to 7.05 seconds, t=21.
> The tier was a tax. **On Qwen, removing the tier made it 31.2% slower** — the tier was a
> subsidy, t=−48.
>
> Say both halves every time: **the tier costs Llama 12–14% of throughput and pays Qwen 29.5%.**
> TTFT and throughput here are one effect, amplified about five times by the closed loop. A
> reviewer reproducing this at moderate load will measure the 12–14%, not the seconds.
>
> Every multi-tier system we can actually run fetches every hit unconditionally. **One of these
> two deployments is always wrong.**
>
> One paper does decide — **MTDS**, peer-reviewed 2025, three-tier — and it decides **per
> request**, by comparing an estimated transfer time against an estimated recompute time. Say
> this before anyone finds it. It is prior art for the phenomenon, and it makes our result
> sharper, not weaker: they attribute the problem to **edge bandwidth**; we show the sign flips
> between two models **on the same hardware**, which makes it architectural.

**We are not an outlier — we are the axis.** Qwen agrees with HCache, CacheTune, LMCache and
Mooncake, who all report tiers helping. Llama agrees with vLLM issue #22605's independent ~10%
report. MHA vs GQA straddles the line.

---

## 8 · A tier hit pays one request and bills everyone else

**Figure:** `png/06_median_vs_tail.png`

> Why can a tier be a tax? Because a hit is not free to the system, only to the request that
> gets it. Switching the SSD tier on moves the **median 1.77 seconds faster** — the request
> that hits genuinely skips a prefill. And it moves the **95th percentile 33.9 seconds slower**,
> because everyone queued behind it waits on the same transfer path.
>
> That is a negative externality, and its size scales with bytes per token.
>
> The asymmetry that makes it work this way: **loads sit on the critical path, stores do not.**
> A request waits for its KV before prefill; an offload blocks nobody. Llama pulls 1,311 MB per
> request over PCIe; Qwen pulls 133.

**The counter-intuitive part, if asked:** *aggregate* transfer time actually favours the tier arm
(1,761 s vs 2,158 s — bypassing reads causes more store churn). Only the **critical-path leg**
explains the sign. On Llama, tier-on adds 473 s of critical-path load time = 39% of its
1,208 s wall-clock slowdown.

---

## 9 · Mechanism: UNIDENTIFIED

**Figure:** `png/07_mechanism.png`

> Here is the part I want to be precise about, because it changed **last night at 20:51**.
>
> Bytes predict **which side** a deployment lands on. They do **not** explain the **magnitude**.
> We have eliminated four candidates, each tested on its own leg with a verified dose:
> disk I/O explains 0.8%; recompute throughput 4%; queueing amplification 5× of a 42.8× effect;
> and last night, **critical-path PCIe bytes — an 8× dose that landed at a verified 7.08× moved
> the tier's value by 8%**. We pre-registered −2,966 ms. We observed +1,316. The falsifier tripped.
>
> What the null shows is sharper than a confirmation would have been. **70 ms per request of
> verified transfer costs Qwen 151 ms of TTFT. The same ~99 ms costs Llama 4,238 ms.** Same code,
> same tier, same instrument. 2.2× versus 42.8×. **Transfer overlaps with compute on one model
> and not the other.**
>
> One candidate was left, and it is the only one no test had addressed. **Every elimination above
> was single-factor** — TP was varied on small blocks, bytes at TP=1. At TP=2 both workers must
> hold their KV shards before the batch proceeds, a barrier absent at TP=1 that would defeat
> exactly the overlap Qwen enjoys. If it were an interaction, every single-factor test would come
> back null exactly as these did.
>
> **It ran overnight and it is REJECTED.** The 2×2 is complete, the dose verified at 7.66× at
> TP=2, and the fourth cell landed at **+1,361 ms — dead centre** of the +1,300..+1,450 band the
> other three occupy. The whole grid spans **118 ms** while doubling parallelism *and*
> multiplying verified transfer time sevenfold. **Five candidates eliminated, each pre-registered.
> By the terms written before the arm ran, we stop looking.**

| cell | tier value | t |
|---|---|---|
| TP=1, 1× | +1,434 ± 30 | 48.3 |
| TP=1, 8× | +1,316 ± 31 | 42.0 |
| TP=2, 1× | +1,376 ± 26 | 52.2 |
| **TP=2, 8×** | **+1,361 ± 28** | 48.9 |

> **So the honest position is: the mechanism is unidentified and we have stopped hunting it.**
> Five candidates ruled out on their correct legs, each against a falsifier written first, is
> itself the contribution — those are useful negatives for anyone else chasing this.

**Be precise about what runs, because the obvious design is not the one we chose.** The 2×2 is
**within Qwen**: TP × an 8× PCIe dose, three cells banked (+1,434 / +1,316 / tier-pays) and the
fourth — TP=2 with the dose — is the runner. **We are not running Llama at TP=1.** Llama at TP=1
cannot hold a 16 GiB KV cache beside 13.5 GB of weights on a 24 GB card, so it would need the
GPU cache shrunk — varying two things at once, which is the exact capacity confound that voided
the first disk sweep. It would also be 4 arms and ~16 h instead of 2 arms and ~4 h.

**Pre-registered before either arm ran:** the three banked cells sit at +1,300 to +1,450 ms; a
fourth cell inside that band is a null, outside it is the interaction. **Falsifier: still paying
> +1,000 ms rejects the interaction, and then we report five eliminated candidates, no
identified mechanism, and stop looking.**

> ⚠️ **Never say "the mechanism is bytes."** Say: *bytes predict the side, the magnitude is
> unidentified, and we ran out of candidates.* The measurement in claim 1 is untouched and
> era-clean; it is the **explanation** that is open.

**A fifth candidate, closed the night before this meeting, for free.** MTDS reports empirically
that load time grows *non-linearly, slow-then-fast* while recompute grows linearly. If true, Llama
could sit past the knee and Qwen before it — a big asymmetry from a small byte ratio, and the one
shape no dose test could catch, because a dose scales magnitude, not position on a curve. We
tested it offline against 93 banked arms, no GPU: **Qwen fits one line, `3.20 ms + 0.0738 ms/MB`,
R² = 0.9678 over 32 arms**, and ms/MB *falls* slightly with size — the fixed-overhead signature,
the opposite of a knee. Cross-model, ms/MB is flat to 10% over a 9.2× size range. **Scope it when
you say it:** the counter times transfer execution, not the requesting sequence's wait, so this
closes the execution leg and says nothing about queueing. Llama is formally inconclusive
within-model (no two banked arms differ 2× in mean transfer size).

**Also worth stating:** one of our own falsifications was itself retracted on 08-26 — the disk
dose was read as killing the byte-rate rule, and re-deriving it from the transfer counters showed
it had moved CPU→GPU by only 1.04×. The sweep's real result (disk I/O is not the bottleneck)
stands; the falsification did not. That is in the ledger.

---

## 10 · The method: gate the fetch, keep the tier

**Figure:** `png/08_gate.png`

> The prescription is not "switch tiering off". It's **congestion-gated fetch**: when a tier hit
> is available, look at how many bytes are in flight right now. Quiet — take it, the hit is
> nearly free. Backed up — recompute the prefill instead, and spend GPU we have rather than
> queue we don't.
>
> One local signal. Decided per hit, not a config knob set once at deploy time. Fully lossless —
> recompute returns the same KV, bit for bit. And it's nearly free to implement: a per-tier gate
> on the read path.
>
> The signal validates itself. **It fires 1.5 times per request on Llama and 0.03 times per
> request on Qwen.** Nobody told it which model it was running on.
>
> And before anyone asks it — **we are not the first to decide.** MTDS, peer-reviewed 2025,
> three-tier, chooses fetch-vs-recompute **per request, at prefill, from an estimated transfer
> time.** We choose **per hit, at serving time, from measured bytes.** That is not a cosmetic
> difference: our own 8× PCIe dose, verified landing at 7.08×, moved the tier's value by 8% —
> **bytes do not predict the magnitude, so an estimate of exactly that form mispredicts here.**

**Why this belongs on the method slide and not only in related work.** Anyone who knows MTDS is
thinking it while you draw the diagram, not two slides later. Conceding at the moment of claim
makes the granularity choice part of the method's definition; conceding late makes it look like
damage control. It also sets up slide 12, which then only has to add the architecture point.

---

## 11 · It beats both static extremes — and it improves SOTA

**Figure:** `png/09_gate_results.png`

> On our stack, Llama at saturation: gated at **6.18 s** beats never-fetch (6.85), no-tiers
> (6.67) and always-fetch (11.09). **+667 ms over the best static configuration, t=9.5.** Its
> median beats even always-fetch, because that arm's own congestion was delaying the very
> requests receiving hits.
>
> Then we installed the same rule inside **LMCache** — the SOTA multi-tier KV cache — in their
> own `LocalDiskBackend`, on their own vLLM. **Their disk tier costs 190 ms on MHA**, same sign
> as ours on a different codebase. **Our gate recovers 557 ms, t=6.8.** And critically,
> **gated-disk beats having no disk at all by 367 ms, t=14.1** — the gate keeps the tier's
> capacity benefit while removing its tail cost. Hence: **keep the tier, gate the fetch.**
>
> Now the scope, and I want to give it before anyone asks. **The gate pays where the transfer
> path congests and costs where it does not.** At 74% utilisation in open loop it's 164 ms
> *worse* — the cleanest gate in the project, zero divergence. On Qwen it's 128 ms worse, and it
> fires 0.03×/request there, so the signal is behaving correctly. **The gate is enabled by the
> byte-rate rule, not run unconditionally.**

**Withdrawn, say it before being asked:** the vs-always-fetch figure of +4,913 ms is withdrawn as
a headline. The open-loop re-measure revealed the load dependence. +667 ms and +557 ms stand,
scoped to saturation.

**LMCache disclosures:** n=1,000 not 4,800 (their disk tier needs ~730 MB/request; the full
workload would demand ~3.5 TB), LMCache 0.5.3 on its own vLLM 0.27.1, no compiled `c_ops` — all
in-pair comparisons only, never against our 0.26 arms.

---

## 12 · Where we sit

**Figure:** `png/10_related_work.png`

> Comparators are **multi-tier KV caches only** — systems where a block can live on GPU, in
> DRAM, or on disk. Sorted by one question: **when is fetch-vs-recompute decided?**
>
> vLLM's OffloadingConnector, LMCache, PCR, Tutti, Mooncake, KVDrive: **never** — every hit is
> fetched. HCache: at design time. **CacheTune is our nearest neighbour** and must be cited
> prominently — it is multi-tier and it does balance compute against data movement. But its
> recompute ratio is fixed by a single offline calibration pass, it's **lossy** at 94.8% of
> generation quality, and it never decides at hit time on runtime congestion. We're at the far
> end: per hit, from live congestion, fully lossless.
>
> **What we never claim:** the fetch-vs-recompute tradeoff is known — vLLM's own preemption does
> it, HCache builds a design on it, the vLLM docs state the caveat. Throttling I/O under
> congestion is decades old in storage and networking. None of that is ours.
>
> **What is ours, narrowly:** the crossover measured live on both sides with one knob; the
> decomposition that a tier hit buys median and sells tail; a per-hit lossless gate that beats
> both static extremes and improves a deployed system; and the demonstration that policy value
> is downstream of the asymmetry.

**MTDS is the nearest prior art and must be conceded first — read at source 08-26.** *Multi-tier
dynamic storage of KV cache*, Springer *Complex & Intelligent Systems*, 2025. Three-tier
GPU→DRAM→SSD, four A10s, PCIe Gen4, peer-reviewed. Its **Policy #3 "No Load"** fires *"if the
transfer time for the match exceeds the recomputation time"*, and it states plainly that
*"limited data transfer bandwidth at the edge may lead to excessive loading latency, offsetting
the intended performance gains."* **So "nobody decides fetch-vs-recompute" is false and must
come out of the talk.**

What survives, and it is defensible: MTDS decides **per incoming request at prefill**, from
request metadata, using an **estimated** transfer time. We decide **per hit at serving time**
from **measured** in-flight bytes. That distinction is not cosmetic — our own PCIe dose test
falsified exactly this class of estimator: an 8× verified byte dose moved the tier's value 8%,
so a transfer-time formula built on bytes mispredicts the magnitude on our stack. **Their
framing is also different**: they attribute the loss to edge bandwidth; we show the sign flips
between two models on identical hardware, which makes it architectural rather than a
deployment limitation.

**Two facts about MTDS to have ready.** First, **no code** — the paper releases its datasets
(ShareGPT, a Wikipedia random set) but no repository, so like CacheTune and KVDrive it is prior
art we cite and cannot run. LMCache remains the only comparator we can empirically engage, and
notably **MTDS baselines against LMCache too**, which independently validates it as the right
target.

Second, and this is the one to say out loud: **MTDS evaluates GPT-2, Llama-2-7B, Llama-3-8B and
Qwen-3-14B — MHA and GQA, side by side, on one machine — and never compares their
architectures.** The paper does not state which attention variant any model uses. They attribute
the loading cost to edge bandwidth throughout. **The crossover was sitting in their own results
and nobody looked at it.** That is the cleanest defence claim 1 has, and it is stronger stated
as an observation about the field than as a criticism of them.

**The second prior-art line — same treatment.** *Predictive Multi-Tier Memory Management* (arXiv 2604.26968) already computes KV
bytes/token per attention architecture and states the spread as **8–57×** — the same variable we
measure. It uses it for **tier sizing**. It never asks whether a hit is worth fetching, never
studies fetch-vs-recompute, and reports monotonic throughput gains with no case of a tier
hurting. **So never claim novelty on "MHA and GQA differ in bytes/token" — that is published.**
Our claim is that this known variable **flips the sign of a tier's value**, which nobody has
connected. Volunteer this before being asked; it is a stronger position than being caught in it.

**Excluded on purpose:** KVP, H2O, SnapKV, KIVI, PEEK, SAE-Cache. They change *what is kept in
GPU*, not *where KV lives across tiers*, so a "miss" is not the same event. Related work,
never a baseline. (PEEK reports 7.9× TTFT on vLLM with public code — **we never claim a TTFT win
over PEEK**; different problem.)

---

## 13 · What lands when

*No figure.*

| | when | what it decided |
|---|---|---|
| **TP × bytes interaction** | **DONE 08-27 07:00 — REJECTED** | Fourth cell +1,361 ± 28, dead centre of the +1,300..+1,450 band; whole 2×2 spans 118 ms. Dose verified 7.66× at TP=2. **Fifth null; the mechanism hunt is over.** |
| **`trough_v8` + control** | **DONE 08-27 02:18 — claim 2 SURVIVES** | First read appeared to falsify it against a stale baseline. The same-day control `belady_rec_v8b` reversed it: warming **costs 2,442 ms ± 155, t=+15.8**, ~3× Era 7's 863 ms. |
| ⚠️ **`bypass_v8b`** | **running, ~14:30 today** | **Claim 1's headline is UNVERIFIED.** `belady_rec_v4` re-ran on 08-27 and came back **3,710 ms faster** with no code change — the arms behind −4,238 ms are 14 h apart, both within 26 h of the 08-23 power outage. This re-derives it on two same-day arms. |
| `l_pcie2` / `l_pcie2_byp` | keep banked, twin ~12:00 | Risk 5 — is claim 1 a property of *this* PCIe link? Also the first keep-vs-bypass GPU-stall comparison |
| gate load sweep | ~22:00 today | Claim 3's utilisation threshold — where the gate crosses from cost to benefit |
| analytical model | writing week | Whether the byte-rate rule travels to hardware we don't own |
| **MTDS** | **DONE 08-26 22:5x — read at source, and it narrows us** | It *does* decide fetch-vs-recompute (Policy #3), on three tiers, peer-reviewed. Claim 1's phenomenon is prior art; claim 3's differentiator narrows to per-hit-from-measurement vs per-request-from-estimate. Its access control is offload *priority across GPUs* keyed on predicted hit probability — **not** a congestion gate on the read path. Figures 5 and 10 updated. |
| **Kareto** (arXiv 2603.08739) | DONE 08-26 — no conflict | Offline Pareto tier *configuration*; no fetch-vs-recompute, no bytes/token, no tier-hurts case. |
| **Load-time non-linearity** | **DONE 08-26 23:30 — LINEAR** | Qwen fits `3.20 ms + 0.0738 ms/MB`, R² = 0.9678 over 32 arms; ms/MB falls with size (0.879), the opposite of a knee. Execution leg only. `tools/analyze_load_linearity.py`, 26 tests. Llama inconclusive within-model. |
| **CacheScout** (arXiv 2608.14624) | writing week | Has a gate, and measures that ungating it costs **22%** — but it gates *background warmup* competing for **GPU**, not fetch-on-hit competing for the **transfer path**. Cite it; it independently corroborates our idle-gating result. Word claim 3 as gating *the fetch*, never "gating" generally. |
| eLLM, KVServe, KVDrive, HCache, CacheGen, Mooncake reads · vLLM + LMCache issue-tracker search | writing week | Novelty closure. A prior "offloading hurts TTFT" report would narrow our claim to the quantified cross-architecture version. |

**⚠️ THE ONE THING TO SAY ABOUT CLAIM 1's NUMBER.** Do not quote −4,238 ms as settled today.
Overnight we re-ran its keep arm's exact config and got **7.392 s against the banked 11.088 s** —
a **3,710 ms drift (t=−17.7)** with no serving-path commits in between. The timing points at the
08-23 power outage: that arm was banked **+8 h** from recovery, its partner **+22 h**, and an
unclean power loss degrades SSD and filesystem I/O for days. Banked data cannot tell whether both
arms drifted together (headline stands) or only the keep arm did (headline inflated ~8×).
`bypass_v8b` settles it at ~14:30, with the decision rule written first: **a new tier value more
than 1 s from −4,238 means the paper quotes the new number and the old is retracted.**

Say it as: *the cross-model **sign** is solid and same-day — MHA costs, GQA pays. The **magnitude**
is being re-derived this afternoon.* That is a stronger position than being asked about it.

---

## Backup — numbers to have loaded

| | |
|---|---|
| Llama tier off | +3,865 ms ± 184, −35.4% TTFT, t=21.0, gate PASS ⚠️ magnitude under re-derivation |
| Qwen tier off | −1,434 ms ± 30, +31.2% TTFT, t=−48.3, gate PASS |
| Llama no-tiers vs all-tiers | +4,427 ms ± 199, t=22.2 |
| Per-tier, Llama SSD | p50 −1.77 s, p95 **+33.9 s** |
| Per-tier, Llama DRAM | p50 −0.37 s, mean +187 ms |
| Gate vs never-fetch | +667 ms, t=9.5 (same-day pair, unaffected by the drift) |
| Gate at 74% util (open loop) | **−164 ms ± 22, t=−7.3, PASS, 0.0 min divergence** |
| Gate on Qwen | −128 ms, t=−7.6 |
| LMCache disk tier | +190 ms ± 79, t=2.4 |
| LMCache + our gate | +557 ms ± 82, t=6.8 |
| LMCache gated vs no disk | +367 ms ± 26, t=14.1 |
| PCIe dose | 8× dose, 7.08× verified; +1,434 → +1,316 ms, t=42.0 |
| Load dependence | −4,238 ms at conc=8, −845 ms at conc=2, t=−18.1 |
| Llama Belady ceiling | +749 ms ± 208, t=3.6, gate-passed |
| Qwen Belady ceiling | ≤270 ms |
| KVP recipe, priced | +45 ms (Llama) / +20 ms (Qwen) vs +100 ms bar |
| PCR | reproduced 1.87×; its eviction ≡ LRU |

**Validity, one line if asked:** substrate v4.1 — vLLM's async tier-lookup forced ~29 timeouts per
request (each discarding a real hit) and its store queue was unbounded (the 600 s stalls). Both
fixed at source with regression tests. Zero stalls, zero assertions, hit==load exact on every arm
since. Three gate FAIL/WARNs are disclosed rather than hidden, all from the same cause: a
treatment that changes throughput makes the faster arm outrun the baseline's clock in a closed
loop, so traversal divergence grows *with* the effect size.
