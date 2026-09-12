# The deck for Mon 2026-09-14 — where it is and how to rebuild it

Built 2026-09-12 from `HANDOUT.md` in this folder. `slides/` is gitignored, so what is versioned is the
figure code and its test; this file is the pointer.

* **Figures**: `slides/09142026/` — `svg/`, `png/`, `pptx/` (one editable PowerPoint per figure),
  `deck.pptx` (all thirteen, one slide each), `render.sh`, `OUTLINE.md` (the talk, one paragraph per
  slide) and `README.md` (the index). Self-contained; it points at no older folder.
* **Code**: `tools/fig_0914.py`. **Test**: `tests/test_fig_0914.py`.

```
.venv/bin/python tools/fig_0914.py && slides/09142026/render.sh
.venv/bin/python -m unittest tests.test_fig_0914
```

## Slide → figure

| slide | figure | kind |
|---|---|---|
| 1 | `01_lmcache_what_it_is` | mechanism: the three tiers, a request's path, the two decisions |
| 2 | `02_device_in_the_middle` | mechanism: the hit that arrives later than the recompute |
| 3 | `03_problem_hit_not_a_win` | mechanism + where the field sits |
| 4 | `04_problem_writes_wasted` | mechanism + where the field sits |
| 5 | `05_problem_rule_or_learner` | mechanism: the two loops, and the ceiling |
| 6 | `06_proposal_fetch_rule` | the rule and its three measured inputs |
| 7 | `07_proposal_store_admit` | the counter and the gate |
| 8 | `08_proposal_learner` | the residual, the strata, the price |
| 9 | `09_setup` | the chain and the two switches |
| 10 | `10_results_llama` | TABLE A |
| 11 | `11_results_qwen` | TABLE B + the two-model anchor |
| 12 | `12_results_robustness` | TABLE C |
| 13 | `13_results_learners` | TABLE D + the ask |

## Where the numbers come from

Means and p99s in tables A and B are read out of the banked arm files in `results/prefetch_ceiling/` at
build time (`ms()` in `fig_0914.py`), so a cell cannot drift from the run that produced it. Paired
deltas, shares and bounds are registered in `FACTS` with the register field they come from, and the test
greps that field. `fact()` refuses an unregistered number.

## The pending cells to fill in

Drawn today as their registered passes-if / fails-if band, never as a number:

| task | what it fills | where |
|---|---|---|
| T86 | the load axis row (concurrency 16 and 32) | slide 12, row 2 |
| T87 | the Qwen load rung | slide 12, row 3 |
| T88 | the third Llama anchor replicate | slide 12, row 4 (and slide 10's cross-session note) |
| T89 | the price of a deferral | slide 13, row 8 (and slide 8's closing strip) |
| T90 | the congestion-priced bandit, if T89 opens the gate | slide 13, row 9 |

Each one is a FACTS entry plus the cell that prints it, then `render.sh`. The test refuses the number
if the register field does not contain it.

## Known discrepancies against HANDOUT.md (09-12)

* Table A's disk row: the handout says 10,997 ms; the banked arm file `lm_s1_disk.json` and T76's own
  result string both say **10,995** (n 999). The figure uses the arm file.
* Table A's p99 column: the handout's 20,958 / 13,954 / 15,851 differ by 1-2 ms from the arm files'
  `summary.ttft_p99` (20,959 / 13,956 / 15,852). The figure uses the arm files.
