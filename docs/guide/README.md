# Code Guide — how this project actually works

This folder explains the implementation to someone who has **not** worked on LLM
serving before. It assumes you can read Python and use a terminal, and nothing else.

The rest of `docs/` answers *what we found* and *what we claim*. This folder answers
*what the code does and why it is shaped that way*.

---

## The project in one paragraph

We serve a large language model with [vLLM](https://github.com/vllm-project/vllm).
When vLLM processes a prompt it produces a large intermediate tensor called the **KV
cache**, and it can reuse that work when a later prompt starts with the same text.
GPU memory is small, so vLLM 0.26 can spill the KV cache down a hierarchy — GPU → host
DRAM → SSD. Somebody has to decide *what to keep*, *what to fetch back*, and *when*.
This project measures how much those decisions are worth. We do that by injecting our
own policies into a real vLLM engine, running a realistic RAG workload against it, and
comparing arms under strict pairing discipline. The headline finding is negative in an
interesting way: most of these decisions are worth very little, and the one that pays
is a one-line client-side rule.

---

## Reading order

Read these in order the first time. Each one assumes the previous.

| # | file | what you get |
|---|---|---|
| 1 | [`01-background.md`](01-background.md) | KV cache, prefix caching, blocks, TTFT — the vocabulary. No project code. |
| 2 | [`02-vllm-internals.md`](02-vllm-internals.md) | How vLLM 0.26 is put together: the process split, the scheduler, block hashes. Where our code is even *allowed* to run. |
| 3 | [`03-vllm-offloading.md`](03-vllm-offloading.md) | **The vLLM offloading subsystem in depth** — the connector, the tiering manager, the store/load job lifecycle, and the five extension surfaces we use. |
| 4 | [`04-our-engine-extension.md`](04-our-engine-extension.md) | `rlkv_engine_ext.py` walkthrough: every hook and every guard, with the bug each one exists for. |
| 5 | [`05-policies-and-tiers.md`](05-policies-and-tiers.md) | The policy layer: `TierTracker`, the baselines, the Belady oracle, the learned policy, and our bounded SSD tier. |
| 6 | [`06-client-and-warming.md`](06-client-and-warming.md) | `bench_client.py`, the workload, and **warming** — the mechanism behind the main result. |
| 7 | [`07-running-an-experiment.md`](07-running-an-experiment.md) | `run_baseline.sh` line by line, the environment-variable reference, and how to run the tests. |
| 8 | [`08-failure-modes.md`](08-failure-modes.md) | The traps. Read this before you trust any number you produce. |
| 9 | [`09-glossary.md`](09-glossary.md) | Every term and every `RLKV_*` variable in one place. Use as a lookup, not a read-through. |

If you only have twenty minutes and you care about the vLLM integration, read
[`03`](03-vllm-offloading.md) then [`04`](04-our-engine-extension.md).

---

## The 30-second mental model

```mermaid
flowchart LR
    C["bench_client.py<br/>(our client)"] -->|HTTP| API["vLLM API server"]
    API --> EC["EngineCore process<br/>(scheduler + model)"]
    EC <--> EXT["rlkv_engine_ext.py<br/>(our code, injected)"]
    EC --> GPU["GPU KV cache"]
    GPU <--> DRAM["DRAM tier"]
    DRAM <--> SSD["SSD tier<br/>(bounded_fs_tier.py, ours)"]
```

Three things are ours:

1. **The client** (`bench_client.py`) — issues the workload, does the warming, records
   per-request latency. This is the only piece that would exist in a real deployment.
2. **The engine extension** (`rlkv_engine_ext.py` and friends) — runs *inside* vLLM's
   engine process, replaces the eviction policy, adds prefetching, and patches around
   several vLLM 0.26 bugs.
3. **The harness** (`run_baseline.sh`, `scripts/`, `tools/`) — starts a clean engine,
   runs one arm, and checks the result is trustworthy.

Everything else is stock vLLM 0.26.0.

---

## Where the code lives

Python sits at the repository root rather than in a package directory. That is
deliberate: vLLM imports `rlkv_engine_ext` **by module name from the working
directory**, so a package layout would break the injection path. See
[`02-vllm-internals.md`](02-vllm-internals.md#25-how-our-code-gets-into-the-engine).

```
RL_KV/
├── rlkv_engine_ext.py     ← runs inside vLLM's engine process (the integration)
├── bounded_fs_tier.py     ← our SSD tier, replaces vLLM's unbounded one
├── queue_inspector.py     ← reads vLLM's pending-request queue
├── tier_tracker.py        ← our own model of "where does each block live"
├── baselines.py           ← LRU / PCR / Bayesian eviction policies
├── belady_oracle.py       ← clairvoyant policy, used as a measuring instrument
├── learned_policy.py      ← the trained scorer, as a live policy
├── bench_client.py        ← the load generator + warmer
├── warm_policy.py         ← WHEN to warm (the zoo of timing rules)
├── rag_workload.py        ← builds the RAG prompts
├── hw_etiquette.py        ← shared-machine preflight (mandatory)
├── run_baseline.sh        ← one arm, end to end
├── serve_env.sh           ← environment for `vllm serve`
├── scripts/               ← multi-arm experiment runners
├── tools/                 ← offline analysis, simulators, trainers
├── tests/                 ← pytest suite (run it, it is fast)
└── results/               ← banked evidence, one JSON per arm
```
