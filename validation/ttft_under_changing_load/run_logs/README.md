# Run logs

The engine's log of every arm behind slide 56 -- 42 logs, one per policy per session (`serve_lmcache_<arm>.log`, ~30 MB each,
~1.4 GB in all) -- together with each session's own log (`*_chain.log`: the arms' start and end, the checks at 300 requests and
at the end, the other jobs' phases) and the three RAG workloads (`requests.jsonl` of `hiloc4800T3L`, `hiloc4800`,
`hiloc4800MiL`), are published as a release asset of this repository: **Releases -> `ttft-under-changing-load`**.

They are not in the tree because of their size. Each arm's log is named after its result file
(`serve_lmcache_lm_dx1vs_s16b4.log` belongs to `results/prefetch_ceiling/lm_dx1vs_s16b4.json`).
