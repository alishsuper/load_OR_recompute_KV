# Preliminary report 09-08 — the talk, one paragraph per figure (first version, 2026-09-06 evening)

*Slides 1-3 are one page per technical novelty (00a/00b/00c); the rest are their backup. Three novelties, three figures each: (a) what existing systems do, (b) the problem we
measured, (c) how we solve it and what the main challenge was. Every number on a figure is registered
in `tools/fig_0908.py` (FACTS) with the register field it comes from; a test greps the field. Where a
result is not banked yet (T46 w9 tonight, T47 Qwen and T37b on Monday) the figure says so and shows
the registered pass/fail band. The user revises the figures after T37b lands.*

## Slides 1–3 — one page per technical novelty (09-07)

*Each page argues one thing: that this is a technical novelty, not a measurement. Same five parts every
time — the claim in one sentence, what already exists, why ours is technically different, what we have,
and the work that would prove it (with the state of that work marked). Open each page on the amber strip.*

**00a · Novelty 1 — the signal.** Concede the decision first: MTDS already declines a hit when transfer
time exceeds recompute, so "nobody decides" is not our claim and never was. What is ours is the quantity
that computes the decision. MTDS reads the device's nominal bandwidth, on the DRAM hop, with no
congestion term — and a nominal number is identical whether the tier is idle or saturated, so such a rule
cannot react to load. Ours reads the bytes queued ahead and the rate the device is actually delivering,
subtracts the GPU's own backlog (a fetch overlaps the wait for the GPU, a recompute joins it), and
calibrates nothing. Evidence: +2,818 ± 96 ms on Llama-2 with 1,382 of 2,700 hits declined, −23 ± 11 ms on
an idle tier, a cap curve flat over 16×, and −3,853 ± 133 of LMCache's own +4,946 ± 127 ms tier cost
handed back inside their code. Then be honest about what settles it: the head-to-head against MTDS's own
Eq. 9, same drive and session, registered at ≥ 1,500 ms — in progress. Say plainly that if that arm comes
back within 500 ms, the honest sentence becomes "a published heuristic already covered this".

**00b · Novelty 2 — the criterion.** Concede the mechanism in the first breath: reuse-count admission is
Flashield's line and we do not claim it. The claim is what a KV write is worth — P(reuse) × (recompute −
read), not P(reuse) × miss cost. The consequence is a mechanism difference, not a framing: the two
criteria admit *different blocks*, because a block certain to be reused is still refused when reading it
back loses to recomputing it, and hit-rate admission cannot express that. The (recompute − read) term
only exists on a tier where reads can lose to the GPU, which is why the read and write decisions collapse
into one policy over the same measured quantities. Evidence: 80.4% of blocks written to the SSD are never
read again, an oracle writes 92.2% less and serves 51.7% *more* hits, and live on Llama-2 the device
writes halve while TTFT improves +227 ± 58 ms. The work that would prove it: the attestation pair (in
progress), then the arm that isolates the criterion — same counter, reuse alone versus reuse *and* price,
one session (not built) — and the transfer test, the criterion on LMCache's store path against the
+1,095 ± 40 ms residual their disk tier still costs after our read rule (queued).

**00c · Novelty 3 — the learned policy.** Say "proposed" out loud. Nobody has a learned policy on a
multi-tier KV cache: the tiering systems decide by counting or statistics, and KVP — the one RL paper for
KV caches — puts per-head agents on token eviction inside the GPU, rewarded on output quality, and calls
multi-tier its own future work. What we propose is an RL policy that makes the tier decision, rewarded on
the TTFT we measure. The interesting part is why it has not been possible: the blocker is data, not the
model, because in a normal run every decision follows the rule and no counterfactual exists to learn
from. We manufacture one — flip one priced decision in five at random, at a known probability — which
makes the log an exploration-logged dataset, so candidate policies can be scored off-policy instead of
costing an engine arm each. Be honest in the same breath: our own learners, built on the rule's own
signals, tie or lose to it (−887 ± 68 … −58 ± 58); the features were the limit, not the idea. Three steps
would prove it: room to learn (in progress), the signals the rule cannot see logged in a flip arm (not
built), and a learner that beats the rule by > 100 ms at t > 3 in one same-session pair — only the third
turns the proposal into a contribution.

## Novelty 1 — the fetch-or-recompute decision (claim C10)

