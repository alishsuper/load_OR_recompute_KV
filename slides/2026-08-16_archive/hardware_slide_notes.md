# Slide notes

## Part 1 — "The hardware: three levels of memory for one cache"

Every line on the figure, with the explanation to say (or paste into the slide notes).

## Title & subtitle

**"Three levels of memory for one cache"**
There is one logical cache — the KV cache — but it is physically spread across three
memories of very different speed and size. The whole project is about deciding which
pieces live at which level.

**"The KV cache is saved computation — losing a block costs seconds of GPU work."**
When the model reads a prompt, it computes an internal representation (called keys
and values — "KV") for every token it has read. Saving that work means the next
request that starts with the same text can skip straight past it. In our tests a
prompt is about 6,800 tokens of retrieved documents, and redoing that computation
from scratch takes seconds on the GPU. So every cached block is prepaid work, and
evicting the wrong one sends the GPU back to redo it.

**"When a level fills up, blocks overflow down (→) and are fetched back when needed (←)."**
Think desk → shelf → basement. Things you use constantly stay on the desk; when the
desk is full, something moves to the shelf; when the shelf is full, to the basement.
When you need a shelved item again, you fetch it back — slower than the desk, but far
faster than rebuilding it from nothing.

## Level 1 — GPU (24 GB)

**"GPU · runs the model"**
All actual computation happens on the GPU. A cache block is only *usable* while it
sits in GPU memory — the other two levels are just parking.

**"NVIDIA GeForce RTX 3090 · 24 GB"**
A consumer flagship GPU. The LLM's weights (Qwen2.5-7B ≈ 15 GB) already occupy most
of the 24 GB, so only a few GB remain for cache blocks — while the workload produces
tens of GB of blocks worth keeping. That shortage is the whole story: with enough
fast memory, nothing would ever be evicted and no policy would be needed. The
shortage is what turns caching into a decision problem — and deciding well is this
project. (Not to be confused with the RL policy: that is a tiny scorer running on
the CPU in microseconds; it takes no meaningful GPU memory.)

**"Holds the model and the hottest KV-cache blocks"**
"Hottest" = the blocks most likely to be needed by the very next requests.

**"(machine has two; experiments use one)"**
We tested splitting the model across both cards. It complicated measurement, the
cards lack a fast interconnect, and it didn't pay off — so every result in this talk
comes from a single GPU, which keeps runs clean and repeatable.

## Level 2 — RAM (188 GB)

**"RAM · main memory"**
The computer's ordinary memory, on the CPU side — about eight times the GPU's space.

**"First overflow level — KV blocks that no longer fit on the GPU"**
RAM is the waiting room next door to the GPU: when the GPU runs out of space, blocks
wait here instead of being thrown away. The GPU cannot use a block while it sits in
RAM — it must be copied back first — but that copy is quick, and far cheaper than
rebuilding the block from scratch.

**"(shared with the rest of the machine)"**
This is a shared workstation, so the cache never takes all of it: a guaranteed
margin is always left free for the operating system and other users, checked
automatically before every experiment.

## Level 3 — SSD (2 TB)

**"SSD · disk"**
The slowest level, but by far the largest — the final parking spot before a block
would have to be thrown away entirely.

**"Second overflow level — older blocks, kept instead of recomputed"**
Recomputing a deleted block costs seconds of GPU work; copying it back from SSD
costs a fraction of a second. A slow copy beats an expensive redo.

**"(only a few GB reserved for the cache)"**
Deliberately small. If the cache is big enough to hold everything, nothing is ever
truly evicted, every eviction strategy behaves identically, and there is nothing to
study. Shrinking the disk tier creates the pressure that makes strategy differences
visible and measurable. (This connects directly to the PCR-reproduction slide.)

## Gradient bar & footer

**"faster · smaller → bigger · slower"**
The classic memory-hierarchy trade: each step down gains roughly an order of
magnitude in space and loses speed. The research question in one line: given this
trade, which blocks deserve the fast levels?

**"One shared Linux workstation"**
Others use this machine too — one reason the project has a strict measurement
protocol (pre-run checks, repeated runs, warm-up before measuring).

