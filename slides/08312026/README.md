# Deck — 2026-08-31, 09:00 Taiwan (group meeting: advisor, professors, students)

**15 minutes, six slides: the idea, the problem measured, evidence the direction is right, the learned
controller, the plan and the asks.** `OUTLINE.md` is the talk; `NUMBERS.md` is the single source for
every number and wins any disagreement; `data/` holds the plotting inputs.

Self-contained, per the standing rule: **every figure this deck uses lives here**, as `svg/` (source)
and `png/` (what goes into the deck), numbered in slide order. Nothing points at an older folder —
reused figures were copied in and renumbered.

## Figure index

**Five figures are shown.** Slide 5 (plan and asks) is text. Cut from six slides on 08-29 to fit
15 minutes with slack for questions: the bandit moved out of the ladder into slide 4 (it was told
twice), the phase inset folded into slide 3, and the ask went onto slide 1 as well as the last slide
so an overrun cannot swallow it.

| slide | png | built by | status |
|---|---|---|---|
| 0 · how it works today | `png/00_always_fetch.png` | `fig_0831.py` — the same port, `idea=False` | figure 02 with the decision taken out: grey pill ("no decision to make / every SSD hit is fetched"), header "WHAT HAPPENS TODAY", RECOMPUTE annotated "happens only when no tier still has it", footer states the gap. A test pins the exact set of strings that may differ from 02 |
| 1 · the problem | `png/01_fetch_cost.png` | `tools/fig_0831.py` ← `results/prefetch_ceiling/{belady_rec_v9,bypass_v9}.json` | **the motivation slide** (user, 08-30). Llama-2-7B only: both arms' TTFT sorted fastest to slowest on a log axis, the **81st-percentile crossing** marked, the region beyond it shaded, and a three-row panel (median / slowest 5% / slowest 1%). Ends on an amber **OUR MOTIVATION FOR THIS WORK** box — the same amber as slide 2's decision pill. Every number — percentiles, the crossing, the 6-in-10 paired split, the direction of each comparison — is recomputed from the two result files. The three-model bar chart moved to **B4** |
| 2 · what we change | `png/02_architecture.png` | copied from 08282026 `04a_architecture`, ported | the pill said "THE GATE sits here · slide 4b" (no such slide here) → a two-line pill, **"the CPU decides / fetch this hop, or recompute"** (one line on a wire read as though the wire decided) (how often it fires was tried under the SSD box and cut — it confused readers; it is a spoken answer in OUTLINE.md, and the counter is on `questions/Q1`); the GPU tier said 16 GiB (one card's half under TP=2) → **32 GiB**, stated whole like the DRAM and SSD tiers; the DRAM box said "first overflow when the GPU fills", which describes a cascade vLLM does not do → **"the GPU cannot read the SSD — it reads from here"**; the FETCH box said "carry the KV back up the links" → **"read the saved KV back onto the GPU"** (and the subtitle and footer with it); the request column is a **RAG badge** over "the input prompt: a question plus its 2 retrieved articles" (RAG was the first word of a body line, and the three chips were never named as the prompt they form); the token caption is one line, "a piece of text"; **one colour per tier** — GPU blue, DRAM purple, SSD red (the SSD's colour on slides 1 and 3); DRAM and SSD were both the same grey; the empty left column holds a **"WHAT IS A TOKEN?"** panel (Q2, cut to one column; every number derived from `GEOMETRY`); the right column is headed **"THE TWO CHOICES"** and the footer names them and names the tier — it read "a choice between these two" and "every tier hit", which included the DRAM hits that are never gated |
| 3 · the fixed gate | `png/03_fixed_gate.png` | `fig_0831.py` ← `{belady_rec_g10,gated_g10}.json`, same session 08-28; Llama-2-7B, 4,800 requests, 8 workers | **what the gate measures**, drawn as the bytes it is: 32 Llama-2 blocks (512 tokens) in the pipe with the cap marker; the rule in two lines, full width ("bytes in flight > limit"); then a **mean / slowest 5% / slowest 1% table**, both arms side by side (6.92 → 5.96 s, 18.3 → 14.2 s, 34.9 → 18.5 s). **"Why 256 MB?" is deliberately not on the figure** — it is a spoken answer (OUTLINE §3), and a test fails the figure if it reappears |
| 4 · what comes next | `png/04_future_work.png` | `fig_0831.py` — no data source, by instruction | **the adaptive rule came off the deck on 08-31 (user): it is next meeting's slide, and keeps its whole figure as B14.** In its place, three of the four directions the user named, as full-width rows — 1 make the limit adapt · 2 learn the decision · 3 beyond one dataset — each with what is missing today and a green **→** line proposing what we would do. **A fourth card (comparing against the other KV stores vLLM takes in the same connector slot) was cut on the user's word — *"three is enough for now"* — and kept as a spoken answer in OUTLINE §4;** a test fails the figure if it comes back without one. Three cards also let the rows run full width, which reads from the back of a room in a way a 2×2 grid of small type does not. **A proposal, not a report (user, 08-31): "we shouldn't show any experiment results, just a concept ... imagine we haven't done anything of that."** So there is no measurement anywhere on it, and a test fails the figure if a two-digit number, a ±, a percentage or a millisecond appears — the card numbers are the only digits it allows. What we have actually run sits in B14 and in the spoken plan (slide 5). The corpus names on card 3 are checked against `rag_workload.py`. Cards guard their own width — `Svg.check()` only sees the canvas |
| 5 · plan and asks | — | — | text (OUTLINE §5). No figure |

**Behind their slide** — one click away, not in the 15 minutes:

