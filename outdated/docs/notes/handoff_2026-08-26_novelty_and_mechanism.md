> **STATUS 2026-08-27 10:00 — this handoff's open items are now CLOSED.**
> * `tp_interaction` (its "last live candidate") **ran and was REJECTED**: fourth cell
>   +1,361 ± 28 ms, dead centre of the band, dose verified 7.66×. Five eliminations; the
>   mechanism hunt is over and reported as unidentified.
> * `trough_v8` did **not** subtract claim 2. Its apparent falsification used a stale
>   baseline; the same-day control `belady_rec_v8b` reversed it and warming now **costs
>   2,442 ms ± 155, t=+15.8** — ~3× Era 7.
> * NEW and not in this note: `belady_rec_v4` drifted **3,710 ms** between 08-23 and 08-27,
>   so **claim 1's magnitude is under re-derivation** (`bypass_v8b`, ~14:30 today).
> Current state lives in `docs/notes/experiment_ledger.md` and the meeting brief; read those
> first and this note only for the novelty reasoning, which stands.

# Handoff — 2026-08-26 23:00 · novelty sweep + a new mechanism lead

**Written for another session that is running experiments.** No GPU work was done here; this is
a literature sweep plus a deck build. But three findings change what is worth running and two
change how a running result should be read. Read §1 and §3 before touching anything.

Sources of truth unchanged: `docs/meetings/meeting_2026-08-31.md` (brief),
`docs/notes/experiment_ledger.md` (results), `docs/analysis/NOVELTY.md` (novelty, now extended).

---

## 1. DO NOT — three rules that outlive tonight

1. **Do not edit the pre-registration in `scripts/tp_interaction.sh`.** It was written 21:0x on
   08-26, before either arm ran, and it is UNCHANGED. New context found afterwards lives in
   `scripts/tp_interaction.sh.notes` precisely so the pre-registration stays clean. If you learn
   something that bears on the prediction, append to the `.notes` file with a timestamp — never
   revise the prediction after the fact.
2. **Do not say "more information makes it worse."** The v3 inversion (foresight losing to the
   one-bit rule by 1,090 ms; the −1,753 ms marginal) **did not reproduce on v4.1**. Ledger 08-24:
   *"on v4 trough and clairv2 are indistinguishable from each other and from baseline → the
   inversion was a substrate artifact."* The surviving claim is weaker and safe: **perfect
   foresight is worth zero** (`clairv2_v4` +202 ms ± 200, t=1.0). This was live on a deck slide
   until tonight; it is fixed there now.
3. **Do not claim "nobody decides fetch-vs-recompute."** It is false — see §2.

---

## 2. The novelty finding: MTDS is nearest prior art and it narrows us

**MTDS** — *Multi-tier dynamic storage of KV cache for LLM inference under resource-constrained
conditions*, Springer *Complex & Intelligent Systems* 2025, DOI 10.1007/s40747-025-02200-4.
Read at source 08-26 22:55. Three-tier GPU→DRAM→SSD **on vLLM**, 4× A10, PCIe Gen4,
**peer-reviewed** — the only refereed system in the near neighbourhood.

> **"Policy #3: No Load.** If a request does not match any existing KV cache in the database,
> **or if the transfer time for the match exceeds the recomputation time**, it is assigned to
> Class #3."

> "Although reusing KV cache during the prefill stage can reduce TTFT, **limited data transfer
> bandwidth at the edge may lead to excessive loading latency, offsetting the intended
> performance gains.**"

**What must change in how we write:**

- "Nobody decides fetch-vs-recompute" → **false, remove it.**
- "Every deployed system fetches every hit unconditionally" → scope to **"every system we can
  run"** (verified: vLLM OffloadingConnector, LMCache, PCR, Tutti, Mooncake, KVDrive).
- Claim 3's differentiator narrows from *"nobody decides"* to **"nobody decides per hit, from
  measurement."**

**What survives, and it is defensible:**

