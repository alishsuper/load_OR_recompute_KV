# data

| path | what |
|---|---|
| `workload/<name>/` | one workload: `manifest.json` (how it was built, measured token counts and reuse) and `requests.jsonl` (the prompts, in order) |
| `sched/` | arrival schedules: how many clients send at once, and when they pause (`stoch_a_w16.json` is the current runs'; `_w4`, `_w8`, `_w32` are the same schedule at up to 4, 8 and 32 clients, for the sweep over the number of clients) |
| `traces/mooncake/` | Kimi's public Mooncake traces (Apache-2.0), the source of the trace workloads |
| `task_queue.json` | the project's task log: every task's registration, status and outcome, under the names in use at the time (`docs/NAMES.md` maps them) |
| `related_top10.json`, `claim_pairs.json`, `claims_context.json`, `risk_register.json` | the literature comparison and the claims it supports |
| `arm_substrate.json` | which drive each banked arm's tier was on |
| `system_events.json` | the machine's reboots (a reboot is a comparability boundary between sessions) |
| `task_outcomes.json` | one outcome per finished task, as grouped in the summary tables |
| `drive_probe_voided.json` | drive probes kept on record but not counted by the drive's stop rule, each with its reason |
| `deck_baseline_1024.json` | the 10-23 deck's slide text, the baseline later decks were compared with |

`requests.jsonl` files are not in the tree (100-150 MB each). The three workloads of slide 56 are in the release
[`ttft-under-changing-load`](https://github.com/alishsuper/load_OR_recompute_KV/releases/tag/ttft-under-changing-load)
(`workloads.tar.zst`; unpack from the repository root: `zstd -dc workloads.tar.zst | tar -xf -`). Each workload's
`manifest.json` (tracked) records how it was built: compare a rebuilt workload's manifest with it before using it.

## The current workloads
| name | used by | what |
|---|---|---|
| `hiloc4800T3L` | TTFT under changing load, Llama-3.1-8B | multi-user RAG: each prompt = 2 documents retrieved from a 200-document corpus + a question; ~6,763 tokens, 16 output tokens; 4,800 requests (a run serves the first 2,000); measured KV reuse ratio 0.78 (`manifest.json`) |
| `hiloc4800` | the same, Qwen3-8B | the same requests, cut for the Qwen tokenizer (~6,762 tokens) |
| `hiloc4800MiL` | the same, Mistral-7B | the same requests, cut for the Mistral tokenizer (~6,771 tokens) |
| `mcconv2000sp32t` | Mooncake traces: chat | Kimi's conversation trace's prefix-block structure with our text, 2,000 requests from position 1,000, at most 32,000 tokens, in the spread order |
| `mctool2000sp32t` | Mooncake traces: agents | the same from the tool-agent trace |

How they were built: `hiloc4800` (Qwen2.5 tokenizer) and `hiloc4800L` (Llama-2 tokenizer) by `rag_workload.py` (seed 0:
corpus, queries, retrieval and order fixed by the seed, so both hold the same document pairs in the same order);
`hiloc4800T3L` and `hiloc4800MiL` derived from `hiloc4800L` (the same 4,800 requests in the same order, each document cut to
the token budget under that model's tokenizer; the manifest's `derived_from`) by `outdated_code/tools/ctx_workloads.py`, which
needs the local tokenizer folders `models/llama-2-7b-hf/` and `models/llama-3-8b-hf/` (not in git) -- the published
`requests.jsonl` files are the exact record; the two trace workloads by `tools/run/trace_workload.py`
(arguments in each manifest). Older workloads (`hiloc4800L`, `hiloc4800Q*`, `zipf4800`, `pcr_ds*`, ...) belong to earlier
experiments; their manifests say how they were made.

Rebuilding them (from the repository root; compare each rebuilt `manifest.json` with the tracked one):

```bash
.venv/bin/python3 rag_workload.py --name hiloc4800  --corpus-size 200 --n-requests 4800 --target-repetition-ratio 0.4 \
    --target-input-tokens 6800 --tokenizer Qwen/Qwen2.5-7B-Instruct          # Qwen3-8B (the same tokenizer family)
.venv/bin/python3 rag_workload.py --name hiloc4800L --corpus-size 200 --n-requests 4800 --target-repetition-ratio 0.4 \
    --target-input-tokens 6800 --tokenizer models/llama-2-7b-hf               # the sequence the next two are cut from
.venv/bin/python3 outdated_code/tools/ctx_workloads.py hiloc4800T3L 6800 --tokenizer models/llama-3-8b-hf               # Llama-3.1-8B
.venv/bin/python3 outdated_code/tools/ctx_workloads.py hiloc4800MiL 6800 --tokenizer mistralai/Mistral-7B-Instruct-v0.3  # Mistral-7B
.venv/bin/python3 outdated_code/tools/ctx_workloads.py --verify hiloc4800T3L                # same sequence, token stats
```
