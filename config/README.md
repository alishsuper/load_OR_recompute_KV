# config

How our two decisions are switched on and set (both are environment variables read by `lmcache_hook/`):

| file | what |
|---|---|
| `decision1.env` | decision 1 -- at admission, load or recompute each cache hit (and which part), priced from the measured tier state |
| `decision2.env` | decision 2 -- while a request waits, preload its hit's SSD part into CPU memory, only if it pays and fits the wait |
| `arms_ttft_under_changing_load.md` | every arm's FULL environment in the TTFT-under-changing-load runs (slide 56), per model |
| `hw_scope.py` | the machine's shared-hardware scope, imported by `hw_etiquette.py` |

The full system is `decision1.env` + `decision2.env`. The values are exactly what the runners of slide 56 set (they set them
inline; these files are the record, generated from those runners on 12-03). The baselines' settings are in `baselines/README.md`;
the serving stack (vLLM, LMCache, the `vllm serve` flags) in `vllm/README.md`.
