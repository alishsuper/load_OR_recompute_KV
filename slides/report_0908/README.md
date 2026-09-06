# Preliminary report 09-08 — three technical novelties in nine figures (first version, 2026-09-06)

**Three novelties, three figures each: (a) what existing systems do, (b) the problem we measured,
(c) how we solve it and what the main challenge was.** One figure per slide in `deck.pptx` (ten slides:
three per novelty plus one discussion figure on preemption, the advisor's question). `OUTLINE.md` is the talk, one paragraph per figure. The user revises the figures
after T37b lands (Monday night); until then figures 1c and 3c say which results are pending.

Self-contained, per the standing rule: **every figure this deck uses lives here**, as `svg/` (source,
written by `tools/fig_0908.py`), `png/` (for a picture-based deck) and `pptx/` + `deck.pptx` (the same
figures as editable PowerPoint shapes, via `tools/svg2pptx.py`), numbered `<novelty><letter>` in slide
order. Rebuild from the repo root:

    .venv/bin/python tools/fig_0908.py && slides/report_0908/render.sh

Every measured number on a figure is registered in `tools/fig_0908.py` (`FACTS`) with the register field
it comes from (`data/task_queue.json`, `data/claims_context.json`, `data/risk_register.json`);
`tests/test_fig_0908.py` greps that field and refuses any thousands-formatted number or ± value on a
figure that is not registered. Nothing is typed from memory.

## The figures

| figure | slide | says |
|---|---|---|
| `01a_decision_existing` | novelty 1 (C10), existing work | every system takes a tier hit; Cake/CacheFlow split it, MTDS decides from a nominal number; nobody asks whether the hit is worth taking now |
| `01b_decision_problem` | novelty 1, the problem | fetching costs 1.8 s on Llama-2 and saves 1.4 s on Qwen on the same drive; LMCache's own disk tier costs +4,710 ms and a cap recovers 4% of it |
| `01c_decision_solution` | novelty 1, solution + challenge | the zero-constant rule (+2,818 ± 96 on Llama-2, a tie on Qwen, the cap sweep flat); the challenge was measuring capacity and cost inside the engine |
| `02a_admission_existing` | novelty 2 (C11), existing work | KV systems store every block; flash caches admit for hit rate; IMPRESS drops tokens; nobody prices a write against recompute |
| `02b_admission_problem` | novelty 2, the problem | 80% of writes never read; an oracle cuts writes 92% and raises hits 52%; ~8 TB written per arm, wear 2% → 25% in six days |
| `02c_admission_solution` | novelty 2, solution + challenge | admit on the third sighting: writes halve, TTFT +227 ± 58 faster; the challenge was attesting the gate acted (T36 tonight) |
| `03a_bound_existing` | novelty 3 (C2/C6), existing work | the learned-caching line reports gains without ceilings; no instrument settles whether RL can help the fetch decision |
| `03b_bound_problem` | novelty 3, the problem | four learners lose or tie (−887, −853, −208, −176, −58 ± 58), the cap sweep is flat, the model-based bound was INVALID; the headroom is unmeasured |
| `03c_bound_solution` | novelty 3, solution + challenge | T37b: flip one decision in five, price the other branch by exchangeability, H = Σ positive gains judged against its permutation null; registered PASS H_adj ≤ 100 ms / FAIL > 300 ms; runs Monday |
| `04a_discussion_preemption` | discussion (the advisor's question, 09-06) | preemption is the scheduler's GPU-block policy and never fires at our operating point (0 events, peak KV 42–64%, four slots); recompute-everything is our never-fetch arm (right on one model, wrong by 1.4 s on the other); an admission pair (max_num_seqs 4 → 8) is a separate axis, ~5 h, not before Tuesday |

## Status

| novelty | evidence on the figures | pending |
|---|---|---|
| 1 · the decision (C10) | T34a/T34b quads, T44 l7 + T46 w8/w9, T30 Llama, T29 | T47 Qwen (the final rule on the light tier, Mon ~04:50), T49 (capacity-matched LMCache, Mon ~08:20), T41 (vs MTDS, Mon evening); T46 w9 banked 22:06 (recovers 78% of the tier cost, still +1,095 over no-disk) goes into 1b/1c in the revision |
| 2 · admission (C11) | the trace/simulator finding, T21 on the Crucial | T36 attestation re-run (Mon ~10:50–16:20) |
| 3 · the bound (C2/C6) | the four learner pairs, T29, T37 INVALID | T37b (Mon ~08:20–10:50, amended 09-06 23:05 against its noise floor): the number that turns the negatives into a bound |

First version 2026-09-06 evening. Figures 1c and 3c carry the pending markers; 3c is a proposal until T37b banks.
