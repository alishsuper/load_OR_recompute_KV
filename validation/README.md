# validation

One folder per published result, named by what was tested. Each folder lets a reader check that result independently: a
script that rebuilds the published numbers from the raw per-request data in this repository and compares them with the
publication, the run logs, and every per-request decision.

| folder | result | where it was shown |
|---|---|---|
| `ttft_under_changing_load/` | TTFT of seven policies while the load on the cache tiers changes, three models | slide 56 of the 11-23 deck, presented 11-30 |

What ran and how to run it again: `experiments/<same name>/`. The settings of our two decisions: `config/`; of the baselines:
`baselines/`; the serving stack: `vllm/`.
