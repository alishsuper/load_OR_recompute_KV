# Handoff — figures for the 1:1 on Fri 2026-08-28 (noon)

*Written 08-27 19:05 by the experiment session. The figure revision happens in a separate
Claude session; this file is what that session needs. The experiment session keeps running
the arms and will refresh the numbers, not the design.*

## What exists

| file | what it shows | built from | status |
|---|---|---|---|
| `svg/tier_value_by_model.svg` | 11 tier on/off pairs, Qwen (blue, pays) vs Llama (red, costs); bars ± 1 s.e.; labels with t | result files, `tools/fig_1on1.py::fig_tier_value` | **regenerates**; gains a 12th row (`Llama · v9 (same session)`) when `belady_rec_v9`/`bypass_v9` bank Fri ~06:30 |
| `svg/gate_vs_load.svg` | gate value vs offered rate (0.35 loses −164, 0.40 pays +1,753), right panel = mean/p50/p95/p99/achieved at 0.40 | result files, `fig_gate_vs_load` | **regenerates**; the 0.44 point is added automatically when `ol44_full`/`ol44_gated` bank (~21:45 Thu) — the placeholder line "0.44 req/s: lands ~21:45" is replaced by the number |
| `svg/lookup_wait.svg` | wait per secondary-tier lookup (Qwen 2.7 s, Llama 8.6 / 14.3 s by substrate), GPU stall panel, five eliminated candidates | result files + constants in the script (stall %, eliminations) | regenerates; stall numbers and eliminations are literals in the script — edit there if wording changes |
| `SLIDES.md` | the deck order the user set (hardware → dataset → related work → architecture+metric → methodology → results → current/future) and which 08-27 figures to reuse | — | text |

Reused unchanged from `../08272026/svg/`: `01_setup`, `01b_workload`, `01c_architecture`,
`08_gate`, `09_gate_results`. **Do not reuse** `05_crossover`, `07_mechanism`,
`10_related_work` (they carry the retracted −4,238 ms / "mechanism unidentified" framing) or
the RL slides (`02`–`04`; the 1:1 does not cover RL).

## How to rebuild (one command, no dependencies)

```
.venv/bin/python tools/fig_1on1.py            # -> slides/08282026/svg/*.svg
.venv/bin/python -m unittest tests.test_fig_1on1
convert -density 96 slides/08282026/svg/X.svg -resize 1280x720 /tmp/X.png   # to look at one
```

The generator is plain-SVG Python (no matplotlib on this box — do not `pip install` into the
venv, the serving stack depends on it). Each figure passes a self-check before it is written:
XML well-formed and no `<text>` past the 1280-px canvas (estimate 0.55 em per character). A
failing figure is **not** written — if a rebuild prints `ValueError: text overflows canvas`,
shorten or split that string; both 08-26 figure defects were exactly that.

## Where every number comes from

- Tier values: paired mean of (bypass − keep) TTFT over common ok indices, files in
  `results/prefetch_ceiling/`, pairs listed in `TIER_PAIRS` in the script. Sign convention:
  **negative = the tier was costing** (switching reads off helped).
- Gate value: mean TTFT(full) − mean TTFT(gated), positive = gate helps, `GATE_POINTS`.
- Lookup wait: vLLM's `kv_offload_lookup_async_delay_seconds_{sum,count}` in each arm's
  summary.
- Every number in the brief: `docs/meetings/one_on_one_2026-08-28.md` (the source text),
  with the ledger `docs/notes/experiment_ledger.md` behind it.

## Style conventions (keep if revising)

1280×720, white ground, ink `#1f2a30`, muted `#6b7a83`, grid `#d9dfe3`; **red `#b8432f` =
Llama / MHA / "costs"**, **blue `#2f6fb8` = Qwen / GQA / "pays"**, green `#2e8b57` = the gate
helping. Titles 28 px bold, subtitle 15 px muted, body 14, footnotes 12. Every figure states
its sign convention in the subtitle and its pairing status in the footnote.

## What will change before the meeting (the experiment session does these)

| when | what | figure affected |
|---|---|---|
| ~21:45 Thu | `ol44_gated` banks → 0.44 gate point. **Caveat to carry into the caption:** the tier-on arm saturates near 0.40 in this rig (it achieved 0.393 of 0.40 offered; at 0.44 it is running ~0.40), so the 0.44 point mixes tail removal with a capacity difference — report the achieved rates beside the value | `gate_vs_load` |
| ~01:00 Fri | drift A/B/D verdict (which host variable moved the Llama cost 10×) | `lookup_wait` footnote ("the host variable is being named tonight") — replace with the named variable |
| ~06:30 Fri | `claim1_pair_v9` banks → Llama's clean same-session number | `tier_value_by_model` (12th row, automatic); brief §6.2 |

After each, the experiment session re-runs the generator and commits; pull before revising.

## Things the revising session should know

