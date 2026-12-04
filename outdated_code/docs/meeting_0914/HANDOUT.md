# Handout for the Mon 2026-09-14 09:00 meeting deck (final: Sun 09-13 18:50 -- every experiment is banked, nothing pending)

Read this whole file before opening a figure file. It is the contract between the session that runs the
experiments (the "chain session", which keeps banking results into `data/` and `results/` until Sunday ~11:00)
and the session that builds the deck (the "deck session"). Everything the deck needs is here or is pointed to
from here; nothing in the deck is typed from memory.

## 0. Audience, purpose, the one sentence

Audience: the advisor plus other professors who have never heard of this work. Present from scratch. The one
sentence the whole deck exists to land:

> A KV tier only pays if every byte is priced at the *measured* rate, on both decisions (fetch-or-recompute,
> store-or-not); LMCache does neither; two zero-constant rules fix it on LMCache itself; and a learner cannot
> beat those rules unless it also prices what its choices cost everyone else, which we measured.

Thirteen slides, three result tables, no graphs of results (tables only, per the user), figures for mechanisms.
Every number in a table carries its arm name, task, session and n. Say "fails if", never "falsifier".

## 1. The deck, slide by slide

| # | slide | figure (one per slide unless noted) | source of the words |
|---|---|---|---|
| 0 | Title + the one sentence | none | this file |
| 1 | LMCache, part 1: what it is | three tiers as boxes (GPU KV cache -> 16 GB pinned CPU backend -> SSD `LocalDiskBackend`), a request's path: lookup by 256-token chunk hash -> load the hit chunks -> prefill the rest -> STORE EVERYTHING after prefill. Two red diamonds mark the only two decisions: FETCH-OR-RECOMPUTE on a hit, STORE-OR-NOT after prefill. LMCache's shipped answers: always fetch, always store. | `docs/analysis/RELATED_WORK.md` (LMCache entry), `results/notes/lmcache_ttft_table_2026-09-11.md` |
| 2 | LMCache, part 2: the device in the middle | one timeline: the loads queued AHEAD of a request on the SSD, its own load, then prefill; beside it the same request recomputed. The takeaway: on a saturated device a load can be LONGER than the recompute it replaces, and how much longer depends on the queue at that moment. | note `t82_lmcache_mtds_2026-09-12.md` (the +3.0-3.4 s tier cost) |
| 3 | Problem 1: a hit is not always a win | TTFT of "fetch" vs "recompute" as bytes queued ahead grow; the crossing point. Where the field sits: LMCache (names "adaptive loading", sec 8.4/8.7, ships no rule); Cake ICML'25 / CacheFlow (split the fetch across compute and I/O, never withhold it); MTDS (declines by a formula with a NOMINAL bandwidth constant); IMPRESS FAST'25 (declines lossily, drops tokens). | `data/related_top10.json`, claims register C10 `improves` |
| 4 | Problem 2: most writes never pay back | writes vs reads per request (~6:1 on our trace) and the share of written bytes never read (80.4% trace, 92% in the sim). Field: Flashield / CacheLib / CacheSack / Baleen (learned flash admission by predicted reuse, general caches, not priced by recompute); IMPRESS (drops tokens). | claims register C11 `improves`/`delta`; memory: never claim the MECHANISM, the asymmetry is the finding |
| 5 | Problem 3: can a learned policy beat a rule here? | two loops: "train in a simulator, deploy" (KVP) vs "measure in the engine against a ceiling" (nobody). LCR and CacheScout assert RL is too slow and use a GBDT / a counter. The question mark sits over the decision diamond. | claims register C6 `improves`, C3 |
| 6 | Proposal 1: the zero-constant fetch-or-recompute rule | the inequality with its three MEASURED inputs: decline a hit iff (bytes queued ahead + its own bytes) / measured delivered rate, net of the GPU backlog, exceeds its recompute time. No constant anywhere; the inputs are read from the tier and the engine at decision time. | claim C10 (`data/claims_context.json`), `bounded_fs_tier.py` wait mode |
| 7 | Proposal 2: store admission by the recompute asymmetry | the counter (admit on the second sighting, touch >= 2) AND the gate (act only where the measured read-vs-recompute sign says a read is not already a win). Caption must say: the mechanism is classical; the finding is that on a real KV tier 9 of 10 writes never pay back, so the counter recovers most of the oracle losslessly. | claim C11; T36, T54, T62, T76, T53 |
| 8 | Proposal 3: a learner as a RESIDUAL over the rule (the proposal slide) | the rule stays in charge; a constrained contextual bandit may INVERT it per live margin stratum (quintiles of the rule's own margin), explores with a coin inside each stratum so its estimates are causal, and must pay for its FOOTPRINT: the queue time its extra deferrals impose on everyone else, which we measured as a curve (TABLE E). Frame explicitly as a PROPOSAL whose feasible region is measured: proposals 1 and 2 carry the result; this one says where a learner could still pay and why every learner so far did not. | claim C6; notes `t80_live_2026-09-11.md`, `t89_price_of_a_deferral_2026-09-13.md`, `t90_priced_bandit_2026-09-13.md`, `t91_budgeted_residual_2026-09-13.md` |
| 9 | Setup | vLLM engine <-> LMCache connector <-> CPU tier <-> SSD, with OUR HOOK as two small switches at the lookup and at the store; the client sends the workload; the counters we read. Text block below. | section 4 of this file |
| 10 | Results A: Llama on LMCache | TABLE A | section 3 |
| 11 | Results B: Qwen on LMCache, and the two-model anchor | TABLE B | section 3 |
| 12 | Results C: robustness (workloads, load, replicates, MTDS) | TABLE C | section 3 |
| 13 | The RL result and the ask | TABLE E (the price curve) + TABLE D (the learners, three live rows) + one line for the A100 ask. The sentence: "the room near the rule is real, the footprint is controllable, no learner yet keeps the room; the rule and admission carry the result". | section 3, section 5 |

## 2. Wording rules (each one has cost us before)

- Never "beats MTDS" bare. Say: their published rule (nominal bandwidth) never declines a hit on a saturated
  device, so it is always-fetch; at the measured rate it TIES ours on LMCache (+54 +/- 30) and loses +925 on our
  own tier where loads queue. Two cells, stack named. "Their decision rule reimplemented at our decision point",
  never "their system".
- Never "the tier is free" in absolute terms. On Llama, LMCache's own CPU tier is +641 ms WORSE than native vLLM;
  with the disk tier and both mechanisms it is still +350 above native. "Parity" is against LMCache's own
  cpu-only configuration. Say which anchor every time.
- Every Qwen number carries: "at 400 GB the Qwen working set is page-cache resident (the device saw 0 GB of
  reads); the 'SSD tier' is host RAM there". That is why the tier helps on Qwen.