**"Serving engine: vLLM"**
A widely used open-source LLM serving engine — the same software real deployments
run. Results here transfer to practice; this is not a toy simulator.

**"Model: Qwen2.5-7B"**
An open 7-billion-parameter model: large enough to be realistic, small enough to fit
on one 24 GB GPU.

**"This project decides which blocks live at which level"**
The one-sentence project statement — everything else in the talk is either the
machinery to make that decision or the machinery to measure whether it helped.

---

## Part 2 — "Three rules for the same decision" (policy comparison)

**What is a "block"?**
vLLM chops each prompt's KV cache into fixed pieces — a block holds the saved
computation for a 16-token slice of text. One of our ~6,800-token prompts is ~425
blocks; a full run produces 26,000+ of them (~23 GB). The block is the unit of every
decision on this slide: keep this 16-token slice near the GPU, or push it down?

**"Where does each block live right now?"**
This tells the rule the *price* of each decision. A block can have copies on several
levels at once. Evicting a RAM block whose copy already sits on SSD is cheap — the
data survives, access just gets slower. Evicting the only copy destroys seconds of
prepaid GPU work. LRU cannot tell these two cases apart.

**"How often does this block come back?"**
The closest thing to seeing the future. Recency says where a block *was*; reuse
history says where it is *going*. In our workload the same popular documents are
retrieved by many queries, so their blocks return again and again. Measured: blocks
that return within ~13 requests are worth ~11 points of hit rate; blocks that return
after ~150 are worth almost nothing.

**Why learn the rule (RL) instead of writing it by hand?**
Combining these signals means messy trade-offs: is a frequently-returning-but-old
block worth more than a recent-but-never-reused one? Does the answer change when RAM
is nearly full, or when a safe copy exists below? A human would have to invent
thresholds for every case; learning discovers them from feedback, because the reward
— measured user waiting time — reports which combinations actually helped.

### For Q&A, not for the slide: what the lever survey found

**The finding.** We pulled every lever that could make the learned rule better — a
stronger optimizer, the extra features, chunk-sized actions, a corrected training
environment — and priced each in milliseconds. Best combination: ~+20 ms of waiting
time saved, against a measured 268 ms ceiling for a perfect, future-seeing rule.

**Why the extra signals bought so little: redundancy, not wrongness.** The signals
are real (document identity correlates with future reuse at ρ ≈ 0.5). But a block
that comes back often is *also* a block touched recently, early in a popular prefix
— so once the scorer knows recency and position, the fancy signals add almost
nothing new (adding document identity improved reuse prediction by ΔR² = +0.013,
about 1 % of variance). Like job title barely improving an income guess once you
know the neighborhood and the car: same underlying information, different label.

**Where the rest of the 268 ms went.** Even when the learned rule predicted better
than LRU (it won on hit rate), the winnings were eaten by two costs hit-rate metrics
never see: fragmentation (LRU accidentally evicts whole prefixes; a per-block scorer
shatters them — +23.7 % more load operations) and the compute tax (~40 ms per
request just to run the scorer ~70,000 times). "A policy can win the prediction game
and lose the latency game."

**Scope: "in this regime."** All of this is measured for per-block eviction, on
stock vLLM, with a compact-KV model, on prefix-shaped RAG reuse. Chunk-level
actions, models with bulky KV, or transfer-overlap support each change the
economics — the claim is not "learning can't help caches," it is "here is exactly
what a learned per-block scorer is worth in this well-specified setting, and why."

**Why this is a contribution, not a failure.** A negative result is publishable when
the escape routes are measured shut: the optimizer objection is answered (RLOO
improved 5× over imitation, then plateaued), the simulator objection is answered
(it predicted live results out of sample), the metric objection is answered (the
pricing model converts hit rates to milliseconds and shows where they leak). What
remains is a property of the problem, measured for the first time.

**"So the two blue chips don't matter?" — the precise answer.**
They are the *hypothesis*, and the slide presents them as such. The measured answer
so far, in this regime, is that their marginal value on top of the simple signals is
small — and putting a number on that is the finding. It is not the final word: the
RL training loop is still in progress, and in neighboring regimes (different action
granularity, different model families) the same signals may be worth much more.

