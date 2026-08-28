# Deck — 2026-08-27, 12:00

- `SLIDES.md` — 13 slides: the talk track, what to say, and the numbers to have loaded.
- `png/` — the renders. **This is what you drop into the deck.**
- `svg/` — the editable sources, one per figure.
- `render.sh` — rebuild `png/` from `svg/`.

Slides 1, 6 and 13 are text-only and have no figure. Slide 2b is a second setup figure, not a renumbering.

Numbers come from `docs/meetings/meeting_2026-08-31.md`. That brief wins any disagreement.

## Re-rendering a figure

Edit the source in `svg/`, then:

```sh
./render.sh 07_mechanism     # one figure
./render.sh                  # all ten
```

Two constraints of this renderer, learned the hard way:

- **No `<tspan>`** — it overprints. Use separate `<text>` elements with explicit `x`.
- **No `marker-end`** — arrowheads must be explicit `<polygon>` triangles.

## Figure index

| file | slide | says |
|---|---|---|
| `00_related_intro` | 1b | Introduction to the field: 7 systems by what they bring, tiers, lossless, fetch decision, code. **No "this work" row** |
| `01_setup` | 2 | Three tiers, identical block geometry, blocks 9.1× apart in bytes |
| `01b_workload` | 2b | What a request is: question + top-2 Wikipedia articles, documents first; 78% token reuse; 6,762 in / 16 out |
| `01c_architecture` | 2c | GPU / DRAM / SSD and the links between them; a RAG request; fetch-vs-recompute as the choice |
| `02_rl_plan` | 3 | The serve → measure → price → train → deploy loop we set out to build |
| `03_five_lanes` | 4 | Five decisions priced; four leave a learner nothing, the fifth is not a policy question |
| `04_rl_verdict` | 5 | KVP's recipe nets +45 / +20 ms against a pre-registered +100 ms bar |
| `05_crossover` | 7 | One knob, both signs — throughput twin on the figure; the unconditional-fetch claim scoped to "every system we can run" |
| `06_median_vs_tail` | 8 | A hit buys median (−1.77 s) and sells tail (+33.9 s), drawn to scale |
| `07_mechanism` | 9 | Four eliminated + a fifth closed offline; the Qwen 2×2 with the pre-registered falsifier. **Says UNIDENTIFIED — do not soften** |
| `08_gate` | 10 | Congestion-gated fetch: one local signal, per hit, lossless — **with the MTDS differentiator on the figure** |
| `09_gate_results` | 11 | +667 ms over the best static config; +557 ms inside LMCache; scope included |
| `10_related_work` | 12 | Positioning by *when* fetch-vs-recompute is decided — five stations, MTDS as nearest prior art |

## Corrections already applied

- **`03_five_lanes` row 3** previously read "foresight on top: −1,753 ms" / room left "negative".
  That was a v3 substrate artifact — `clairv2_v4` re-measured at **+202 ms ± 200, t=1.0**, and
  the ledger retracted the inversion on 08-24. The row now says foresight is worth **zero**,
  which is weaker and survives. **Never say "more information makes it worse."**
- **`07_mechanism` implied Thursday runs Llama at TP=1. It does not.** The 2×2 is **within
  Qwen** (TP × 8× PCIe dose), three cells banked, the fourth is the runner. Llama TP=1 was
  rejected in the runner's own design notes: it cannot hold a 16 GiB KV cache beside 13.5 GB of
  weights on a 24 GB card, so it would vary two things at once — the capacity confound that
  voided the first disk sweep — at 4 arms and ~16 h instead of 2 and ~4 h.
- **`05_crossover` said "every deployed system fetches every hit unconditionally."** False —
  MTDS decides. Now scoped to "every system we can run", with MTDS named as the exception.
- **`08_gate` branch labels overlapped the boxes.** The elbow moved from x=700 to x=720 and both
  labels re-placed in clear space.

## Novelty findings, 08-26 web search

- **No RL or trained policy exists in any multi-tier KV cache.** Nearest are statistical, not
  learned. KVP is single-tier and names multi-tier as its own future work.
- **arXiv 2604.26968 already publishes the 8–57× bytes/token spread by attention architecture**
  and uses it for tier sizing. Added to `10_related_work`'s "never claim" box. Our claim is that
  the variable flips the **sign** of a tier's value, not that the variable exists.
- **MTDS** (Springer 2025, DOI 10.1007/s40747-025-02200-4) — **READ 08-26 22:55, and it narrows
  us.** Three-tier GPU→DRAM→SSD on vLLM, peer-reviewed, and its Policy #3 declines to fetch *"if
  the transfer time for the match exceeds the recomputation time."* **"Nobody decides
  fetch-vs-recompute" is now FALSE.** What survives: per-hit-from-measurement vs their
  per-request-from-estimate. It has **no code**, and — the fact that protects claim 1 — it
  evaluates Llama-2-7B (MHA), Llama-3-8B and Qwen-3-14B (GQA) side by side and **never compares
  their architectures.** Now its own station on `10_related_work`.
- **Kareto** (arXiv 2603.08739) — checked, no conflict. Offline Pareto tier sizing.
- **CacheScout** (arXiv 2608.14624) — has a gate, but it gates *background warmup* contending for
  the **GPU**, not fetch-on-hit contending for the **transfer path**. Corroborates our
  idle-gating result. Constraint: word claim 3 as gating *the fetch*, never "gating" generally.

## Mechanism result, 08-26 23:30 — a fifth candidate closed, offline

MTDS reports load time growing *non-linearly, slow-then-fast*. Tested against all 93 banked arms
with `tools/analyze_load_linearity.py` (26 tests), no GPU: **Qwen fits `time = 3.20 ms + 0.0738
ms/MB × size`, R² = 0.9678 over 32 arms**, and ms/MB *falls* with size (0.879) — the
fixed-overhead signature, the opposite of a knee. Cross-model, ms/MB is flat to 10% over a 9.2×
size range. **Execution leg only** — the counter times the transfer, not the requesting
sequence's wait. Llama inconclusive within-model (lever only 1.60×). On `07_mechanism` as a
dashed sub-box, deliberately not a fifth struck-through row: those four are dose-verified live
experiments, this is an offline counter analysis.

## Things that will age

- `07_mechanism`'s amber cell is the thing to edit when the interaction arm lands Thursday
  morning. Pre-registered: three banked cells sit at +1,300 to +1,450 ms; inside that band is a
  null, outside it is the interaction. Falsifier is still paying > +1,000 ms.
- Slide 6's single warming sentence is the only place claim 2 appears, deliberately —
  `trough_v8` can subtract it. No figure depends on it.
