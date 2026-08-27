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
