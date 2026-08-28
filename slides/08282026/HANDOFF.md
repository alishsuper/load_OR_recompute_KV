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
| ~~21:45 Thu~~ **done 21:08** | `ol44_gated` banked: +1,996 ± 204 ms (t=+9.8). The capacity caveat did NOT materialise — both arms achieved 0.432/0.431, so it is an equal-load point; p95 18.7 → 7.0 s, p99 61 → 11.5 s, 0.46% of fetches declined. Figure regenerated and rendered | `gate_vs_load` ✔ |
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

## Revision needed after 08-28 12:35 — risk 1 relocated from "the CPU" to "the SSD's service latency"

**What changed (ledger 2026-08-28 12:35, commit `f50e91e`; ask the experiment session before touching
anything outside this folder).** The host's own 10-minute monitor (`sysstat`, `/var/log/sysstat/sa20–28`)
had been recording all week. Read against the arms it shows: every Llama tier arm keeps the Kingston's
queue ~1,600 requests deep (127 kB each); **fast keep arms (wait 7–10 s/lookup) get 121–163 ms per I/O,
slow keep arms (13–16 s) get 187–227 ms**, same depth, same request size, and the lookup wait follows.
The **CPU power-saver arm (drift B) produced the same drive signature (230 ms per I/O)** — so "CPU-bound"
was the wrong locus: the CPU's power state slows the drive's service. Onset is an event mid-arm (g9 at
09:10; v8b at 01:20 on 08-27). Trigger candidate under test: untrimmed churn (no `discard`, weekly trim,
each keep arm unlinks 4–6 TB of block files; the first trim pass at 12:34 reclaimed 978 GiB). The 08-27
"TRIM and the drive were eliminated" verdict is withdrawn. Numbers in every figure are unchanged; the
wording on four figures is not.

**Data for the revision (in this folder, regenerable by the experiment session):**
- `data/sar_await_by_arm.csv` — per arm: wait s/lookup, drive await ms, queue depth, IOPS, read/write
  MB/s, util, and `state` (slow/fast for Llama keep arms). This is the natural new panel for slide 7:
  x = drive await, y = wait per lookup, one point per arm, two clusters.
- `data/gpu_stall_15min.csv` — GPU fully-stalled % per 15 min for v9, gated_g9, g9, v8b, bypass_v9: the
  "onset is mid-arm" evidence (g9: 24, 22, then ~50; v8b flips at bin 5).

**Exact edits, by figure (proposals — the figure session decides the wording):**

| figure | now says | should say |
|---|---|---|
| `lookup_wait.svg` (slide 7) | "So the wait is CPU work, not bytes in flight" · "What does move it: the CPU." · "its power state alone moves the wait 1.58×" | "The wait is the SSD's service time under a ~1,600-deep queue: 121–163 ms per I/O in the fast arms, 187–227 ms in the slow ones." · "What moves it: the drive's service latency — and the CPU's power state moves *that* (230 ms per I/O at power-saver, 1.58× on the wait)." Keep 14.3 / 2.7 / 5.3×. |
| `lookup_wait_full.svg` (A4) | "and that wait is CPU-bound … TRIM and the drive were eliminated." | "and that wait is the drive's service latency at saturation; the CPU power state reproduces it (230 ms/IO); TRIM is the trigger candidate under test (978 GiB reclaimed 14 h after the last trim)." The five-candidates panel is unchanged (those legs were single-factor byte/throughput doses; none measured service latency). |
| `tier_value_by_model.svg` (slide 6) | row labels "slow CPU · 14.5 s/lookup (boot A)", header "rows differ only in the CPU's power state", caption "Llama's mean cost tracks the CPU power state", footer "every pair same-session, pairing gate PASS" | labels "slow substrate · 14.5 s/lookup (boot A)" etc.; header "rows differ only in the substrate state, shown as the wait per SSD lookup"; caption "Llama's mean cost tracks the SSD's service latency: −4,008 (slow state) → −375 → −100 ms (fast, t=−1)". Footer: the −375 row's pair fails the age-gap check (12.1 h apart) — say "the −100 row is same-session and gate-clean; the others are catalogue pairs shown for the trend". |
| `03_related_work.svg` (slide 3) | Cache-Craft cell: "our cost is a CPU-bound wait pipelining can't hide" | "our cost is the tier's service latency under a saturated device queue — pipelining hides transfer, not that". |
| `gate_results.svg` (slide 9) | "same machine state for all three" | keep, add "(verified: 7.9 vs 8.1 s/lookup; arms 7 h apart — provisional until the same-session re-run, running now, lands ~17:30)". If `gate_pair_llama_v2` banks before the deck is final, replace 7.02 / 6.42 with `belady_rec_g10` / `gated_g10` (chain log `logs/gate_pair_llama_v2_chain.log`, "CLOSED-LOOP GATE VALUE" line). |
| `A6_gate_results_full.svg` | +667 ms (`gated_v4` vs `belady_rec_v4`) | **do not show** — the pair is confounded (14.3 vs 7.2 s/lookup); already backup-only. |
| SLIDES.md status line / slide 7 title "why fetching hurts on Llama" | "Drift A/B named CPU power state" | "Drift A/B + the disk trace: the wait is the SSD's service latency; CPU power is one of two triggers; the other (untrimmed churn) is under test". |

