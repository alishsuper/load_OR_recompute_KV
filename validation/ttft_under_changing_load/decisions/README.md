# Per-request decisions

Every decision of every arm behind slide 56, extracted from the run logs by `../extract_logs.py`: per arm, `decisions.csv`
(decision 1 at admission), `preloads.csv` (decision 2's lookup at arrival), `promotions.csv` (each preload carried out) and
`admits.csv`. Each row carries `index`, which joins it to the same request's TTFT in `results/prefetch_ceiling/<arm>.json`.
The columns are described in `../README.md`.

The CSVs are in the release [`ttft-under-changing-load`](https://github.com/alishsuper/load_OR_recompute_KV/releases/tag/ttft-under-changing-load) as `decisions.tar.zst` (`zstd -dc decisions.tar.zst | tar -xf -`).
To make them yourself from the logs (`serve_logs.tar.zst` unpacks to `logs/`):

    python3 validation/ttft_under_changing_load/extract_logs.py logs/serve_lmcache_*.log --out validation/ttft_under_changing_load/decisions/