| | MTDS | ours |
|---|---|---|
| when | per **request**, at prefill onset | per **hit**, at serving time |
| signal | **estimated** transfer vs recompute time | **measured** in-flight bytes |
| attribution | edge bandwidth (a deployment limit) | bytes/token — sign flips on identical hardware |
| their access control | offload **priority across GPUs**, keyed on predicted hit probability | a gate on the **read** path |

Our PCIe dose (08-26 20:51) falsified their class of estimator on our stack: an 8× dose verified
at 7.08× moved the tier's value **8%**. Bytes predict the side, not the magnitude — so a
transfer-time formula built on bytes mispredicts. Same objection already on file against
CacheTune's `r0 = ti/(tc+ti)`. **Two independent systems use the analytical form; we have the
measurement showing it is insufficient.**

**The fact that protects claim 1:** MTDS evaluates **GPT-2 1.5B, Llama-2-7B, Llama-3-8B and
Qwen-3-14B** — MHA and GQA side by side, on one machine, including the exact model we use — and
**never compares their architectures.** The paper does not state the attention variant of any
model. The crossover was in their own results, unlooked at.

**No code released** (datasets only). Cite, cannot run. It baselines against vLLM, Mooncake and
**LMCache**, which independently validates our comparator choice.

Full read, with the four-facts table and what MTDS does *not* establish: `analysis/NOVELTY.md`,
"Fourth sweep (2026-08-26 22:39)".

---

## 3. ~~A NEW MECHANISM LEAD~~ — TESTED 23:30, candidate ELIMINATED on the execution leg

From the same paper:

> *"Empirical results show that as the number of reusable tokens increases, the KV cache loading
> time exhibits a **non-linear slow-then-fast growth trend**, while the KV cache recomputation
> time grows **linearly**."*

**We have assumed load time is roughly linear in bytes.** If it has a knee, then at our prefix
lengths (~6,800 tokens of retrieved documents) **Llama could sit past the knee and Qwen before
it** — producing a large asymmetry from a small byte ratio. That is **exactly the shape the four
dose tests failed to explain**, and no dose test could have caught it: **doses scale magnitude,
not position on a non-linear curve.**

**TESTED, and the answer is linear.** `tools/analyze_load_linearity.py` (26 tests), run against
all 93 banked arms. No GPU touched.

| model | arms | mean-size range | ms/MB ratio | verdict |
|---|---|---|---|---|
| **Qwen** | 32 | 2.44x | **0.879** | **LINEAR — eliminated** |
| Llama | 45 | 1.60x | — | INCONCLUSIVE (lever below the 2x floor) |

**Qwen fit: `time = 3.20 ms + 0.0738 ms/MB x size`, R^2 = 0.9678 over 32 arms.** One line, small
positive intercept. A slow-then-fast knee cannot produce that, and the ms/MB ratio of 0.879 is
*below* 1.0 — ms/MB falls slightly with size, the ordinary fixed-overhead signature and the
**opposite** of the hypothesised shape. Cross-model (confounded): over a **9.2x** size range
ms/MB is flat to 10% and lower at the big end.

**SCOPE — quote it with the verdict.** The counter times transfer EXECUTION, not the requesting
sequence's WAIT. This eliminates the candidate on the execution leg and says nothing about
queueing. Llama is formally inconclusive within-model because no two banked Llama arms differ by
2x in mean transfer size; the cross-model point makes creating that lever low-value.

**So: do not spend a GPU arm on this.** The mechanism is still UNIDENTIFIED and `tp_interaction`
remains the last live candidate. Full entry: ledger 2026-08-26 23:30.

---

## 4. How to read the two runs in flight

**`trough_v8` (claim 2, warming on Era 8).** Whatever it returns, the load-bearing sentence is
directional, not numerical: *policy value is downstream of the fetch asymmetry — warming's only
product is tier hits, so warming can only pay where tier hits are worth having.* The deck states
it that way on purpose and no figure depends on the magnitude. If warming pays on Era 8, that
sentence still holds; it just means Era 8 sits closer to the crossover.

