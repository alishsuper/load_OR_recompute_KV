# Paper survey — the talk, one paragraph per figure (started 2026-09-05)

*The ten closest works, in the rank order of `data/related_top10.json`, two to three figures each:
(a) what the idea is, (b) what was built and shown, (c) where we differ or pick up. Built one paper at
a time; this outline grows with the deck. No result of ours is on any figure — the deck explains the
field, and our numbers live in the report.*

## Paper 1 — Cake: "Compute or Load KV Cache? Why Not Both?" (ICML 2025)

**1a · The idea.** Start from the question in its title: a long prompt's KV is saved on a slow tier —
recompute it on the GPU, or load it back? Cake refuses to choose: the GPU computes chunks from the
front, the storage tier loads chunks from the back, and they meet in the middle. Walk the strip: blue
chunks 1–3 came from the GPU, red chunks 4–8 from storage, the amber dashed line is where they met.
*Say it plainly:* the split is not chosen by anyone — it is wherever the two pointers cross, and both
resources always run. Then the right panel, their Figure 4: compute cost per chunk grows with the
chunk's position (each chunk attends to everything before it), load cost per chunk is flat (the same
bytes every time), so the GPU should take the cheap early chunks and storage the expensive late ones.
Bottom: what it buys — both arms in parallel, so at best about half the better single resource; their
headline 2.6× on average, Table 3's 2.23× over load-only and 3.76× over compute-only. *Land the
footer:* Cake makes the two share the work; it never asks whether one of them should be used at all.

**1b · What was built, and where its own tables lose.** Three cards. Built: on LMCache + vLLM, about
1,000 lines; LMCache v0.1.4 is the load-only baseline and vLLM v0.6.2 chunked prefill the compute-only
one; MHA and GQA models, 4k–16k prompts, 2×A100 and 1×H100; no code published. The storage: a
simulator — read the sentence, the disk is a programmed delay from chunk size and a bandwidth number;
five bandwidths stand in for devices; every KV is precomputed, so 100 % hits, no misses, no writes,
nobody else on the link. The headline: 2.6×, averaged after excluding the cells where one baseline is
"extremely weak". Then the chart, from their own Tables 4 and 5, with the 1.0 line: against
compute-only on a 7 Gbps link with the GPU fully free, Cake is at 0.99× on a 4k prompt and barely
above 1 beyond; against load-only on the GQA models with a small GPU share, Cake is at 0.80–0.99×. The
authors say why (§5.3): when the sequence is short the GPU is much faster than the link, and Cake "still
assigns a portion of the workload to the I/O-only method". *Footer:* splitting costs whenever one side
clearly wins — to the GPU on a slow link, to the link on a busy GPU — and that is exactly the case a
decision handles.

