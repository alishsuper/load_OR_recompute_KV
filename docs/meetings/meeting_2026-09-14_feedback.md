# Professors' feedback, Mon 2026-09-14 — what was said, what the record says, what we do next

Relayed by the user after the meeting (three points). Each point gets: their words as relayed, the verdict from the
record (every quotation grepped in the PDF text), and the sentence to take back to them.

## 1. "Smart scheduling under heavy load" (= our fetch-or-recompute) — "there is already a paper discussing this"

**The paper**: FairCache (Bai, Gao, Xu, Zhao, Zhou, Wong; IEEE TPDS 2026; `reference_notes/faircache-tpds2026.md`).
Public code on vLLM 0.6.2 + LMCache. Downloaded by the professors' institution on 09-11.

**Verdict: the match is on the word *scheduling*, not on the decision.** FairCache is a multi-tenant **fairness**
system. It decides two things: *which tenant's request runs next* (`u* = argmin CPI_u`, start-time fair queuing over
`CPI = α·(prefill − hit tokens) + β·decode + γ·hit tokens`) and *which block is evicted* (cold-first by an exponential
reuse model, then the tenant with the largest footprint). It never decides whether a hit is loaded:

> *"When a new request's prefix matches the KV cache in the caching system, the serving system retrieves the hit KV
> cache from the off-GPU caching layer to the GPU HBM rather than recomputing it."* (§II)
> *"A cache hit triggers the transfer of KV states corresponding to T_C^r tokens from host memory to the GPU over
> PCIe."* (§IV-B1)

"Recompute" appears twice in 17 pages, both times as the thing caching avoids. Its I/O price γ is a constant:
*"We obtain these coefficients via one-time offline profiling"*, *"α : β : γ ≈ 1:10.71:0.07"* — a hit's transfer is
7 % of a prefill token, fixed per model-hardware pair, host memory only, and the number exists to **charge** the
tenant (*"The cache-hit tenant saves the prefill term but pays for the I/O it triggers"*), not to choose.

**Where the user is right, and how to say it:**
- *Different layer.* FairCache sits above the load path (batch composition); ours sits inside it
  (`LocalDiskBackend.batched_contains`: a declined chunk reads as absent; `submit_put_task`: admission). A
  FairCache-scheduled request still passes through our hook. Same stack, orthogonal, composable.
- *Their constant is the one we measured to be wrong under load.* γ = 0.07 α offline; on Llama-2 / Crucial the
  measured load cost is 767 µs/token vs a 274 µs/token prefill (γ/α ≈ 2.8, `mtds_eq9_binding_2026-09-10.md`). A
  profiled γ under-charges a saturated tier forty-fold — which makes *their* Matthew effect worse, not better. Our
  rule is what their price index would need to be true under load. That is the constructive sentence.
- *The word to drop is "scheduling".* Pitch it as **an admission decision on LMCache's load path: for each hit,
  load or recompute, decided from the measured state of the tier at that moment**. The professors heard
  "scheduling under load" and reached for the scheduling paper on their desk.
- *The ladder to show them* (each rung verified in RELATED_WORK §0): LMCache §8.4/§8.7 names the decision and ships
  no rule → MTDS (Jan 2026) decides on a nominal bandwidth constant → Cake / CacheFlow split the fetch and never
  withhold it → ours declines on the measured rate and the bytes queued ahead. On LMCache 0.5.4 it recovers
  2,859 ± 107 of the tier's +3,373 ms cost on Llama (T76) and is inert where the tier already pays (Qwen, T53).

**Caveat to keep:** if they meant a *different* paper, ask for the title. If it was FairCache, ask them which sentence
in it decides load-vs-recompute — there is none, and the paper's own §II says the opposite.

## 2. "Novelty from a fetch/recompute condition on token size" (LMCache §8.7's sentence)

**Verdict: not novel as stated — and the record shows why the token count is the wrong variable at our lengths.**

1. *It is LMCache's own published recommendation* (§8.7: *"loading should be enabled only when the context length
   surpasses the crossover point where loading becomes faster than prefilling"*). Implementing an author's stated
   recommendation is engineering the authors can ship in any release (memory `lmcache-novelty-check-0902`: the
   prior art that retires this claim would arrive as an LMCache release, not a paper).
