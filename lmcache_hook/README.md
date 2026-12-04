# lmcache_hook

The rule itself. Python modules loaded into vLLM 0.27.1 and LMCache 0.5.4 at start-up by `sitecustomize.py` when this folder is on
`PYTHONPATH`; every behaviour is off unless its `RLKV_*` variable is set (all switches, and the full `vllm serve` command:
`config/README.md`).

## Decision 1 -- load or recompute, when a request is admitted (`rlkv_sched_rule.py`)

For a hit of n cached tokens, recomputing costs `T_rec = n x p` (p: the GPU's measured time per token) and loading costs
`T_load = W_S + n x b / R` (b: KV bytes per token per GPU; R and W_S: the SSD's read rate and wait). The rule loads exactly the
cheapest part -- nothing, what is in CPU memory, or everything cached -- and ties within 10 % go to loading less. With a short
wait this is one threshold: **load if R > R\* = b / p**. R comes from the drive's own read latency (`/proc/diskstats`, every
second): while the drive reads quiet, the quiet drive's rate measured once per model; while it reads busy, the rate of the rule's
own recent loads, with no test reads sent into the busy drive.

## Decision 2 -- preload while the request waits (`rlkv_prefetch.py`)

Start copying the hit's SSD chunks into CPU memory if the copy **pays** (its drive time is under 0.9 x the recompute time it
saves) and **fits** (the drive's wait, the preloads queued ahead and this copy finish within 80 % of the predicted queue wait),
without pushing an earlier preload past its deadline. At admission the hit then loads from CPU memory (~16 ms for a 3,328-token
hit).

## The current implementation

Decision 1 with the cheaper side channel and quiet-drive pricing (T260) and no test reads on a busy drive (T267), plus decision
2's rate variant (T239/T240) with the quiet-drive pay test (T261). The runners in `experiments/` set exactly the switches their
registration names.

## The other modules

| module | what |
|---|---|
| `sitecustomize.py` | attaches the modules below at start-up (Python imports it when this folder is on `PYTHONPATH`) |
| `rlkv_fused_copy.py` | the fix for LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout (without it loaded hits return wrong KV; on in every arm), and the timer of the copy from CPU memory to the GPU (`RLKV_SCHED_CPU_LIVE`, under test) |
| `rlkv_lmcache_gate.py` | a congestion gate for LMCache's disk tier; in the current runs only its measure mode (`RLKV_LMCACHE_GATE_MODE=measure`), which times the finished-load wait decision 1 prices |
| `rlkv_defer.py`, `rlkv_abandon.py` | earlier designs kept off by default: deferring an admission whose preload has not finished (T170), stopping an SSD load half-way (T273; not used) |

The tests are in `tests/` (`test_sched_rule*.py`, `test_prefetch_*.py`, `test_lmcache_gate.py`, ...); a commit that changes this
folder runs the full suite.
