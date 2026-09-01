# Monday 2026-08-31 — 15 minutes — v4 (Sun 14:45 refresh of the v3 cut deck): 6 slides, 5 figures

**v4u (user, 08-30, amended 08-31) — the deck the meeting actually gets.** 00 how it works today →
01 what always fetching costs → **03 the fixed gate** → **04 what comes next** → 05 plan, with 02 what
we change between 01 and 03. The old ladder slide is gone: **its two steps are now a figure each**, so
the room sees the mechanism and its measured result together instead of three rows of deltas. The
learner (old slide 4), the phase breakdown (03b) and the load sweep (03c) are **appendix** — B13, B11,
B12.

**08-31 (user): the adaptive rule is not presented today — it is next meeting's slide.** It keeps its
whole figure as **B14**, and slide 4 is now the four future-work directions. So today's deck shows the
problem and *one* solved step (the fixed gate, +957 ms), and says plainly what is still open.
**Spoken: 0:45 + 2:15 + 1:15 + 2:15 + 1:30 + 1:30 = 9:30, leaving ~5:30 for questions.**

*Audience: the advisor's group (professors and students). Shape: idea + ask → problem → evidence the
decision pays → is it learnable, and what the learner taught us → plan and asks. Numbers are banked as
of **08-30 14:45 (v4 refresh)** — `NUMBERS.md` is the single source; `data/` holds the plotting inputs;
`START_HERE.md` says what is final and what still lands tonight (T25/T28 by ~22:00, T26 ~02:30, T27 ~07:00).*

**Why v3.** v2 was six slides budgeting 13.5 minutes of talking — 90 seconds of slack in a 15-minute
slot, with professors in the room. Three cuts (user's go, 08-29): the bandit was told twice (ladder row
4 and the whole of slide 5) and is now told once, on slide 4; the phase inset became a strip inside
slide 3 instead of a slide; and the ask moved onto slide 1 as well as the last slide, so an overrun
cannot swallow it. **12:15 spoken, ~2:45 for questions.** *(Superseded by v4u above.)*

**v4i (user, 08-30): a slide 0.** The opening is now a pair — the machine as it works today, then the
same machine with the decision in it. It costs **+0:15 net**, not a whole slide: figure 00 takes over
the setup (tiers, sizes, what a token is), so slide 1 shrinks from 1:45 to 1:15 and becomes purely the
delta. **12:30 spoken, ~2:30 for questions.** If the clock is tight on the day, the cut is slide 0's
second half — say "always fetched, no question asked" over the figure and move on.

**v4a (user, 08-30).** The ask comes off slide 1 — it goes by PM after the meeting, and slide 5 still
carries it. The column it used now answers the question the professor asked first, in the place the
talk first says "token": **what a token is, and what one weighs.** Same slide, same 1:45 — it is a
thing to point at while saying "6,762 tokens", not a thing to read.

**Say this out loud once, at the start of rehearsal: the footers on every figure are there to answer a
question, not to be read.** Reading them roughly doubles each slide.

## 0. How it works today (0:45) — figure 00
The same machine you are about to see, with our idea taken out. Multi-tier KV caching as it ships:
GPU → DRAM → SSD, and **if a tier still has the block, it is always fetched** — however busy the
drive is at that moment. Recompute is not a choice here; it is only what happens when no tier has
the block at all. Point at the grey pill on the NVMe link: *no decision to make*.

Leave them with the footer: **"Nobody asks whether recomputing would have been faster."** Do not
argue it yet — slide 2 is the evidence that the question is worth asking.

*This slide also does the setup work: the three tiers, the token panel, the sizes. Slide 1 is then
one difference, not a new picture — which is why it only needs 1:15.*

## 1. The problem, measured (2:15) — figure 01
**One model, one pair, and the whole motivation.** Llama-2-7B, the same 4,800 requests run twice: once
with every SSD hit fetched, once with every SSD hit recomputed. Nothing else differs. Sort each run's
requests fastest to slowest and the two curves **cross at the 81st percentile**.