- "Three synthetic reuse structures from our generator", never "workloads" as if production. Production traces
  are future work (risk 13).
- Never claim the admission MECHANISM (Flashield/CacheLib/Baleen own it); claim the asymmetry and the gate.
- Never a TTFT win over PEEK (7.9x, GPU-only, public code): a different regime.
- Every quotation from a paper is grepped in the PDF text before it goes on a slide (`docs/paper/quotes/`).
- The learner slide says "the room exists, the learner reaches it, and cannot keep it", never "RL failed".
- p99: MTDS-measured and never-fetch arms have BETTER p99 than our rule on our tier (never fetching never
  waits). Where a table shows a mean, show the p99 beside it and let the reader see the trade.

## 3. The result tables (every cell: arm, task, session, n)

Conventions: mean TTFT in ms over the arm's requests; "+/-" is the paired standard error on common indices;
Crucial SSD; LMCache 0.5.4 with PYTHONHASHSEED=0; concurrency 8; 1,000 requests per arm unless noted.
Sessions are named by task; arms in the same task ran back to back in one session with the control first.

### TABLE A -- Llama-2-7B TP2 on LMCache, disk 2 x 200 GB (= 400 GB on the drive)

| configuration | mean ms | p99 ms | arm (task) | vs the row above it |
|---|---:|---:|---|---|
| native vLLM (GPU prefix cache only, no connector) | 6,963 | 9,917 | lm_n1_stock (T81); T88 7,005 | |
| LMCache cpu-only (16 GB CPU backend, no disk) | 7,624 | 10,843 | lm_s1_cpuonly (T76) | native -> cpu-only +641 +/- 19 (T81: 6,963 -> 7,604) |
| + disk (LMCache as shipped) | 10,997 | 20,958 | lm_s1_disk (T76) | +3,373 +/- 105 (t 32) |
| + disk + our fetch rule | 8,138 | 13,954 | lm_s1_disk_wait (T76) | disk -> rule -2,859 +/- 107; vs cpu-only +514 +/- 31 |
| + disk + admission (touch >= 2) | 7,566 | 16,034 | lm_s1_admit (T76) | disk -> admission -3,429 +/- 122; vs cpu-only -58 +/- 64 (parity); writes 602 GB vs ~2,234-3,168 |
| + disk + both | 7,644 | 15,851 | lm_s1_both (T76) | vs cpu-only +20 +/- 63 (THE HEADLINE: parity at -73% writes); second session (T81) 7,312 = -291 +/- 61; third session (T88) 7,587 = -44 +/- 62. Quote all three. |
| + disk + MTDS Eq. 9, nominal 3.5 GB/s | 10,762 | 20,311 | lm_m1_disk_mtdsn (T82) | declined 0 of 575 hits: always-fetch (+11 +/- 103 vs disk) |
| + disk + MTDS Eq. 9, measured rate | 8,011 | 12,610 | lm_m1_disk_mtdsm (T82) | declined 84%; vs our rule in the same session (8,065) +54 +/- 30, a tie |

