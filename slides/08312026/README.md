# Deck — 2026-08-31, 09:00 Taiwan (group meeting: advisor, professors, students)

**15 minutes, six slides: the idea, the problem measured, evidence the direction is right, the learned
controller, the plan and the asks.** `OUTLINE.md` is the talk; `NUMBERS.md` is the single source for
every number and wins any disagreement; `data/` holds the plotting inputs.

Self-contained, per the standing rule: **every figure this deck uses lives here**, as `svg/` (source)
and `png/` (what goes into the deck), numbered in slide order. Nothing points at an older folder —
reused figures were copied in and renumbered.

## Figure index

**Four figures are shown.** Slide 5 (plan and asks) is text. Cut from six slides on 08-29 to fit
15 minutes with slack for questions: the bandit moved out of the ladder into slide 4 (it was told
twice), the phase inset folded into slide 3, and the ask went onto slide 1 as well as the last slide
so an overrun cannot swallow it.

| slide | png | built by | status |
|---|---|---|---|
| 1 · the idea | `png/01_architecture.png` | copied from 08282026 `04a_architecture`, ported | the pill said "THE GATE sits here · slide 4b" (no such slide here) → **"THE DECISION · every SSD hit"**; a **"MY ASK FROM THIS MEETING"** box added in the empty left column: the A100 window, ~1.5 days |
| 2 · the problem | `png/02_tier_value.png` | `tools/fig_0831.py` ← `data/tier_value_by_model.csv` | three bars ordered by KV heads (Qwen 4 → Llama-3 8 → Llama-2 32), ± 1 s.e. and t on each, the drive's queue/service under each keep arm |
| 3 · the ladder | `png/03_gate_ladder.png` | `fig_0831.py` ← `data/gate_ladder.csv` | **three rows** — no gate → fixed → adaptive, with the paired delta between each, and the phase breakdown (fill −270 / steady +278 / +340) folded in as the bridge to slide 4 |
| 4 · learnable? and the learner | `png/04_learner.png` | `fig_0831.py` ← `data/learnability.csv` + the result files | **merged**: left, how much of the decision a policy can capture (oracle / policy / rule / constant + the ablation); right, the learner's three steps — what we tried (−887), what we changed (measured TTFT reward), what cannot lose (the floor). Card 2 **auto-states the T20 verdict** when `ttft_g13` banks |
| 5 · plan and asks | — | — | text (OUTLINE §5). No figure |

**Behind their slide** — one click away, not in the 15 minutes:

| # | png | show it when |
|---|---|---|
| 02b | `png/02b_drive_state.png` | someone asks *why* the sign flips: one point per arm, queue depth vs service time, log–log |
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
