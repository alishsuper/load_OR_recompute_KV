# Deck — 2026-08-28, noon (1:1)

> **Status (08-28 07:27): work in progress — overnight results are in.** Drift A/B named **CPU power state** (fig 7); claim-1 pair: tier on Llama at `performance` is neutral on the mean (−100 ± 105 ms), pays the median, costs p99 3.5× (fig 6, now titled *two behaviours*); LMCache equal-length set: our gate recovers −195 ms and 2 s of p99, gated disk beats no disk −303 ms (fig 9); gate sweep complete (fig 8). **Pending before noon: the closed-loop Llama gate pair (~11:15)** — it would update slide 9's left panel and the brief's §0 sentence. Run `.venv/bin/python tools/fig_1on1.py && ./render.sh` before touching the deck. The brief's new §0 is the one-page overnight summary.

Self-contained: **every figure the deck uses lives here**, as `svg/` (editable source) and `png/` (what you drop
into the deck), numbered in slide order. Nothing points at an older folder. Rebuild `png/` with `./render.sh`.

- `SLIDES.md` — the slide order and what each slide says.
- `HANDOFF.md` — how the three regenerated figures are built and what changes overnight.
- Numbers come from `docs/meetings/one_on_one_2026-08-28.md`. That brief wins any disagreement.

## Figure index

| slide | png | svg | status |
|---|---|---|---|
| 1 hardware | `png/01_hardware.png` | `svg/01_hardware.svg` | copied from 08-27 `01_setup`; **08-28 07:50**: hardware facts only — tier boxes carry the device and KV budget, the 9.1× has its one-line reason (8× KV heads 32 vs 4, ×1.14 layers 32 vs 28; verified from the model configs), footer is host + stack; the load condition moved to slide 5's footer |
| 2 dataset | `png/02_dataset.png` | `svg/02_dataset.svg` | copied from 08-27 `01b_workload`; footnote adds 1,890 prefixes / 84% of requests; **08-28 08:05**: band A is the RAG pipeline — question (SQuAD) → retriever (MiniLM, cosine, top-2 of 200 Wikipedia articles, offline) → prompt → LLM (Llama-2-7B / Qwen2.5-7B on vLLM, 16-token answer, TTFT measured there); facts from `rag_workload.py` and the manifest |
| 2b prefill | `png/02b_prefill.png` | `svg/02b_prefill.svg` | **new 08-28**, simplified 08:35 for a reader new to serving — reading vs writing on a timeline: first time the documents are seen (read every token = prefill, ≈1.8 s, then the first word), seen again (memory kept, only the question is read, TTFT a fraction), and where the memory lives (GPU instant / DRAM short / SSD can be longer than reading again → the choice, slide 4). One number, no results |
| 2c RAG cache vs ours | `png/02c_rag_vs_ours.png` | `svg/02c_rag_vs_ours.svg` | **new 08-27 (evening)** — answers the labmate's "multi-tier RAG KV cache" question: RAGCache (arXiv 2404.12457) beside ours, in general terms only, no result numbers (what is cached · where it lives · on a hit · the decision · what it needs to know · built for); facts from the paper. Optional; show if the question comes up | — moved after the dataset slides 08-28 (was 3b)
| 3 related work | `png/03_related_work.png` | `svg/03_related_work.svg` | **new 08-27, revised 23:59** — brief §3 as a table; LMCache row carries its own paper's call for the rule (§8.4, no SSD arm in its eval); MTDS row carries the Eq. 9 contradiction; PEEK row replaced by **Cache-Craft** with the sweep-measured answer; **08-28 08:50**: LMCache and MTDS rows highlighted as the two closest (amber tint, CLOSEST pill), the other five muted; LMCache problem cell updated to the 06:08 set (tail cost p99 +2.7 s replaces the 08-25 +190 ms); years added to every row 08-28 (vLLM 0.26 2026; CacheTune/Tutti arXiv 2026, HCache EuroSys '25, Mooncake FAST '25; PCR Mar 2026); footer banner removed 08-28 (its sentence is brought out on the result slides) |
| 3b LMCache, explained | `png/03b_lmcache.png` | `svg/03b_lmcache.svg` | **new 08-28 09:10** — concept only, three panels: how LMCache works (four tiers, a hit anywhere is loaded back, always), the problem (a hit behind other loads arrives later than re-reading would, and holds the queue — a tail problem; their §8.4 names the decision and makes none), what we change (~20 lines in LocalDiskBackend: load path busy? no → load, yes → say miss). No numbers; points at slide 9 |
| 3c MTDS, explained | `png/03c_mtds.png` | `svg/03c_mtds.svg` | **new 08-28 09:10** — concept only: how MTDS decides (estimated load time vs estimated re-read time, once per request; both scale with size so the ratio is one fixed number), the problem (the same hit is fast on a quiet path and slow on a busy one, the estimate says load both times; on our machine it never says no), what we change (bytes in flight, per hit, now — timetable vs looking out of the window). No numbers |
| 4 architecture + metric | `png/04a_architecture.png`, `png/04b_gate.png` | `svg/04a_architecture.svg`, `svg/04b_gate.svg` | copied from 08-27 `01c_architecture`, `08_gate`, unchanged |
| 6 R1 tier value | `png/06_tier_value.png` | `svg/tier_value_by_model.svg` | **regenerated** by `tools/fig_1on1.py`; **deck version since 08-28 10:30: four rows** — Qwen baseline and the Llama CPU-power series (boot A slow boot → boot C balanced → boot C performance); the other eight pairs are appendix A3 |
| 7 R3/R4 lookup wait | `png/07_lookup_wait.png` | `svg/lookup_wait.svg` | **regenerated**; **deck version since 08-28 12:10: two same-boot bars** (Qwen 2.7 s vs Llama 14.3 s per lookup) — labelled by model only, the subtitle names the state (the slow CPU state of slide 6's first Llama row) instead of a third boot letter (12:25) + four one-line facts (not the transfer / not the disk or GPU / GPU idle while waiting / the CPU's power state moves it 1.58×) and a closing band tying the wait to the gate; headline is the question it answers. The stall panel and the five-candidate table are appendix A4; footnote removed 12:30 (no on-slide A4 pointer) |
| 8 R7 gate vs load | `png/08_gate_vs_load.png` | `svg/gate_vs_load.svg` | **regenerated**; **deck version since 08-28 12:50**: headline is the question (does the gate help? yes — once the server is busy, mostly by cutting the worst waits), the experiment in two lines (fixed arrival rate 0.35/0.40/0.44, 2,400 requests, always fetch vs gated), the plot with ms values only (quiet/busy/busier ticks), one card per rate (gate costs 164 ms · p99 6→7 s / saves 1,753 · p99 79→11 / saves 1,996 · p99 61→11), outcome band. t-values, achieved rates, the crossing band, the table and the pre-registration footer are appendix A5 |
| 9 R5 gate + LMCache | `png/09_gate_results.png` | `svg/gate_results.svg` | **regenerated by `tools/fig_1on1.py` since 08-28 13:20** (`fig_gate_results`): headline is the question (does the gate beat the simple choices? yes — on our stack and inside LMCache); left, the same-state series under the pinned CPU profile on boot C (user's option b): always fetch `belady_rec_v9` 7.02 s / never fetch `bypass_v9` 6.92 s / gated `gated_g9` 6.42 s — gate +493 ms over never-fetch (t 6.6), +602 over always-fetch (t 5.0), p99 44 → 25 s; right, the 06:08 LMCache set as three cards (disk alone −108 mean but p99 +2.7 s; +gate −195, tail back; gated vs no disk −303); band carries the Qwen gate cost (−128 ms, fires 0.03×). No footnote (removed 13:30 at the user's call): the left arms being 7 h apart / provisional is said aloud — see SLIDES.md row 9. The previous hand-drawn slide (11.09 s † bar, +667 vs never-fetch, scope strip) is appendix A6 |
| 10 warming | — | — | text (one line per model) |
| 11 current & future | — | — | text (brief §7 tables) |

