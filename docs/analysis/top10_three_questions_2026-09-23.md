# The ten closest works against three questions — targeted re-read, 2026-09-23

**Why this pass exists.** Six of the ten were last read on 08-27 or 09-02, for different questions. The
risk was never unread papers; it was papers read for the *wrong* question. The 09-22 sweep proved the
point by finding an explicit recompute rule in Mooncake §6.2 and a shipped GPU-gated prefetch stop in
SGLang HiCache, neither surfaced by any earlier pass. This is the same exercise run over the ten.

**The three questions.**
- **Q1 — does a GPU-side quantity enter the decision arithmetic?** Not "does it mention load". Queue
  depth, batch occupancy, running/waiting counts, prefill rate, backlog — does one of them appear in an
  equation, inequality or threshold test? If yes: `yes-measured` (sampled while serving) / `yes-offline`
  (fitted) / `yes-modelled` (analytic or assumed) / `no`.
- **Q2 — is the cost of deciding accounted for?** Directory/index/metadata lookup, planning, matching,
  any per-request overhead the policy itself adds. `measured` / `asserted` / `absent`.
- **Q3 — is a hit treated as spanning levels?** Does one prefix live partly in GPU, partly in DRAM,
  partly on storage, and does anything decide **where to stop loading** — or is it one binary decision
  about one hop? `per-level` / `one hop`.

**Method.** Targeted, not a full re-read: to the parts of each paper that could answer these, read
properly. Every quotation in this file and in the ten note sections was grepped as a literal string in
the `pdftotext` extraction before it was written. Where a quote spans a line break, it was verified
against a whitespace-joined extraction. Per-paper detail and the quotes themselves live in
`docs/analysis/reference_notes/<slug>.md` under the heading
`## Re-read 2026-09-2X against the three questions (GPU price / decision cost / per-level)`.

**Ranking note.** The registry changed *during* this pass: SGLang HiCache was admitted at rank 3
(`09314bd`) and Mooncake refused (`62bbd0d`), which pushed CacheFlow→4, MTDS→5, IMPRESS→6, LMCache→7 and
evicted **HBF Sucks?** from the ten. The table below covers the ten named for this task (the 09-22
snapshot), so it includes HBF and excludes HiCache — HiCache was read by the sibling agent and its
answers are in `sweep_0922_gpu_load_prior_art.md` and its own note. Ranks shown are the **current** ones.

---

## The table

