# Load or Recompute? A Per-Hit Rule from Measured Tier State

When part of a request's prompt is already cached, a serving system can **load** that cached KV (from CPU memory or an SSD) or
**recompute** it on the GPU. Which is faster depends on how busy the machine is at that moment: an SSD shared with another job's
writes can be slower than recomputing, a quiet one is much faster. Serving systems choose with a fixed policy; this repository
implements a **rule that decides for every cached hit from the machine's measured state**, inside vLLM 0.27.1 + LMCache 0.5.4,
and measures it against fixed policies on Llama-3.1-8B, Qwen3-8B and Mistral-7B (two RTX 3090 GPUs, an NVMe SSD tier).

## Check the published results -- no GPU needed

Python 3 only (standard library), on any machine:

```bash
git clone https://github.com/alishsuper/load_OR_recompute_KV.git && cd load_OR_recompute_KV
python3 validation/ttft_under_changing_load/rebuild_table.py      # last line: 105 of 105 cells match the published table
```

It recomputes every cell of the published table (mean TTFT, seven policies x three models x five load conditions) from the
per-request result files in this repository. What each cell means, the run logs and every per-request decision:
[`validation/README.md`](validation/README.md).

## Run the experiments on our server

The machine is shared and an experiment takes it over (both GPUs, the SSD tier at `/mnt/tier`, ~13 h a session), so agree a time
slot first. Prerequisites, setup, the commands and how long each run takes: [`experiments/README.md`](experiments/README.md).
The two newest experiments there: the changing-load run repeated at up to 4, 8, 16 and 32 clients, to see what the two
decisions do when a request hardly waits ([`experiments/client_count_sweep/`](experiments/client_count_sweep/README.md); run 12-23 to 12-26),
and the same run with the preload started just in time instead of at arrival (built 12-26, not run yet:
[`experiments/just_in_time_preload/`](experiments/just_in_time_preload/README.md), its section on the main run).
Built 12-31, not run yet: the same run with our two arms that make the choices of the two closest policies, beside ours
([`experiments/closest_policies_stand_ins/`](experiments/closest_policies_stand_ins/README.md)).
Built 01-01, not run yet: the same run with the other job on the SSD at other strengths, to see where loading stops paying
([`experiments/ssd_level_sweep/`](experiments/ssd_level_sweep/README.md)).

## What is where

| folder | what it holds |
|---|---|
| [`lmcache_hook/`](lmcache_hook/README.md) | **the rule itself**: decision 1 (load or recompute at admission) and decision 2 (preload while waiting), attached to vLLM / LMCache |
| [`config/`](config/README.md) | how the two decisions are switched on and set, every switch, and the full `vllm serve` command |
| [`baselines/`](baselines/README.md) | the four policies we compare against: always load, always recompute, an offline estimate, load + preload |
| [`vllm/`](vllm/README.md) | the serving stack: pinned versions and how the hook attaches |
| [`experiments/`](experiments/README.md) | one folder per current experiment: its runner, launcher and README; how to re-run them |
| [`validation/`](validation/README.md) | one folder per published result: a script that rebuilds the published numbers and compares them |
| [`results/`](results/README.md) | per-run result files (one per policy per session) and the written result of each experiment |
| [`data/`](data/README.md) | workloads, arrival schedules, the public traces, the task register |
| [`docs/`](docs/README.md) | registrations written before each run, meetings, related work, `NAMES.md` (current and earlier file names) |
| [`tools/`](tools/README.md) | readers (`analyze_*.py`), run infrastructure (gates, keepers, checks), workload builders, the figure drawing library |
| `scripts/`, `tests/` | the boot-time guards and keepers; the test suite (`python3 -m unittest discover -s tests`, ~40 min, no GPU) |
| `bench_client.py`, `rag_workload.py`, `hw_etiquette.py` | the load generator, the RAG workload builder, the shared-machine pre-run check |
| [`outdated_code/`](outdated_code/README.md) | earlier work kept for its history |