| # | png | show it when |
|---|---|---|
| B9 | `png/B9_drive_state.png` | the old 01b — queue depth vs service time, one point per arm, log–log. Explains the GQA/MHA sign flip, so it sits beside B4 |
| B10 | `png/B10_slow_when.png` | **why those requests are slow — they are the same requests**: the run tick by tick (466 bursts, longest 15 in a row), 19% slow overall against 49% right after a slow one, the same requests at 17.4 s fetched / 8.6 s recomputed, correlation 0.29. Slide 1 has no behind-slide figure; this is the appendix answer |
| B11 | `png/B11_gate_segments.png` | the phase breakdown of the gate's effect (fill −270 / steady +278 / +340) — was behind slide 3 |
| B12 | `png/B12_gate_vs_load.png` | the gate against arrival rate: it loses at 74% load and pays at 84% — was behind slide 3. **The only load sweep, and it is Llama-2 only** |
| B13 | `png/B13_learner.png` | is it learnable, and what the learner taught us — was slide 4. The Thursday story, and the answer if anyone asks whether a learner beats the rule |
| B14 | `png/B14_adaptive_gate.png` | **was slide 4 until 08-31** — the limit as a **wait budget**: `limit = bytes read off the SSD over 2 s × 0.5 s`, clipped 64 MiB–2 GiB, plotted against drive speed with the fixed 256 MB as a flat line that cannot move, and the two measured drive states (0.85 / 3.3 GB/s) marked on it. Result card: 6.09 → 5.85 s, 15.3 → 13.6 s, 20.7 → 18.0 s. Show it when card 1 of slide 4 draws a question, or when anyone asks about the constant. The remaining guess (the 0.5 s budget) is **spoken**, not printed — OUTLINE §4; a test fails the figure if it reappears |
| B4 | `png/B4_tier_value_full.png` | someone says "those are two different models" — the same figure with Llama-3-8B back in: Llama-2's family and size class, 8 KV heads, +1,496 ms, landing with Qwen |
| 03b | `png/03b_gate_segments.png` | someone wants the phase breakdown bigger than the strip on slide 3 |
| 03c | `png/03c_gate_vs_load.png` | someone asks whether the gate helps under a fixed arrival rate (the open-loop sweep) |

**Backup:**

| # | png | built by | status |
|---|---|---|---|
| B1 | `png/B1_slow_state.png` | `fig_0831.py` ← `data/tier_replay_v3_phases.csv` | the risk-1 mechanism in one panel: 0.85 GB/s flat for 2 h 23 min under an engine that sends the drive nothing, 3.9 within minutes of it leaving |
| B2 | `png/B2_methodology.png` | copied from 08282026 `A1_methodology`, ported | box 4 now reads **13 checks** and names **check 9: substrate**; box 2 says "fail condition" (deck wording rule); the old deck's slide pointers and the "384 tests" count are gone |
| B3 | `png/B3_lmcache.png` | `fig_0831.py` ← the `lm2_*` result files | the LMCache set as three cards, **computed** not retyped |
| B5 | `png/B5_bandit.png` | `fig_0831.py` | the fetch-delay bandit's full diagnostic: 52% deferred, SSD reads 427 → 24 MB/s, p50/p99, the fitted weights |
| B6 | `png/B6_gate_ladder_full.png` | `fig_0831.py` | the whole ladder with the two learner rows left in — if the room wants the bandit next to the hand rules |
| B7 | `png/B7_learnability.png` | `fig_0831.py` | the headroom figure standalone, at full size |
| B8 | `png/B8_controller.png` | `fig_0831.py` | the controller diagram standalone: context → rule → fetch/recompute → measured TTFT back, with the guarded override |

B4 (the risk register) stays text — it is a table, not a figure.

**Q&A explainers live in [`questions/`](questions/README.md)** — seven figures answering the
professor's questions of 08-29 (what a token weighs, what the 256 MB is, where a fetch really comes
from, what happens to KV on the GPU, who does what, whether prefill is real, what p99 means). They are
not deck figures and the talk does not use them; open one if the question comes up, or send the folder
afterwards. `questions/README.md` maps each question to its figure.

## Rebuild

```sh
.venv/bin/python tools/fig_0831.py     # svg/ and questions/svg/ from data/*.csv + the result files
slides/08312026/render.sh              # both trees -> png/ and questions/png/ (or name one figure)
```

**Sunday ~17:00 refresh:** the experiment session updates `NUMBERS.md` and `data/*.csv`, then run the
two commands above. When `ttft_g13` banks, two figures update themselves from the result files with no
csv editing: **slide 4's second card** states the measured delta against the rule and whether the
pre-registered fail condition was met, and **B6** grows its fifth row.

`tests/test_fig_0831.py` (38 tests) checks that every figure builds, parses, keeps its text inside the
canvas, carries the banked numbers, obeys the wording rules, avoids the four ImageMagick traps, that
both trees hold a png for every svg, and that no Q&A figure leaks into the deck's slide numbering.

## Wording rules on every caption

- "fail condition met / not met", never "falsifier".
- Never "beats PCR"; never a TTFT win over PEEK — the one place PEEK is named is the sentence that
  disclaims it.
- The controller results are **Llama-2-7B (MHA)** results and are scoped so on the slide.
- **fetch** = copy stored KV back into the GPU; **recompute** = run prefill over those tokens again.
  The papers' own terms ("load", "No Load") appear only inside quotes.

## Renderer constraints (ImageMagick `convert`)

No `<tspan>` (it overprints), no `marker-end` (arrowheads are explicit `<polygon>`), no
`stroke-dasharray` (dashes are drawn as segments), no `opacity` (translucency is blended into the
colour). All four are enforced by the tests.
