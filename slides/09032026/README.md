# Deck — 2026-09-03, small internal meeting: LMCache explained, then our proposal

**Ten figures, three parts: what LMCache is (1–5) · our motivation, in LMCache's own words
(6–7) · who has been here before, and what we do differently (8–10).** `OUTLINE.md` is the
talk, one paragraph per slide. Nothing on the ten deck figures is a measurement of ours — the
deck is a proposal. What we have already measured inside LMCache is one click away as **B1**.

Self-contained, per the standing rule: **every figure this deck uses lives here**, as `svg/`
(source) and `png/` (what goes into the deck), numbered in slide order. Nothing points at an
older folder.

## Figure index

| slide | png | what it shows | sources |
|---|---|---|---|
| 1 · why keep the KV at all | `png/01_why_reuse_kv.png` | The same prompt three times: first seen (prefill for every token), seen again with the KV still on the GPU (vLLM's prefix cache), seen again with the KV outside the GPU (**LMCache's job: the amber bar**). Below: why the KV cannot stay on the GPU (65,536 tokens ≈ 10 prompts) and what a token weighs (512 / 128 / 56 KiB on the three models). Bars are schematic and say so | tier geometry derived from `fig_0831.GEOMETRY`; the abstract quote |
| 2 · what LMCache is | `png/02_what_is_lmcache.png` | Three columns: the engine (vLLM/SGLang, 16-token pages, GPU-only prefix cache) · **LMCache** (connector · cache engine in 256-token chunks · storage backends · control API) · the tiers below the GPU (DRAM, local disk, remote). Two uses: context caching, PD disaggregation | paper §1, §4, §6, §7 |
| 3 · one request through vLLM and LMCache | `png/03_request_path.png` | **The "how vLLM is used across the tiers" slide.** Six numbered steps on the left (arrive · the scheduler asks the connector · LMCache looks it up tier by tier · the connector answers N tokens or None · load the hits while prefilling the rest · store the new KV down), the three layers on the right with the numbered arrows. Names the paper's seven connector functions (Table 2) | paper §6 Table 2, §5; `docs/guide/03-vllm-offloading.md` |
| 4 · what makes it fast | `png/04_what_makes_it_fast.png` | Their three contributions as three cards: batched movement (16-token pages vs 256-token chunks; **Table 5: 400 vs 88 Gbps**), compute/I-O overlap (layer pipelining; prefetch during the queue wait; 1.46×), the standard connector (7 functions; control API; backends). Footer: **whether to load is not one of the three** | paper §5, §8.6, Table 5 |
| 5 · what it reports, and the tier it does not | `png/05_what_it_reports.png` | Left: the headline (8× H100, 500 GB DRAM; 1.9–8.1× TTFT at QPS 1, 2.3–14× rate, up to 15× throughput). Right: **what each tier got** — GPU and DRAM measured, remote measured once (§8.4, 15 Gbps ≈ 1.9 GB/s — SSD-class bandwidth), **local SSD not measured**. Bottom: their production lessons, including the one that runs the other way (22–32% lower TTFT from a ~1 GB/s object store) | paper §8.1–8.4, §9 |
| 6 · their own sensitivity study | `png/06_crossover.png` | **Motivation 1.** A schematic of their Figure 15 (prefill on B200 vs loading at 32/64/128 Gbps; crossover at 256K tokens at 32 Gbps — labelled as a schematic, not their data) beside the two sentences: §8.4 *"adaptive decisions … need to be made"* and §8.7 *"loading should be adaptive"*. Third card: what they built for it — nothing; the connector can defer (return None) but not decline; v0.5.5rc3 checked 2026-09-02 | paper §8.4, §8.7, Table 2; memory `lmcache-novelty-check-0902` |
| 7 · what we want to build | `png/07_our_idea.png` | **Motivation 2 / the proposal.** On a disk hit: *is fetching cheaper than recomputing, right now?* → report the HIT (LMCache loads) or report a MISS for now (vLLM prefills; the KV stays on disk). Right: where it sits in vLLM terms (the connector's answer to `get_num_new_matched_tokens` is the only thing that changes) and the three versions of the rule in order: fixed → adaptive → learned (kept only if it beats the rule alone) | `lmcache_hook/rlkv_lmcache_gate.py` (the mechanism); advisor goals 6–7 |
| 8 · who has been here before | `png/08_existing_works.png` | The top three of `data/related_top10.json`, in rank order: **Cake** (ICML'25, on LMCache+vLLM: splits, never decides; names our rule as future work), **MTDS** (the one that declines a hit — from a per-request estimate, on the DRAM→GPU hop), **IMPRESS** (FAST'25: publishes the effect; loads less, lossy). Each: what it does · where it stops · code | the three PDFs; `docs/analysis/reference_notes/` |
| 9 · what we do differently | `png/09_differently.png` | A five-column matrix (decides? · signal · the tier it prices · lossless · code) for LMCache, Cake, MTDS, IMPRESS and ours; below, the two things none of them has (a rule that adapts to the drive; a clairvoyant bound on the decision) | `docs/analysis/RELATED_WORK.md` §0 |
| 10 · how we get there | `png/10_plan.png` | Five steps: reproduce LMCache on our box · install the decision in their disk backend · make the rule adaptive · learn on top of the rule (kept only if it wins) · price it against always-fetch, never-fetch and a clairvoyant gate. Side cards: what we report, what we do not do. Footer: SGLang only if the vLLM result asks for it | advisor goals 1–7 (memory `advisor-ultimate-goals`) |

**Backup — one click away, not in the talk:**

| # | png | show it when |
|---|---|---|
| B1 | `png/B1_lmcache_measured.png` | someone asks *"have you actually run LMCache?"* — steps 1 and 2 of the plan have run once with the fixed rule: their disk tier on Llama-2-7B, three 1,000-request arms in one session. **Computed from the result files** (`lm2_cpuonly`, `lm2_disk`, `lm2_disk_gated`, the 08-28 06:08 set), never retyped. LMCache 0.5.3 on its own vLLM 0.27.1 — the version measured, not the one installed now (0.5.4) |

## What this deck is careful about

- **Every quotation is verified at source.** `tools/fig_0903.py` keeps a registry (`QUOTES`) of
  every sentence printed in curly quotes; `q()` refuses an unregistered one, and
  `tests/test_fig_0903.py` greps every fragment in `pdftotext` output of the PDF it cites, and
  checks that every “…” span on every figure is a registered quotation, whole. (A summariser
  fabricated a Cake quote on 09-02; this is the guard.)
- **No result of ours on the deck figures.** A test fails any of 01–10 that carries a ±, a
  t-value, a result file or "ms faster". B1 is the only figure with measurements.
- **Numbers are derived, not typed.** The token weights, the GPU tier size and "≈10 prompts"
  come from `fig_0831.GEOMETRY`; B1's deltas come from the result files.
- **Nothing visual claims a result it does not have.** Slide 1's bars say "schematic, not
  measured"; slide 6's chart says "schematic of their figure … not their data points".
- **PCR and PEEK are not named** (professors, 09-02: LMCache is the focus); a test checks it.
  Never "SOTA", never a TTFT win.

## Rebuild

```sh
.venv/bin/python tools/fig_0903.py     # svg/ — every figure self-checks before it is written
slides/09032026/render.sh              # svg/ -> png/ (or name one figure: ./render.sh 06_crossover)
.venv/bin/python -m unittest tests.test_fig_0903
```

## Renderer constraints (ImageMagick `convert`)

No `<tspan>` (it overprints), no `marker-end` (arrowheads are explicit `<polygon>`), no
`stroke-dasharray`, no `opacity` (translucency is blended into the colour). All four are
enforced by the tests. Every string inside a box goes through `fit()`, which refuses a line
that does not fit its column, so a figure that builds is a figure whose text fits.