- **Below the crossing, fetching wins** — 5.5 s vs 8.1 s at the median, so 2.6 s a request. (The 81st
  percentile is where the two *curves* cross; the *per-request* split is 6 in 10. Do not say "81% of
  requests" — they are different statistics, like the two medians below.)
- **Above it, fetching loses, and badly** — 16.8 vs 10.9 s for the slowest 5%, and **44.4 s vs 12.8 s
  for the slowest 1%**: half a minute of extra waiting.
- **The mean says nothing happened.** Per request, fetching **helps 6 out of 10 and hurts the other
  4, harder than it helps**: about 3 s saved when it helps, about 5 s lost when it hurts. Those
  almost cancel, so the two runs differ by only 0.1 s on average (−100 ± 105 ms, t = −1.0 — the
  figure says it without the sign convention, which now lives on B4). Say this out loud: **look only
  at the average and you would think nothing happens here at all.**

**Land it on the amber box, which is the slide's whole point and is labelled OUR MOTIVATION FOR THIS
WORK:** *nothing in the system knows which side of that line a request is on — it always fetches.
That is the decision we add.* Pause there. It is the one sentence from slide 1 that has to survive
into slide 2, and slide 2's pill is the same amber.

**Expect: "why are those 20% slow? they are the same requests."** They are — and that is the point.
Being slow does not travel with the request: the correlation of per-request TTFT between the two runs
is only **0.29**, and the slowest 19% under fetching average **8.6 s when recomputed** instead of
17.4 s. They are ordinary requests. What differs is **the moment**: slowness comes in bursts — a
request is slow 19% of the time overall but **49% of the time when the one before it was slow**
(469 bursts, longest streak 15), and there is no scheduler wait before they start (0.00 s in both
groups), so the wait is inside the fetch. With 8 requests in flight and MHA pulling ≈10× the KV bytes,
the drive saturates in episodes — queue ~1,500, 120–230 ms per read — and whoever asks during an
episode waits behind it. **So the right answer depends on the drive's state at that instant, not on
anything about the request. You cannot decide it from request features; you have to measure it.**
That sentence is the reason for the gate's design and the honest framing of slide 4.

*If asked "is this just one old model?":* **B4** — the same measurement on Qwen2.5-7B and Llama-3-8B.
The effect follows KV heads (4 / 8 / 32), not the model family: Llama-3 is Llama-2's family and size
class and lands with Qwen at +1,496 ms. Say the mechanism: an MHA request pulls ≈10× the KV bytes and
saturates the drive — queue ~1,500 and 120–230 ms per read on Llama-2, against 74 and 32 ms on Qwen.

*If asked "so GQA is fine — what is left to improve?":* on this workload, **yes, and we measured it** —
the gate on Qwen costs +85 ± 17 ms (t = +5.2, pair `q_none_v2:q_gated_v2`), while on Llama-2 it gains
957 ms and halves the p99. The variable is **whether the fetch path is saturated**, not the
architecture. Do **not** claim GQA would need the gate at higher load: every gate arm here is Llama-2.

*If asked "why are those requests slow — they are the same requests?":* **B10**, which is the whole
answer in one page. *If asked about the drive's own state across arms:* B9. *If asked why the tail
moves between sessions:* B1.

**On the median number.** The ledger's +486 ms is the median of the *per-request paired differences*;
slide 1 shows each arm's own median, so the figure's number is **+2,606 ms (5.5 s vs 8.1 s)**. Quote
the figure's when pointing at the figure. See the note in NUMBERS.md.

## 2. What we change (1:15) — figure 02
Same picture as slide 0, one thing added. **Our idea: decide per SSD hit whether to fetch or
recompute, from what the system measures at that moment.** The grey pill has become the amber one —
that rectangle is the entire change, and it is one branch in vLLM's tier lookup. Why it matters: TTFT is mostly prefill; a hit saves prefill only if
fetching is faster than recomputing it *right now* — and "right now" is a device state the host cannot
see but can measure.

Two things to point at, not read. **Left panel, one sentence:** a token is a piece of text, and what it
*weighs* is the KV it leaves behind — 512 B × layers × KV heads, so 512 KiB on Llama-2 and 3.3 GiB for
one of these prompts; the GPU holds about ten of them, everything else spills down. (That is also the
setup for slide 2's whole point: the weight is set by KV heads.) **Right column, the two choices:**
FETCH or RECOMPUTE. The amber pill sits on the NVMe link because **that link is the only optional
arrow on the slide** — fetch issues that hop, recompute never does — and it says *the CPU decides*,
because nothing on that link decides anything. It fires **on an SSD hit, and only there**: no hit means nothing to fetch, so there is no choice to make. It is one branch in the tier's
`lookup()`: the block is resident, and we either answer HIT (fetch it) or answer MISS anyway (decline
our own hit, and the engine prefills). A GPU or DRAM hit is never gated.

*Not on the slide, but keep it in your pocket* — it was tried there and confused people, so it is a
spoken answer now. **The decision fires about 140 times inside a single request**, because KV is
looked up 16 tokens at a time: 672,568 SSD hits across one 4,800-request run. That is the answer to
"why not learn it with a model?" — the decision is an arithmetic test on bytes in flight because it
runs on the scheduler's critical path, hundreds of times per request. The counter is on
`questions/Q1` if it needs a figure.

The DRAM box carries the answer to "why the CPU at all?" — **the GPU cannot read the SSD; it reads
from here**. That is why an SSD fetch is two hops and why the CPU is on the path at all, and it is
worth one sentence here because it is the first thing the room asked.

**And "fetch" always means one thing here: promote from the SSD.** vLLM checks the CPU primary tier
first and returns HIT before our code is reached, so a DRAM hit is fetched unconditionally and cannot
be declined — which is why the footer says *every SSD hit*, not every tier hit. DRAM hits happen in
both arms of every pair, so they cancel in the paired difference; nothing we report is a claim about
DRAM. (An SSD fetch is two hops — SSD→DRAM over NVMe, then DRAM→GPU over PCIe. We decline the first.)

*If asked what a token is in more detail, or whether the weight depends on the model:* `questions/Q2`.
*If asked whether a fetch is really from the SSD:* `questions/Q1`. *No ask on this slide* — it is on
slide 5, and it goes by PM afterwards.

## 3. The gate: one number, one comparison (2:15) — figure 03
**What we measure, in one sentence:** the bytes already asked of the SSD that have not arrived yet.
One counter in the tier — add on submit, subtract on completion. Not requests, not blocks, not a
rate. Point at the pipe: **256 MiB is 32 Llama-2 blocks, 512 tokens, already asked for and still on
their way.** The rule is two lines: over the cap → answer MISS and recompute; under it → answer HIT
and fetch.

**"Why 256 MB?" is not on the slide — say it, and say it before anyone asks.** It was set by hand on
08-27, "about 32 blocks in flight", and **its sensitivity has never been measured**. The sweep
(128 / 512 / 1,024 MB against 256, one session) is queued and lands Monday afternoon — after this
meeting. Owning that in one sentence is what earns slide 4: the constant is the weakness, and slide 4
is the fix. If you skip it and someone finds it, the same fact costs you the room instead.

**What it buys**, all three on the slide side by side: mean **6.92 → 5.96 s** (957 ± 96 ms, t = 10),
slowest 5% **18.3 → 14.2 s**, slowest 1% **34.9 → 18.5 s**. Same session, one variable. Read the tail
rows out loud — the mean is the smallest of the three effects, and that is the point.

*If asked where the effect comes from within a run:* B11 (fill −270 / steady +278 / +340). *If asked
at what load it starts to pay:* B12 — it loses at 74% load and pays at 84%. **Llama-2 only; do not
generalise it.**

## 4. What comes next (1:30) — figure 04
**A proposal, not a report (user, 08-31): no experiment results on this slide — "imagine we haven't
done anything of that."** Everything we have actually measured lives on slides 1 and 3, in B14, and in
the dates on slide 5. **Three cards, not four** (user: *"maybe just remove 4, three is enough for
now"*). Say the split first — **1 and 2 remove a number we choose by hand; 3 removes a caveat** — then
one sentence per card. Do not read the cards out.

1. **Make the limit adapt.** The gate's limit is one number, chosen by hand for one drive — and a
   drive's speed changes with load, with heat, and with whatever else is running. The proposal:
   derive the limit from the rate the drive is showing right now.
2. **Learn the decision.** A hand-written rule is a shape we picked: one signal, one threshold. Which
   hits are worth fetching may depend on more than that. The proposal: learn it from what each
   decision actually cost.
3. **Beyond one dataset.** Everything in the talk is one workload — Wikipedia articles and SQuAD
   questions. Reuse and prompt length are exactly what the decision turns on, and this workload fixes
   both. The proposal: other corpora and other shapes — long documents, code, chat turns.
**Closing line on the slide:** *everything measured so far is one workload; 3 is what makes the answer
general.* Say the scope out loud before anyone else does.

**If asked "what about other systems?" — the fourth card, cut for time, and a good answer.** vLLM takes
a KV store as a **plug-in connector**, and ours is one of them (`OffloadingConnector`); LMCache,
Mooncake and FlexKV register in the same slot (`LMCacheConnectorV1`, `MooncakeStoreConnector`,
`FlexKVConnectorV1` — all in vLLM 0.26's own factory). So comparing against them is a **config change
on the stack we already run**: same engine, same client, same workload, swap the store. *And why not
PCR or MTDS: they publish no code — which is why we compare against systems that ship rather than
reproducing papers.*

**If someone asks "have you tried any of these?"** — yes, 1 is built and measured (B14, +241 ± 68 ms
on Llama-2) and 2 has two failed attempts we can explain (B13). That is an answer to a question, not
a line on the slide.

### If the rule comes up (it will, from card 1) — B14
The cap is really a **wait budget** — how long a new fetch should be willing to queue. Bytes only mean
time if you know how fast the drive is, so measure it:

> **cap = (bytes this drive actually delivered in the last 2 s) × 0.5 s**, clipped to 64 MiB … 2 GiB.
> In words: as many bytes as this drive can really deliver in half a second, right now.

The picture is the argument: as the drive changes, the measured cap moves with it — **0.85 GB/s (our
own engine competing for the drive) → 425 MB; 3.3 GB/s (the box to itself) → 1,650 MB** — and the
fixed 256 MB is a flat line that cannot move. **Measured, never nominal** is the sentence that
separates this from MTDS Eq. 9.

**What it buys, on top of the fixed gate:** **241 ± 68 ms (t = 3.5)** — mean 6.09 → 5.85 s, slowest 5%
15.3 → 13.6 s, slowest 1% 20.7 → 18.0 s. Same three rows as slide 3, so the two are read the same way.

**Then say the honest part, because the advisor will:** one guess is left — the half-second budget.
Removing it (decide from the measured recompute cost of *this* hit instead) is the rule we bring to
Thursday. Count of guesses: fixed gate 1, adaptive rule 1, the next one 0. *(This is slide 4's card 1,
told at length. Today it is a backup; next meeting it is the slide — figure B14 is already built.)*

### "Why 0.5 s?" — expect this, and answer it in four beats
It is the strongest question available, and the answer is better than a shrug. **Rehearse it.**

1. **What it is.** The budget is a stand-in for *what a recompute costs*: the wait beyond which
   recomputing is the better deal. Waiting longer than that for a fetch is irrational by definition.
2. **We know it is wrong, and by how much.** The ledger's own finding (08-29 15:58): *"the true
   recompute cost is roughly twice c"*, with c = 0.5 s. So the budget is about **half** what it
   should be, which means the rule recomputes **more eagerly** than optimal.
3. **We know what that error does, because we measured it in a harsher form.** The fetch-delay bandit
   compared a fitted fetch delay (~1.2 s) against this same constant c = 0.5 s. "Defer" won nearly
   every comparison: it deferred **52%** of SSD hits, cut the drive's reads by **94%**, removed the
   tail (p99 22.3 → 14.3 s) and paid for it at the median (p50 4.56 → 8.00 s) — **−887 ± 68 ms**
   overall. Our own note calls that *"the MTDS Eq.-9 failure inside our own controller"* — the exact
   failure we criticise in prior work, reproduced by us, caught by us.
4. **So the principled value is not a constant at all.** It is the measured recompute cost of *that*
   hit, which is T30 — zero constants — and it is what Thursday is about. Meanwhile **T29** (running,
   lands Monday afternoon) measures the loss surface around the cap, and its pre-registration says
   the optimum sits **above** 256 MB — the same direction the recompute-cost number predicts.

**If you only get one sentence:** *"It stands in for what a recompute costs. We have measured that it
is about half the real value, we have measured what that error does, and removing the constant
entirely is the next rule."*

*If asked whether a learner beats the rule:* B13 — we tried, and the measured-TTFT learner is 853 ms
behind the rule; the rule is the floor a learner has to sit on.

## 5. Plan and asks (1:30) — text
**Slide 4 said the directions; this slide says the dates and the ask — do not re-list the directions.**
Banked this weekend: the rule in the induced slow state (tie — the constant happens to be right there);
the stock-tier control (vLLM's own DRAM tier costs +30 ms vs no tiers: the effects are the SSD tier's and the
decision's, not our implementation's); the crossing pinned at 80–84%; the rule on the GQA side (Llama-3
−0 ± 38, Qwen −113 ± 17 vs always-fetch — no harm where fetching is cheap, which is what was
pre-registered). Landing Monday afternoon: the cap-sensitivity sweep (T29). By Thursday noon: the
zero-constant rule (T30) — slide 4's card 1, finished.
**Ask, again: an A100 window after Thursday (week of 09-07)** for the replication set — signs transfer; and the
slow-state mechanism is a host property (NVMe sharing the engine's data path), so a box with the drive
on its own root complex is the direct test — ~1.5 days exclusive GPU + local NVMe.
Risks in one line: the substrate state is measured, induced and guarded in three layers, not assumed away.

## Backup (not in the 15 minutes)
**B14 the adaptive rule** — the slide this deck does not show and the next one does; it is the answer to
"what about the constant?" and to card 1 of slide 4 · 02b drive state per arm · 03b the phase inset at full size · 03c the open-loop sweep (now with 0.375) · B1 the
risk-1 mechanism · B2 methodology and the 13-check pairing gate · B3 the LMCache set · B5 the bandit
diagnostic · B6 the full ladder (now with the slow-state rows) · B7 the headroom standalone (T9 ranges) · B8
the controller diagram · B9 the slow-state pair (`data/slow_state_pair.csv`) · B10 the stock-tier control
(NUMBERS.md) · B4 the risk register (text, NUMBERS.md).