**1a · Existing systems always take a tier hit.** Three cards, three habits. Left: LMCache, vLLM's
offloading connector, AttentionStore, IMPRESS load every resident hit; LMCache's paper names
"adaptive loading" as future work and ships no switch. Middle: Cake and CacheFlow split the fetch
with the GPU (front from compute, back from the tier) but never withhold it. Right: MTDS decides
once, from the device's nominal bandwidth, with no in-flight term. The amber box is the question
none of them asks at lookup time: given the bytes queued ahead, the GPU's backlog and this prompt's
recompute cost, is fetching this hit faster than recomputing it? *Say it plainly:* on their hardware
the answer was always yes, so nobody asked.

**1b · The right answer flips with the load.** Two bar panels, same drive, same session per model.
Llama-2 saturates the tier: always-fetch 8,497 ms, never-fetch 6,689, a fixed cap 5,975, the adaptive
cap rule 5,879 — fetching costs 1.8 s. Qwen leaves the tier idle: always-fetch 4,597 is the best
constant and every cap loses (114 and 144 ms). Bottom: LMCache's own disk tier on the same drive,
hits served: 7,664 ms without disk, 12,374 with it (+4,710 ± 127 per request), 12,180 with our cap
gate inside it (recovers 193, not significant). *Say it plainly:* one constant cannot serve both
models, and a cap cannot fix a tier whose hit costs more than the recompute.

**1c · Our rule.** The amber strip is the whole method: defer iff max(wait_tier − backlog_GPU, 0) >
tokens × c, every input measured inside the engine (capacity as the larger of the delivered rate
and each load's service rate; c from the scheduler's step time; the backlog from the queue). Left:
Llama-2 always-fetch 8,594 → wait rule 5,776, +2,818 ± 96 ms (t 29), 1,382 of 2,700 decisions
deferred, 2.6 TB read instead of 5.5; Qwen 4,600 vs 4,608, a tie, the cap rule's loss gone — with the
caveat that the Qwen pair ran a pre-fix build and T47 re-measures it Monday. The T29 sweep line:
64 MB / 256 MB / 1 GB / adaptive within 20 ms, so the constant was never load-bearing. Right, the
challenge card: throughput is demand not capacity (the Qwen loss), the per-request prefill estimate
drifted 15× in one run, and a recompute joins the GPU queue — each fixed with a test, and an effect
gate that aborts an arm at minute five if the rule is not deciding from measurements. Status strip:
proven at saturation; open on the light tier (T47), inside LMCache (T46 tonight), vs MTDS (T41).

## Novelty 2 — store admission by the recompute asymmetry (claim C11)

**2a · Existing systems write every block, or admit for hit rate.** KV systems (LMCache, vLLM
offloading, AttentionStore, CachedAttention) write every evicted block to the next tier as if a write
cost nothing but space. Flash caches (Flashield, CacheLib, CacheSack, Baleen) learn an admission
filter, but their objective is hit rate and a hit is assumed to be worth its read. IMPRESS stores
fewer bytes by dropping tokens, which is lossy. The amber box: a write pays back only if the block is
read again *and* that read beats recomputing it; on this tier a read rarely does, so most writes can
never pay back. *Say it plainly:* with a datacentre SSD and a hit always worth taking, storing
everything is harmless; with a consumer SSD the queue writes ~8 TB per arm and the drive went from
2% to 25% wear in six days.

**2b · Nine of ten writes never pay back.** Left bars, relative to store-everything on the engine
trace: 80.4% of tier writes are never read; an oracle admitter writes 7.8% of the bytes (−92.2%) and
serves 51.7% more hits, because the tier stops evicting useful blocks for useless ones; a
touch-≥-3 variant (the SIMULATOR's, not the live arm's) gets −85.4% / +28.8% with no oracle. Right: what the drive says — ~8 TB written
per Llama-2 arm, wear 2% → 25% in six days, about a point per arm. Bottom: why this is KV-specific: a
generic write is worth P(reuse) × miss cost; a KV write is worth P(reuse) × (recompute − read), and
when the read costs more than the recompute the write is worth less than nothing even if reused.

**2c · Our rule.** Admit a block once a SECOND request asks for it (RLKV_STORE_ADMIT_SEEN=2, the live threshold); recompute it before that. Live on the Crucial
(T21): the device writes halve and TTFT is +227 ± 58 ms faster at the same time, because fewer writes
sit in front of the reads. The simulator numbers for the same rule (−85.4% writes, +28.8% hits) sit
beside the oracle's. The challenge card: attesting that the gate acted — a pair that differs by one
switch can also differ by drift, so the pairing gate must see the switch's counters; T21's could not,
and T36 (chained tonight after T46) re-runs the pair with the attestation in place. Not claimed: the
mechanism, which is Flashield's line; claimed: the price and the measured share of worthless writes.

