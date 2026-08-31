# HANDOFF — 08-31 deck (figure session) — v2, Saturday 19:10

Read `OUTLINE.md` (six slides, 15 min) and take every number from `NUMBERS.md` / `data/*.csv` — never
retype from chat. Meeting-folder rule: every figure lives here as svg + png, numbered in slide order,
with `render.sh` and an index; reuse from `../08282026/svg` only by copying into this folder. The
experiment session refreshes numbers Sunday ~17:00; figures marked [Sun] get one more data row then.

## Figure list, in slide order
| # | figure | status | source / notes |
|---|---|---|---|
| 01 | architecture with the decision point on the SSD-hit path | reuse `04a_architecture` | no numbers |
| 02 | tier value by model — three bars ordered by KV heads (Qwen 4, Llama-3 8, Llama-2 32), error bars, t on each | update `tier_value_by_model` | `data/tier_value_by_model.csv`; caption "three 7B-class models, two signs, one variable — KV heads" |
| 02b | (optional panel) drive await vs lookup wait per arm, two clusters + the Llama-3 point (queue 35 / 7 ms) | new/update | `data/sar_await_by_arm.csv` + NUMBERS.md |
| 03 | the gate ladder — bars: no gate 6.92 · fixed 5.96 · adaptive 5.85 · fetch-delay bandit 6.84 · [Sun: TTFT learner]; deltas vs the previous step with ± and t; p99 as a small marker | new (replaces `gate_results`) | `data/gate_ladder.csv` |
| 03b | inset: adaptive vs fixed by segment — fill −270 / 600–2,400 +278 / 2,400–4,800 +340 | new | NUMBERS.md slide 3 |
| 03c | (optional) open-loop `gate_vs_load` — keep from 08282026 | reuse | — |
| 04 | learnability — four bars: oracle 1,944 · learned 1,147 (59%) · adaptive rule (~38%, online) · constant 497 (26%) | new | `data/learnability.csv` |
| 05 | controller diagram: measured context → learner → fetch / recompute → measured TTFT feeds back; the adaptive rule drawn as the default path with the learner as a guarded override (the T24 floor) | new, no numbers | — |
| B1 | risk-1 mechanism: replay throughput vs time, shaded "DRAM-only engine running" (min 0–143), flat 0.85 → 3.9 GB/s; reference line 3.3 (alone) | new | `data/tier_replay_v3_phases.csv` (steady = r_ops > 0; mixed = read+write MB/s / 1000) |
| B2 | methodology / pairing gate | reuse `A1_methodology` | add "check 9: substrate (per-lookup wait ratio)" |
| B3 | LMCache set | reuse (08282026 numbers) | −108 / −195 / −303 |
| B5 | bandit diagnostic: defer share 52% vs ~3%, SSD reads 24 vs 427 MB/s, p50 / p99 both arms | new, small | NUMBERS.md slide 5 |

Wording rules for every caption: "fail condition met / not met" (not "falsifier"); never "beats PCR" or a
TTFT win over PEEK; the controller results are Llama-2 (MHA) results, scoped so.

## 08-29 19:54 — BUILT: all twelve figures are in `svg/` + `png/`, generator + tests in the repo

The figure list above is done. `tools/fig_0831.py` writes every figure in `svg/` from `data/*.csv`
and, where a csv cell is still empty, straight from `results/prefetch_ceiling`; `./render.sh` renders
`svg/` → `png/` (niced, because an arm is usually in flight). `README.md` is the slide → file index.
`tests/test_fig_0831.py` (19 tests) holds the numbers, the wording rules and the four ImageMagick
traps; `.venv/bin/python -m unittest tests.test_fig_0831` is the gate.

Sunday ~17:00, after `NUMBERS.md` and `data/` are refreshed:

    .venv/bin/python tools/fig_0831.py && slides/08312026/render.sh

Nothing else. **The gate ladder's fifth row (`ttft_g13`) fills itself** from the result files the
moment the arm banks — mean TTFT, p99, throughput and the paired delta against `adaptive_g13`. Until
then it renders as a grey "running" row carrying the pre-registered fail condition.

Three deviations from the table above, all deliberate:

- **01** — the reused architecture pill said "THE GATE sits here · slide 4b"; that slide does not
  exist in this deck, so the copy says "THE DECISION · every SSD hit". The port aborts if the pill
  text moves or if a replacement is wider than the pill.
- **B2** — besides check 9, box 2 now says "fail condition" (deck wording rule, was "falsifier"),
  the two "slide 8" pointers became "slide 3" / "backup 3c", and the "384 tests" count came off the
  slide rather than going stale. The port aborts if any of those strings survive.
- **B3** — built fresh rather than copied: the 08-28 figure's left panel is superseded by the gate
  ladder, and the LMCache numbers are now **computed** from `lm2_cpuonly` / `lm2_disk` /
  `lm2_disk_gated` instead of retyped. Note the sign: the ledger's −108 / −195 / −303 are
  `mean(treatment − control)`, i.e. three *improvements*; the slide says "faster", not "cost".

Also new: **02b** (drive state, one point per arm — the mechanism panel for slide 2, log–log) and
**03b** (the segment inset). B4, the risk register, stays text.

## 08-29 20:31 — CUT to 5 slides (user's go): 4 deck figures, the full versions demoted to backup

v2's six slides budget 13.5 min of talking in a 15-min slot — 90 s of slack with professors in the
room. `OUTLINE.md` is now v3 (v2 is not kept here; it is in git history) and the figure set is:

| shown | was |
|---|---|
| 01 architecture **+ the ask box** | 01 (the ask was only on slide 6) |
| 02 tier value | 02 |
| 03 gate ladder, **three rows** + the phase strip folded in | 03 (five rows) + 03b as its own slide |
| 04 **learner** — headroom on the left, the three steps on the right | 04 learnability + 05 controller, two slides |
| 5 plan and asks (text) | 6 plan and asks |

Three reasons, in order of size: the bandit was told twice (ladder row 4 and all of slide 5); slide 4
existed to set up slide 5 and cost a transition to do it; and the ask sat last, where an overrun eats
it. The full versions are **B6** (whole ladder), **B7** (headroom standalone) and **B8** (controller
diagram) — nothing was deleted, only demoted.

**Slide 4's second card auto-states the T20 verdict.** When `ttft_g13` banks it prints the measured
delta against the rule and "fail condition met / not met" against the pre-registration (a win is
>= +300 ms at t > 3); until then it says "Running tonight." B6's fifth row fills the same way. The
Sunday refresh is still just `fig_0831.py && ./render.sh`.

Guards added with the cut: the ask block is raw SVG inside a fixed-width box, so `Svg.check()` never
sees it — `port_architecture` measures its five lines against the box (all-caps bold runs ~0.80 em per
character, mixed case ~0.56) and aborts rather than shipping a line that spills. Tests are 24 now, and
include "the deck ladder must not mention the bandit" so the double-telling cannot come back.

## 08-29 21:18 — Q&A explainer family started: Q2 (what is a token, what does one weigh)

The professor sent seven questions on 08-29. They are not deck slides; they are the questions a room
asks. Answering them as figures makes the folder usable after the meeting as well as during it, so
`Q<n>_*.svg` is a third family beside the deck numbers and the B backups.

**Q2 built.** Three panels: (1) a REAL token split — the Llama-2 tokenizer run on a sentence from
`data/workload/hiloc4800L/requests.jsonl`, 16 tokens at 4.19 chars/token, which is exactly one vLLM
block; (2) the unit — one square = one token × one layer × one KV head = 2 × 128 numbers × 2 bytes =
512 bytes; (3) the same token on all three models **drawn to one scale**, so the printed area is the
weight: 1,024 / 256 / 112 squares, 512 / 128 / 56 KiB per token, 9.1×.

