# Improving LMCache's TTFT by pricing its two decisions in-run — a methodology proposal

*Draft 2026-09-14, written at the professors' request after the Monday meeting: the method as reasoning from the
published literature, not as an experimental report. Our own measurements appear only in §7, boxed and labelled as
preliminary evidence, so the reader can separate the argument from the numbers.*

## 1. The problem, in the incumbent's own words

LMCache (Cheng et al., arXiv 2510.09665) is the deployment standard for KV-cache reuse beyond GPU memory: it keeps KV
chunks in CPU memory and on disk and loads them back on a prefix hit. Its own paper identifies a decision it does not
make. §8.4: *"the loading delay may even surpass the prefill delay, particularly when the input context is short or
model is small … Thus, adaptive decisions between KV cache loading and prefilling need to be made when KV cache resides
in a remote storage server."* §8.7 measures the crossover — at 32 Gbps, loading beats prefill only above 256K tokens —
and concludes: *"LMCACHE's KV cache loading should be adaptive: under low bandwidth, loading should be enabled only
when the context length surpasses the crossover point where loading becomes faster than prefilling."* As shipped
(0.5.4 and 0.5.5, checked at source 09-20), LMCache loads every hit and stores after every prefill by default. Its one way to decline a
hit is a static token count (`min_retrieve_tokens`, since v0.3.14, off by default) that knows nothing about the tier.

So the system has exactly two decisions on the TTFT path and takes neither:

1. **Fetch or recompute** — on a hit, load the chunk from the tier or recompute it on the GPU.
2. **Store or not** — after prefill, write the new KV to the tier or discard it.

The proposal is a method for taking both, with no tuned constants, from quantities the serving system can measure
while it runs; and a statement of where a learned policy can and cannot improve on that.

## 2. What the literature already has