| # | work | Q1 GPU price | Q2 decision cost | Q3 levels | what this changes for us |
|---|---|---|---|---|---|
| 1 | **py-kvcache** (2609.11744) | **no** (paper) / **yes-modelled** (code) | **measured** | one hop (per-level *pricing*) | Paper: *"Nothing is measured or fitted while serving."* Code: a real per-hit `t_recompute ≤ t_load` test with a `gpu_wait` term — but `gpu_wait = 0.0` at the top of every `plan()` and only accumulates the recomputes that same call just created. Never the engine's backlog. **Q2 is the hit**: they built a filesystem-metadata microbenchmark, report 1.17–1.21 M lookups/s against a workload demanding ~170/s, and measure *"the first file read begins approximately 6 ms after cache lookup starts"*. The directory question is not open. |
| 2 | **Cake** (2410.03065) | **no** | **measured** (aggregate, unquantified) | one hop | Algorithm 1 contains no cost term at all; adaptation is a race — *"whenever I/O or compute availability changes, the merging point of the two processes shifts accordingly"*. GPU utilisation is an **axis they set by hand** (token-budget share = "50% GPU utilization"), never a signal. §5.8 measures engine-step duration and concludes *"negligible overhead, as it only performs a lightweight check"* — true only because its storage is a simulated sleep. The cleanest contrast for "measured in-run". |
| 4 | **CacheFlow** (2604.25080) | **no** | **absent** | one hop | Builds its entire framing on contention — *"critically ignore resource contention under batched serving"* — then prices it with a per-request length: *"CacheFlow prioritizes requests with the largest remaining recomputation cost"*. No occupancy, no queue depth. `L∆` is *"lightweight offline profiling"*. Zero discussion of its own per-step global re-sort cost. **The proof that naming contention and pricing it are different acts.** |
| 5 | **MTDS** (s40747-025-02200-4) | **no** | **asserted** | one hop | Eq. 9 is nominal PCIe bandwidth and nothing else; *"Assuming the PCIe transfer bandwidth is Bw"*, and they concede it *"overlooks GPU computation initialization overhead and PCIe transfer setup time"*. Decision cost discharged by asymptotics — matching *"must be both fast and reliable"*, no number. Policy #1 fires on *"the DRAM database"*; SSD is an eviction sink. **One resource, one hop, zero decision cost** — now quotable as a three-way separation. |
| 6 | **IMPRESS** (fast25) | **no** | **measured** | **per-level** | Serves one prefix piecewise from three levels: the match is the run *"whose KVs are stored in GPU memory, CPU memory, or disk"*, and *"If KVs in R_important are not in GPU memory, they are loaded from disk or CPU memory"*. And it prices its own index: *"it averages only 6% of our system's overhead"*, build time *"less than one minute"*, off the critical path. Kills two of our corollaries at once. Survivor: its stopping point is chosen in **token-importance space**, never by a per-level cost comparison. |
| 7 | **LMCache** (2510.09665) | **no** | **asserted** | one hop | Asks for the rule twice and builds neither: *"adaptive decisions between KV cache loading and prefilling need to be made"*, and §8.7's ask is **context length alone**, parameterised offline by link bandwidth — no queue or rate term. Decision cost is one sentence of design intent — *"it does not introduce overheads (e.g., inter-process communication) at API level"* — with **no lookup/controller latency number anywhere**, which for a shipped production system is a citable gap. `min_retrieve_tokens` appears 0 times in the paper. |
| 8 | **Cache-Craft** (2502.15734) | **yes-modelled** | **absent** | **per-level** | The only one of the ten with a GPU *time* in a formula: Eq. 16 sets preload depth from `(1 − T_prefill/T_load)`, *"𝑇𝑝𝑟𝑒𝑓𝑖𝑙𝑙 is prefill computation time and 𝑇𝑙𝑜𝑎𝑑 is KV loading time"* — never said to be sampled while serving, and it sizes a *preload depth*, not a fetch. Genuinely per-level: *"the most frequently used chunk-caches are stored in GPU, less frequently ones in CPU, and infrequent ones in SSD"*, with the levels priced separately (*"0.03s from the CPU and 0.59s from the SSD"*). Online planning (metadata probe + Algorithm 1's per-layer sort and entropy argmax) is never timed; the framing is *"masking any overheads"*. |
| 9 | **IMNS** (imns26) | **no** | **absent** | **per-level** (analysis only) | **Publishes our contribution-2 observation, on our exact stack.** *"whether loading wins depends on object granularity and the boundary between GPU-resident and storage-resident reuse. If the remaining unmatched suffix is tiny, retrieving a whole partial chunk may be worse than recomputation."* With a number: *"only the tail remains logically useful after GPU prefix matching … about a 6.7× read amplification"*. Builds nothing — *"We do not propose a new serving engine or a new KV policy"* — and its remedy is layout, not policy. |
| 10 | **CachedAttention** (2403.19708) | **yes-modelled** | **absent** | one hop | **Puts a prefill-rate term in a load-vs-prefill inequality, in ATC'24**: *"Imperfect overlapping happens when Tload Lhist > Tpre f Lnew, which indicates that the transmission time is larger than the partial prefilling time"*, sizing `Sbuf = B(Tload·Lhist − Tpref·Lnew)`. Analytic per-token constants; it sizes a read-buffer, never whether to fetch. The queue-as-prediction reading **survives and is now grep-anchored**: the look-ahead windows are bytes/bytes capacity ratios (`Lpw = Cmem/Skv`) and eviction is membership-exemption — nothing priced. `index`, `metadata`, `hash`, `lookup`: **0 occurrences in the whole paper.** |
| — | **HBF Sucks?** (2608.11668) *(evicted from the ten during this pass)* | **no** | **absent** | one hop | Design-time placement tests, no runtime policy; `f` is an aggregate campaign statistic. But it holds a **ceiling** next to ours: *"The exposed fraction is a hard ceiling on any media improvement; even an infinitely fast tier (𝑘 → ∞) cannot beat 𝑓."* and claims *"which no serving study has measured."* Its connector number (399 vs 1,293 s) is the cost of *using* the tier, not of deciding. |

**Tally.** Q1: **zero `yes-measured`**, three `yes-modelled` (py-kvcache's code, Cache-Craft, CachedAttention),
eight `no`. Q2: three `measured`, two `asserted`, six `absent`. Q3: three `per-level`, eight `one hop`.

---

## Claims at risk

Named by the sentence, not the paper, so each can be fixed in place.

**1. "We are first to put a storage term and a GPU term in one inequality." / "Nobody compares load time
to prefill time." — DEAD, and older than we thought.**
CachedAttention (ATC'24) compares `Tload·Lhist` against `Tpref·Lnew` in §3.2.1. Cache-Craft (SIGMOD'25)
divides one by the other in Eq. 16. py-kvcache's repo does it per hit with a `gpu_wait` term. The
proposal's *"What none of them may claim"* paragraph (§5, added 09-22) names py-kvcache, HiCache and
Mooncake — **CachedAttention and Cache-Craft must be added to that same paragraph**, or the paragraph
reads as an incomplete disclosure. The surviving separation is unchanged in substance but must now be
stated positively: *the terms are sampled from the engine while it serves and are load-dependent;
everywhere else they are analytic constants or offline curves, and everywhere else they size an overlap
or a preload depth rather than deciding whether to touch the tier.*

**2. Contribution 2's founding observation — "a hit is not one thing; it is a prefix held partly in GPU,
then CPU, then SSD" — is already published, on our exact stack, with a number.**
IMNS (IEEE IMNS 2026, rank 9, in our own top ten, read 09-02) states it and quantifies it at 6.7× read
amplification. IMPRESS serves one prefix from three levels. Cache-Craft places chunks per level and
prices the levels separately. §5.2 *"Position against the neighbours"* currently lists MTDS, py-kvcache
and HiCache and **mentions none of these three**. That paragraph is the single most exposed passage in
the proposal. What survives: nobody chooses the cut **by price, per level, in-run** — IMPRESS cuts in
token-importance space, Cache-Craft's placement is frequency-ordered and static, and IMNS's remedy is
layout (*"Finer-grained persistence for partial tails"*) with no mechanism at all.

**3. "Nobody prices the cost of their own decision." / the `t_dec` framing as an open question. —
WEAKENED on both halves.**
py-kvcache built a dedicated filesystem-metadata microbenchmark and reports both a throughput headroom
(1.17–1.21 M lookups/s vs ~170/s demanded) and a latency (*"approximately 6 ms"* from lookup to first
read); IMPRESS reports its probe cost at 6% and its index build at under a minute off-path. The board's
directory/checking-time question (09-14) therefore has partial published answers. The defensible form is
narrower: *no one puts the decision's own cost inside the decision, and no one measures it under load* —
and note that IMPRESS's 6% has an undefined denominator and no absolute per-request time, which is the
only daylight left there. Do not lean on it harder than that.

**4. Claim (c), the ceiling — needs explicit scoping against HBF Eq. 7.**
HBF bounds what a faster *device* can be worth and says *"which no serving study has measured."* Ours
bounds what *deciding* is worth. Both are ceilings on a tier; a reader who knows HBF will collide them.
Never write "first to bound the tier" unqualified. Secondary problem: HBF was **evicted from the ten
during this pass**, so if the ceiling sentence cites it, the citation now points outside the table —
rehome it before the deck is built.

**5. Memory note `prior-art-retired-three-claims` — one word of precision on MTDS.**
"MTDS learns its length thresholds from recorded load times" is upheld, but the metadata module records
the load time and *"the estimated recomputation time"*. **Never write "MTDS measures both times in-run."**

**6. A blanket "prior work makes one binary decision about one hop" is now false** and must never be
written as a blanket. It is true of MTDS, LMCache, CachedAttention, Cake, CacheFlow and HBF; it is false
of IMPRESS, Cache-Craft and IMNS.

**What takes no damage.** Claim (a), **measured in-run**, is untouched and is now the load-bearing one:
**not one of the ten lets a queue depth, batch occupancy, running/waiting count or prefill rate sampled
while serving enter a decision.** Zero `yes-measured` across eleven works. Every GPU term found in this
pass is an analytic constant, an offline curve, or — in py-kvcache's code — a model of the planner's own
output re-zeroed on every call.

---

## Ranking implications

- **IMNS (9) → raise it.** It is the only work of the ten on our exact stack (vLLM + LMCache + local
  NVMe) that puts the GPU/storage boundary at the centre of the fetch-vs-recompute question, and it is
  the one that pre-empts our newest contribution's framing. It ranks low today because it proposes
  nothing; by the registry's own rule (proximity to *our contribution*, not to a mechanism) that
  undersells it. Recommend promotion — the user's call, and it needs an eviction to pay for it.
- **IMPRESS (6) → closer; re-check the 5/6 ordering against MTDS.** It beats MTDS on two of the three
  questions (per-level, decision cost measured) and loses only on "declines a hit".
- **CachedAttention (10) → closer as a *hazard*, not as a competitor.** It never decides anything, so it
  stays low on the registry's criteria — but on claim (b) it is now the most dangerous paper in the
  table, and the rank does not communicate that. Flag it in the note rather than moving it.
- **Cache-Craft (8) → closer on Q3.** The only work that both spans levels and prices them per level,
  and the only one with a GPU time term in a published equation. If the per-level contribution stays in
  the proposal, Cache-Craft is the work to beat on placement.
- **CacheFlow (4) → further.** Clean `no`/`absent`/`one hop`. Its value to us is rhetorical (contention
  named but unpriced), not competitive. Rank 4 is generous on the registry's criteria.
- **HBF Sucks? (evicted during this pass) → the eviction case is weaker than it looked.** On the ceiling
  axis it is the closest published competitor to claim (c). Eviction is defensible on the other criteria
  (simulated, no decision, 16–66× faster device), but the ceiling citation must be rehomed first.
- **MTDS (5), Cake (2), LMCache (7), py-kvcache (1) → unchanged.**

---

## The single most uncomfortable finding

**Our newest contribution — the per-level "where to stop loading", the one the professors' own question
produced on 09-21 — has its founding observation already published, by an IEEE paper that is rank 9 in
our own top ten, measured on our exact stack, with a number attached.** IMNS: *"whether loading wins
depends on object granularity and the boundary between GPU-resident and storage-resident reuse. If the
remaining unmatched suffix is tiny, retrieving a whole partial chunk may be worse than recomputation."*
We read that paper on 09-02, for a different question, and filed it as "its remedy is layout; ours is
policy" — which is still true and is still the escape, but it means §5.2 currently presents as new an
observation we have had in the building for three weeks. The fix is cheap and must happen before the
deck: cite IMNS as the measurement that motivates contribution 2, and claim only the mechanism — the cut
chosen by price, per level, from rates and queues measured in-run.
