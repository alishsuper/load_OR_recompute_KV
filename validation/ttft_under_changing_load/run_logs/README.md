# Run logs

The engine's log of every arm behind slide 56 -- 42 logs, one per policy per session (`serve_lmcache_<arm>.log`, ~30 MB each,
~1.2 GB unpacked) -- together with each session's own log (`*_chain.log`: the arms' start and end, the checks at 300 requests and
at the end, the other jobs' phases) and the three RAG workloads (`requests.jsonl` of `hiloc4800T3L`, `hiloc4800`,
`hiloc4800MiL`), are published as the release [`ttft-under-changing-load`](https://github.com/alishsuper/load_OR_recompute_KV/releases/tag/ttft-under-changing-load) of this repository:

| file | what it holds |
|---|---|
| `serve_logs.tar.zst` | the 42 engine logs (`logs/serve_lmcache_<arm>.log`) |
| `decisions.tar.zst` | every per-request decision as CSV (`decisions/<arm>/*.csv`, made by `extract_logs.py`) |
| `run_logs.tar.zst` | the eight sessions' logs and, per arm, the other jobs' on/off times, CPU-busy samples, the drive's read counters, the TTFT feed |
| `workloads.tar.zst` | the three request sets (`data/workload/hiloc4800T3L`, `hiloc4800`, `hiloc4800MiL`) |
| `runs.txt`, `SHA256SUMS`, `README.txt` | the 42 arm names, checksums, a description |

Unpack from the repository root (paths are relative to it): `zstd -dc FILE | tar -xf -`. With the GitHub CLI:
`gh release download ttft-under-changing-load -D release/`.

They are not in the tree because of their size. Each arm's log is named after its result file
(`serve_lmcache_lm_dx1vs_s16b4.log` belongs to `results/prefetch_ceiling/lm_dx1vs_s16b4.json`).