| work | decides fetch-vs-recompute? | on what signal | tier | code |
|---|---|---|---|---|
| LMCache (2510.09665) §8.4/§8.7 | names it; ships one static knob (`min_retrieve_tokens`: skip the load below a token count; default off) and no rule that looks at the tier | a constant token count; the paper recommends context length at a fixed bandwidth | CPU + disk + remote | yes |
| py-kvcache (arXiv 2609.11744, Sep 2026) | yes — declines a DRAM/SSD hit below a break-even prefix LENGTH; its code (not its paper) adds a load / defer / decline planner | an **offline calibration** per node and model (*"Nothing is measured or fitted while serving"*); the planner uses a modelled queue and GPU backlog | GPU + DRAM + real enterprise NVMe, idle and read-dominated | yes |
| MTDS (Complex & Intell. Syst. 12:104, 2026) | yes — Policy #3 *No Load* when *"the transfer time for the match exceeds the recomputation time"* | nominal PCIe bandwidth, `bytes / B_w` vs recompute (Eq. 9) | GPU+DRAM+SSD; the loader prices the DRAM→GPU hop | no |
| Cake (ICML 2025) / CacheFlow (2604.25080) | no — they **split** each fetch between compute and I/O and never withhold it | analytical: harmonic-mean optimum under a known link; CacheFlow adds batch-level I/O allocation | emulated link, no device | no |
| IMPRESS (FAST'25) | yes, lossily — drops tokens to shrink the load | importance scores | SSD | — |
| FairCache (TPDS 2026) | no — schedules **which tenant** runs next and **which block** is evicted; loads every hit | a Combined Price Index with an I/O coefficient γ *"obtain[ed] … via one-time offline profiling"*, γ ≈ 0.07 α | host memory | yes |
| Flashield / CacheLib / Baleen (flash caching) | store side: admit by predicted reuse | reuse prediction | flash | partly |
| NVIDIA Dynamo KVBM (default since 2025-10) / SGLang HiCache (option) | store side: write a KV block to disk only on its second sighting, *"to extend SSD lifespan"* | a sighting count ≥ 2 | DRAM → SSD | yes |

Two observations organise the table. **(a)** Every rule that decides prices the tier from something fixed before serving — a
token count (LMCache's knob), a nominal bandwidth (MTDS), a profiled coefficient (FairCache), a known link (Cake/CacheFlow), a
break-even calibrated offline (py-kvcache, whose unpublished-in-paper planner adds a *modelled* queue). None reads the rate the
device is delivering now. py-kvcache says why that matters in its own discussion: *"A static threshold based only on prefix
length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing."* **(b)** On the
store side, second-sighting admission is shipped practice (Dynamo, HiCache), adopted for drive endurance, and py-kvcache withholds
a store below its static break-even. Nobody conditions the write on the *measured* price of reading it back, and nobody reports
what the stored bytes were causally worth; flash-cache admission assumes a miss must be fetched, which is false for KV.

## 3. Why a constant price cannot decide on a real tier

Write the two sides for a request of `L` tokens whose KV is `b` bytes per token, on a tier delivering `B` bytes/s:

    t_load(L)      = t_setup + (Q_ahead + L·b) / B
    t_recompute(L) = c₁·L + c₂·L²

`c₁` is the engine's prefill cost per token, `c₂` the attention term that only matters at very long contexts,
`t_setup` the fixed cost of a load (file open, object deserialisation, RPC), `Q_ahead` the bytes already queued on the
tier ahead of this request. Load iff `t_load < t_recompute`.

Every published rule is a special case. LMCache §8.7 and MTDS take `t_setup = 0`, `Q_ahead = 0`, `B` fixed; at RAG
lengths (`c₂L² ≪ c₁L`) the tokens then **cancel** and the rule collapses to `b / B ≥ c₁` — a per-(model, device)
constant that returns the same answer for every request in a run. The crossover LMCache measured is real, but it
lives in the long-context regime where `c₂L²` binds, over a link whose bandwidth really is fixed. On a local disk tier
none of that holds: `B` is whatever the queue leaves after the store stream and the other loads, and it moves
within a run by a factor of five. A rule with a constant `B` therefore selects always-fetch or never-fetch for the
whole deployment and cannot be right for both halves of the run.

Two measurements bound the other terms (T104, 15,000 completed loads read from LMCache's own per-load lines). The fixed cost
`t_setup` is 0.2–0.8 ms, so the length below which a load cannot win is at most 11 tokens — under the 256-token chunk that is the
smallest hit the system can serve. And the several hundred milliseconds in a Llama load that do not scale with its bytes are a wait,
not a setup cost: +1,078 ms where every KV block is written, +270 ms where writes are admitted sparingly. Length does re-enter, in
the direction the professors expected and by a small amount — a two-document hit beats recompute 56 % of the time against 50 % for
one document — which is the `c₂` term beginning to show. Where prompts run to tens of thousands of tokens on an idle drive, as in
py-kvcache's study, that term dominates and the crossover really is a length (6,203 tokens for their 4B model). At our lengths, on a
saturated drive, it is the queue.

The method follows from the equation: **measure `B` and `Q_ahead` at decision time, take `c₁` from the engine's
recent prefill rate, and decide per request.** No constant is fitted; every term is read from the system. The
professors' length rule, MTDS's nominal rule and ours are the same inequality with progressively fewer terms held
constant, and the proposal evaluates them as a ladder (§6).

## 4. The method

### 4.1 Rung 1 — the measured fetch-or-recompute rule

At LMCache's lookup (`LocalDiskBackend.batched_contains` and its async twin), for each chunk hit:

- `B` — the delivered rate of the tier, from a trailing window of completed loads (bytes / wall time), held at the
  last value when the window is empty;
- `Q_ahead` — the bytes of loads already issued and not yet complete;
- `c₁` — the engine's prefill cost per token, from its recent prefills on this GPU pair;
- a **backlog term**: the GPU time this request would wait for anyway (queued prefills), subtracted from the load
  side, since a load that finishes inside that wait costs nothing.

Decline the hit iff `t_setup + (Q_ahead + L·b) / B − backlog ≥ c₁·L`. A declined chunk reads as absent, so the engine
recomputes it through its normal path — the rule adds no code to vLLM. Where the tier is fast enough that the
inequality never holds (small-KV models, idle tiers), the rule is silent and costs nothing; that is the intended
behaviour of a rule with no constant.

### 4.2 Rung 2 — store admission by the recompute asymmetry

A KV write is worth `P(reuse) · (t_recompute − t_load) − t_write`. Two consequences: **(i)** where `t_recompute <
t_load` (rung 1's own quantity is negative) no write can pay, and the tier should admit nothing; **(ii)** where it is
positive, `P(reuse)` is the whole question, and its cheapest lossless estimator is a reuse count — admit a chunk on its
second sighting. The mechanism is classical (Flashield, CacheLib, Baleen); what is new is conditioning it on the
measured sign, which no flash-cache system can do because in flash caching a miss cannot be recomputed. Hook:
`submit_put_task`. Expected effect: most writes never pay back on a reuse-structured workload, so the write stream —
which is what saturates the device and lowers `B` for everyone — shrinks by a large factor, and rung 1 has less to
decline.

Two design rules follow from the first gated run (T102, 09-20), and both belong to the method rather than to the code.
**One decision per engine.** Under tensor parallelism every rank prices its own reads, and a chunk is served only when every
rank holds it; ranks whose measured rates sit either side of the break-even (882 and 847 MB/s against 873, in that run) reach
opposite conclusions, so the sign must be decided once and shared — a rank that concludes "reads lose" publishes it and its
peers adopt it. **A measured rule must keep measuring.** The rate is sampled by the reads the rule allows, so "decline" is an
absorbing state: once the held rate falls below the break-even nothing refreshes it, even after admission has removed the
write stream and the device has recovered. The remedy is a bounded probe — fetch one priced hit when the held rate is older
than a staleness window — whose cost is one possibly-losing load per window and whose benefit is that the rule can notice a
regime change, including the one its own admission decision causes (§4.3's footprint, in miniature).

### 4.3 Rung 3 — a learner as a residual over the rule, paying for its footprint

The rule is a one-sided estimate: it prices this request's load against this request's recompute and ignores the
effect of its decision on the queue. A learned policy could in principle do better by acting where the rule's margin
is small. The published learned-cache line (KVP, LPC) trains in simulators or on hit-ratio proxies; LCR and CacheScout
argue RL is too slow for the hot path. Our proposal is narrower: a **contextual bandit that owns only the residual** —
it may invert the rule inside strata of the rule's own margin, explores with a coin inside each stratum so its
estimates are causal, and is charged a **footprint**: the queue time its extra deferrals impose on requests it does not
decide. The footprint must be measured, not shaped; a learner whose reward omits it will take room that exists on
the requests it decides and lose it on the requests it does not. The claim for rung 3 is conditional: a learner pays
only if its excess deferral stays inside the region where the footprint is cheap; outside it, the rule is the policy.

## 5. How this differs from each neighbour

- **LMCache**: their §8.4/§8.7 asks for the rule; we supply one with the bandwidth and queue measured in-run and show
  their length rule as its fixed-bandwidth special case.
- **MTDS**: same decision, nominal bandwidth; on a saturated device their Eq. 9 never fires. Ours adds `B_measured`,
  `Q_ahead` and the backlog term. Their SSD is the eviction sink and never enters the loader's price.
- **py-kvcache**: the closest work. Same decision, lossless, on a real NVMe, with public code — priced by a break-even length
  calibrated offline, evaluated on an idle read-dominated enterprise drive, where by their own account the gate *"protects
  against a loss rather than producing a gain"*. Ours measures the rate and the queue while serving, on a saturated drive with a
  competing write stream, where the decision is worth seconds. They name that version as future work; the two regimes are
  complementary, and their calibrated gate is a baseline arm we can run (it is LMCache's `min_retrieve_tokens` with a measured value).
- **Cake / CacheFlow**: they split, we choose; a split is right when the two resources are balanced, a choice when
  one dominates — Cake's own tables lose to compute-only at short sequences and its future work names the fallback.
  The two compose (choose first, split what is fetched).
- **FairCache**: a scheduler above the load path, for fairness across tenants, with the I/O price as a profiled
  constant used to charge. Ours is inside the load path, for TTFT, with the price measured to choose. Composable; and
  on a saturated tier their constant under-charges a hit by more than an order of magnitude, which makes the unfairness
  they study worse — a measured price would serve them too.
- **Flash-cache admission, Dynamo KVBM, SGLang HiCache**: mechanism inherited — second-sighting admission is shipped for KV
  caches already, for endurance. The recompute asymmetry (a miss can be recomputed, and often cheaper than the read) is the
  condition none of them expresses, and the measured sign is what our gate latches on.

## 6. Evaluation plan

- **Baseline**: LMCache 0.5.4 as shipped (CPU backend + `LocalDiskBackend`), anchored to native vLLM (GPU prefix cache
  only) so the tier's value is stated against the configuration a reader actually runs.
- **The ladder of fetch rules, same session, same requests**: always-fetch (LMCache) → length rule at nominal bandwidth
  (LMCache §8.7 / MTDS Eq. 9) → the same at the measured rate → the full rule (rung 1). Then admission alone (rung 2),
  both, and the residual learner (rung 3) with its footprint reported.
- **Metrics**: mean and p99 TTFT; bytes written to the device (endurance); hit tokens served; the rule's decline share.
- **Models**: one MHA (Llama-2-7B, 0.5 MB/token) and one GQA (Qwen2.5-7B, 56 KB/token), because `b` is the largest
  term in the inequality and the tier's sign is expected to flip between them.
- **Workloads**: RAG-shaped with three reuse structures; one production-shaped trace (ATC'25 Aliyun statistics).
- **Hardware**: a power-capped consumer pair now; an A100 server when available, to separate the GPU-class term (`c₁`)
  from the device term (`B`).
- **Discipline**: control and treatment in one session, control first; 1,000 requests per arm; an effect gate at
  300 requests that aborts an arm whose own counters do not move; three sessions for any headline; device bytes read
  from the NVMe counters, not from the cache's hit counters.

## 7. Preliminary evidence (boxed: motivation, not results)

> On LMCache 0.5.4, Llama-2-7B, a 400 GB disk tier on a consumer NVMe, 1,000 requests per arm, one session (T76):
> the tier as shipped costs **+3,373 ± 105 ms** per request over LMCache's CPU-only configuration; rung 1 alone recovers
> **2,859 ± 107** of it; rung 2 alone reaches parity (−58 ± 64) with **73 % fewer device writes**; both, parity in
> three sessions (+20 / −44 / −291). On Qwen2.5-7B (T53) the tier *helps* as shipped (−2,388 ± 60), rung 1 is inert
> (0 % declines) and rung 2 alone hurts (+1,033) — the sign condition in §4.2 is why it is stated as gated.
> The length rule at nominal bandwidth, run inside LMCache (T82): **0 of 575 hits declined** — always-fetch under
> another name; at the measured rate, 84 % declined and a tie with rung 1 (+54 ± 30).
> The footprint of §4.3 is a measured convex curve (T89): ~1 s per excess deferral within ten points of the rule's
> deferral share, ~4.4 s beyond twenty; three live learners lost −511 / −695 / −274 ms and the third bounded its
> footprint to +3.7 points.
> New since 09-14. With the page cache bounded so that 82 % of the disk tier's loads came off the device (T96), the tier still helps
> on Qwen2.5-7B: **−2,340 ± 56 ms** (−2,388 with the cache unbounded) — the sign is the model's KV size, not the host's RAM. And a
> fit on 15,000 completed loads (T104) puts the fixed per-load cost at 0.2–0.8 ms: no length threshold reaches a served hit.

## 8. Risks, and what each rung fails on

- **LMCache ships an adaptive rule.** Then rung 1 becomes "the measured version of what they shipped"; the length
  rule's silence on a local tier (§3) remains the finding.
- **On enterprise NVMe the queue never forms.** Rung 1 is silent by design; rung 2 carries the endurance result; the
  claim narrows to write-dominated tiers. The A100 arm tests this.
- **`t_setup` is large on LMCache's disk path.** CLOSED by T104: 0.2–0.8 ms, a threshold of at most 11 tokens. What remains of the
  length effect (56 % vs 50 %) is reported and credited; it is the quadratic term, and py-kvcache's long-prompt regime is where it rules.
- **LMCache moves under us.** v0.5.5 (09-12) rewrote the store function our admission hook wraps and made the disk path faster again;
  every number here is 0.5.4. The hook's contract test runs on the real class before any 0.5.5 arm, and the margin is expected to shrink.
- **The rule's estimator starves itself.** Seen on 09-20: after the latch the rule declined 183 of 183 priced hits on a rate
  last measured ten minutes earlier. On Llama-2 this costs nothing (the tier's best outcome there is parity with no tier), but
  on a model between the two regimes it would hide a recovered device. The probe of §4.2 is the remedy; it fails if its cost
  under sustained saturation exceeds what it recovers after a regime change — a three-arm test (rule, rule + probe, each under
  store-all and under admission) that needs the second drive.
- **A learner keeps the room.** Rung 3 becomes the headline and the rule its floor; the proposal is written so that
  either outcome is a result.

## 9. What the next step needs, and what it buys

Everything in §7 was measured on one machine with one consumer NVMe as the tier. That drive has now written 562 TB
against a 600 TBW rating (55 % of its own life counter), and the final evaluation in §6 — both models, three
workloads, three sessions per headline — writes an estimated 50–100 TB more. Two resources turn the preliminary
evidence into the study:

| resource | what it buys | cost |
|---|---|---|
| a 2 TB NVMe for the tier (consumer part, e.g. Crucial T500) | the final runs on a drive with known headroom; the current drive becomes the **second substrate** for the cross-drive replicate a reviewer will ask for | one drive |
| an A100 server, on loan for ~1 week | separates the GPU-class term (`c₁`, prefill speed) from the device term (`B`): whether the tier's sign is a property of the model's KV size or of consumer hardware | lead time |

Without them the study is a single-machine, single-drive result; with them it has two substrates and two GPU classes,
which is the minimum a systems venue expects for a claim about a decision rule.
