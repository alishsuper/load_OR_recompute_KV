# data

| path | what |
|---|---|
| `workload/<name>/` | one workload: `manifest.json` (how it was built, measured token counts and reuse) and `requests.jsonl` (the prompts, in order) |
| `sched/` | arrival schedules: how many clients send at once, and when they pause (`stoch_a_w16.json` is the current runs') |
| `traces/mooncake/` | Kimi's public Mooncake traces (Apache-2.0), the source of the trace workloads |
| `task_queue.json` | the project's task log: every task's registration, status and outcome, under the names in use at the time (`docs/NAMES.md` maps them) |
| `related_top10.json`, `claim_pairs.json`, `claims_context.json`, `risk_register.json` | the literature comparison and the claims it supports |
| `arm_substrate.json` | which drive each banked arm's tier was on |
| `system_events.json` | the machine's reboots (a reboot is a comparability boundary between sessions) |
| `task_outcomes.json` | one outcome per finished task, as grouped in the summary tables |
| `drive_probe_voided.json` | drive probes kept on record but not counted by the drive's stop rule, each with its reason |
| `deck_baseline_1024.json` | the 10-23 deck's slide text, the baseline later decks were compared with |

`requests.jsonl` files are not in the tree (100-150 MB each). The workloads of the current results are published with the run
logs (`validation/ttft_under_changing_load/run_logs/README.md`).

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
the token budget under that model's tokenizer; the manifest's `derived_from`) -- the script that derived them is not in the
repository, so the published `requests.jsonl` files are their record; the two trace workloads by `tools/trace_workload.py`
(arguments in each manifest). Older workloads (`hiloc4800L`, `hiloc4800Q*`, `zipf4800`, `pcr_ds*`, ...) belong to earlier
experiments; their manifests say how they were made.