Readings for the slide: (1) the tier as shipped costs 3.4 s; (2) the fetch rule alone takes 2.9 s back; (3)
admission alone reaches parity and cuts writes 73%; (4) both = parity, and the rule is SILENT under admission
(1% of its decisions), so the two are substitutes on this write-dominated regime, presented as scenarios and never
stacked; (5) MTDS as published never declines; (6) native vLLM beats every LMCache configuration on Llama.
Cross-session variation of the "both" arm: +20 (T76) vs -291 (T81); T88 decides which is the noise. Quote the
interval per session, never one point.

### TABLE B -- Qwen2.5-7B TP1 on LMCache, disk 1 x 400 GB (the device saw 0 GB of reads: page-cache resident)

| configuration | mean ms | arm (task) | vs the row above it |
|---|---:|---|---|
| native vLLM | 6,704 | lm_qn1_stock (T84) | |
| LMCache cpu-only | 6,068 | lm_q1_cpuonly (T53); T84 6,055 | native -> cpu-only -649 +/- 32: LMCache's CPU tier HELPS on Qwen by the same ~640 ms it HURTS on Llama |
| + disk | 3,677 | lm_q1_disk (T53) | -2,388 +/- 60: the tier HELPS as shipped |
| + disk + our fetch rule | 3,657 | lm_q1_disk_wait (T53) | -23 +/- 13: the rule is inert (0% declines; the queue never forms) and costs nothing |
| + disk + admission | 4,711 | lm_q1_admit (T53) | +1,033 +/- 36: admission HURTS where reads are already wins -- the gate exists for this cell |
| + disk + both | 4,691 | lm_q1_both (T53); T84 4,719 | cpu-only -> both -1,381 (T53) / -1,336 +/- 45 (T84): replicates |

Reading: the sign of the tier is the model's KV bytes per token (Llama-2 MHA 0.5 MB vs Qwen2.5 GQA 56 KB), not
the tier. The two-model native anchor (+641 / -649) is the cleanest single picture of the thesis; put it on the
slide as its own two-row mini table.

### TABLE C -- robustness