- Two drives: the tier drive (Kingston, hot, throttles at 76/79 °C) and a new Crucial at
  `/mnt/tier`. Not a figure topic for the 1:1; it is in the brief's appendix only.
- The retraction story (−4,238 → −375 ms) is deliberately **out** of the 1:1 per the user; the
  brief carries the Llama magnitude as a range (0.4–4.0 s) and a sign.
- Never write "beats PCR" or claim a TTFT win over PEEK (memory: `baseline-papers-what-they-actually-claim`, `peek-is-the-sota-competitor`).
- The user's standing rule: every tool ships with tests in the same commit; the figure
  generator has `tests/test_fig_1on1.py` (6 tests) — extend it if you add a figure.

## Two questions the user asked (08-27 19:15), answered here for the revising session

**Why only SVG?** Three reasons. (1) No plotting library exists in the venv (no matplotlib) and
the venv is the *serving* stack — installing into it risks the arms, so figures are plain SVG
written by a script. (2) SVG is text: versioned and diffed in git, no binary blobs, rescales
to any slide size without blur, and the number labels stay editable. (3) It matches the 08-27
deck, which is all SVG. Rasterize when a PNG is needed:
`convert -density 96 slides/08282026/svg/X.svg -resize 1920x1080 X.png` (ImageMagick is on
the box; `rsvg-convert`/`inkscape` are not).

**Where are the other figures?** Only the three *result* figures were generated, because they
are the ones whose numbers change tonight. The full slide-to-figure map is in `SLIDES.md`:

| slide | source | exists? |
|---|---|---|
| 1 hardware | `../08272026/svg/01_setup.svg` | yes, reuse |
| 2 dataset | `../08272026/svg/01b_workload.svg` | yes, reuse |
| 3 related work | brief §3 table | **text only** — the 08-27 `00_related_intro`/`10_related_work` carry the retracted −4,238 ms and must not be reused as-is; a cleaned map is a good thing for the revising session to make |
| 4 architecture + metric | `../08272026/svg/01c_architecture.svg`, `08_gate.svg` | yes, reuse |
| 5 methodology | brief §5 list | **text only** — no flow figure exists; the ASCII flow in brief §4 and the six steps in §5 are the content if one is wanted |
| 6 tier value (R1) | `svg/tier_value_by_model.svg` | generated |
| 7 lookup wait (R3/R4) | `svg/lookup_wait.svg` | generated |
| 8 gate vs load (R7) | `svg/gate_vs_load.svg` | generated |
| 9 gate + LMCache (R5) | `../08272026/svg/09_gate_results.svg` | yes, reuse (the 0.35 point on it is still right) |
| 10 warming (R2) | brief §6.1 R2 | text |
| 11 current & future work | brief §7 tables | text |

So: 5 reused, 3 generated, 3 text tables, and two candidates for the revising session — a
related-work map without the retracted number, and a methodology/system-flow figure.

## Working alongside the experiment session (same repo, same branch)

- The experiment session owns `tools/fig_1on1.py` regeneration and commits to `main` after each
  arm lands (~21:45, ~01:00, ~06:30). Work only inside `slides/08282026/` to avoid overlap, and
  commit your own changes there; nothing else needs coordination.
- Don't touch `results/`, `logs/`, `scripts/`, or anything running. Never start an engine.
- If you change the generator, keep `tests/test_fig_1on1.py` green and extend it for any new
  figure (project rule: every tool ships with tests in the same commit).

## Revision status (figure session, 08-27 20:10) — read before the next regeneration

- `tools/fig_1on1.py` was revised (design only, data paths untouched; 11 tests green, commit `e3f2d12`):
  labels say **boot A / B / C** instead of substrate 7 / 8a / 8b (A = 08-20 boot, B = 08-23, C = 08-24 22:52);
  group headers name GQA/MHA; the gate figure shows achieved rates under each tick and a per-rate tail table
  (the 0.44 column fills itself when `ol44_*` bank); the lookup figure puts Qwen boot B beside Llama boot B.
  **Fills are pre-blended via `_blend()` and dashes drawn as segments** — ImageMagick ignores
  `opacity`/`fill-opacity` and mis-renders `stroke-dasharray`; keep using `s.rect(..., opacity=)` and
  `s.dashed(...)`, they do the right thing.
- The v9 row label is `Llama · same session (08-28)`; the "host variable is being named tonight" literal in
  `fig_lookup_wait` is unchanged, replace it as planned.
- After each regeneration run `slides/08282026/render.sh` so `png/` (the deck-drop folder) is fresh.
- Everything the deck uses now lives in `slides/08282026/svg` + `png`, numbered in slide order (README index).
  New: `03_related_work`, `05_methodology`. Revised copies: `02_dataset` (footnote), `09_gate_results` (†
  on the always-fetch bar, both open-loop points in the scope box, R5 caveat).
