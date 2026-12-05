# real_data_loader

Slide 56's comparison on Llama-3.1-8B with one change of co-tenant: when the CPU is busy, the job beside the engine is a **real data
loader** -- `tools/cotenants/data_loader_cotenant.py`, 44 processes tokenizing Wikipedia text with Llama-3.1-8B's own tokenizer, as a
training job's data loader would -- instead of the synthetic memory-copy job. The question: does the full system still follow the best
policy, phase by phase? Task T278; registration (bars set before any run): `docs/notes/real_data_loader_2026-12-05.md`.

- **Schedule:** ten phases of 200 completions, `q,c,q,c,q,c,q,c,q,c` (quiet / the data loader). The SSD-busy phases are left out of this run.
- **Arms:** `s` the full system, `e` the offline estimate, `a` always load, `n` always recompute (`config/`, `baselines/`).
- **Sessions:** `lm_dl1` (forward: s e a n) and `lm_dl2` (reverse); arms `lm_dl<k>v{s,e,a,n}_s16b4`; ~12-13 h for both.
- **Run:** `touch logs/T278_GO; setsid nohup bash experiments/real_data_loader/launch_real_data_loader.sh &` (it waits for any other
  experiment launcher, refuses on `logs/ARM_ALERT` or `logs/DRIVE_HOLD`, runs the full test suite, then the two sessions).
- **Runner:** `run_real_data_loader.sh`, a copy of `experiments/ttft_under_changing_load/run_changing_load_three_models.sh` with named
  changes only (`tests/test_run_real_data_loader.py` diffs the two). Chain logs: `logs/t278_real_loader_<suffix>llama31_chain.log`.
- **Reader:** `tools/analysis/analyze_real_data_loader.py [--json FILE]` (LEADS / FOLLOWS / BEHIND for the whole run, the quiet and the
  data-loader phases, against the best of n, a, e; slide 56's synthetic CPU-busy cells printed beside).