2. *It is already implemented in the literature.* MTDS Policy #3 — No Load when *"the transfer time for the match
   exceeds the recomputation time"* (Eq. 9, nominal PCIe bandwidth; vLLM, GPU+DRAM+SSD, Jan 2026). CacheFlow's
   offline-profiled length threshold L_Δ is the continuous cousin. Both in RELATED_WORK §0 since 09-02.
3. *Tokens cancel.* At RAG lengths both sides are linear in L: `load = L·bytes_per_token / B_w`,
   `recompute = L·c`. The rule reduces to `bytes_per_token / B_w ≥ c` — a per-(model, device) constant that selects
   always-fetch or never-fetch for the whole run. We ran exactly this rule inside LMCache (**T82**, 09-12): at the
   nominal 3.5 GB/s it **declined 0 of 575 hits** (+11 ± 103 vs plain disk: always-fetch under another name); at the
   *measured* ~0.7 GB/s it declined 84 % and tied our rule (+54 ± 30). On Qwen it cannot decline at any bandwidth
   (0.18× of the threshold). The 256K-token crossover LMCache measured is the long-context regime (quadratic
   attention on B200) over a fixed 32 Gbps network link. Ours is a local SSD whose delivered rate is what the queue
   leaves (0.5–0.8 GB/s under the 400 GB footprint vs 3.5 nominal) — so the crossover moves per request, and the
   rule that finds it per request is the contribution. The token-only rule is its fixed-bandwidth special case.

**Where their instinct is right (put this in the proposal, it costs nothing and it is true):** length re-enters at
the two ends. At the short end a per-load **setup cost** (file open, serial object loads — LMCache §8.4's "when the
input context is short") makes tiny hits not worth loading regardless of bandwidth; at the long end the **quadratic
prefill term** makes recompute superlinear and favours loading. The general rule therefore has three terms:

    decline iff  t_setup + (Q_ahead + L·b) / B_measured  ≥  c₁·L + c₂·L²

Their rule is the case `t_setup = 0, Q_ahead = 0, B fixed`; MTDS-measured is `t_setup = 0, Q_ahead = 0`; ours is
`c₂ = 0` (no request of ours is long enough for it to bind). Whether `t_setup` is measurable on the LMCache disk path
from banked load timings is a two-hour off-engine fit (T104 below). If it is significant, a length threshold exists at
the short end and we say so with their name on it.

**The sentence for them:** "You are right that a crossover exists. LMCache found it in context length because their
bandwidth was fixed. On a local tier the bandwidth is not fixed — it is what the queue leaves — so the crossover
moves with every request. We ran the length rule on our machine: it never fires. The rule that measures the rate and
the queue fires on 84 % of hits and recovers 2.9 of the 3.4 seconds the tier costs."

## 3. "Provide a methodology proposal — your thinking, from the existing papers, not from experiments"

**Deliverable:** `docs/proposal/methodology_proposal_2026-09-14.md` (drafted the same day; the user edits before it
goes out). Shape: problem in LMCache's words → the ladder of what exists (with FairCache placed on its own axis) →
the method as three rungs (the measured fetch rule with the three-term cost model; store admission by the recompute
asymmetry, gated by the measured sign; a residual learner that budgets its footprint) → how it differs from each
neighbour → evaluation plan → risks and what would falsify each rung. Our banked numbers appear only in a boxed
"preliminary evidence" section, labelled as motivation, so the document reads as thinking rather than results — which
is what they asked for — while the numbers show the thinking has already been checked once.

**Framing decision taken in the draft (user to confirm):** accept the professors' token-size rule as the *first rung*
of the method (it is LMCache's own recommendation and a one-line arm), and show in the same document where it is
silent. This turns the disagreement into a ladder they proposed the bottom of.

## Queue consequences (added to `data/task_queue.json`)

- **T103** (P1, off-engine): the methodology proposal — draft today, user review, send. Passes if every claim in it
  maps to a verified quote or a banked arm and the FairCache separation is in it.
- **T104** (P2, off-engine, ~2 h): fit `t_load = t_setup + bytes / B` on banked LMCache load timings; report whether
  `t_setup` is significant. Gives the professors' length rule its regime, if it has one.
- **T100** (prior-art sweep, Tue): FairCache is now read and placed; the sweep still owes the three re-worded claims.

Related memory: `professors-feedback-0914`, `advisor-ultimate-goals`, `lmcache-novelty-check-0902`,
`prior-art-retired-three-claims`, `quotes-verified-at-source`.