## Novelty 3 — the RL question answered as a bound (claims C2 / C6)

**3a · Existing work reports a learner's gain, never the room it had.** KVP trains an RL eviction
policy in a simulator and scores it by hit rate; LPC learns a prefix cache with a GPU-only oracle;
LeCaR, CACHEUS and Flashield are bandits and classifiers judged against LRU; LCR and CacheScout say
RL caching adapts slowly and costs too much; CacheTune calibrates a ratio offline. The amber box: "a
learner did not beat the rule" is a statement about the learner; "no rule using this context can beat
it by more than X ms" is a statement about the problem, and only the second answers whether RL is
worth pursuing. Our priced-ceiling method already gives that ceiling for eviction, admission and
prefetch timing; the fetch-or-recompute lane had none, because its oracle needs every request's
counterfactual branch.

**3b · Four learners lose or tie.** Bars, learner minus rule, with the ±100 ms bar dashed: the
fetch-delay bandit −887 ± 68 and the TTFT-reward learner −853 ± 69 (Kingston); the cost learner
−208 ± 56 (a reward bug) and, fixed, −176 ± 58 (its premise fails); the TTFT learner floored by the
rule, −58 ± 58, a tie — the clean test, with the client's measured TTFT as reward and 770 overrides
that gained nothing. Right: two hints the rule sits near the ceiling — the T29 sweep is flat, and the
model-based bound (T37) explained 40% of TTFT and was INVALID by its own registration. *Say it
plainly:* the honest sentence today is "four learners do not beat the rule, and the headroom above
the rule is unmeasured" — strong evidence, not yet the proof the advisor asked for.

**3c · Our instrument.** Run the wait rule as usual, but flip a random fifth of its priced decisions
(seeded) and let those requests follow the flipped branch; log the rule's branch, the flip, the
margin and the tokens; bucket by margin quintile × token class (split at the run's median prompt length). Inside a bucket, flipped and followed
requests are exchangeable, so gain_b = mean TTFT(followed) − mean TTFT(flipped) prices the other
branch with no model, and H = Σ (n_b/N) · max(0, gain_b) is the most any context rule could gain over
ours — an upper bound, since it takes every positive bucket at face value and never pays for the
negative ones. Registered before the build and amended the same evening against its own noise floor (on T24's
real rule arm with zero headroom the positive-part sum alone gives H ≈ 147 ms, p95 327): flip fraction
0.20, seed 43, buckets split at the run's median prompt length, ≥ 200 flips and every bucket populated,
H judged against its permutation null, PASS if H ≤ null p95 and H_adj ≤ 100 ms, FAIL if H > null p95 and
H_adj > 300 ms; either answer is a result. The challenge card: an unbiased counterfactual inside a live serving system — randomisation
replaces the model T37 could not fit; the switch must be inert by default, seeded, sticky, never
touch cold-start or the learner's non-sticky pricing, and the effect gate must see it flipping at
minute five. Built on a side branch because it is serving-path code; runs Monday after the chain.

## Discussion — preemption (the advisor's question, added 09-06 23:40)

**4a · Two layers, one queue.** Left card: the scheduling layer. vLLM admits requests under a block budget and a
token budget; our engines run four slots (max_num_seqs = 4) with eight clients, so four run and four wait.
Preemption fires only when GPU blocks run out: the newest running request is evicted and recomputed later
(older versions could swap it to DRAM). Middle card: the tier layer, ours: at lookup a resident prefix is
fetched (its wait overlaps the GPU queue) or recomputed (it joins the queue); the rule prices both, and the
backlog term is that queue, measured each step. Right card: what our logs say — zero preemption events in
the Qwen control arm, the Llama-2 wait arm and LMCache's disk arm; peak GPU KV usage 42–64 percent, so the
scheduler is never forced to evict; and "Running 4, Waiting 4" through every saturated arm, so half of TTFT
is the admission queue the rule already prices. Bottom-left: preemption's fallback, recompute everything,
is our never-fetch arm: wrong on Qwen's idle tier (it loses 1.4 s to fetching) and beaten by the rule by 0.8 s
on Llama-2, where the rule takes the few hits that pay. Bottom-right: what a comparison would
mean — recompute-vs-swap is a constant vLLM chose at design time, the same asymmetry we exploit; admission
(max_num_seqs 4 → 8, or chunked prefill) is a separate, composable axis that would need its own control pair,
about five hours, not before Tuesday; a strict preemption arm has nothing to compare because it never
triggers. *Say it plainly:* preemption decides who holds GPU blocks; our rule decides whether to touch the
tier; the queue between them is inside the rule.

