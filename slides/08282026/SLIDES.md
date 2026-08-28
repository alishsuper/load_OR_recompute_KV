# 1:1 deck — Fri 2026-08-28, noon

> **Status (08-28 07:27): work in progress — overnight results are in.** Drift A/B named **CPU power state** (fig 7); claim-1 pair: tier on Llama at `performance` is neutral on the mean (−100 ± 105 ms), pays the median, costs p99 3.5× (fig 6, now titled *two behaviours*); LMCache equal-length set: our gate recovers −195 ms and 2 s of p99, gated disk beats no disk −303 ms (fig 9); gate sweep complete (fig 8). **Pending before noon: the closed-loop Llama gate pair (~11:15)** — it would update slide 9's left panel and the brief's §0 sentence. Run `.venv/bin/python tools/fig_1on1.py && ./render.sh` before touching the deck. The brief's new §0 is the one-page overnight summary.

*Order set by the user on 08-27: hardware → dataset → related work → architecture + metric →
methodology → results → current & future work. Every figure lives in this folder (svg/ + png/, see README.md). Figures marked (regen) are built from the
result files by `tools/fig_1on1.py` and are rebuilt after tonight's arms land:*
`.venv/bin/python tools/fig_1on1.py`. *Source text for every number: `docs/meetings/one_on_one_2026-08-28.md`.*

| # | slide | figure | status |
|---|---|---|---|
| 1 | **Hardware** — 2× RTX 3090 (TP=2), Threadripper 3960X / 188 GB, NVMe Gen4; vLLM 0.26 official offloading connector; GPU 16 GiB → DRAM 65 GiB → SSD 400 GiB; Llama-2-7B (MHA, 8.4 MB/block) vs Qwen2.5-7B (GQA, 0.92 MB/block) | `svg/01_hardware.svg` → `png/01_hardware.png` | copied in; hardware facts only, 9.1× reasoned in one line (07:50) |
| 2 | **Dataset** — RAG trace, 4,800 × ~6,800 tokens, 1,890 unique prefixes, 84% of requests share one, two schedules, conc 8 + open-loop sweeps | `svg/02_dataset.svg` → `png/02_dataset.png` | copied in, footnote extended; RAG pipeline with retriever and LLM drawn (08:05) |
| 2b | **Prefill, in plain words** — the model reads the whole prompt before it writes a word and keeps a memory of every token (the KV cache); TTFT is mostly reading time; seen again, the documents are not re-read, only the question; where the memory lives sets how long bringing it back takes, and on an SSD hit it can be slower than re-reading — that choice is the work | `svg/02b_prefill.svg` → `png/02b_prefill.png` | new 08-28, simplified |
| 2c | **Multi-tier RAG KV cache vs ours** — general terms, no numbers: RAGCache caches per document in a knowledge tree over GPU + host DRAM, always loads on a hit, and decides *which documents to keep* from access history; we cache prefix blocks over three tiers and decide *whether to fetch a hit at all* from one live signal. Say: same cache, same workload shape; they pick what to keep, we pick whether to fetch. The results for our side are slides 6–9; comes right after the dataset | `svg/02c_rag_vs_ours.svg` → `png/02c_rag_vs_ours.png` | in the talk order (user: important for the advisor) |
| 3 | **Related work** — the table from brief §3: what each system does, the problem we found, how we tackle it (vLLM connector, **LMCache**, **MTDS**, IMPRESS, GQA-only tier papers, Cache-Craft, PCR) — LMCache and MTDS highlighted as the closest two, the rest muted | `svg/03_related_work.svg` → `png/03_related_work.png` | new 08-27; highlights 08-28 |
| 3b | **LMCache, explained** — how it works (a hit anywhere is always loaded back) · the problem (behind other loads a hit arrives later than re-reading and holds the queue; its paper says the decision "needs to be made") · what we change (busy? → say miss, ~20 lines in its disk backend). Concept only; numbers on slide 9 | `svg/03b_lmcache.svg` → `png/03b_lmcache.png` | new 08-28 |
| 3c | **MTDS, explained** — how it decides (estimated load vs re-read time, once per request → one fixed number) · the problem (same hit fast or slow depending on the moment; the estimate cannot see it and never says no here) · what we change (measure bytes in flight per hit, now). Concept only | `svg/03c_mtds.svg` → `png/03c_mtds.png` | new 08-28 |
| 4 | **System architecture + the metric** — three tiers, gate on the SSD-hit path; mean TTFT beside p99 and throughput, and why | `svg/04a_architecture.svg` + `svg/04b_gate.svg` → `png/04a_*`, `png/04b_*` | copied in, unchanged |
| 6 | **Result 1 — one tier, two behaviours** (R1: GQA pays; MHA pays the median and bills the tail; MHA mean cost tracks CPU power) — **four bars**: Qwen baseline +1,434; Llama −4,008 (slow boot) → −375 (balanced) → −100 (performance). Say aloud: six more Qwen conditions all +1.25…+1.43 s | `svg/tier_value_by_model.svg` → `png/06_tier_value.png` | (regen) — trimmed to four rows 08-28; full set is A3 |
| 7 | **Result 2 — why fetching hurts on Llama** (R3 + R4): the wait per SSD lookup, 2.7 s (Qwen) vs 14.3 s (Llama) on the same boot; not the transfer, not the disk, not the GPU; the CPU's power state alone moves it 1.58×. Say aloud: the stall numbers and the five-candidate table (A4) | `svg/lookup_wait.svg` → `png/07_lookup_wait.png` | (regen) — trimmed to two bars + four facts 08-28 12:10; full evidence is A4 |
| 8 | **Result 3 — does the gate help?** (R7): yes once the server is busy — quiet 0.35 costs 164 ms, busy 0.40/0.44 saves 1.75–2.0 s per request, p99 from over a minute to 11 s, median unchanged. Say aloud: t = 7.5 / 9.8, achieved rates equal in every pair, pre-registered crossing band (A5) | `svg/gate_vs_load.svg` → `png/08_gate_vs_load.png` | (regen) — **complete: three points, 0.44 banked 21:08** |
| 9 | **Result 4 — it beats the static extremes and fixes a defect in LMCache** (R5) | `svg/09_gate_results.svg` → `png/09_gate_results.png` | copied in, revised (see README) |
| 10 | **Warming** (R2) — one line each model; optional | brief §6.1 R2 | text |
| 11 | **Current & future work** — brief §7 tables | table | text slide |

