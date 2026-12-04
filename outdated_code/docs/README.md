# docs/

| folder | contents |
|---|---|
| `guide/` | **how the code works** — a beginner-oriented walkthrough of the implementation, especially the vLLM integration. Start at `guide/README.md` |
| `paper/` | the write-up skeleton (`WRITEUP.md`) and the original project spec |
| `analysis/` | living analysis documents: claims & their evidence (`CONTRIBUTION_OPTIONS.md`), why RL closed (`RL_DIRECTIONS.md`), **KVP tested on our problem, both models (`KVP_ASSESSMENT.md`)**, candidate directions (`NOVELTY.md`) |
| `meetings/` | material for advisor meetings — **start with `meeting_2026-08-31.md`, the authoritative current-numbers brief** |
| `notes/` | working notes tied to specific experiment programs — `experiment_ledger.md` (every arm, chronologically) and `substrate_versions.md` (every engine defect: how found, how fixed, and the evidence the current v4 substrate is sound) |

`guide/` answers *what the code does and why it is shaped that way*; everything else
answers *what we found and what we claim*. `paper/ARCHITECTURE.md` is the
presentation-ready one-page view of the same system.

Experiment evidence lives in `results/prefetch_ceiling/` (final `.json` per arm; the
`summary` block of each file records provenance, including `SALVAGED` markers).
Runners live in `scripts/`. Python stays at the repo root deliberately: vLLM imports
`rlkv_engine_ext` by module name from the working directory, and the sim/analysis
modules import one another.