### Compact slide sentences (4) for the policy-comparison slide

1. A cache "policy" is simply the rule that decides which blocks stay in fast
   memory when it fills up.
2. LRU sees only how recently each block was used; PCR also watches the queue of
   waiting requests; our learned rule adds two more signals — where each block
   lives and how often it returns — and is trained on real, measured waiting time.
3. Everything else is identical — same engine, same memory levels, same test — so
   any difference between the arms comes from the rule alone.
4. The 0.27 s is the measured value of the *eviction game only*: the gap between
   LRU and a perfect, future-seeing eviction rule on the hardest test (0.10 s on
   the low-reuse control). It caps eviction — not other levers such as prefix
   warming, which are measured separately.

### Ready-to-paste slide text for the policy-comparison slide

**Title options (pick one):**
- Three rules for the same decision
- Who decides what stays in fast memory?
- From hand-written rules to a learned one

**On-slide bullets (the figure carries the detail — keep these short):**
- A cache *policy* = the rule that decides, when fast memory is full, which block gets pushed down
- LRU sees one thing: how recently each block was used
- PCR adds a second: which requests are already waiting in line
- Ours sees two more — where each block lives, how often it returns — and has an actual goal: user waiting time
- The prize is measured: a perfect, future-seeing rule beats LRU by **0.27 s per answer**

**Speaker script (~45 seconds):**
"Every cache needs a policy — that's just the standard word for the rule that
answers: when fast memory is full, what gets pushed down? LRU, the default
everywhere, is one line: throw out the oldest. PCR's contribution is a second
signal — look at the requests already waiting in line, and protect the blocks
they'll need. Our step is different in kind: instead of hand-writing the rule, we
learn it. The learned scorer sees more — where each block currently lives, how
often it comes back — and, more importantly, it optimizes the thing we actually
care about: how long users wait. And the prize is measured, not guessed: a perfect
rule with knowledge of the future beats LRU by 0.27 seconds per answer. That
ceiling is what any smarter rule is chasing. The dashed loop is the honest part:
turning measured waiting time into training feedback is still in progress."

**Transition in (from the architecture/reproduction slides):**
"So the machinery works and the cache is deliberately small — now the question
becomes: who decides what stays in the fast levels?"

**Transition out (to results/current work):**
"So how much of that 0.27 seconds did the learned rule capture — and where did the
rest turn out to be hiding? That's the next slide."

---

## Part 3 — "The data" (two notes)

**Note 1 — what the data is, and why it's built this way.**
The documents are English Wikipedia and the questions are real SQuAD questions
about those same articles, matched by retrieval. Every request is built
documents-first, question-last, in a fixed order — so requests that retrieve the
same documents share an identical beginning, which is exactly what the cache can
reuse.

**Note 2 — one knob, three workloads.**
Corpus size is the single tuning knob — fewer documents means the same ones return
more often — giving three tests: the PCR reproduction (500 articles, 56 % repeat),
the hardest case (50 articles, 58 %), and a low-reuse control (600 articles, 12 %).
One honest flag: our PCR workload is more repetitive than the paper's 40 % target,
so it is more cacheable than theirs.

---

## Part 4 — "Three open problems" (one sentence each)

