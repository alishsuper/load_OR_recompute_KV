# Questions — figures answering the professor's questions of 2026-08-29

**Not deck figures.** The talk is six slides in `../` and does not use these. Each one answers a
question the professor asked, in one page, so it can be opened live if the question comes up or sent
on afterwards. Same 1280×720 house style; `svg/` is the source, `png/` is what you drop into a slide
or a mail.

Rebuild from the repo root: `.venv/bin/python tools/fig_0831.py && slides/08312026/render.sh`.

| # | the question, as asked | the figure, in one line |
|---|---|---|
| Q1 | *Why do we need the CPU? Why not go directly to the SSD? And when we say time, do we mean SSD → GPU, or SSD → CPU → GPU?* | `Q1_fetch_path` — the path as built (two hops, no SSD → GPU: vLLM's own design principle 2 says secondary tiers cannot touch GPU memory), then where the blocks really came from: **91 / 88 / 89% from the SSD** |
| Q2 | *What exactly are tokens? What is the weight of one token? Does it depend on the LLM?* | `Q2_token_weight` — a real 16-token split from our own workload; one square = one token × one layer × one KV head = 512 bytes; the same token on three models **drawn to scale**: 512 / 128 / 56 KiB, 9.1× |
| Q3 | *What is the 256 MB? The number of requests in flight?* | `Q3_gate_bytes` — no: **bytes already asked of the SSD that have not arrived**. The pipe holds exactly 32 blocks, which is exactly 256 MiB on Llama-2; the same 256 MiB is 32 / 128 / 293 blocks across the models |
| Q4 | *What happens with KV on the GPU — fetched or recomputed? Do we keep it? Do we use LRU?* | `Q4_gpu_kv` — both arms leave **identical GPU state**, kept by vLLM's own prefix cache and evicted LRU (stock). Below it: a block is written to DRAM *and* the SSD at once, a DRAM eviction never causes a recompute, and only an SSD eviction does |
| Q6 | *The LLM runs on the GPU — what exactly is the GPU doing? The CPU? The SSD?* | `Q6_who_does_what` — what each machine **holds**, **runs**, and **runs out of**, then the same SSD hit as two who-is-busy timelines, deliberately the same length |
| Q7 | *Do we need to do prefill, or do we just check the KV cache?* | `Q7_prefill` — real prefill every time; a "recompute" is the engine running the prefill it would have run anyway. Proved by effect: keep arm 672,568 SSD loads, bypass arm 0 |
| Q8 | *What does p99 mean, in simple words? How is it the slowest 1%? Can we control it?* | `Q8_p99` — the run's own sorted curve, whole and magnified. p99 is the **48th slowest of 4,800**; those 48 averaged 45.6 s with no gate and 21.5 s with it. Nothing sets it — it is measured |

Q5 was not asked (the professor's list skips it).

## Two things these figures are careful about

- **Nothing is retyped.** Q1's shares come from `../data/fetch_origin.csv` (built from each arm's own
  tier counter) and are re-derived from the result files by the tests; Q2's geometry is checked against
  `models/*/config.json`; Q8's curves are computed from every request of the two arms.
- **No visual claims a result it does not have.** Q6's two timelines are drawn the same total length on
  purpose — which one finishes first is the measurement — and a test enforces it. Q2's three grids share
  one pitch, so the printed area really is the weight.

## From the 08-30 slide review (not on the professor's list)

| question | figure | the answer in one line |
| --- | --- | --- |
| "During the run do we send requests at the same speed? Or do we change it so it becomes slow?" | `png/Q9_request_rate.png` | Neither, on slide 1's arms. They are **closed-loop**: 8 workers, each sending its next request when its own previous one returns, so the rate is an outcome (0.64 req/s fetching, 0.55 recomputing) rather than a setting. Open-loop Poisson at a fixed rate is the other generator, used for the load sweep (`03c`); phases exist for deliberate bursts. Congestion on slide 1 is not induced — it emerges. |