**One sentence for the talk if only one thing changes:** *"We first wrote 'CPU-bound'; the host's disk
trace shows the CPU power state acts through the SSD's service time, and a second trigger — the drive
never being told our deleted tier blocks are free — is being tested right now with a written falsifier."*

*Caveat on `sar_await_by_arm.csv`:* the `state` column is a rule (Llama keep arm, wait > 12 s), not a
judgement. Two arms have a slow wait with a fast drive and belong outside the two clusters: `belady_live`
(08-21, a learned-policy arm at a different queue depth, aqu 647) and drift D on the Crucial (`/mnt/tier`,
online discard — not in the file, nvme1n1). Plot keep arms on the Kingston; mention the two as open.

## Revision done (figure session, 08-28 13:55) — every row of the table above is applied

| figure | what changed | commit |
|---|---|---|
| slide 7 `lookup_wait.svg` | fact 4 → "What moves it: the SSD's service time." (121–163 ms per I/O fast, 187–227 slow; CPU power-saver acts through it, 230 ms, 1.58× on the wait); fact 2 → "Not more disk traffic, not the GPU."; band → "the SSD's service time under a ~1,600-deep queue — not bytes in flight"; subtitle → "slow SSD state". 14.3 / 2.7 / 5.3× kept | this commit |
| A4 `lookup_wait_full.svg` | footer → drive's service latency at its saturated queue, CPU power-saver reproduces it, TRIM under test; five-candidates panel unchanged | this commit |
| slide 6 `tier_value_by_model.svg` (+ A3) | labels "slow SSD · 14.5 s/lookup (boot A)" / "fast SSD · 8.6" / "fast SSD · 7.9"; header "rows differ only in the SSD's state"; caption "tracks the SSD's service latency: −4,008 (slow state) → −375 → −100 ms (fast state, t=−1)"; footer "the −100 row is same-session and gate-clean; the other Llama rows are catalogue pairs shown for the trend". "substrate" deliberately not used on slides (08-27 review: jargon; test enforces it) — "SSD state" instead | this commit |
| slide 3 `03_related_work.svg` | Cache-Craft cell → "our cost is the SSD's service latency under a saturated queue — pipelining can't hide that" | this commit |
| slide 9 `gate_results.svg` | subtitle "same SSD state for all three (7.9 vs 8.1 s per lookup)". The provisional / 7 h caveat is said aloud (user removed the footnote at 13:30; SLIDES.md row 9 carries it). Arms still `belady_rec_v9` / `gated_g9` — g10 was at 600 requests (4.55 s/lookup) at 12:36; swap when the chain log prints CLOSED-LOOP GATE VALUE | this commit |
| A6 | marked DO NOT SHOW in README/SLIDES | this commit |
| SLIDES.md / README status line | rewritten: the state is the SSD's service latency; CPU power is one of two triggers; the other (untrimmed churn) under test; the one-sentence talk line is on row 7 | this commit |

Not done, on purpose: the drive-await vs wait-per-lookup scatter from `data/sar_await_by_arm.csv` was
not added to slide 7 (the user wants the deck figures simple; slide 7 now has two bars and four facts).
It would be a one-panel appendix figure (A7) if the user asks — keep arms on the Kingston, two clusters,
`belady_live` and drift D noted as off-cluster.

## 17:10 — slide 9 numbers: the same-session closed-loop pair banked
`belady_rec_g10` (always fetch) 6.919 s mean, p99 34.9, thr 0.647 · `gated_g10` 5.962 s, p99 18.5, thr 0.626
(−3.4%) · gate value **+957 ± 96 ms (t=10.0)**, n=4,800, in the pre-registered band; pairing gate clean
(substrate WARN 1.24× is the treatment: fewer loads in flight). Replace 7.02 / 6.42 with 6.92 / 5.96 and
"p99 44 → 25 s" with "35 → 18.5 s"; say "+1.0 s per request" instead of "+0.5 s". The never-fetch bar
(6.92 from `bypass_v9`) is from a different session — either drop it from the panel or footnote it; there
is no same-session bypass arm for this pair. Report the −3.4% throughput beside the TTFT numbers
(closed loop: the gate trades throughput for TTFT). Source: ledger 2026-08-28 17:08.