1. **Hand-written, frozen rules.** Every serving stack ships a fixed, human-designed
   cache policy (vLLM's LRU, PCR's and PEEK's hand-tuned heuristics) — we propose
   replacing the rule with a small RL policy trained in our
   serve → measure → price → train → deploy loop.
2. **The wrong goal.** Where learning exists it targets proxies — offline accuracy
   (KVP) or hit rate — so our RL reward is the measured waiting time of real
   requests on the live engine, with the policy's own compute cost priced in.
3. **Not deployable.** Learned caching today either changes the model's answers
   (KVP drops tokens) or requires engine surgery (PEEK) — our policy only moves
   blocks, keeping answers bit-identical, and acts through the public API of an
   unmodified engine.

Status line to say aloud: the measurement and training machinery is built and
validated; the learned policy itself is the work in progress.

---

## Part 5 — "Reproducing prior work (PCR)" (pcr_reproduction)

1. We rebuilt PCR's test and its two decision techniques on stock vLLM; the third
   — an engineering trick for hiding transfer time — is deliberately absent, which
   is why our 1.9× sits below their paper's 2.47×.
2. The result: extra cache levels make answers ≈1.9× faster, but LRU and PCR's
   smart placement finish 0.04 s apart — the speedup comes from having the levels,
   not from choosing cleverly what to keep.
3. Consequence, and the bridge to every later slide: to study placement rules at
   all, the cache must be made small.

## Part 6 — "What we reused, what we added" (system_vs_pcr)

1. Top half: what we took from PCR — prefix caching (vLLM's flavor) and queue
   preloading rebuilt as engine hooks; layer-wise overlap skipped on purpose
   (transfer engineering, not a decision rule — and now commodity in LMCache).
2. Bottom half: what exists in neither LRU nor PCR — a bounded disk tier that
   makes eviction real, the pluggable learned rule, and the measurement
   instruments.
   *Q&A guard: their 2.47× belongs to their full system including the skipped
   trick — this slide makes no head-to-head claim.*

## Part 7 — "System architecture" (architecture)

1. Color is the story: blue is built in this project — the bounded SSD tier, the
   in-engine policy driver and its three hooks, the TierTracker residency map,
   and the whole measurement layer; gray is stock vLLM.
2. Every experiment flows through this one stack — workload in on the left,
   per-request measurements out at the bottom — and test arms differ only in
   which policy is plugged in on the right.

## Part 8 — "Warming pays the same" (conservation)

1. Left panel: warming saves 208–234 ms per answer whether the selection is
   clairvoyant, naive, or literally random — indistinguishable within noise.
2. Right panel: the same total benefit is only *routed* differently — random's
   few targets keep ~4.6 s each; oracle spreads the same pot widely in slivers.
3. The law: total delivered benefit is invariant — selection chooses *who* wins,
   never *how much*. Deployment consequence: no oracle needed; warm anything
   sensible.
4. The surviving question is the tail: random accidentally helps the worst-off
   requests (best p95/p99); a selector that targets the tail *deliberately* is
   the open experiment — the first objective here that is not conserved.

## Part 9 — "Related work" (related_work)

1. Capabilities, not numbers — results from different papers ran on different
   hardware, workloads, and baselines, so their numbers cannot be compared
   fairly; what can be compared is what each system does.
2. Ours is the only row green in all four columns: a bounded multi-level cache,
   queue awareness, learning from measured waiting time, and unchanged answers.
   *Q&A guards: the 2026 rows are concurrent work (PCR could not have cited
   them, and neither could we at proposal time). HyMCache shares our public-API
   discipline — what stays ours alone is queue-informed warming under a shared
   budget, and the conservation law.*

## Part 10 — "The RL proposal" (rl_proposal)

1. The loop: serve real traffic → measure waiting time → price each decision →
   train in a validated replica (~100× cheaper than live) → deploy a
   microsecond scorer. Four of five stages are built and validated; training is
   the current work.
2. The table below: only ours combines learning from feedback, a real-latency
   objective, cross-request multi-level scope, and answers that stay identical.
3. The takeaway band is deliberately honest: three lanes already carry measured
   answers — eviction ≈ 20 ms of a 268 ms ceiling, PCR's rule ≈ 0, warming
   selection at the mean = 0 by the conservation law — and the open lanes are
   tail-targeted selection and shifted workloads.

## Part 11 — "One policy, four decisions" (four_decisions)

1. The policy makes four kinds of decisions, and we priced each lane before
   betting the learning effort on it: eviction's prize measured tiny (~0.02 s
   of a 0.27 s ceiling), warming at the average measured zero (conservation).
2. The two open lanes — protecting the slowest answers and surviving workload
   shift — are where the RL effort now aims; the shift experiment is running.

*If asked "why show closed lanes at all?"* — because the closures are the
result: nobody else has priced these lanes, and the instrument that closed
them is what makes the open bets credible.

*If asked "what if the shift arms also come back flat?"* — then we say so;
the figure claims nothing about them until they land (footnote states this).
