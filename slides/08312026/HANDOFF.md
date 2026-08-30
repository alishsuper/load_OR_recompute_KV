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