| question | cells | source |
|---|---|---|
| Is parity workload-specific? (Llama, 2 x 200 GB) | hiloc4800L (reuse 78%): +20 +/- 63; zipf4800L (72%): -128 +/- 61; lorep4800L (70%): +176 +/- 53. Tier cost +3,373 / +2,954 / +3,114. Writes -73 / -74 / -75%. Hit tokens rose 4-8% under admission. | T76, T85 (notes `t85_workloads_2026-09-12.md`) |
| Does the fetch rule return under load? (Llama, conc 16 and 32 with max-num-seqs 8, admission alone vs admission + rule) | c16: admission 3,795 / +rule 3,825 (t8 +30), rule declined 0%; c32: 3,769 / 3,835 (+62), declined 0%. REGISTERED NULL: beside admission the read point does not return up to 4x load (the rule sees the page cache's rate). Absolute TTFT not comparable to the 8:4 ladder (max-num-seqs 4 -> 8): show only the within-level contrast. | T86 (note `t86_load_axis_2026-09-12.md`) |
| The load rung on Qwen (conc 32 with max-num-seqs 8: cpu-only / disk / both) | cpu-only 3,510 / disk 1,839 / both 2,464: the tier helps -1,671 +/- 45 (-48%; -39% at 8:4), admission still costs +625 +/- 33 (T53 +1,033), the rule silent (0%). cpu-only -> both -1,046 (PASS). Absolute TTFT not comparable to 8:4 (engine batch 4 -> 8). | T87 (note `t87_qwen_load_2026-09-12.md`) |
| Third replicate of the Llama anchor | native 7,005 / cpu-only 7,631 / both 7,587: cpu-only -> both -44 +/- 62 (T76 +20, T81 -291: parity in two of three sessions, report all three); native -> cpu-only +626 +/- 21 (T81 +641). | T88 (note `t88_third_anchor_2026-09-13.md`) | `logs/t81_stock_anchor_n2_chain.log` |
| MTDS on our own tier (the mechanism cell) | MTDS nominal 8,810 (declined 0 of 2,745) / MTDS measured 6,542 (declined 99.8%) / ours 5,617 (declined 53%); measured -> ours +925 +/- 56 (t 16.4), n=4,800. MTDS-measured p99 11.3 s vs ours 18.5 s. | T41, T58 |

### TABLE D -- the learners (novelty 3), all in-engine against a measured ceiling, all Llama on our tier

| learner | design | result | what it taught |
|---|---|---|---|
| T26 cost learner | overrides the rule by a learned cost | -208 +/- 56 (loses) | the recompute reward was fabricated (fixed in T38) |
| T38 cost learner, correct reward | same, correct cost | -176 +/- 58 (loses); better p99 | a floor on the rule does not make a learner safe |
| T24 TTFT-reward learner floored by the rule | 30% override cap | -58 +/- 58 (tie) | the floor holds; no gain |
| T64 off-policy, richer state | 8 temporal features | ties the constant | the negative is not feature poverty |
| T75 learned admitter (write side) | uplift model, zero constants | loses to touch >= 2 offline | the room is the asymmetry, not the policy class |
| T68 fitted policy, live | inverts where the counterfactual bound said the room is | -1,008 +/- 56 (loses); deferral 97% | THE FOOTPRINT: the 2,221 requests it never decided paid -2,322 ms each |
| T80 rule-anchored causal bandit, live | residual over the rule, coin inside live margin quintiles, causal | -511 +/- 59 (loses) BUT its own inversions were +1,230 ms faster (n=1,038) | first learner whose decisions beat the rule; lost to exploration (-1,413 s) and the footprint (-2,319 s): each excess deferral costs the undecided ~4.4 s |
| T89 the price of a deferral | the rule at +0/+5/+10/+20 points of forced deferral (realised +4.1 / +6.9 / +13.4) | PRICE 1.12 / 1.00 / 1.88 s per excess deferral (undecided +79 +/- 52 / +147 +/- 53 / +617 +/- 55 ms over ~2,100 each); VALID, CONVEX (ratio 0.60, on the boundary), gate OPEN. vs the learners' ~4.4 s at +20/+44. Prediction (linear, closed) was wrong. | LINEAR -> -4.4 s is the marginal price and no learner on this decision can pay it; CONVEX -> room near the rule |
| T90 the congestion-priced bandit | T80 + the measured price (the +10 arm's 1,004 ms) as its bar + exploration locked at 5% | -695 +/- 60 (loses); exploration cost -1,413 -> -304 s, but deferral 80% (+28 pts) and 4.3 s per excess deferral on 2,181 undecided (-3,230 s); own inversions +561 ms each | THE CURVE: +4 1.1 / +7 1.0 / +13 1.9 / +20 4.5 / +28 4.3 / +44 4.35 s per deferral. A learner must BUDGET its excess, not bar its gain; the budgeted residual (best strata up to ~+7-10 pts) was run as T91 (next row) |
| T91 the budgeted residual | T80 + locked exploration + a self-rising bar on deferring inversions while the excess deferral exceeds 8 points | -274 +/- 60 (loses; the smallest loss of the three): the realised excess was +3.7 pts (T80 +20, T90 +28) and the undecided paid -233 ms each (vs -1,063 / -1,481) -- THE FOOTPRINT IS CONTROLLABLE; but the bar tracked the rule's in-regime answer (+25 pts), wound up to 21 s, froze greedy inversions after ~300 decisions, and the fill-phase inversions lost -740 ms each | three live learners: -511 / -695 / -274. The room near the rule is real, the footprint is controllable, no learner yet keeps the room; the corrected design (trailing-window excess, anti-windup, stationary exploration) is T93 next week. The rule and admission carry the result. | predicted NULL: "priced correctly, the learner is the rule" |

The counterfactual bound that opened the RL task: T37b, H = 2,795 ms per request (null p95 452), 20% randomised
flips; on Qwen T61 H = 1,718. Both are the ceiling the learners were measured against.

## 4. Setup text block (slide 9)

Two power-capped consumer GPUs (Llama-2-7B at TP2; Qwen2.5-7B at TP1); host DRAM; one Crucial NVMe SSD as the
tier (delivered ~0.5-0.8 GB/s under this load; saturated), 400 GB tier budget for both models (LMCache's disk
budget is per rank: 2 x 200 GB for Llama, 1 x 400 GB for Qwen). vLLM serving, LMCache 0.5.4 through its KV
connector (CPU backend 16 GB pinned, `LocalDiskBackend`), PYTHONHASHSEED=0 so chunk hashes match across
processes (before this fix every LMCache arm served zero hits). Our hook (`lmcache_hook/rlkv_lmcache_gate.py`)
sits at two points: the disk lookup (a declined chunk reads as absent, so the engine recomputes it) and the store
offer (admission). Workload: RAG-like, 4,800 unique prompts, KV reuse 78% (hiloc), Poisson arrivals, concurrency
8, 1,000 requests per arm. Discipline: control and treatment in the same session, control first; every arm passes
an effect gate at 300 requests (the treatment's own counters must move) or aborts; the arm verdict checks hits
served, errors, and pairing; device bytes read from the NVMe counters, not from the cache's own hit counters.

## 5. The ask (slide 13, one line)

The sign of the tier is a KV-size property on this machine; an A100 server (the advisor can lend one on notice)
tests whether it is also a GPU-class property. T15 is built; only the lead time is the cost.

## 6. Tooling and conventions for the deck session

- Template: `tools/fig_0908.py` (figures) + `tests/test_fig_0908.py` (the FACTS registry: every printed number is
  a key whose value names the register field it comes from, and the test greps that field). Copy the pattern into
  `tools/fig_0914.py` / `tests/test_fig_0914.py`. Source fields: `tasks[Txx].result` in `data/task_queue.json`,
  `claims[Cn].status|improves|delta` in `data/claims_context.json`, `risks[n].state` in `data/risk_register.json`.
- SVG dialect: 1280x720, no <tspan>, no marker-end, no stroke-dasharray, no opacity; every string through `fit()`.
  `tools/svg2pptx.py out.pptx fig1.svg ...` makes each figure an editable pptx (python-pptx in `.venv`).
- Meeting folder: `slides/09142026/` (gitignored) is SELF-CONTAINED: `svg/`, `png/`, `pptx/`, numbered in slide
  order, `render.sh` (copy `slides/report_0908/render.sh`), `deck.pptx`, `OUTLINE.md`, `README.md`. Never point
  at an older folder.
- Tables are tables: for slides 10-13 the figure is a rendered table (same dialect), not a chart.
- Figures for related work: `slides/paper_survey/` already holds 2-3 approved figures per top-10 paper (fig_0905.py);
  reuse elements, do not redraw from memory.

## 7. Git rules (two sessions on main at once)

- The deck session touches ONLY: `tools/fig_0914.py`, `tests/test_fig_0914.py`, `docs/meeting_0914/*`,
  `slides/09142026/*` (ignored). It never edits `data/*.json`, `results/`, any `scripts/*.sh`, `tools/effect_gate.py`,
  `tools/provenance.py`, `lmcache_hook/`, or `bounded_fs_tier.py`.
- Commit by file name (`git add tools/fig_0914.py tests/test_fig_0914.py docs/meeting_0914/...`), never `git add -A`.
  The pre-commit hook runs the fast invariants; a figure-fact test must be green before each commit (the chain
  gate runs the FULL suite before every launch and REFUSES a launch on a red test -- a red fig test would stall
  the experiment chain).
- No push to GitHub (standing rule). `slides/` is gitignored; the figure code and its test are what is versioned.
- The chain session merges branch `t89` into main tonight through the T89 launcher and keeps committing to
  `data/` and `results/`; disjoint files, no conflict. Do not create a worktree on `t89`.
- Never edit a running script; never put engine literals in commands that kill by pattern.

## 8. Files to read first

`results/notes/lmcache_ttft_table_2026-09-11.md`, `t68_live_2026-09-11.md`, `t80_live_2026-09-11.md`,
`t81_stock_anchor_2026-09-11.md`, `t82_lmcache_mtds_2026-09-12.md`, `t84_stock_anchor_qwen_2026-09-12.md`,
`t85_workloads_2026-09-12.md`, `t53_qwen_ladder_2026-09-11.md`, `mtds_eq9_binding_2026-09-10.md`;
`docs/paper/WRITEUP.md` (contribution list), `docs/analysis/RELATED_WORK.md` sec 0 (what prior art already did);
`data/claims_context.json` (the register, ranked by novelty of the method).

## 9. Status at hand-over (Sun 09-13 18:50)

Nothing pending. Every task in the chain is banked: T76, T55, T68, T53, T80, T81, T82, T84, T85, T86, T87, T88, T89, T90,
T91. The machine is idle (no engine, no waiter, no alert). The queue holds only the report (T52), Monday's A100 ask (T69),
the T73 footnote and eleven PLANNED tasks for next week (T92-T102, not built) -- see `data/task_queue.json`.
`git log -- docs/meeting_0914/HANDOUT.md` shows this file's revisions; main is at the commit that banked T91.

## 10. The RL story in one table (slides 8 and 13) -- TABLE E, the price of a deferral, and the three live learners

The externality: what one EXTRA deferral (a hit the policy declines beyond what the rule declines) costs the OTHER requests
in the queue, per excess deferral, measured on Llama-2 on our tier (the instrument), same session as its control.

| excess deferral share over the rule | source | price per excess deferral |
|---|---|---:|
| +4.1 points (148 forced) | T89 dose arm, undecided +79 +/- 52 ms over 2,101 | **1.12 s** |
| +6.9 points (313 forced) | T89 dose arm, +147 +/- 53 over 2,141 | **1.00 s** |
| +13.4 points (711 forced) | T89 dose arm, +617 +/- 55 over 2,161 | **1.88 s** |
| +20 points | T80's learner, -1,063 ms x 2,181 undecided | ~4.5 s |
| +28 points | T90's learner, -1,481 ms x 2,181 undecided | ~4.3 s |
| +44 points | T68's fitted policy, -2,322 ms x 2,221 undecided | ~4.35 s |

Reading: ~1 s within ten points of the rule, ~4.4 s beyond twenty; convex (T89's registered ratio 0.60, on the boundary).
Against it, T80's strata were worth +5.1 / +4.4 / +2.6 s to their OWN requests: the room near the rule is real.

| live learner (Llama, our tier, same session, 4,800 requests) | what it added to T80 | V = rule - learner | excess | footprint per undecided | its own inversions |
|---|---|---:|---:|---:|---:|
| T80 rule-anchored causal bandit | -- | -511 +/- 59 | +20 pts | -1,063 ms | **+1,230 ms** each (n=1,038) |
| T90 congestion-priced bandit | a fixed 1.0 s bar (T89's +10 price) + exploration locked at 5% | -695 +/- 60 | +28 pts | -1,481 ms | +561 each |
| T91 budgeted residual | a self-rising bar while the excess exceeds 8 points | **-274 +/- 60** | **+3.7 pts** | **-233 ms** | -740 each (froze in the fill phase) |

Reading for the slide: the footprint is CONTROLLABLE (T91), the room is REAL (T80's own inversions, T89's curve), and no
learner yet keeps the room: T80 lost it to the footprint, T90's fixed bar bounded nothing, T91's bar wound up on the wrong
excess measure and froze. The corrected design is next week's T93 (trailing-window excess against the realised share, a bar
that can release, stationary exploration); the arithmetic caps its upside at a few hundred ms. Say "a constrained contextual
bandit that owns the residual over the rule and prices its own footprint"; never "RL failed"; never "RL works".

## 11. What changed since the plan of Saturday noon (for the deck session)

- T86: beside admission the fetch rule has NO regime on LMCache up to concurrency 32 (0% declines; the rate it sees is the
  page cache's). Scenario framing by write-path control, never stacked.
- T87: on Qwen the tier pays MORE under load (-1,671, -48%); admission still costs (+625); the rule silent.
- T88: parity replicates (-44; three sessions +20 / -44 / -291); the native gap replicates (+626 / +641).
- T89 / T90 / T91: TABLE E and TABLE D above. My registered predictions were wrong three times (linear -> convex; null ->
  fail; null -> fail) and each is recorded in the task's result.
- The engine-batch caveat: T86/T87's load levels raise max-num-seqs 4 -> 8, so their absolute TTFT is not comparable to
  the 8:4 ladders; only within-level contrasts are estimands.

## 12. A labmate's proposal for the same meeting: "Bandwidth-Aware Multi-Tier Cache Orchestration" (KVP inside LMCache)

Read 09-13 22:15 (a 10-slide deck the user dropped in the repo; not versioned, removed after reading). Three ideas:
(a) pre-RPC filtering -- KVP scores tokens and the lowest-ranked are TRUNCATED before LMCache serialises a chunk (lossy);
(b) RL-driven routing by KVP utility: top 20% of tokens pinned in GPU, mid 50% to CPU, bottom 30% to remote storage;
(c) an offline RL loop (stable-baselines3) with a "migration latency penalty", then TTFT/ITL under PD disaggregation.

Where it meets our results (say this constructively; it is complementary, not competing -- they are on the WHAT-to-keep axis,
we are on the WHEN-to-fetch/store axis):
- (a) is IMPRESS's territory (FAST'25, top-10 #4): lossy truncation at the tier; the model reads a different context, so a
  quality measurement is mandatory before any TTFT number. We never ran a lossy arm by design (C10/C11 are lossless).
- (b) rests on token utility predicting TTFT. Our C4 measured that it does not on a tiered system: learned eviction that
  WON on capture lost +90-109 ms live (fragmentation of whole-prefix loads + the per-call compute tax), and a 26.9 pp
  Belady-vs-LRU hit-rate gap was worth ~nothing in TTFT. Per-token routing also fragments the 256-token chunks that make
  LMCache's I/O efficient (their own slide 4). And the tier's sign is set by KV bytes/token and device saturation, not by
  token utility: on Llama the SSD tier costs +3.4 s as shipped (T76), on Qwen it helps (T53/T84).
- (c) an OFFLINE reward cannot see the queue the policy creates at serving time: T68 (a fitted policy, -1,008 ms) and
  T89's curve (1 s per excess deferral near the rule, 4.4 s beyond +20) are the measured version of exactly that gap
  (C3: six train/serve gaps). If they build it, the in-engine counterfactual bound (T37b's design) is the cheap first test.
- KVP's per-head MLP scores every token in the hot path; LCR/CacheScout's hot-path budget objection (and our compute-tax
  measurement, 36-41 ms/request) applies at store/load time.
What of ours helps them directly: the native-vLLM anchor (their "network I/O overhead" baseline is LMCache's, which is
+641 ms worse than native on Llama), the price of a deferral (a migration penalty they could MEASURE instead of shaping),
and the effect-gate/preflight harness. Offer the handout's tables, not a critique.
