# docs/

| folder | contents |
|---|---|
| `paper/` | the write-up skeleton (`WRITEUP.md`) and the original project spec |
| `analysis/` | living analysis documents: claims & their evidence (`CONTRIBUTION_OPTIONS.md`), why RL closed (`RL_DIRECTIONS.md`), candidate directions (`NOVELTY.md`) |
| `meetings/` | material prepared for advisor meetings |
| `notes/` | working notes tied to specific experiment programs |

Experiment evidence lives in `results/prefetch_ceiling/` (final `.json` per arm; the
`summary` block of each file records provenance, including `SALVAGED` markers).
Runners live in `scripts/`. Python stays at the repo root deliberately: vLLM imports
`rlkv_engine_ext` by module name from the working directory, and the sim/analysis
modules import one another.