`GEOMETRY` in `fig_0831.py` is checked against `models/*/config.json` by the tests, so the figure
cannot drift from the models we actually serve; the tests also assert the three grids share one pitch
(otherwise "drawn to the same scale" would be a lie) and that the split is 16 tokens with four pieces
of "Southeastern".

**Q1 and Q3 built too** (user's ask, same evening).

Q1 needed a new data file: `data/fetch_origin.csv`, generated from each keep arm's own `RLKV-SSD`
stats line in `logs/serve_*.log` (the `loads` counter) against the engine's `kv_offload` CPU→GPU bytes
in the result json. **90.7 / 87.5 / 89.2% of blocks reaching the GPU were promoted from the SSD first**
on Llama-2 / Llama-3 / Qwen — DRAM is 8,320 of the 59,520 blocks below the GPU, and one request needs
≈423 of them. A test recomputes blocks_to_gpu from the result files, so the csv cannot go stale
silently. The figure also carries the caveat that writes are not controlled in either arm.

Q3 draws the cap rather than asserting it: the pipe holds exactly 32 blocks, which is exactly 256 MiB
on Llama-2, with the cap line at the end of them. Then the same 256 MiB as 32 / 128 / 293 blocks across
the three models — the reason the counter is in bytes and not in blocks or requests — and the adaptive
form (rate over 2 s × 0.5 s, clipped 64 MiB–2 GiB, verified against `adaptive_g11`'s own banner).

**Q6 and Q8 built** (user's ask, same evening).

Q6 answers "what does each machine actually do" as three columns — holds / runs / runs out of — with
the scarce resource named per component, then the same SSD hit as two who-is-busy timelines. The two
lanes are drawn **exactly the same total width** and a test enforces it: the schematic must not encode
an answer, because which one finishes first is the measurement.

Q8 plots the run's own sorted TTFT curve twice — whole run, and the last 5% magnified — from every
request of `belady_rec_g10` / `gated_g10`. p99 = the 48th slowest of 4,800; those 48 averaged 45.6 s
with no gate and 21.5 s with it (35.2 → 18.5 s at p99 itself). It says plainly that p99 is measured,
not set, and carries the caveat that ~48 samples make it noisier than the mean. Numbers are computed
at figure time, and a test re-derives the printed p99 values from the arms.

**Q4 and Q7 built, and the explainers moved to `questions/`** (user's ask). The meeting folder now has
two trees: `svg/` + `png/` for the five-slide deck and its backups, `questions/svg/` + `questions/png/`
with its own README for the seven Q&A figures. `render.sh` renders both; `fig_0831.py` takes the
meeting directory (not the svg directory) and writes both. A test asserts no `Q*` figure sits in the
deck tree, since that would make `png/` misread in slide order.

Building Q4 corrected something I had wrong and would have drawn wrong. Reading
`vllm/v1/kv_offload/tiering/manager.py`: **the SSD is write-through, not filled by DRAM eviction** —
design principle 1 is "when a block is stored to the primary tier, it is cascaded to ALL secondary
tiers". So a DRAM eviction never causes a recompute (it only demotes a hit from DRAM speed to SSD
speed, which is exactly the Phase-1 null-result finding in `bounded_fs_tier.py`'s own docstring), and
**only an SSD eviction can force a recompute** — which is why bounding that tier mattered. Q4 says
this; Q1 now also cites design principle 2 ("the primary tier is the gateway; secondary tiers cannot
access GPU memory directly") in place of leading with the GPUDirect argument, which is the weaker
citation for the same fact.

Q7 shows a request's two lives (first sighting → full prefill ≈1.8 s of GPU work; seen again → the
choice), what a recompute actually is (the tier answers MISS and the engine prefills), and the
verified-by-effect proof (keep 672,568 SSD loads vs bypass 0). Workload facts re-measured from
`requests.jsonl`: 4,800 requests, 1,890 distinct prefixes, 84% of requests share a prefix.

All seven questions are answered. Nothing outstanding on this thread.

## History of incremental notes (superseded by the table above; kept for provenance)
## 08-29 08:20 — Llama-3-8B pair banked: third bar for `tier_value_by_model`
Add Llama-3-8B (GQA, 8 KV heads) to the tier-value-by-model figure: **+1,496 ± 28 ms (t=54),
n=4,792**, keep 3.894 s vs bypass 5.389 s TTFT; source `results/prefetch_ceiling/belady_rec_l3.json`
/ `bypass_l3.json`. Order the bars by KV heads (Qwen 4 → Llama-3 8 → Llama-2 32) so the sign change
reads as a geometry axis. Slide-2 caption: "three 7B-class models, two signs, one variable — KV heads".
For the sar panel, the Llama-3 keep arm ran the drive at queue 35 / 7 ms await; Llama-2 arms
1,500+ / 120–230 ms (numbers in the ledger entry 08-29 08:20).

## 08-29 11:25 — adaptive pair banked (slide 5 / slide 3 figure `gate_results`)
Add a third bar or row to the closed-loop gate figure: **fixed 256 MB gate 6.088 s → adaptive cap
5.847 s (+241 ± 68 ms, t=3.5), p99 20.7 → 18.0, thr +6.4%**; source `results/prefetch_ceiling/gated_g11.json`
/ `adaptive_g11.json`. A per-segment inset is worth it: fill −270 ms, 600–2,400 +278, 2,400–4,800 +340
(the learned-controller argument in one picture: the hand rule loses where the state changes fastest).

## 08-29 16:05 — bandit pair banked (slide 5): add the bandit bar, keep it honest
Closed-loop gate figure, fourth bar: **fetch-delay bandit 6.844 s (−887 ± 68 vs the adaptive rule's 5.957)**,
with p99 14.3 vs 22.3 shown beside it (the bar loses on the mean, wins on the tail). Source
`results/prefetch_ceiling/adaptive_g12.json` / `bandit_g12.json`. If a small diagnostic panel fits: the
bandit deferred 52% of SSD hits vs the rule's ~3% (`gate_deferred` 1,936 of ~62k), SSD reads 24 vs 427 MB/s.
Sunday's TTFT-reward bandit (`ttft_g13`) would be the fifth bar if it lands before the deck freezes.

## 08-29 18:50 — risk-1 mechanism panel (backup slide / risk register): T22 v3
One line chart from `data/tier_replay_v3_phases.csv` (columns t, read_MBps, write_MBps; steady windows
= r_ops > 0): mixed GB/s vs minutes, with a shaded band "DRAM-only engine running" (minute 0–143) — the
drive sits flat at 0.85 GB/s under an engine that sends it nothing, and climbs to 3.9 GB/s within minutes
of the engine stopping. Caption: "the slow state is the engine's own data movement starving the NVMe
path — reproduced without any SSD traffic from the engine". Reference line at 3.3 GB/s (the drive alone,
T22 v2) if it fits.

## 08-29 23:40 — T20 landed (slide 3 ladder, fifth bar; slide 5)
Fifth bar on the gate ladder: **TTFT-reward learner 6.814 s (−853 ± 69 vs the rule's 5.959)**, p99 20.0; source
`results/prefetch_ceiling/adaptive_g13.json` / `ttft_g13.json`, row added to `data/gate_ladder.csv`. Slide 5's
diagnostic (B5) gains a second column: recompute share 89%, fetch observations 288 vs 2,619. Slide 5 caption:
"two learners, two reward designs, both lost to the measured rule — the decision's own cost, not the request's
TTFT, is the reward" (see NUMBERS.md slide 5).
(23:45) Note to the figure session: I replaced your slide-5 "[Sun: the card …]" bracket with the T20 sentence and
filled the T20 row in `data/gate_ladder.csv` and NUMBERS.md; your other slide-5 wording is untouched. Commit
`1c39a44` swept your working-tree edits to OUTLINE.md into my commit — nothing lost, just committed early.

## 08-30 14:45 — v4 REFRESH (experiment session): numbers final except four pending; regenerate figures
`NUMBERS.md` and `data/` are refreshed; `START_HERE.md` added for the slide session. Regenerate:
`.venv/bin/python tools/fig_0831.py && slides/08312026/render.sh`, then `tests.test_fig_0831`. What changed for figures:
- **04 / B7 (headroom):** `data/learnability.csv` now carries the online shares as ranges — constant 26–49% (three arms),
  adaptive rule 49–55% (three arms), learners 4% / 5% — replace the "adaptive ~38%" bar with the range (or the best arm 55%
  with the range in the label). Hindsight 59% stays.
- **03 / B6 (ladder):** unchanged fast-state rows; the learner row (`ttft_g13`) fills from the result files (−853). For B6 add
  the two slow-state rows from `data/slow_state_pair.csv` (fixed 7.158 / adaptive 7.368, p99 41.9 / 49.4) as a second group
  labelled "induced slow state".
- **03c (open loop):** `data/gate_vs_load.csv` has the 0.375 point (−71 ± 59); the crossing band 80–84%.
- **B9 (new, backup):** the slow-state pair — four bars (fast fixed / fast rule / slow fixed / slow rule) with p99 markers;
  caption: "the rule adds +241 where the drive is fast and ties where it is slow — its least-measured term".
- **B10 (new, backup, text or three bars):** stock-tier control — gpuonly 6.67 · vLLM's own DRAM tier 6.70 (+30 ± 14) ·
  the same under disk load 6.71 · our bypass 6.85 (+187).
- **B4 (text):** the risk register block is in NUMBERS.md.
Pending rows (T25, T28, T26, T27) will be appended here with the time they land; the slide session should not wait for
them to start — the deck reads "running" until then.
(15:05) Refresh applied and figures regenerated by the experiment session: `gate_ladder.csv`'s learner row is back to the
auto-fill contract (empty cells; the generator computes −853 from the result files); `learnability.csv` carries one
numeric row per online arm (no range cells); the generator's slide-4 online bar/sentence now say 49–55% (T9, best arm 55%)
instead of the ~38% estimate; `tests.test_fig_0831` updated for the banked T20 verdict and the T9 wording — 19 tests green.

## 08-30 (v4a) — slide 1 reworked: the ask out, "what is a token" in

**User's call, going figure by figure before the talk.** Three changes to `01_architecture`, all in
`tools/fig_0831.py:port_architecture`:

1. **The ask block is gone.** It goes by PM after the meeting; slide 5 still carries it. `OUTLINE.md`
   slide 1 is retitled "The idea" and the v3 note about the ask being said twice is superseded.
2. **The footer names the two choices.** It read *"Every tier hit is a choice between these two"* —
   which two was not said. It now reads *"…a choice: FETCH it back up the links, or RECOMPUTE it on
   the GPU"*, and the right-hand column got the header it never had: **THE TWO CHOICES**.
3. **The freed column answers "what is a token?"** — Q2 cut to one column: the token chips (with
   "Southeastern" split into four, in purple, because amber is spoken for three times on this slide),
   512 B × 32 layers × 32 KV heads = 512 KiB per token, 3.3 GiB for one prompt, ≈ 10 prompts on the
   GPU, "Everything else spills down". Every number is derived from `GEOMETRY` and `PROMPT_TOKENS`,
   so slide 1 and Q2 cannot drift apart (test asserts both print the same 512 KiB).

**One substantive correction that came out of it.** The ported figure labelled the GPU tier **16 GiB**
while labelling DRAM 65 GiB and SSD 400 GiB. 16 GiB is one card's half under TP=2: vLLM reports "GPU
KV cache size: 65,536 tokens" on this box, which is 4,096 blocks × 8 MiB = **32 GiB** across the pair
(and matches Q1's `TIERS`, which already said 4,096 blocks). With the token panel next to it the half
would have read as an arithmetic error — 65,536 × 512 KiB is 32 GiB, not 16. The tier is now stated
whole, like the two below it. **The same 16 GiB may appear in the 08-27 and 08-28 decks; not touched.**

**Why the port does its own width checking.** `Svg.check()` only sees figures built through `Svg`, and
this one is raw SVG, so `_text(..., right=)` / `_adv()` guard it. Calibrated against the renderer at
density 130 (mixed 600-weight ≈ 0.43 em/char, caps ≈ 0.69, a letter-spaced caps header ≈ 2.5× its
stated letter-spacing) and then set *above* both that and real Arial metrics, because a deck SVG opened
in Keynote is measured by the viewer's font. The estimate guards; it never places. The first attempt
coloured FETCH/RECOMPUTE by chaining five `<text>` elements at estimated offsets — it rendered with
visible gaps and would overlap under real Helvetica, so the footer is one element and uncoloured.

Figures: `.venv/bin/python tools/fig_0831.py && slides/08312026/render.sh 01_architecture`.
Tests: 57 green (`tests.test_fig_0831` 42 + `tests.test_fig_1on1` 15). No commit — the T20 pair is
still in flight (`no-serving-path-commits-mid-pair`).

**08-30 (v4b) — the pill, after the user asked what it meant.** *"THE DECISION · every SSD hit"* named
the spot but not the choice, and "hit" hid the granularity. Two changes:

- pill → **"DECIDE: fetch or recompute"**, which points at the two boxes the header and footer now
  name. It fits the existing 220-wide rect, so no geometry moved.
- SSD box gains one muted line: **"one decision per block hit · 672,568 in a 4,800-request run"**,
  read from `data/fetch_origin.csv` (`ssd_sync_hits`, the no-gate Llama-2 arm, where every resident
  lookup answered HIT — so it is the count of times the decision would fire).

Grounding, for the Q&A: the decision is one branch in `bounded_fs_tier.py:753`, inside the tier's
`lookup()` — `if key in self._resident and self._fetch_gate_bytes:` … `return LookupResult.MISS`.
A miss is not a decision (nothing to fetch); only a **hit** offers the choice, and declining one's own
hit is what makes the engine prefill. A GPU or DRAM hit is never gated.

**08-30 (v4c) — the pill, again: "why is it between CPU and SSD?"** (user). The placement is right and
the wording was not. What the decision controls is *whether that NVMe hop happens at all* — fetch
issues it, recompute never does, and it is the only optional arrow on the figure; every other arrow
always happens. But "DECIDE:" names an agent, and there is no agent on a wire: the decider is the CPU,
one box up, and the other branch does not touch that link at all. Structural cause: all three boxes
are **storage**, so the figure has nothing to point at as the decider.

Now a two-line pill in the same place, 220 × 52 in the 460→530 gap (`_pill()`):

    the CPU decides
    fetch this hop, or recompute

Considered and not done: drawing the branch properly (a node on the SSD hit with two arrows, one up
the NVMe link and one across to RECOMPUTE). It is the most honest picture, but it is real redrawing on
the densest part of the slide and the right-hand column plus the footer already carry the fork. Offer
it again if the two-line pill still draws the question in rehearsal.

`_text()` is anchor-aware now (start / middle / end), so a centred label in a fixed-width rect is
guarded the same way a left-aligned one is; the guard test covers all three.

**08-30 (v4d) — "every tier hit" named no tier.** Three boxes sit under *WHERE ITS KV LIVES*, so the
footer read as any of them, and it overclaimed: a DRAM hit is **not** a choice. `tiering/manager.py`
checks the CPU primary tier first and returns HIT before any secondary tier's `lookup()` runs, so our
gate is unreachable on a DRAM hit — the decision is structurally *"do we take the SSD hop?"*, and
"fetch" in this project always means **promote from the SSD**. Footer → **"Every SSD hit is a
choice…"**, and the `aria-label` with it (it still said "The gate sits on the NVMe link"; now "The CPU
decides"). Measured split, for the Q&A: 90.7 / 87.5 / 89.2% of blocks reaching the GPU came from the
SSD; the other ~10% were already in DRAM, fetched, never gated — and live in *both* arms of every
pair, so they cancel in the paired difference.

The port's same-length check now applies only to replacements flagged as sitting in a rect that is not
being redrawn (`old_new` entries carry a `boxed` flag). The aria-label is prose and needed to grow.

**08-30 (v4e) — plain-language pass on slide 1** (user: *"fetch this hop sounds weird … carry the KV
back up the links also sounds weird … one decision per block hit is the same issue"*). All three were
the code's vocabulary on the slide that exists to introduce the vocabulary:

| was | is |
| --- | --- |
| pill: "fetch this hop, or recompute" | **"fetch from the SSD, or recompute"** — also says where from, which is the one thing the pill's placement kept raising |
| FETCH box: "carry the KV / back up the links" | **"read the saved KV / back onto the GPU"** — parallel to RECOMPUTE's "redo the prefill / on the GPU": *read* vs *redo* |
| SSD box: "one decision per block hit" | **"one decision per 16-token block"** — defines "block" inline instead of assuming it |
| subtitle: "Either we carry it back up…" | **"Either we read it back from the SSD…"** — same idiom, in the first line anyone reads |
| footer: "FETCH it back up the links" | **"FETCH the saved KV"** |

The `aria-label` follows the same wording. A test now fails the figure if "this hop", "back up the
links", "block hit" or "carry it back up" reappear on it. The FETCH box's two lines are re-emitted
through `_text()` rather than string-swapped, so their centring is width-guarded like everything else.

Considered and left alone: RECOMPUTE's "redo the prefill". "Prefill" is defined one box up ("prefill
runs here") and is the word slide 2 onward depends on, so it earns its place; `questions/Q7` is the
backup if it is challenged.

**08-30 (v4f) — the DRAM box.** *"first overflow when the GPU fills"* → **"all KV to and from the GPU
passes through here"**. Not only hard to read: it described a cascade that does not happen. `manager.py`
principle 1 is *"always offload to all tiers — when a block is stored to the primary tier, it is
cascaded to ALL secondary tiers"*, so a block leaving the GPU is written to DRAM **and** the SSD at
once; DRAM is not a staging area the SSD inherits from later. What is true and useful here is
principle 2 (*primary tier is the gateway*) with principle 3 (*staged promotion*) — which is also the
professor's Q1, "why the CPU at all, why not straight to the SSD". Saying it in this box makes the two
hops of an SSD fetch obvious one box down, and pre-empts the question on the slide that raises it.

**08-30 (v4g) — two more lines that did not land** (user, going line by line):

- DRAM box: "all KV to and from the GPU passes through here" → **"the GPU cannot read the SSD — it
  reads from here"**. Same fact, said as a constraint rather than in the passive; "passes through"
  did no work.
- SSD box: "one decision per 16-token block · 672,568 in a 4,800-request run" → **"one decision per
  16 tokens · about 140 per request, 672,568 in this run"**. The abstraction only means something
  once you see how many that is inside ONE request: a 6,762-token prompt is ~423 blocks, of which
  ~140 were found on the SSD (the rest were already on the GPU, in DRAM, or genuinely new). The
  per-request number carries the sentence; the total carries the scale. Both derived — 140 is
  `ssd_sync_hits // 4,800`, asserted in the test.

The jargon test now also fails on "16-token block" and "passes through here".

**08-30 (v4h) — the decision-rate line is cut** (user: *"maybe just remove one decision … sentence.
I think it confuses people"*). It was a third line in the SSD box competing for the same glance, and
two rewrites did not fix it. `_hit_rate()` and `WORKLOAD_REQUESTS` are deleted rather than left
unused. Nothing is lost: the counter still lives on `questions/Q1` (tested there), and the framing
that made it worth saying — **~140 decisions inside one request** — is now a spoken line in
`OUTLINE.md`, filed as the answer to "why not learn it with a model?".

Slide 1 is now: three boxes each saying one thing, a two-line pill, the token panel, two choice boxes,
one footer. A test asserts the SSD box stays at one line.

**08-30 (v4i) — figure 00, the same machine without the idea** (user: *"exactly like figure 1 but
just without bringing our idea … so it will be easier to understand what we improve"*).
`port_architecture(out, idea=False)` — one function, one flag, so the two figures cannot drift.

What differs, and nothing else does: title, subtitle, the right column's header
(**WHAT HAPPENS TODAY** / THE TWO CHOICES), the pill (grey **"no decision to make / every SSD hit is
fetched"** vs amber "the CPU decides / fetch from the SSD, or recompute"), a note under RECOMPUTE
(**"happens only when no tier still has it"**), and the footer. The token panel, all three tiers and
every number are identical on both. **A test pins the exact symmetric difference of the two figures'
text**, so anything else that drifts apart fails.

Two judgement calls worth knowing:
- Figure 01 is retitled **"What we change"** (was "How it fits together"). With slide 0 doing the
  architecture, slide 1 is the delta and the title should say so. Easily reverted.
- Figure 00 keeps RECOMPUTE rather than showing FETCH alone. In the stock system recompute is not
  absent — it is what happens on a **miss**. Showing it, annotated, sets up slide 1 exactly: the idea
  moves recompute from "only on a miss" to "a choice on a hit".

Budget: +0:15 net, not a slide's worth — figure 00 absorbs the setup, so slide 1 drops 1:45 → 1:15.
**12:30 spoken, ~2:30 for questions.**

**08-30 (v4j) — problem before solution** (user). Deck order is now 00 how it works today → **01 the
tier does not always pay** → **02 what we change** → 03 the ladder → 04 learnable → 05 plan. Files
renumbered to match (the meeting-folder rule is "numbered in slide order"): `02_tier_value` →
`01_tier_value`, `02b_drive_state` → `01b_drive_state`, `01_architecture` → `02_architecture`. The
port's error prefix is now "arch:" rather than "01:", so a future renumber does not lie in a
traceback. Slide 0's footer is the bridge: *"Nobody asks whether recomputing would have been faster"*
→ slide 1 shows when it would have been.

**08-30 — a scope finding the user's question surfaced, and it is not a slide problem.**
User, reading slide 1: *"seems like GQA is doing fine, nothing we can improve, right?"* Correct, and
measured — not merely an impression from the figure:

| pair | model | gate value |
| --- | --- | --- |
| `q_none_v2 : q_gated_v2` (same session 08-28) | Qwen2.5-7B, GQA | **the gate COSTS +85 ± 17 ms, t = +5.2** |
| `q_none : q_gated` | Qwen2.5-7B, GQA | costs +128 ± 17 ms, t = +7.6 |
| `belady_rec_g10 : gated_g10` | Llama-2-7B, MHA | gains −957 ± 96 ms, t = −10.0 |

And **every gate result in the deck is Llama-2 (MHA)**: the ladder arms `belady_rec_g10 / gated_g10 /
adaptive_g11` all serve `/models/llama-2-7b-hf` (checked in the serve logs), and `fig_gate_vs_load`'s
own subtitle says "Llama". So the deck currently shows: where the tier already pays (GQA) the gate has
nothing to add and costs a little; where the tier fails (MHA) the gate is what rescues it.

**The mechanism says this is about saturation, not architecture** — and the numbers are already on
slide 1 in the smallest type on the figure: drive queue under the keep arm is **74** (Qwen, 32 ms per
I/O), **35** (Llama-3, 7 ms), **~1,500** (Llama-2, 120–230 ms). MHA pulls ~10× the bytes and saturates
the drive; GQA at this load never gets near it, so there is nothing to gate. Framed as "MHA needs
this", the contribution sounds obsolete — GQA is what ships now. Framed as "a saturated fetch path
needs this, and here is the threshold", it is general with a measured boundary. But the threshold is
only measured on Llama (`03c`, rates 0.35/0.40/0.44), so **"GQA would need it at higher load" is
currently an argument, not a result.** Cheapest closing experiment: a Qwen arm at a rate that puts the
drive queue near Llama-2's, gated vs not, same session.

**08-30 (v4k) — slide 1 cut to two models** (user: *"we have two examples: one GQA and another MHA.
let's not show so many experiment results"*). `fig_tier_value(out, full=False)` drops Llama-3-8B from
the deck figure; `full=True` is the new **B4_tier_value_full**.

Not deleted, because it is doing a job: Qwen vs Llama-2 differ in family, tokenizer and training, so
two bars alone invite *"you compared two different models"*. Llama-3-8B is Llama-2's family and size
class differing in KV heads (8 vs 32) and lands with Qwen — that is what makes the claim geometry
rather than family. The deck figure therefore keeps **one sentence** naming it and pointing at B4,
and a test asserts both that the third bar is gone (no "+1,496 ± 28 ms", no "8 KV heads", no
`bypass_l3`) and that the pointer is present. Closing line changed with it: "Three 7B-class models,
two signs, one variable — KV heads" → **"Same size class, same code, same workload. Two signs — and
the drive tells you which."**, which sets up the saturation framing the GQA question needs.

**08-30 (v4l) — slide 1 loses its footer** (user: *"remove footer starting from 'same size class' and
make remaining parts bigger"*; whole-footer reading confirmed). `fig_tier_value` now carries two
layouts: `full=True` keeps the small chart and all five footer lines (it is the backup, and the
backup is the one that gets read); the deck version drops everything below the rule except the
sources line and grows the chart into the space — plot 380–1120 → 470–1010 over a shorter axis
(hi 2000 → 1500, since the +1,496 bar is gone), rows 140–470 → 168–590, and roughly 1.4× the type:
model 19 → 27, attention 14 → 19, drive 12 → 15, value 16 → 19, bar height 34 → 54.

Nothing measured was lost. The drive state — the actual explanatory variable behind the GQA question
— was the smallest text on the old figure and is now large, under the model name, next to the bar it
explains. It also lost our vocabulary on the way: "drive under the keep arm: queue 74, 32 ms per I/O"
→ **"drive queue 74 · 32 ms per read"**. The rest is spoken (OUTLINE §1) or in B4.

**08-30 (v4m) — slide 1 says what the result means** (user: *"can we add some experiment result
words? like it's a motivation for our idea. also, remove same code… and sources…"*). The method line
("Same code, workload… run back to back in one session. Bars ± 1 s.e.") and the sources line are off
the deck figure; three lines take their place, sized to be read:

> **The same SSD cache is worth 1.4 s a request on one model, and nothing on the other.**
> On that one it is worse than nothing where it hurts most: the slowest 1% wait 44 s instead of 13 s.
> **Always fetching is one fixed answer to a question whose answer keeps changing — that is what we change next.**

The 1.4 s is `tier_value_ms / 1000` off the csv, not typed (test asserts it). The chart gives back a
little height for them (rows now 150–540) and is still far larger than the original.

**Two things went with those lines, on purpose, and are worth knowing before the room asks:** the
pairing claim ("run back to back in one session", "± 1 s.e.") — the error bars and the ± in each label
still show it, and B4 states it; and the pointer to **B4** itself, so *"you compared two different
models"* is now a spoken answer, not a printed one. Both are in OUTLINE §1. B4 keeps everything.

**08-30 — v4m reverted** (user: *"revert it"*). Slide 1 is back to the v4l state: title, the bar
definition, the method line ("Same code, workload… run back to back in one session. Bars ± 1 s.e."),
the big two-bar chart, and the sources line. The three takeaway lines and the removal of the method
and sources lines are undone; `fig_tier_value`, the tests and README.md are all back. **v4l stands,
v4m does not** — read the two notes above as a pair.

**08-30 (v4n) — slide 1 is now the Llama-2 distribution** (user: *"focus only on llama-2-7b … we must
show somehow that fetching all the time hurts compared to recomputing … the main goal of this picture
is to show the existing problem and as a result our motivation"*). `01_tier_value` → **`01_fetch_cost`**
(`fig_fetch_cost`); the three-model bar chart is B4 only.

Why the bar had to go: it reported **−100 ± 105 ms**, which reads as *nothing happens here* — the
opposite of a motivation. The pair it summarises is enormous in both directions and cancels. Plotted as
two sorted curves (`belady_rec_v9` fetched, `bypass_v9` recomputed, same 4,800 requests):

| | recompute | fetch | |
| --- | --- | --- | --- |
| median | 8.1 s | 5.5 s | fetching **2.6 s faster** |
| slowest 5% | 10.9 s | 16.8 s | fetching 5.9 s slower |
| slowest 1% | 12.8 s | **44.4 s** | fetching **31.6 s slower** |
| mean | 6.92 s | 7.02 s | −100 ± 105 ms, t = −1.0 |

**They cross at the 81st percentile** (both 9.53 s), computed by bisection on the two curves, not
typed — `_crossing()`, asserted in the test. Fetching is right for 81% of requests and wrong for 19%,
and one fixed policy has to serve both sides. That is the argument, and it also earns the deck's use
of tails: a mean-only evaluation of this pair concludes there is nothing here.

**A real numbers conflict, now fixed in the docs.** NUMBERS.md and OUTLINE.md said the Llama-2 median
gain was **+486 ms**; the figure shows **+2,606 ms**. Both are right and they are different statistics:
486 is the *median of the per-request paired differences* (what the ledger computes), 2,606 is the
*difference of the two arms' medians* (what a sorted-curve figure can show). NUMBERS.md now carries a
callout naming both and saying which to quote beside the figure; OUTLINE §1 repeats it. Left alone:
`docs/notes/experiment_ledger.md`, which is a log of what was computed and is correct as written.

**08-30 — "why are 20% of requests slow? it's the same requests"** (user, on slide 1). Checked, and
the answer is stronger than the figure currently says. **It is not the same requests.**

| evidence | value |
| --- | --- |
| correlation of per-request TTFT between the two arms | **0.29** — being slow does not travel with the request |
| the slowest 19% under fetch, when recomputed instead | **8.6 s** (ordinary) vs **17.4 s** fetched |
| the other 81% | 4.6 s fetched, 6.5 s recomputed |
| scheduler wait before the request starts | **0.00 s in both groups** — the wait is inside the fetch |
| a request is slow, overall | 19% of the time |
| …when the request just before it was slow | **49%** — 469 bursts, longest streak 15 |

So slowness is a property of **the moment, not the request**: with 8 requests in flight and MHA
pulling ≈10× the KV bytes, the SSD read path saturates in episodes (drive queue ~1,500, 120–230 ms per
read), and whoever asks during an episode waits behind it. Half a minute at p99.

**This is the argument for the whole design and it should be said out loud:** the right answer depends
on the drive's state at that instant, not on anything about the request. You cannot decide it from
request features — you have to measure. That is why the gate reads in-flight bytes, and it is the
honest framing of the "is it learnable?" slide.

**08-30 (v4o) — slide 1 sizing** (user): the two setup lines are drawn directly rather than through
`head()` (15/13 → 17/16, since this figure has no footer to carry detail), and the sources footer is
gone. Plot moved down to 168–512 to clear the bigger lines. B4 carries provenance and the other models.

**08-30 (v4p) — Q9, and 01b replaced.**

**`questions/Q9_request_rate`** (user: *"can you make a figure out of it"*) — the load generators, side
by side: closed-loop (8 workers, each sending its next when its own previous returns → the rate is an
outcome: **0.64 req/s fetching, 0.55 recomputing**, same 4,800 requests) against open-loop Poisson at a
set rate (0.35 / 0.40 / 0.44, what `03c` uses), plus phases for deliberate bursts. Carries the reason
closed-loop exists, from `bench_client.py`: open-loop bursts put paired s.e. at 0.55 s against 0.026 s
unloaded, so a +1.11 s effect we know is real stopped reaching significance; position inside a burst is
worth ~1.2 s of TTFT on its own. Closing line: **nothing induces the tail on slide 1 — it emerges.**

**01b: the drive scatter → "why are those requests slow?"** (user: *"I really don't understand what is
happening here… if this figure ain't important, just remove it"*). The scatter explained the GQA/MHA
sign flip, and that comparison left the deck with B4, so its job was gone. Simplifying it to Llama-2
would have been worse, not better — **the drive is saturated in BOTH arms** (queue 1,498 fetching /
1,496 recomputing, util 83% / 91%), because write-through means the recompute arm still writes; the
difference is 751 MB/s of reads against 0, and reads are on the critical path while writes are not.
That is a harder story than the one it replaced. The scatter is kept as **B9**.

The new `01b_slow_when` answers slide 1's own question, and every number is recomputed by `_slow_run()`
from the two arms: the run drawn tick by tick (**466 bursts, longest 15 in a row**), **19%** of requests
slow overall against **49%** right after a slow one, and the same slow requests at **17.4 s fetched vs
8.6 s recomputed**, per-request correlation **0.29**. "Slow" is slide 1's own line (the TTFT at the
crossing), asserted equal in the test so the two figures cannot disagree about who is slow.

Closing line, and the reason this belongs in the deck at all: **being slow is not a property of the
request, it is a property of the moment the drive is in — which is why the decision has to read the
machine's state at that instant, since there is nothing in the request to read it from.**

**08-30 — `01b_slow_when` → `B10_slow_when`** (user: *"move this into appendix"*). Slide 1 now has no
behind-slide figure; "why are those requests slow" is an appendix answer, reached only if asked.
OUTLINE §1's expected-question block points at B10. The finding itself is unchanged and still the
sentence to have ready: being slow is a property of the moment, not of the request.

**08-30 (v4q) — slide 1's closing lines, said without statistics vocabulary** (user: *"I like this
sentence, can you make it easier to understand?"*). Was: *"The mean cannot see it: 5.5 s vs 8.1 s at
the median, but −100 ± 105 ms on the mean (t = −1.0). The two halves cancel."* Three things made it
opaque — a signed number, a ± , and a t — and the sign convention that made −100 readable
(*"positive: fetching pays"*) left the deck with the bar chart. Now:

> **Fetching helps 6 requests in 10. It hurts the other 4, and hurts them harder.**
> About 3 s saved on each one it helps, about 5 s lost on each one it hurts.
> They nearly cancel — the average gap is 0.1 s, smaller than its own error bar. A mean alone would
> have said nothing is here.

No sign, no ± , no t, and every number derived by `_paired_split()` from the two arms (2,863 helped /
1,934 hurt of 4,797; 3.26 s and 5.07 s mean effect; 0.10 s gap against a 0.105 s s.e.).

**It also fixes a real error.** The old bold line read *"the better call for 81% of requests"*. 81% is
where the two **sorted curves** cross — a statement about distributions. The **per-request** split is
**60/40**. Same class of mistake as the +486 / +2,606 median: a distribution statistic quoted as if it
were a paired one. The chart annotation still says "they cross at the 81st percentile", which is
correct about curves; a test now fails the figure if "81% of requests" reappears, and OUTLINE §1 warns
against saying it aloud.

**08-30 (v4r) — slide 1's closing lines again, in plain speech** (user: *"6 out of 10"; the other two
sentences "sound so weird"*). The awkwardness was grammatical, not statistical: *"About 3 s saved on
each one it helps"* is an elliptical passive with no subject, and *"They nearly cancel"* opens with a
pronoun whose antecedent is two lines up. Rewritten as sentences someone would actually say:

> **Fetching helps 6 out of 10 requests, and hurts the other 4 — harder than it helps.**
> When it helps, it saves about 3 seconds. When it hurts, it costs about 5.
> The gains and the losses almost cancel: on average the two runs differ by only 0.1 s.
> Look only at that average, and you would think nothing happens here at all.

Same numbers, all still from `_paired_split()`. The rule moved 566 → 556 to fit the fourth line.

**08-30 (v4s) — slide 1 ends on two lines** (user: *"just remove starting from 'when it helps…' and
ending with '…here at all.'"*). The three explanation lines are off the figure:

> **Fetching helps 6 out of 10 requests, and hurts the other 4 — harder than it helps.**
> **Nothing in the system knows which side of that line a request is on — it always fetches. That is
> the decision we add.**

What the run does, then why it is our problem. Sizes up to 22 / 18 in the freed space. The arithmetic
those lines carried — 3 s saved when it helps, 5 s lost when it hurts, 0.1 s apart on the mean, less
than its own error bar — is **spoken**, from OUTLINE §1, and `_paired_split()` still computes it (the
test asserts loss > gain, which is what "harder than it helps" claims, and gap < s.e., which is why
the mean sees nothing).

**08-30 (v4t) — the motivation is boxed and named** (user: *"this sentence is quite important. can we
highlight it and say it's our motivation for this work"*). Slide 1's last line now sits in an amber
callout headed **OUR MOTIVATION FOR THIS WORK**:

> Nothing in the system knows which side of that line a request is on — it always fetches.
> That is the decision we add.

Amber deliberately: it is the colour of slide 2's decision pill, so the box and the thing it argues
for are already the same colour when they meet one slide later. Layout: rule 566 → 560, headline 606
→ 592, box 40/608/1200×96 with the label at 636 and the two lines at 668 / 692. A test asserts the
label is present and that the figure still ends on "That is the decision we add." OUTLINE §1 says to
pause on the box.

**08-30 (v4u) — the ladder becomes two slides; three figures go to the appendix** (user: *"03b, 03c,
04_learner are not needed for Monday's meeting, keep it in appendix. After architecture there should
be two figures. One to explain fixed gate in very easy way… especially what are we calculating and
why 256 MB. And adaptive rule figure."*).

Deck: 00 → 01 → 02 → **03 fixed gate** → **04 adaptive rule** → 05 plan. **10:00 spoken, ~5 minutes
for questions.** The old `03_gate_ladder` is dropped from the deck entirely (B6 already holds the full
ladder); `03b` → **B11**, `03c` → **B12**, `04_learner` → **B13**.

**`03_fixed_gate`** — the counter drawn as the bytes it is (32 red blocks in a pipe with the cap
marker: *"the cap of 256 MiB is 32 of them — 512 tokens — already asked for and still on their way"*),
the rule in two lines, and the result band: **957 ms faster per request (± 96, t = 10), slowest 1%
34.9 → 18.5 s.**

**The "why 256 MB?" panel is the important one, and it is deliberately unflattering.** The ledger
(`learned_gate_plan.md` T29) says: *"The constant was set by hand on 08-27 ('~30 Llama blocks in
flight'); its sensitivity was never measured."* The slide says exactly that, plus that the sweep
(128 / 512 / 1,024 against 256) is queued and lands **Monday afternoon — after the meeting**. The
advisor's standing objection is *"a presented constant is a guess"*; saying it first turns the
weakness into the motivation for slide 4 instead of an attack surface.

**`04_adaptive_gate`** — the cap as a wait budget, the rule in one line, and the picture that carries
the argument: cap against drive speed, the measured cap rising and clipping at 2 GiB, the fixed
256 MB flat and unable to move, with the two measured states marked (**0.85 GB/s with our own engine
running → 425 MB; 3.3 GB/s with the box to itself → 1,650 MB**, both from B1). Result **241 ± 68 ms
(t = 3.5)**, 6.09 → 5.85 s, p99 20.7 → 18.0 s. Closes by naming the one guess that is left — the 0.5 s
budget — and pointing at Thursday. Guess count: fixed gate 1, adaptive rule 1, T30 zero.

Both figures read their arms through `_pair_line()`, which returns the effect as a **gain** rather
than a signed delta, so no sign convention appears on either slide. A test asserts the two slides
between them still carry every number the ladder did (957 / 241 / 6.92 / 5.96 / 6.09 / 5.85 / 34.9 /
18.5 / 18.0).

**08-30 (v4v) — the "why that number?" block comes off slide 3** (user). The rule box takes the full
width instead (40→1240) with the two rule lines at 22 pt. The fact is unchanged and still the one to
rehearse: the 256 MB was set by hand on 08-27 ("~30 Llama blocks in flight"), its sensitivity has
never been measured, and the sweep lands Monday afternoon — **after** the meeting. OUTLINE §3 now
says to say it before anyone asks, and why: if it is skipped and someone finds it, the same fact
costs the room instead of earning slide 4. A test fails the figure if "Set by hand", "sensitivity",
"128 / 512 / 1,024" or "WHY THAT NUMBER" reappears on it — so it cannot drift back on by accident,
and cannot be dressed up either.

**08-30 (v4w) — "what it is worth" becomes a table on both gate slides** (user). Slide 3's band is now
mean / slowest 5% / slowest 1%, both arms side by side with the difference beside each row
(6.92 → 5.96 s and 957 ms ± 96, t = 10; 18.3 → 14.2 s; 34.9 → 18.5 s), filling the space the "why that
number?" panel left. Slide 4's card gained the p95 row so the two slides report the same three numbers
in the same order. `_worth_rows()` builds them from `_pair_line()`, and the test walks that helper
rather than re-typing any of it.

Worth saying out loud on slide 3: **the mean is the smallest of the three effects.** 957 ms on the
mean, 4.1 s at p95, 16.4 s at p99 — the gate is a tail instrument, which is exactly what slide 1 said
the problem was.

**08-30 (v4x) — source footers off slides 3 and 4** (user). Both read "Llama-2-7B, 4,800 requests,
8 workers. Pair … same session …"; the provenance moved into README.md's source column, which is
where a reader looks for it anyway, and a test now fails either figure if a footer comes back. Slide 1
already had none, so the three data slides are consistent.

**08-30 (v4y) — RAG made visible, token caption cut to one line** (user, on figure 00; both changes
are in the shared port, so 00 and 02 move together and the symmetric-difference test still holds).

- *"RAG: a question plus the 2 / Wikipedia articles retrieved for it"* — **RAG was the first word of a
  body line**, which is where the eye goes last, even though it is what the entire workload *is*. It
  is a blue badge on the same baseline now, so the sentence still reads left to right.
- Token caption: *"a piece of text — about 4 characters. A common word is one token; a rarer one
  splits (purple)."* → **"a piece of text"** at 16 pt. The chips already show the split; the sentence
  was explaining a picture that did not need explaining. The purple is now unexplained by design —
  say it if asked, or open `questions/Q2`, which has the full version.

**08-30 — v4y reverted** (user: *"revert"*). Figures 00 and 02 are back to the v4x state: the request
column reads *"RAG: a question plus the 2 / Wikipedia articles retrieved for it"* as plain body text
with no badge, and the token panel's caption is the two lines again (*"a piece of text — about 4
characters. A common word is one token; a rarer one splits (purple)."*). `_rag_badge()` is deleted
rather than left unused; tests and README.md are back. **v4x stands, v4y does not.**

**08-30 (v4z) — one colour per tier on figures 00 and 02** (user). DRAM and the SSD were both
`#f3f4f6 / #9aa1ac`, the same grey — the one thing this figure must not say, since the whole talk is
about how differently those two behave. Now **GPU blue** (unchanged), **DRAM purple** (`#efeaf7 /
#6d5aa8`, title and capacity `#4c3f7a`), **SSD red** (`#fbecea / #b8432f`, title and capacity
`#8f3323`).

The SSD's red is not a new colour: it is already the SSD's colour on slide 3 (the in-flight blocks)
and on slide 1 (the always-fetch curve), so the deck reads as one palette rather than each figure
having its own. Amber stays the decision colour and green stays fetch, both untouched. A test asserts
the shared grey is gone and that each tier's stroke appears exactly once per figure.

**08-30 (v5a) — the request column, reworked** (user, re-asking after the v4y revert and adding the
part that was missing). Two problems, one fix:

- **RAG was the first word of a body line** — where the eye goes last — though it is what the entire
  workload *is*. It is a blue badge now, on the same baseline, so the line still reads left to right.
- **The three chips were never named.** doc A + doc B + question *is* the input prompt, and the figure
  never said so; it described the ingredients instead. Now: **[RAG] the input prompt: / a question
  plus its 2 retrieved articles**, and "6,762 tokens" underneath is then obviously the size of that
  prompt rather than of something unstated.

Token caption cut to **"a piece of text"** at 16 pt (was two lines ending "a rarer one splits
(purple)"). The chips already show the split; the purple is unexplained by design now — say it, or
open `questions/Q2`, which has the full version. Note "fetched" was deliberately avoided in the
rewording ("retrieved", not "fetched") — fetch is the deck's word for the SSD read, and reusing it
for retrieval would collide on the slide that introduces both.

**08-30 (v5b) — "tier" leaves figure 00's body text** (user: *"'if a tier still has it' — tier means
what?"*). It means the layers vLLM's offloading connector manages **below** the GPU — CPU DRAM (the
primary tier) and the SSD (a secondary tier); the GPU is not a tier in that vocabulary, its blocks are
vLLM's own prefix cache. The sentence was correct, but slide 00 is where the room has no vocabulary
yet, and three boxes sit under WHERE ITS KV LIVES, so it reads as any of them.

Worse, figure 00 was using two scopes without saying so: subtitle and RECOMPUTE note said "tier"
(DRAM **and** SSD), the footer said "SSD hit" (SSD only). Both true, never reconciled. Now:

- subtitle → *"A request needs its KV. **If DRAM or the SSD still has it**, it is always fetched…"*
- RECOMPUTE note → *"happens only when / **neither still has it**"*
- aria-label follows: *"…Recompute happens only when neither DRAM nor the SSD still has it."*
- **footer stays "Every SSD hit is fetched…"** on purpose — it is the line figure 02 answers with
  "Every SSD hit is a choice…", and the parallel only works if both say SSD.

The word now survives only in the title, *"How multi-tier KV caching works today"*, where it reads as
the name of the technique rather than as something to resolve. The symmetric-difference test between
00 and 02 was updated to the new strings, so the pairing still holds.

**08-30 (v5c) — the remaining guess comes off slide 4** (user). *"One guess is left: the half-second
budget. / Removing that one is Thursday's discussion."* is spoken now, from OUTLINE §4, which already
carried it. It belongs in the mouth rather than on the slide: the advisor's objection is that a
presented constant is a guess, and conceding it is a thing you say to a person — printed, it sits
there being conceded whether or not anyone raises it. A test fails the figure if either line comes
back. The figure ends on "A constant is right on one drive, in one state. The rule is right on the
drive it is actually running on."

**08-30 — "why 0.5 s?" prepared, in OUTLINE §4** (user: *"I think question why 0.5 s will appear for
sure"*). They are right, and the honest answer is strong rather than defensive. The budget is a
nominal stand-in for the recompute cost; the ledger (08-29 15:58) concludes **"the true recompute cost
is roughly twice c"** with c = 0.5 s; and the fetch-delay bandit already demonstrated what that error
does when it is the *only* thing being compared — a fitted delay of ~1.2 s against the constant made
"defer" win nearly everything (52% of hits deferred, drive reads −94%, p99 22.3 → 14.3 s, p50
4.56 → 8.00 s, **−887 ± 68 ms**), which the note itself calls *"the MTDS Eq.-9 failure inside our own
controller"*. That is the argument for T30, and T29's pre-registration (optimum cap above 256 MB)
points the same way. Four-beat answer written into OUTLINE §4 with a one-sentence fallback.

**08-30 (v5d) — "cap" → "limit"; the byte path named; the half second explained** (user, three asks).

- **"cap" → "limit"** on slides 3 and 4 *and* on `questions/Q3`, so the deck and the explainer that
  answers "what is the 256 MB?" use one word. "Cap" is not an abbreviation, it is just the English
  word for a ceiling — but the user asking what it was short for is the signal, and "limit" loses
  nothing for a room where English is a second language. The appendix figures (B11, B13, B5, B8)
  still say "cap": they are for readers who will also read the code, where it is `cap_bytes`.
  A test fails slide 4 if "cap" reappears on it.
- **From where to where.** The rate is fed on **load** completion only (`bounded_fs_tier.py:873`), and
  a load is the SSD→DRAM promotion — the DRAM→GPU copy is a separate PCIe hop and is not counted,
  nor are stores. The slide said "bytes this drive delivered", which named neither end. Now:
  **"limit = ( bytes read off the SSD in the last 2 s ) × 0.5 s"**, "…can read off the SSD into DRAM
  in half a second", and the x axis is "what the SSD is actually delivering into DRAM, GB/s".
- **"WHY HALF A SECOND?"** fills the free space on the right: *"It stands in for what a recompute
  costs: wait longer than that, and recomputing is the better deal."* Deliberately the explanation
  only — that it is measurably about half the real value stays **spoken** (OUTLINE §4's four beats),
  because the user cut the standing concession from this slide on purpose.

**08-31 (v6a) — the input prompt's own size on figures 00 / 02** (user, a question: *"do we input the
size of input prompt? i mean in kb"*). We never do: the client posts the string
(`bench_client.py:559`), vLLM tokenises it, and everything downstream counts tokens and then 16-token
blocks — the only bytes anywhere in the system are KV bytes, the gate's limit included. But the gap
between what is sent and what it becomes is the reason the tiers exist and the panel showed only half
of it, so the line is now **"one 6,762-token prompt: 25 KB text → 3.3 GiB KV"** (13 pt, same row). The
25 KB is measured, not typed: `PROMPT_TEXT_KB` carries the mean over all 4,800 prompts of
`data/workload/hiloc4800L/requests.jsonl` (26,013 B; 19.5–30.6 KiB), and a test re-measures the file
and fails if the constant drifts — skipping cleanly where `data/workload` is not checked out. Ratio
for the room: **~136,000×**. Recorded in NUMBERS.md under "The token panel".

**08-31 (v6b) — slide 4 becomes future work; the adaptive rule moves to B14** (user: *"I think I won't
be presenting today 04 but next I will for sure. So move it to appendix and create one future work
figure instead"*, naming four items — the adaptive rule experiment, the RL experiment, datasets beyond
Wikipedia, and comparisons against more multi-tier vLLM work).

Deck: 00 → 01 → 02 → **03 fixed gate** → **04 what comes next** → 05 plan. **9:30 spoken, ~5:30 for
questions.** `04_adaptive_gate` → **B14**, whole and unchanged, with every assertion that guarded it;
the ladder test now reads slide 3 + B14. Today's deck therefore shows the problem and *one* solved
step, and says plainly what is still open — which is a cleaner 15 minutes than two solved steps and no
horizon.

**The figure is a proposal, not a report** (user, immediately after: *"in the future work, we shouldn't
show any experiment results, just a concept. Imagine we haven't done anything of that."*). The cards —
**1 make the limit adapt · 2 learn the decision · 3 beyond one dataset** (a fourth was cut, below) —
each carry what is missing today and one green **→** line proposing what we would do. No measurement
appears anywhere on the figure; the enforcing test is the negative one: **no two-digit number, no ±,
no percentage, no millisecond**, so the card numbers are the only digits it allows. The first draft
had the numbers (+241 ± 68, the slow-state tie, 59%, −887 / −853) and they are all still reachable —
B14, B13, and the dates on slide 5 — just not on this slide. The split *1 and 2 remove a number we
choose by hand; 3 removes a caveat* is the spoken argument, and the closing line says the scope out
loud: *everything measured so far is one workload; 3 is what makes the answer general.*

**Card 4 went through two revisions and then came off.** It began as "compare against more multi-tier
systems", proposing SGLang HiCache — a different engine, which is a port. The user corrected the frame
(*"for 4, I was thinking about something vLLM supports"*), and that is much stronger: vLLM takes a KV
store as a **plug-in connector**, ours is one of them (`OffloadingConnector`), and
`LMCacheConnectorV1`, `MooncakeStoreConnector` and `FlexKVConnectorV1` are all in vLLM 0.26's own
registry — so the comparison is a config change on the stack we already run, with nothing else moving.
Then: *"maybe just remove 4, three is enough for now."* **Cut.** The framing is preserved as a spoken
answer in OUTLINE §4 (with "PCR and MTDS publish no code" as the why-not), and a test fails the figure
if the card reappears on the slide.

**Three cards, full-width rows.** With four, the grid was 2×2 at 15 pt in 592-wide cards; with three,
each card takes the whole 1,200 and its body is two long lines instead of three short ones — the same
words, read from the back of a room. Closing line follows the cut: *everything measured so far is one
workload; 3 is what makes the answer general.* Cards guard their
own width the way the ported architecture column does — `Svg.check()` only sees the canvas, so a line
running past a card's rounded corner would otherwise ship silently.

**Slide 5 no longer re-lists the directions** — it is dates and the ask now (OUTLINE §5 says so in
bold), because slide 4 has just said them.

## 08-31 20:45 — note for the figure session (from the experiment session; nothing in this folder was changed)
Your untracked `tests/test_slide_svgs.py` is the only failing test in the repo: `test_rag_comparison_is_general_terms_only`
reads `slides/08282026/svg/03b_rag_vs_ours.svg`, but commit `bc9d339` renamed that figure to `02c_rag_vs_ours.svg`
("the RAGCache comparison moves from 3b to 2c"). Updating the path in the test clears it. No figure or deck file was
touched by the experiment session; the 08-31 deck stays as frozen for today's meeting.