**Backup — in the folder, not in the talk order; show only if asked:**

| # | slide | figure | when to show |
|---|---|---|---|
| A1 | **Methodology** — paired one-variable arms in one session · pre-registration with falsifiers · verify by effect · 8-check pairing gate · per-arm instrumentation · tests | `svg/A1_methodology.svg` → `png/A1_methodology.png` | if asked why a number should be believed (the Llama number moved three times this week: same-session pairs, the pairing gate) — moved to backup 08-28 at the user's call; its metric line (mean TTFT always with p99 and throughput) is said aloud on slide 4a |
| A3 | **Tier value, all twelve pairs** — the dose, TP and concurrency rows behind slide 6 | `svg/tier_value_by_model_full.svg` → `png/A3_tier_value_full.png` | if the advisor asks "is it the bytes?" — otherwise slide 7's right column (and A4's table) answers it |
| A4 | **Lookup wait, full evidence** — three bars (boot B pair + boot C), GPU-stall panel, the five eliminated candidates with shares | `svg/lookup_wait_full.svg` → `png/A4_lookup_wait_full.png` | if the advisor asks "how do you know it is not the bytes / the disk / the GPU?" |
| A5 | **Gate vs load, full evidence** — t-values, achieved rates, zero-crossing band, mean/p50/p95/p99 table, pre-registration line | `svg/gate_vs_load_full.svg` → `png/A5_gate_vs_load_full.png` | if the advisor asks "was the load really equal?" or "was the crossing predicted?" |

**Do not reuse from 08-27:** `05_crossover` (carries the retracted −4,238 / 1.62× framing),
`07_mechanism` ("UNIDENTIFIED" — superseded by the lookup-wait locus), `10_related_work`
(contains the retracted number), the RL slides (02–04) — the 1:1 does not cover RL.

**Morning refresh (Fri ~07:00):** run `tools/fig_1on1.py`, then `slides/08282026/render.sh` (png/ goes stale otherwise); fill the two `[lands …]` rows in
brief §6.2 (claim-1 pair, drift verdict); re-read slide 6 and 8 captions against the numbers.