**Backup figures** (rendered like the rest, not in the talk order; show only if asked):

| slide | png | svg | status |
|---|---|---|---|
| A1 methodology | `png/A1_methodology.png` | `svg/A1_methodology.svg` | **backup since 08-28 09:40** (too detailed for the 1:1; show if asked why a number should be believed). new 08-27 — the six steps of brief §5, each with the failure it catches, plus the metric rule from §4; footer says the two load conditions in words (8 always in flight / fixed arrival rate) since 08-28 07:50 |
| A3 tier value, all pairs | `png/A3_tier_value_full.png` | `svg/tier_value_by_model_full.svg` | **regenerated** with figure 6 (`fig_tier_value(full=True)`): all twelve banked pairs — the Qwen dose/TP rows and the Llama dose/concurrency rows the deck version leaves out |
| A4 lookup wait, full evidence | `png/A4_lookup_wait_full.png` | `svg/lookup_wait_full.svg` | **regenerated** with figure 7 (`fig_lookup_wait(full=True)`): the three bars (both boots), the GPU-stall panel (36.9 / 9.9 %, 16.2 / 9.9 %) and the five single-factor candidates with the share each explains |
| A5 gate vs load, full evidence | `png/A5_gate_vs_load_full.png` | `svg/gate_vs_load_full.svg` | **regenerated** with figure 8 (`fig_gate_vs_load(full=True)`): the previous slide 8 — t-values on the points, achieved rates under the ticks, the zero-crossing band, the mean/p50/p95/p99 table and the pre-registration footer |
| A6 gate results, previous version | `png/A6_gate_results_full.png` | `svg/A6_gate_results_full.svg` | the 08-27 slide 9 as revised this morning: gated_v4 6.18 s vs never fetch 6.85 (+667 ms, t 9.5) with the 11.09 s always-fetch bar marked † (18 h earlier, slow CPU state), no-tiers 6.67 s, LMCache panel, scope strip (Llama saturated / open loop / Qwen), three footnotes |

The regenerated SVGs (four deck figures plus the A3, A4 and A5 appendices) keep the generator's file names (the generator is owned by the experiment session);
`render.sh` renders them to the slide-numbered PNGs above.

## Rebuild

```sh
.venv/bin/python tools/fig_1on1.py        # from the repo root: refresh the three result figures
slides/08282026/render.sh                 # svg/ -> png/, all of them (or name one)
```

**Morning refresh (Fri ~07:00):** `tools/fig_1on1.py` → `./render.sh` → re-read slide 6 and 8 captions against
the numbers → fill the two `[lands …]` rows in brief §6.2.

Vocabulary (user, 08-28): **fetch** = copy stored KV back into the GPU; **recompute** = run prefill over those tokens again. Use these two words on every slide; the papers' own terms ("load", "No Load") appear only inside quotes.

Renderer constraints (ImageMagick): no `<tspan>` (overprints), no `marker-end` (draw arrowheads as `<polygon>`).