**`tp_interaction` (the last mechanism candidate, Thursday AM).** Pre-registration stands
untouched: three banked cells sit at +1,300 to +1,450 ms; a fourth inside that band is a null,
outside it is the interaction. Falsifier is still paying > +1,000 ms.

New context, which does **not** alter the prediction (also in `tp_interaction.sh.notes`):
MTDS runs **Llama-2-7B without TP** and still reports loading exceeding recomputation.

- **This does not pre-empt the hypothesis.** MTDS observes the *first-order* crossover — for long
  enough prefixes, transfer time > recompute time. That is arithmetic and needs no amplification.
  Our hypothesis is about the **amplification**: ~99 ms/req producing 4,238 ms of TTFT (42.8×) on
  Llama vs 70 ms/req producing 151 ms (2.2×) on Qwen. MTDS never measures that, reports no
  numeric thresholds, and reports no cross-request interference or tail latency at all.
- **If the interaction is CONFIRMED:** MTDS is unaffected; they measured a different, first-order
  thing at TP=1.
- **If it is REJECTED (fifth null):** MTDS's TP=1 observation supports reading it as *bytes
  explain the side at first order; the amplification is separate and still unidentified* — which
  is close to what the PCIe dose already said. Then go to §3's non-linearity check rather than
  another dose arm.

---

## 5. Checked and cleared — do not re-do these

| paper | verdict |
|---|---|
| **RL for multi-tier KV caching** | **none exists.** Nearest are statistical, not learned: Bayesian Beta priors (2604.26968), an online Markov counter (CacheScout 2608.14624), MTDS's predicted hit probability. KVP is single-tier and **names multi-tier as its own future work** |
| **arXiv 2604.26968** (Predictive Multi-Tier) | 6 tiers, Bayesian priors, no RL. **Already publishes the 8–57× bytes/token spread across MHA/GQA/MQA/MLA** and uses it for tier *sizing*. Never asks whether a hit is worth fetching; reports monotonic gains and no tier-hurts case. **Never claim novelty on the variable itself** — claim that it flips the sign |
| **CacheScout** (2608.14624) | Has a gate, and measures 22% cost for ungating — but it gates **background warmup** contending for the **GPU**, not fetch-on-hit contending for the **transfer path**. Corroborates our idle-gating result. Constraint: word claim 3 as gating *the fetch*, never "congestion gating" generally |
| **Kareto** (2603.08739) | No conflict. Offline Pareto tier *capacity* configuration; no fetch-vs-recompute, no bytes/token, no tier-hurts case |

---

## 6. Worth adopting later: partial load

MTDS Policy #2 loads the matching prefix and **recomputes the remainder as an incremental
prefill**. We have only two actions — fetch the whole hit, or recompute the whole thing.
**A congestion-gated *partial* fetch is a strictly larger action space than either system has.**
State it as a limitation and as our strongest future-work line; do not claim it. If a new arm is
ever budgeted for the method rather than the mechanism, this is the one.

---

## 7. Where the deck lives

`slides/08272026/` — 13 slides, `SLIDES.md` talk track, `fig/` (10 SVG + PNG).
The old `figures/` moved to `slides/2026-08-16_archive/` with a `STALE.md` explaining what is
wrong with each (the hardware figures say "one GPU, Qwen-only", which is false for v4.1).

Two figures were corrected tonight beyond the novelty edits:
- `03_five_lanes` — row 3 carried the retracted −1,753 ms foresight number. Now +202 ms ± 200.
- `07_mechanism` — implied Thursday runs **Llama at TP=1**. It does not: the 2×2 is **within
  Qwen** (TP × 8× dose). Llama TP=1 was rejected in the runner's own design notes because it
  cannot hold a 16 GiB KV cache beside 13.5 GB of weights on a 24 GB card, so it would vary two
  things at once — the capacity confound that voided the first disk sweep.
