# validation

One folder per published result, named by what was tested. Each folder lets a reader check that result independently: a
script that rebuilds the published numbers from the per-request data in this repository and compares them with the
publication, plus the run logs and every per-request decision behind it.

| folder | result | where it was shown |
|---|---|---|
| [`ttft_under_changing_load/`](ttft_under_changing_load/README.md) | TTFT of seven policies while the load on the cache tiers changes, three models | slide 56 of the 11-23 deck, presented 11-30 |

## How a check works

You need Python 3 and nothing else (standard library only, any operating system, no GPU). From the repository root:

```bash
python3 validation/ttft_under_changing_load/rebuild_table.py
```

1. **The numbers.** Every request's TTFT is in `results/prefetch_ceiling/<run>.json` (one file per policy per session, all in
   this repository). The script averages them the way the slide does and compares every cell with the slide's own table
   (`ttft_under_changing_load/published_table.csv`, read from the slide). Expected last line: `105 of 105 cells match the published table`.
   `tests/test_rebuild_table.py` runs the same check in the test suite.
2. **The method.** `ttft_under_changing_load/README.md` says which runs feed each cell, how the load phases are averaged, and
   which 5 of the 84,000 requests failed and are left out.
3. **The evidence underneath.** The engine's log of every run and every per-request decision (as CSV rows that join each decision
   to its request's TTFT) are in the release
   [`ttft-under-changing-load`](https://github.com/alishsuper/load_OR_recompute_KV/releases/tag/ttft-under-changing-load);
   `ttft_under_changing_load/run_logs/README.md` lists its files and how to unpack them, and
   `ttft_under_changing_load/extract_logs.py` makes the CSVs from a log yourself.

What ran and how to run it again: `experiments/<same name>/` and `experiments/README.md`. The settings of our two decisions:
`config/`; of the baselines: `baselines/`; the serving stack: `vllm/`.
