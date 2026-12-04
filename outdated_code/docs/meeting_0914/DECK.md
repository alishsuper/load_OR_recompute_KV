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
| 8 | `08_proposal_learner` | the residual, the strata, the footprint, the feasible region |
| 9 | `09_setup` | the chain and the two switches |
| 10 | `10_results_llama` | TABLE A |
| 11 | `11_results_qwen` | TABLE B + the two-model anchor |
| 12 | `12_results_robustness` | TABLE C |
| 13 | `13_results_learners` | TABLE E + TABLE D (three live learners) + the ask |

## Where the numbers come from

Means and p99s in tables A and B are read out of the banked arm files in `results/prefetch_ceiling/` at
build time (`ms()` in `fig_0914.py`), so a cell cannot drift from the run that produced it. Paired
deltas, shares and bounds are registered in `FACTS` with the register field they come from, and the test
greps that field. `fact()` refuses an unregistered number.

## Updates

* **09-12 ~14:00** — first build, five cells drawn as registered bands (T86-T90).
* **09-13 evening** — rebuilt from the final handout (nothing pending). Slide 8 reframed as a constrained
  contextual bandit that pays for its footprint, with the measured feasible region; slide 13 now shows
  TABLE E (the price of one extra deferral, a convex curve) and the three live learners (T80, T90, T91);
  slide 12's load axis (T86, registered null), Qwen load rung (T87) and third Llama session (T88) are
  banked; slides 10 and 11 quote the third session; slide 11's caveat says T87 was still page-cache
  resident, which corrects the 09-12 wording that the load rung would touch the device.

* **09-13, later** — slide 2 redrawn on the user's request: one request R with two labelled choices (fetch,
  recompute) on one time axis, an SSD lane and a GPU lane in each, and requests 1-3 drawn in both, so the
  queue R waits behind and the other requests' prefills are visible. The old label "no queue to wait in"
  is gone, since a recompute still shares the GPU.

* **09-13, later** — `B1_architecture` added on the user's request: the stock vLLM + LMCache architecture with
  nothing of ours on it, outside the thirteen numbered slides (it is last in deck.pptx; it belongs before
  slide 1). It states LMCache's CPU and disk budgets as PER GPU WORKER (2 × 16 GB and 2 × 200 GB for Llama-2),
  which slides 1 and 9 still state as single totals ("16 GB pinned").

* **09-13, later** — `B2_architecture_with_rules` added on the user's request: B1 with the two rules drawn at the
  methods lmcache_hook/rlkv_lmcache_gate.py wraps (wait rule at LocalDiskBackend.batched_contains and its async
  twin; admission at LocalDiskBackend.submit_put_task). It states the LMCache version's limit -- no GPU-backlog
  term, a prefill cost measured earlier on this GPU pair -- which slide 6's wording ("no constant", backlog
  subtracted) describes only for our own tier.

## Known discrepancies against HANDOUT.md (09-12)

* Table A's disk row: the handout says 10,997 ms; the banked arm file `lm_s1_disk.json` and T76's own
  result string both say **10,995** (n 999). The figure uses the arm file.
* Table A's p99 column: the handout's 20,958 / 13,954 / 15,851 differ by 1-2 ms from the arm files'
  `summary.ttft_p99` (20,959 / 13,956 / 15,852). The figure uses the arm files.
