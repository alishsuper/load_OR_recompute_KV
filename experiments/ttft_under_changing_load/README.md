# T262 / T265 / T266 / T269 -- TTFT under changing load, three models (slide 56 of the 11-23 deck, presented 11-30)

**What it tests.** Each policy serves the same 2,000 requests while the load on the cache tiers changes every 200 requests:
quiet, another job writing to the cache SSD (unpaced, for the whole phase), another job busy on 44 of the 48 CPU threads, or
both -- in the order q s c b q c s q b q. Seven policies (arm letters): `s` decision 1 + decision 2 (ours), `x` decision 1
(ours), `q` decision 1 + the plain preload, `n` always recompute, `h` load + preload (CachedAttention-style), `e` offline
estimate (Mooncake-style), `a` always load (LMCache). Two sessions per model, forward and reverse arm order, fixed before any data.

**Setup.** The multi-user RAG workload (2 documents from a 200-document corpus + a question, ~6,770 prompt tokens, 16 output
tokens): `data/workload/hiloc4800T3L` (Llama-3.1-8B), `hiloc4800` (Qwen3-8B), `hiloc4800MiL` (Mistral-7B). The closed-loop
arrival schedule `data/sched/stoch_a_w16.json` (up to 16 clients; 16 for 75 % of the requests, 8 for 20 %, 2 for 5 %, 12 pauses
of 9-35 s). vLLM 0.27.1 + LMCache 0.5.4, TP 2, at most 4 running, CPU tier 4 GB and SSD tier 200 GB per GPU on the Crucial
(`vllm/README.md`). Every arm's environment: `config/arms_ttft_under_changing_load.md`.

**Runners and sessions**

| model | arms | runner | launcher | sessions | result note |
|---|---|---|---|---|---|
| Llama-3.1-8B | s x q n | `run_changing_load_our_arms_llama31.sh` | `launch_changing_load_our_arms_llama31.sh` | lm_dx1 (forward), lm_dx2 (reverse) -- T269 | `results/notes/changing_load_our_arms_llama31_result_2026-11-19.md` |
| Llama-3.1-8B | h e a | `run_changing_load_three_models.sh llama31` | `launch_changing_load_llama31.sh` | lm_dw1, lm_dw2 -- T266 | `results/notes/changing_load_llama31_result_2026-11-18.md` |
| Qwen3-8B | all seven | `run_changing_load_three_models.sh qwen3` | `launch_changing_load_qwen3.sh` | lm_dn4, lm_dn5 -- T262 | `results/notes/changing_load_qwen3_result_2026-11-21.md` |
| Mistral-7B | all seven | `run_changing_load_three_models.sh mistral` | `launch_changing_load_mistral.sh` | lm_dn7, lm_dn8 -- T265 | `results/notes/changing_load_mistral_result_2026-11-22.md` |

Llama's two halves are joined through always recompute (`n`), run in both: 24.15 s in T269 against 24.22 s in T266 (the bridge
in `results/notes/changing_load_our_arms_llama31_result_2026-11-19.md`). Registrations (written before any arm): `docs/notes/changing_load_three_models_2026-11-17.md`,
`docs/notes/changing_load_llama31_2026-11-17.md`, `docs/notes/changing_load_our_arms_llama31_2026-11-18.md`. Readers: `tools/analysis/analyze_changing_load.py`,
`tools/analysis/analyze_changing_load_our_arms_llama31.py`.

**Checking the result:** `validation/ttft_under_changing_load/` rebuilds slide 56's table from the banked result files and holds
the run logs and every per-request decision.