**1c · Cake and us.** Left: their future work, in their words, twice — §5.3 "adaptively fall back to a
single-resource mode", §5.4 "a fallback mechanism that dynamically adjusts resource allocation when one
resource significantly outperforms the other". Neither is built. What it needs is an estimate, before
the split, of which resource wins right now — that estimate is our rule, and it has to come from the
machine, not from a bandwidth number typed in. The small panel under it is the composition: one side
clearly wins → use only that one (their future work, our rule); neither clearly wins → split (Cake).
Middle: the rule per hit — a chunk is found on the disk tier; is loading cheaper than recomputing right
now? yes → load it (LMCache as today; Cake's split would fit here when the two are close); no →
recompute it (report a miss for now, vLLM prefills, the KV stays on disk). The signal is measured per
hit: bytes in flight on the disk path, the drive's read rate now, this hit's size, the prefill speed.
Right: what Cake cannot see — a real drive under load (theirs is a constant programmed delay), misses
and writes (theirs has none), a bound (they call the merge point optimal and prove nothing; we price
the decision against a clairvoyant gate), a shared drive under many requests, and public code. *Footer:*
complementary, not competing — our rule chooses the resource; Cake's split is the special case where
neither side clearly wins.

## Paper 2 — CacheFlow: "Efficient LLM Serving with 3D-Parallel KV Cache Restoration" (arXiv, April 2026)

**2a · The idea.** Cake's successor on the same stack, vLLM + LMCache. Say the one-line summary
first: the two pointers of figure 1a, applied on three axes at once, plus a scheduler for the whole
batch. Walk the three panels. Tokens: Cake's strip, unchanged, 512-token chunks meeting in the middle.
Layers: the same two pointers over the layers — the GPU recomputes layer 0, 1, 2 upward while storage
loads the top layers downward. GPUs: each pipeline stage restores its own shard at the same time,
because the small activation entering each stage is saved instead of its KV, so S stages divide the
time by S. Then the two bottom cards. The scheduler: every request keeps its own two pointers, and at
each step the one link goes to the request with the most left to restore — their words, "the largest
remaining recomputation cost". The bound, on paper: split so both arms finish together, which gives
the harmonic mean of the two times, never above the better single resource, with a link whose speed
is known and fixed. Token-wise or layer-wise is a length threshold profiled offline per machine.
*Land the footer:* everything here decides how to split a request and who gets the link next;
nothing decides whether to touch the link at all.

**2b · What was built, and what it reports.** Built on vLLM + LMCache without touching the model or
the application; compared against vLLM prefill, SGLang HiCache, LMCache v0.3.1 and Cake, on three
models and three workloads, on L40S, A100 and H100; no code stated; a preprint, not yet reviewed.
The link: one fixed number — 80, 40 or 10 Gbps standing for InfiniBand, an SSD's read speed and cloud
inter-node bandwidth; 10 Gbps is the default, the slowest, the regime where loading alone can lose to
recompute. No SSD is touched, nothing is written, and the link's speed does not change with the load
put on it. The headline: 10–62 % lower TTFT than the best existing system; 1.6–2.6× against vLLM as
the batch grows from 2 to 8, so the scheduler is where the gain comes from. Then the utilisation bars,
which are the sentence in §4.2 drawn: LMCache saturates the link at 10 % GPU, vLLM sits at 91 % GPU
with the link idle, CacheFlow keeps both busy, 88 % and 78 %. *Footer:* by design the link stays
busy. On a link whose speed does not depend on load that is the right goal; on a real drive it is the
regime our gate exists for.

**2c · CacheFlow and us.** Start with what it shares with us, because it is a lot: the stack, the
problem statement (earlier work treats restoration "as a per-request tradeoff between recomputation
and I/O transfer"), the observation that per-request thinking is "insufficient" once a batch shares
the link, a stated bound, and the 10 Gbps default — the exact regime our decision lives in. So the
disagreement is not about the problem; it is about which question to ask of the link. Middle: two
questions side by side. CacheFlow asks how to split each request and which request gets the link
next — the link is always in use, 78 % busy by design. Ours asks whether this hit should touch the
drive at all, right now — yes: load it (and split it, if you like); no: recompute, the drive is left
alone. They compose: gate first, split second. Right: what its bound assumes against what we measure
— a fixed known link versus a drive whose delivered rate depends on the load we put on it; a bound on
paper with no oracle comparison versus a clairvoyant gate measured in the same run; no misses or
writes versus the store path running beside the reads; batches on a private link versus one shared
drive; no code stated versus LMCache's public code. *Footer:* CacheFlow lowers the floor once the
tier is used; our rule decides whether it is used at all.

## Paper 3 — MTDS: "Multi-tier dynamic storage of KV cache for LLM inference under resource-constrained conditions" (Complex & Intelligent Systems, January 2026)

**3a · The idea.** The one work in the ten that declines a hit. Set the scene: an edge box — four
small GPUs, DRAM, an SSD — where a saved KV loaded over a busy PCIe bus can take longer than
recomputing it; their own motivation is that on one A10 an 8B model takes up to 12 s to the first
token without reuse. Walk the left side: a request arrives, its tokens are matched against the KV
database in DRAM, and it is sorted into one of three policies — Full Load, Partial Load, or No Load.
Read the third in their words: if "the transfer time for the match exceeds the recomputation time",
then "no KV cache will be loaded, and the entire KV cache is recomputed on the GPU". Lossless either
way. Right side, their Figure 6 as a schematic: recompute time grows linearly with the reused tokens,
load time grows slowly then fast, so the two cross twice — small hits are recomputed, mid-size hits
are loaded, very large hits are recomputed again. How it decides: at cold start a formula, the
recompute time saved against bytes over PCIe bandwidth; with history, that request's recorded times.
*Say their own caveat:* the formula "overlooks GPU computation initialization overhead and PCIe
transfer setup time". *Footer:* this is the decision itself, published and peer-reviewed; which hop
it prices, and from what, is the next figure.

**3b · What was built, which hop it prices, what it reports.** Built on vLLM and compared with stock
vLLM offloading, Mooncake and LMCache; the box is four A10s with 64 GB of DRAM and a 2 TB SSD;
four models; ShareGPT with Poisson arrivals and a random dataset; peer-reviewed; no code. *The middle
card is the point of the figure:* the loader's world is DRAM to GPU over PCIe. A Full Load fires when a
request "fully matches an existing KV cache in the DRAM database"; the bandwidth in the formula is
"the PCIe transfer bandwidth"; the SSD is where cold entries are evicted to. No SSD read time, SSD
bandwidth or SSD hit enters the decision anywhere in the paper — by their own numbers the SSD reads
at 7.8 GB/s and PCIe Gen4 tops out at 32 GB/s, and only the second is priced. The headline: 25–31 %
lower TTFT than stock vLLM and more than 20 % more DRAM hits — credited by the authors to the extra,
better-used storage, not to the decision; the loader is isolated in one ablation with no number in the
text. Bottom left, their view of LMCache and Mooncake: "limited to fixed strategies, namely either
fully reusing all KV caches or fully recomputing them", and recompute "cannot be deactivated once
enabled" — independent, peer-reviewed confirmation of the gap the 09-03 deck showed in LMCache's own
words. Bottom right, their own ablation: as the match ratio rises the loader switches from recompute
to load, and "when α becomes very high, the module again adapts by selecting recomputation"; and its
limit — policy selection itself takes long at long inputs. *Footer:* the decision is real and it
wins, on the DRAM hop of an edge box, with its own value never separated from the hit rate.

**3c · MTDS and us.** *This is the delicate one; be generous first.* The same decision: their three
policies are our report-the-hit / report-a-miss, per request, lossless, on vLLM, the KV left where it
is. Their motivation is ours, quoted. It is peer-reviewed and it reports a win, so the decision is no
longer a hypothesis. Then the retired sentence, out loud: we never say 'no one decides whether a hit
is worth taking' — MTDS does. What we say instead: the decision exists as a bandwidth-model heuristic
on the DRAM hop; we ask it on the SSD hop, from a measurement of the drive at this moment, and price
it against a clairvoyant bound. Middle: the same hit at two moments — a quiet drive and a busy one.
MTDS answers "load" both times, because its signal is a per-request estimate: bytes over nominal PCIe
bandwidth at cold start, that request's recorded load time later; neither is the state of the path
now. Ours answers "load" then "recompute", because its signal is the bytes already in flight and the
drive's read rate now. The same hit can get a different answer at a different moment — that is the
whole difference in signal, and it is checkable. Right, axis by axis: the hop, the signal, what it is
worth (their 25–31 % is credited to hit rate; ours is priced against the clairvoyant gate in the same
run), the drive, and code — theirs none, and their Eq. 9 rule is a few lines we can run as an arm
beside ours. *Footer:* MTDS showed the decision pays on the DRAM hop; we ask it on the SSD hop, from a
measurement, and say how much of the possible gain it captures.

## Paper 4 — IMPRESS: "An Importance-Informed Multi-Tier Prefix KV Storage System for LLM Inference" (USENIX FAST 2025)

**4a · The idea.** Start with what a prefix is: the long shared context in front of a query —
few-shot examples, retrieved documents, history — whose KV is saved and reused across requests.
Then the left chart, their Figure 3 as a schematic: loading a prefix KV from the GPU or from CPU
memory beats recomputing it, loading it from the SSD does not — the SSD bar is the tallest, and the
part that cannot be hidden behind computation is most of it. Read their sentences: "reusing them
does not always reduce TTFT" (abstract), "loading from SSD leads to longer TTFT", the I/O "accounts
for 51%-98% of the total TTFT". *Say it plainly:* the effect our rule acts on is theirs, published at
a top storage venue on a 5 GB/s SSD; we co-cite it, we do not claim it. Right: their answer in three
steps. Importance is how much attention a token gets; their insight is that the important token set
is similar across attention heads, so a few probe heads' keys are enough to pick the set for all of
them. Store the KV so the important tokens come out together — reorder inside each chunk, and keep
the hot chunks in the GPU or CPU cache by score. Then load only those tokens' KV, and the rest "do
not participate in further inference": retention 25 %, accuracy drop under 0.2 %. *Footer:* a diet,
not a decision — it always loads, just less, and what it drops changes what the model reads.

**4b · What was built, how it was measured, the tail.** Built on FlexGen, a white-box research
runtime, not a serving engine — their words. One A100, 128 GB of DRAM, a 2 TB Intel SSD whose
measured read throughput is around 5 GB/s; OPT and Llama2 models; prefixes of 4.8k to 5.7k tokens;
10 GB of GPU cache and 32 GB of CPU cache for prefix KV, the rest on the SSD; peer-reviewed; no code.
*The middle card is the point:* caches are pre-warmed before TTFT is measured, so every number is
single-stream — no arrival process, no queue, no store stream; the reuse pattern is synthetic; the
disk baseline is AttentionStore rebuilt from its paper with its scheduler-aware prefetch disabled.
The headline: up to 2.8× lower TTFT, 3.8× less I/O, accuracy drop under 0.2 %, and it holds on
Llama2. Then the chart: their own p99 numbers on RTE with OPT-30B — never reusing 3.9 s, reusing
from disk 9.3 s, the two lossy variants in between, IMPRESS 2.95 s. *Say the ratio:* reuse from disk
made the tail 2.4× worse than never reusing, in a peer-reviewed paper; and they name the regime —
disk reuse "may fail under heavy request loads or in preemptive scheduling scenarios". *Footer:* at
5 GB/s, single-stream, the SSD hit loses to recompute; the effect is published, what load adds to it
is not.

**4c · IMPRESS and us.** Left, what we owe it: the effect, the tail, and the regime — they say load
is where tier reuse breaks, which is exactly where our rule fires. The retired sentence, out loud:
we never say 'no one has observed that an SSD hit can be worse than recompute'; IMPRESS did. What we
say instead: IMPRESS observes the effect single-stream and pays for it in dropped tokens; we measure
what load adds, keep every token, and decide per hit. Middle: a diet, or a decision. IMPRESS, on
every hit: a ten-token prefix, three loaded, seven leave the context — always loads, lossy, the
bytes shrink on every hit. Ours, per hit: the saved KV, every token, either loaded whole or
recomputed whole — sometimes does not load, lossless, the bytes vanish on the hits that would lose.
Both cut the bytes on the disk path, in different places. The two could stack; we do not, because
our setting has no quality knob to spend. Right, axis by axis: lossless, decides per hit, the regime,
the substrate (FlexGen versus vLLM + LMCache), a bound, code. *Footer:* IMPRESS measured the floor of
the effect and paid for it in tokens; we measure what load adds, keep every token, and decide per hit.

## Paper 5 — LMCache: "An Efficient KV Cache Layer for Enterprise-Scale LLM Inference" (arXiv 2510.09665, October 2025)

*The 09-03 deck explained LMCache in five figures; these three compress that to the shape of this
deck. If the room has seen 09-03, walk 5a fast and spend the time on 5b's bottom and on 5c.*

**5a · The idea.** The incumbent: open source, from Tensormesh and the University of Chicago, under
vLLM and SGLang, and the system we build inside. Left, three layers: the engine at the top, with its
scheduler, its 16-token GPU pages and a prefix cache that lives in GPU memory only; LMCache in the
middle — the connector the engine talks to, a cache engine that keeps KV in 256-token chunks keyed
by a hash of the tokens, one storage backend per tier, a control API for operators; the tiers below
the GPU — DRAM, the local SSD, remote stores. Their sentence: it "sits between LLM inference engines
and heterogeneous storage/network devices". The engine never touches a tier itself; everything goes
through the connector's seven functions, which is why our change on 5c is small. Right, their three
contributions: batched movement — vLLM's own offloading moves one 16-token page of one layer per
copy, LMCache gathers a 256-token chunk first, Table 5 says 400 against 88 Gbps; compute and I/O
overlap — the next layer loads under this one's compute, and a queued request's KV is prefetched
during its wait, 1.46×; a standard connector, so vLLM can change under it. *Footer:* all three make
loading faster, and we keep all three; whether to load is not one of the three.

**5b · What the paper measures, and the tier it does not.** Measured: v0.3.6 on an 8× H100 server
with up to 500 GB of CPU memory, against basic vLLM, vLLM's own CPU offloading and two commercial
endpoints; multi-round QA, document analysis and real user traces; public code. *The middle card is
the point:* the tiers one by one — GPU measured, DRAM measured, the remote store measured once on a
15 Gbps link, which is SSD-class bandwidth, and the local SSD never measured: no SSD arm anywhere in
the paper. The headline is real and large — 1.9–8.1× smaller TTFT at QPS 1, 2.3–14× the query rate,
up to 15× throughput — and be fair with the production lessons: their users do win by loading from a
~1 GB/s object store (22–32 %), and truncation halves hit rates. Then the bottom: their own
sensitivity study, a schematic of Figure 15 — prefill on a B200 grows faster than linearly, loading
grows linearly at a slope set by bandwidth, and at 32 Gbps loading only wins past 256K tokens; below
that it loses, the shaded region. Read the sentences beside it: §8.4 "adaptive decisions between KV
cache loading and prefilling need to be made"; §8.7 "loading should be adaptive … only when the
context length surpasses the crossover point". *Footer:* where the tier is slow, their own paper
stops saying "always load" and measures where it flips; the local SSD, our tier, is never measured.

**5c · LMCache and us.** We do not compete with LMCache; we build inside it. Left: the rule they ask
for, in their words, then what they built for it — nothing yet. The connector can say "not now"
(return None, and the request goes back to the queue); it cannot say "never mind, prefill it".
Release v0.5.5rc3, checked 2026-09-02: no adaptive loading, no way to decline a hit. Middle: where
our change sits — the scheduler asks the connector how many of these tokens it already has; LMCache
looks the chunks up tier by tier; and the new branch, on a disk hit: is loading cheaper than
recomputing right now? Yes: report the hit, LMCache loads it as today. No: report a miss for now,
vLLM prefills those tokens, the KV stays on disk. One branch in the disk backend's lookup; nothing
else changes; a DRAM hit is never in question. Three versions in order: a fixed cap, an adaptive
cap that follows the measured drive, a learner on top of the rule kept only if it beats the rule
alone. Right, axis by axis: it never decides, we decide per hit; it prices DRAM and one remote link,
we price the local SSD under load inside its own disk backend; no signal versus bytes in flight and
the drive's rate; no bound versus the clairvoyant gate; its code is public and is what we build on;
it is the substrate and the baseline, ours is an addition kept only if it beats always-load.
*Footer:* the system we build on names the decision, measures where it flips, and leaves it unbuilt;
our opening is inside it, not beside it.

## Paper 6 — HBF Sucks?: "A Full-Stack Characterization of High-Bandwidth Flash for KV-Centric LLM Serving" (arXiv 2608.11668, August 2026)

**6a · The idea.** Their first sentence is the whole paper: "A faster storage device should make
serving faster. We find the opposite." Left, the swap they test — in simulation: today's stack keeps
the whole HBM, host DRAM and a shared SSD pool that reads at 55–219 GB/s; the HBF stack gives up half
the GPU's near tier to put flash in the package. On every request metric the faster device loses:
end-to-end latency 2–5.5× higher, throughput down 4–34 %, goodput 1.1–2.7× lower. "The device is
fine; the drop-in deployment is not." The medium does not decide the traffic, the runtime does: a
running hierarchy keeps the reused blocks near the GPU and hands the far tier what it evicts —
transient, write-heavy KV. Right, the three conditions a faster far tier needs, all three failing.
C1, read I/O on the critical path: it is not, the exposed fraction is about 1 %, so a 3.75× change in
flash latency moves end-to-end latency by less than 1 % — a hard ceiling on any media improvement.
C2, reads outweigh writes: they do not, every trace writes more to the flash tier than it reads back,
1.14× to 4.90× by bytes, and that is "the hierarchy doing its job, not a misconfiguration". C3,
sustainable bandwidth: the thermal model throttles at 202 GB/s and 54 W per stack, well below the
interface peak, and the traces write 48–140 TB a day against a 21.7 TB budget, so the tier lasts
0.56× the SSD pool. *Footer:* the device is not the lever; what the far tier receives is decided by
the runtime, and no runtime here decides anything per hit.

**6b · What was simulated, and what it reports.** Be precise about what this is: a simulation, not a
machine — an extended TokenSim with a 3D-ICE thermal model and an endurance budget, replaying four
complete two-hour production traces from Aliyun with five models on H100 and B200 profiles; the
device itself is projected 2028–2030 hardware, "sourced or swept, not claimed as measured silicon".
The SSD it compares against is a KIOXIA pool tens of times faster than one consumer NVMe, never a
bottleneck, with no per-lookup wait anywhere in the paper — and simulated too, which the paper says
plainly: "it does not show that SSD is the better isolated medium". There is no decision anywhere;
recompute happens only as the consequence of preemption. The headline: 2–5.5× higher end-to-end
latency, and faster flash cannot fix it — "a ceiling, not a tuning outcome". Then the chart, Table 7:
writes over reads on the flash tier, 2.14, 4.90, 1.14, 2.20, every trace above the line. Read the
three sentences beside it, especially the second: "A scheduler that assumes a fixed flash bandwidth
will mispredict service time and build queues it did not expect." *Footer:* on a pool tens of times
faster than a consumer drive, the far tier still writes more than it reads and throttles below its
rated bandwidth.

**6c · HBF Sucks? and us.** Corroboration, not competition. Left, what it says is needed, in their
words: "A working runtime requires flat GPU-managed access, reuse-aware admission, and thermal-aware
write budgeting. This paper's role is to establish, with measurements, why that design is needed."
Three mechanisms, none built — the third incumbent to name a piece of our work as unbuilt, after
LMCache and Cake — and the finding it comes from: reuse is extremely skewed, the top decile of blocks
supplies 64–100 % of reuse reads. Middle, the three side by side: reuse-aware admission, named by
them, built by us as store admission; write budgeting, named against 48–140 TB a day, built by us as
the write-budget keeper; thermal coordination, named at the 202 GB/s throttle, built by us as the
per-arm cool-down and a temperature stamp on every run. *Then the trap:* f ≈ 1 % is an end-to-end
number on two-hour traces dominated by decode; in the same paper TTFT is 2.65× worse; our metric is
TTFT on a drive we saturate — answer with the metric and the device, never by disputing their
number. Right, axis by axis: it bounds the device-speed lever, we bound what deciding is worth; it
has no decision; its device is simulated and never a bottleneck, ours is measured and saturated;
its metric is end-to-end, ours is TTFT; it names the write side, we built it; TokenSim is public,
its extension is not. *Footer:* the strongest independent statement of our write-side motivation,
from a device that does not exist yet; it bounds the device lever, nobody bounds the decision.

## Paper 7 — Cache-Craft: "Managing Chunk-Caches for Efficient Retrieval-Augmented Generation" (SIGMOD 2025, Adobe Research)

**7a · The idea.** A RAG prompt is a query plus retrieved chunks, and the same chunk comes back in
many prompts at different positions — so there is no shared prefix, and prefix caching recomputes
everything. Their production number: exact prefix caching applies to 8 % of requests and 18 % of
prefill tokens. Their problem statement is ours: the load "must not negate the savings from
bypassing recomputation". Three parts to their answer. Reuse a chunk's KV wherever the chunk lands,
and recompute the tokens the new context distorts most — at the headline point 30 % of tokens, keeping
90 % of the base ROUGE F1, so lossy by design. Store chunk-caches by frequency: hot in the GPU, warm in
CPU memory, cold on the SSD, found through a per-chunk hash table. Mask the load: start loading while
the request waits in the queue, and stream the next layer's chunk-caches under this layer's compute;
five chunk-caches from the SSD cost 0.59 s, 0.27 s once the queue wait overlaps them, 0.12 s with the
first 24 of 32 layers preloaded. *Read the last line:* if the preload has not landed at dispatch, it
"defaults to prefill from scratch". *Footer:* they state our problem and engineer it away; they never
ask whether to load, and a missed preload has paid the bytes and the recompute.

**7b · What was built, the drive, what it reports.** In vLLM, on 8× A100 with 1,152 GB of host
memory, LLaMA-3-8B and 70B, continuous batching, two real Adobe production RAG systems; peer-reviewed;
no code released. *The middle card is the scoping argument:* the SSD is an 8 TB NVMe at 16 GB/s; five
chunk-caches load in 0.59 s against a 0.32 s typical wait; and their hot set fits the GPU — 85 % of
requests hit 13.5 % of chunks, 119 GB of chunk-caches in a 135 GB budget — so the SSD holds the cold
tail of a GPU-resident working set. The headline: 51 % less redundant computation than the best prefix
caching, 75 % less than full recompute, 1.6× throughput, 2× latency, 3× lower p99 TTFT — bought with
measurable quality. Then the bottom: their masking claim as a ratio. The 0.59 s load against three
queue waits — 0.32 s typical, 2.15 s at medium load, 7.15 s at high load — gives load ÷ queue of
184 %, 27 % and 8 %, computed from their four numbers. Their sentence: "For higher loads, queue time
can completely mask the loading time even from the SSD." *Footer:* masking is a ratio; the claim holds
when the ratio is small, and their device keeps it small.

**7c · Cache-Craft and us.** *This is the objection a systems reviewer brings, so give the answers in
order.* The reviewer says: SIGMOD'25 showed SSD reuse beats recompute once the load is preloaded
layer by layer, and queue time masks the load at high load. One: we keep the pipelining — LMCache
already preloads during the queue wait and overlaps the layers; the decision sits on top of it, not
instead of it. Two: masking is a ratio of load to queue, 8 % on their 16 GB/s drive; on a consumer
NVMe under load the same bytes take many times longer, and queued preloads compete for the drive with
the requests already running — the ratio decides, not the queue. Three: their hot set fits the GPU,
so the tier decision never binds for them; our working set is far larger than the GPU, so it binds on
every request. And they are lossy. Middle: four ways to decline a load — MTDS before the bytes from a
cost model, IMPRESS never, Cache-Craft after the bytes on a missed deadline, ours before the bytes
from a measurement — and theirs on a timeline: preload starts, dispatch comes, the cache has not
landed, prefill from scratch; the bytes were spent and the recompute is paid too. A deadline is a
fallback, not a choice. Right, axis by axis. *Footer:* we keep their pipelining and add the question
they never ask; where the queue can hide the load our rule says load, where it cannot theirs has
already paid twice. *Never say* "under load the queue slack vanishes" — their §3.5 answers that
directly, and it is wrong: queue time grows with load. The surviving argument is bandwidth, a ratio.

## Paper 8 — "Characterizing Predictability–Latency Trade-offs of KV-Cache SSD Offloading in LMCache for LLM Serving Systems" (IEEE IMNS 2026)

**8a · The idea.** A small, independent, peer-reviewed characterisation of the exact system we
build inside — LMCache's SSD path, traced at the block-device level. Two deployment snapshots: the
legacy stack, LMCache 0.3.0 with buffered I/O and the kernel page cache on a Samsung 980; the current
one, LMCache 0.3.16 with prefix-aware deduplication and O_DIRECT on an RTX 5090 workstation with a
Crucial P310. Four workloads in a 2×2: same or different context, same or different prompt — Set A the
exact repeat at about 94 tokens, up to Set D at 350–450 — 100 stateless requests each, all short,
under two LMCache chunks, so they stress the partial tail. Their own caveat: observational, not
factorial, because version, I/O mode and drive change together. Three findings. The legacy stack only
looks read-free: flush the page cache and the same path issues about 1 GB of sequential reads in
683 ms. Dedup helps only the exact repeat: 1.62 GB of writes collapse to 11.75 MB, the other three
sets still write 2–5 GB. And direct I/O makes the read cost explicit — and it can exceed the
recompute: Set A's warm TTFT rises from 27 to 93 ms because every warm request re-reads the same ~12 MB
partial chunk. *Say why:* 94 tokens, of which 80 fill five 16-token GPU prefix blocks; the 14-token
tail lives in one 256-token chunk file, and the whole file is read to get it. *Footer:* the exact
system we build on, measured by an independent group — the reads are real, and a load can cost more
than the recompute it replaces.

**8b · What was measured, per workload.** What they measured: block traces, two snapshots, four sets
of 100 stateless requests of 94–450 tokens, on a workstation GPU with a consumer NVMe — the same class
of drive as ours; peer-reviewed; no code; and in their words, "we do not propose a new serving engine
or a new KV policy". The caveats they state: observational, so no single number is a direct-I/O
effect; short contexts; one request at a time, so no queue and no concurrency; the current version's
buffered path crashed and is not in the comparison. The headline: Set A, 27 → 93.1 ms, because
"loading the partial chunk from SSD can cost more than simply recomputing a few hundred tokens on the
GPU". The chart, Table II: warm TTFT per set on the current stack — 93.1, 49.5, 40.1, 59.2 ms — with
the legacy 27 ms as the dashed line: the shortest prompt is the slowest. *Footer:* independent,
peer-reviewed, on LMCache itself: once the reads are explicit, a partial-chunk load loses to
recomputing the tail — on a consumer NVMe like ours.

**8c · IMNS'26 and us.** An ally, not a competitor. What it gives us: our premise, stated on LMCache
itself by an independent group; the assumption it refines — that loading a cached object is
worthwhile once it exists; the line to Cake in their related work, with "why that policy is
necessary even on local SSDs" in their words; and a warning for anyone measuring LMCache's disk path
— with buffered I/O the warm reads vanish into the page cache and the SSD looks idle, which is why the
backend a run used has to be checked before trusting it. Middle: the same problem, two remedies. Theirs is
layout: persist the partial tail on its own, lay chunks out by prefix — make the load cheaper, which
moves the crossover. Ours is policy: decide per hit whether to load at all, from what the drive is
doing now — skip the loads that lose, wherever the crossover is. They leave the policy explicitly.
The two compose. And note the regime: the effect appears with one request at a time on a drive like
ours; what load adds — the queue, the store stream, the drive shared — is what our rule reads.
*Footer:* they measured the reads; we decide on them.

## Paper 9 — CachedAttention / AttentionStore: "Cost-Efficient Large Language Model Serving for Multi-turn Conversations with CachedAttention" (USENIX ATC 2024)

**9a · The idea.** The ancestor of the whole prefetch-the-queue line, from Huawei Cloud, with a real
10 TB SSD tier — and the paper that first says in numbers why the disk must never be on the critical
path. Three tiers: HBM on four A100s, 128 GB of host DRAM, 10 TB of SSD, because "most KV caches are
retained in disks". Their §2.4 gives the asymmetry directly: prefilling 2K tokens takes about 360 ms,
loading that same 5 GB of KV from host memory takes about 192 ms over PCIe Gen 4 at 26 GB/s — and the
disks have "an access bandwidth of less than 5 GB/s", so the same 5 GB is at least a second off the
disk, 2.8× the recompute it would have saved. That number is theirs, divided; we print it as a floor,
because their bandwidth is stated as an upper bound. And then the conclusion they draw from it is a
placement rule, not a decision rule: "It is essential to ensure that the KV cache to be accessed in
the immediate future is always placed in the host memory instead of disks." The right half is how
they do it: the job scheduler "maintains a job queue, thus having the full knowledge of waiting jobs",
so a look-ahead prefetching window of C_mem / S_kv jobs pulls a disk hit up to DRAM before the job
runs, and a look-ahead eviction window of (C_mem + C_disk) / S_kv exempts anything it can see —
Belady over the queue it knows. Five mechanisms in all: layer-wise pre-loading with a sized read
buffer, asynchronous saving, scheduler-aware fetching, scheduler-aware eviction, decoupled positional
encoding. *Footer:* every mechanism makes the load land earlier or cost less; not one of them asks
whether the load is worth making.

**9b · What it built and showed.** Not vLLM and not LMCache: their own PyTorch and Transformers
engine with continuous batching and dedicated CUDA streams, on four A100s with 128 GB of DRAM and
10 TB of SSD. ShareGPT, 9K sessions averaging 5.75 turns — about 52K turns, warm up on 10K, measure
the next 42K — against recomputation as the baseline. The scope they state: an item is a whole
conversation, "either all used or none of it is used"; arrivals are synthetic Poisson at λ = 1.0
because the dataset has no timestamps; the load sweep goes only from 0.5 to 2.0 sessions per second
and never leaves the DRAM-hit regime (82 → 77 % hits, TTFT 0.122 → 0.154 s); and the code is not
published — IMPRESS had to reimplement it. The headline is large: TTFT down 85, 61, 87 and 86 % on
LLaMA-13B, 65B, 70B and Falcon-40B, prefill throughput 6.8 to 7.8×, hit rates 86 to 90 %, end-to-end
cost down up to 70 %. The chart is the one that matters to us: where the hits landed. CachedAttention
hits 86 % of requests "with over 99.6% of the hits occurring in DRAM due to its scheduler-aware
policy"; LRU and FIFO hit 58 % and 48 % of requests with 0.6 % and 0.5 % of requests served from
DRAM — the same sessions on the same drive, answered by a different tier. *Say it plainly:* the SSD
is where the capacity and therefore the hit rate come from — HBM alone hits nearly 0 % and HBM with
DRAM only 1.7 to 19.1 % — and yet almost nothing is read from it while a request is waiting. The disk
buys the hit rate; the queue keeps it off the clock. *Footer:* the strongest published form of
"prefetch from the queue and the SSD disappears", on a real 10 TB tier nothing else was reading.

**9c · CachedAttention and us.** This is the paper to hand someone who says our gate is unnecessary
because a good prefetcher hides the disk. It is older than the rest of this deck, it is peer-reviewed,
it has a real SSD tier, and it works. So: what it gives us. Their own framing — "We compare
CachedAttention (CA) with recomputation (RE)" — makes recomputation the thing to beat, never a
runtime option, which is the separation in one line. The asymmetry in numbers, before anyone else.
The placement conclusion. And the origin of the family we sit in: prefetch on arrival into the queue,
2024, with a 10 TB tier — cite this, not the recent papers. We also quote their own load finding
rather than arguing with it: "the impact of varying session arrival rates has a minimal impact on the
effectiveness", over the 0.5 to 2.0 sessions/s they sweep. Then the middle: what the 99.6 % assumes,
three conditions, each with what it needs and what we say. One, the queue is an oracle — the KV a
request needs is known while it still waits; we do not dispute it, and where the queue sees far
enough, prefetching wins. Two, the wait is long enough to move it — a session's KV is gigabytes, and
their own numbers put 5 GB above a second off the disk; the shorter the wait, the more of that second
lands on the clock. Three, nothing else is using the drive — the fetch is free only if no other
request is reading or writing the same tier; under saturation the fetch lengthens the very queue it
was hiding in, which is the thing we measure. Their result is the outcome of an unsaturated tier under
a queue that could be read far enough ahead: a boundary condition, not a law. *Footer:* it predicts
which KV the near future needs and moves it early; it never prices that move against the recompute,
or against the queue behind it.

## Paper 10 — PBKV: "Efficient Serving for Dynamic Agent Workflows with Prediction-based KV-Cache Management" (arXiv 2605.06472, May 2026)

**10a · The idea.** The newest work on the deck, and the one that already makes our argument for
gating a prefetch on idle capacity. The workload is an agentic workflow — Planner, Analyzer, Coder,
Tester, Committer — with a retry loop that sends the code back, and that loop is the whole problem:
"cache reuse is determined by the workflow's structure rather than temporal locality", so a node
idles across a tool call or an agent hop and "LRU may evict it prematurely during this idle period",
which is expensive because "a cache miss in multi-agent serving may force re-prefill of tens of
thousands of tokens accumulated along the entire workflow context". Belady would fix it and KVFlow
tries, by assuming a static agent DAG; PBKV predicts instead. Two tiers, and no third: SGLang's radix
tree on the GPU and HiCache on the host, over 20 GB/s of PCIe — there is no SSD anywhere in this
paper, though their own related work notes that HiCache and LMCache "extend this with hierarchical
GPU-CPU-disk offloading". A GraphSAGE predictor (350K parameters, 1.56 ms per 1,024 requests) emits a
K-step forecast, which becomes a reuse score per cache node, and that score drives two policies with
very different licence. Eviction gets the score outright, behind a deterministic guardrail: retired
cache from finished workflows has no value at all, so "active cache is spared until all retired cache
is drained" — their phrase is "embed deterministic guardrails within a probabilistic system".
Prefetching gets it only under three locks, and the reason is the sentence we care about: "a prefetch
always pays its cost while the benefit materializes only when the prediction is correct". So: space —
it never evicts live cache to make room for a guess, the prefetch region is free space plus retired
cache and nothing else; time — "PBKV activates prefetching only on pure-decode batches", more than
90 % of all batches, so it never competes with a prefill on the critical path; dose — S = min{S_a,
S_bw} with S_bw = Bandwidth × StepDuration from runtime averages, which "typically hides prefetching
cost behind a single decode step and uses only otherwise-idle bandwidth". *Footer:* the forecast is
allowed to be wrong; eviction gets a guardrail, prefetching gets only what nobody else wants.

**10b · What it built and showed.** SGLang plus HiCache, not vLLM: eight A6000s at 48 GB over NVLink,
512 GB of host memory, 20 GB/s of PCIe, Qwen3-14B and Qwen3-32B at TP=2. The baseline is LRU on
SGLang+HiCache at HICACHE_RATIO=1, "the default policy of SGLang", and the workloads are three real
agent frameworks on three benchmarks — HoVer + LangChain, SWE-bench + AutoGen, FinanceBench + CrewAI
— at concurrency 72/24/48. The scope: two tiers and no third, so no miss ever pays a disk; pressure
has to be manufactured before anything is visible at all ("Below 60 workflows, evictions are too rare
to differentiate any policy") and too much of it breaks the baseline ("LRU exhausts memory and crashes
in 3/10 trials at concurrency 84 and 10/10 at 96"); it is a preprint, the predictor is per-workload,
and the code is only "with full hyperparameters in the supplementary code". The headline is real:
1.85× over LRU on workflow latency, hit rate 27.09 % to 69.10 % — 2.55× — and 1.26× and 1.39× over
KVFlow on a static scenario they had to construct to compare at all. **The chart is the ablation, and
it is the reason this figure exists.** Their own Table 1, in the order they turn the mechanisms on:
LRU 189.66 s, lifecycle-aware eviction 146.67 s, hierarchical eviction with prefetching off 108.86 s,
full PBKV 102.60 s. Every step on the figure is computed from the two cells either side of it, so the
last one is unmissable: the idle-gated prefetch is worth 6.26 s of the 87.06 s PBKV takes off LRU —
7.2 % of its own win. They say so themselves: it improves the no-prefetch variant by a "modest but
consistent margin, reflecting the bounded but stable benefit of conservative prefetching". And when
Appendix E relaxes the space lock, "aggressive prefetching becomes counterproductive under inaccurate
predictions, with its cost outweighing its benefit". *Footer:* 93 % of the win is eviction; the
idle-gated prefetch is the last 7 %, and that is the paper's own verdict on its own tier.

**10c · PBKV and us.** This is the honest slide of the set, and it should be delivered as one. The
argument for gating a prefetch on idle capacity is in print, from May 2026, made from the same
asymmetry we make it from — "a prefetch always pays its cost while the benefit materializes only when
the prediction is correct" — and so is the gate itself: PBKV "restricts prefetching to otherwise-idle
GPU space and PCIe bandwidth, so that even under poor predictions, prefetching neither displaces
valuable cache nor competes for on-path bandwidth". So is the dose (budgeting a prefetch against
measured bandwidth), and so is the space lock ("we do not evict any active cache to make room for
prefetched data"). Say it outright: **PBKV is the citation for the principle; we never present
idle-gating as our own insight and we never call it new.** The middle panel is the useful part.
When should a prefetch fire? The literature answers both ways, and both answers are on this deck:
#9 CachedAttention fires when work is queued — on a disk hit for a job that is still waiting, pull
the KV up before that job runs — and #10 PBKV fires only when nothing else wants the bus. PBKV prices
its own answer on its own tier at 7.2 % of its win. **So prefetch timing is a lane we price, not a
contribution we claim.** What is left is on the right: PBKV never leaves GPU ↔ host DRAM, so it never
meets the case where the fetch costs more than redoing the work; it decides which node to evict and
which to pull up, never whether pulling up beats recomputing; it lives inside the engine's radix tree
and scheduler where ours is one branch in a stock cache layer; and what it bounds is eviction regret
under prediction error, on an "eviction-only abstraction" that "is agnostic to whether a second-tier
storage is present" — a robustness result about eviction, not a ceiling on what deciding is worth.
*Footer:* it states the gate before us and prices it on its own tier; what it never faces is a tier
where the fetch can cost more than the recompute.

## If asked

- *"Isn't Cake already the answer to compute-vs-load?"* — 1b's chart: it answers "both", and its own
  tables show "both" losing to one side whenever one side clearly wins. 1c: their own future work is
  to add the choice. Never say "no one has considered compute-versus-load" — Cake's title is exactly
  that; the defensible sentence is about the signal (measured, per hit), the bound, and the regime
  (a real drive, contention, writes).
- *"Could we run Cake as a baseline?"* — no code is published (PMLR and OpenReview checked
  2026-09-02); the comparison stays analytical. CacheFlow (paper 2) is the same idea a generation
  later, also on LMCache + vLLM.
- *"Doesn't CacheFlow's bound cover what you call the ceiling?"* — 2c right column: it bounds the
  *split* under a known fixed link, on paper, and reports no comparison against an oracle. Ours is
  the value of *choosing*, measured in-run against a clairvoyant gate on a real tier whose delivered
  rate depends on the load the policy creates. Say the narrowed sentence, never the old one: nobody
  *measures* the decision's ceiling in-run against an oracle on a real tier.
- *"Isn't MTDS exactly your idea?"* — 3c, left column first: yes, the decision is theirs, and we say
  so. Then the middle: the same hit gets the same answer from MTDS on a quiet and a busy path, and a
  different answer from us — hop, signal and bound are the three separations, and each is checkable.
  Never claim the decision; never say "beats MTDS" (no code, no comparable box).
- *"Can you run MTDS as a baseline?"* — no code, but its cold-start rule (Eq. 9, bytes over nominal
  bandwidth against the recompute time saved) is a few lines against our harness; it is on the plan
  as an arm beside our rule and the clairvoyant gate.
- *"IMPRESS already showed the SSD hit loses — what is new?"* — 4c: the effect is theirs and we say
  so. What they did not measure is what load adds to it (every number is single-stream on a
  pre-warmed cache), and their answer is lossy. Ours: lossless, per hit, from a measurement under
  load, against a clairvoyant bound. Never say "beats IMPRESS" — different runtime, no code.
- *"Could you combine them?"* — 4c middle, last line: a lossless gate in front of a lossy loader
  would stack; we do not, because our setting has no quality knob to spend.
- *"Why not ask the LMCache team to add it?"* — 5c: that is the plan's shape — a branch in their
  disk backend on their public code, measured against their always-load as the baseline. A result
  either way is worth sending upstream; the rule has to be proven better first (adaptive, not the
  fixed gate — the advisor's condition).
- *"Isn't 5b's chart just their Figure 15?"* — yes, a schematic of it, labelled so: the shapes and
  the crossing, not their data points. The sentences beside it are theirs, verified in the PDF.
- *"HBF Sucks? says tier I/O is only 1 % of latency — why does your gate matter?"* — 6c, the trap:
  that is an end-to-end number on traces dominated by decode, and the same paper's Figure 4a has
  TTFT 2.65× worse. Our metric is TTFT on a device we saturate; theirs is E2E on a simulated pool
  that is never a bottleneck. The metric and the device, not their number.
- *"Is it a competitor?"* — no: no decision, no policy, no device. It is the paper that says, from
  production traces, that the write side and the thermal ceiling matter — and builds none of the
  three mechanisms it names. Cite it for the write/read ratio and the fixed-bandwidth sentence.
- *"Cache-Craft says queue time masks the SSD load at high load — doesn't that kill your gate?"* —
  7b bottom and 7c answer two: it is a ratio, 0.59 s of load against 7.15 s of queue on a 16 GB/s
  drive. On our device the same bytes take many times longer and the preloads of queued requests
  compete for the drive. Never argue that the slack vanishes under load — it does not; argue the
  ratio and the shared bandwidth, and offer to measure it: that is what our harness does.
- *"Isn't a deadline miss the same as your decision?"* — 7c middle: no. It never declines to start
  a load, so the bytes are spent either way, and a miss pays the recompute too. Ours decides before
  the bytes.
- *"Doesn't IMNS'26 already show the effect on LMCache — what is left?"* — 8c: yes, and we cite it
  for exactly that. It is one request at a time, short contexts, no policy — "we do not propose … a
  new KV policy" — and its remedy is layout. Ours is the policy, under load, with a bound.
- *"Which LMCache backend did our runs use?"* — a fair question their finding 1 raises: our runs are on
  a later version than both of their snapshots, past the direct-I/O change; their finding 1 is the
  reason to check the backend in a run's LMCache config before trusting an arm.
- *"Why does Cake's storage matter if the idea is general?"* — because a delay simulator cannot show
  the cost we measure: a drive whose delivered rate depends on our own load, reads contending with
  writes, and the tail. In Cake's evaluation the I/O has no cost beyond a programmed pause.
- *"AttentionStore already prefetches from the queue and gets 99.6 % of its hits in DRAM — what is
  left for you?"* — 9c: three conditions. The queue has to be a reliable oracle, the wait has to be
  long enough to move gigabytes at under 5 GB/s, and nothing else can be using the drive. Their setup
  satisfies all three; we never claim otherwise, and we keep prefetching. What we add is the price of
  the fetch when the tier is saturated — where the fetch lengthens the queue it was hiding in.
- *"Whose idea is queue-driven prefetching, then?"* — this paper's, ATC'24, with a real 10 TB SSD.
  Cite it as the origin of the family, never a recent paper, and never call the idea new.
- *"PBKV already says a prefetch should only use idle capacity — so what is left for you?"* — 10c,
  and answer it before it is asked. PBKV is the prior statement of the principle and we cite it as
  such; idle-gating is not ours. What is ours is the decision the gate sits on — load or recompute —
  on a tier where the fetch can lose to the recompute outright, which PBKV never has. And note their
  own ablation: on a GPU↔DRAM tier the gate is worth 7.2 % of their win.
- *"When should a prefetch fire — on the queue, or on idle capacity?"* — an open question, and both
  answers are on this deck: #9 fires when work is queued, #10 only when nothing else wants the bus.
  Say it is a lane we price, never that one side is settled or that we settled it.
- *"Doesn't PBKV's theorem already bound the decision?"* — no. Theorem 5.1 bounds its eviction set's
  regret against the cost-minimising set under prediction error, on an "eviction-only abstraction"
  that "is agnostic to whether a second-tier storage is present". It says nothing about prefetching
  (greedy knapsack, no guarantee) and nothing about what any policy could gain. Keep the clause when
  we say nobody bounds the decision.
