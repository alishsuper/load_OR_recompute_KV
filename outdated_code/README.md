# outdated_code/

Earlier work that the current rule no longer uses, moved here with `git mv` from 2026-11-01 on (so `git log --follow` still finds
each file's history; the folder was called `outdated/` until 12-04). Every file keeps its original path below this folder: `outdated_code/scripts/t66_launch.sh` was
`scripts/t66_launch.sh`, `outdated_code/rl_env.py` was `rl_env.py`.

What is here:

* **11-10 clean-up -- the finished tasks of the T99-T218 era** (the user, 11-09: "the tools folder is messy ... move some outdated
  scripts into outdated folder"): 61 readers and helpers (`tools/t1xx_analysis.py`, `tools/t2xx_analysis.py` up to T218,
  `tools/roofline.py`, `tools/five_terms.py`, ...), 137 runners and launchers (`scripts/t1xx_*.sh`, `scripts/gated_t1xx_launch.sh`,
  ...) and 94 tests (`tests/test_t1xx_*.py`, ...). Chosen by reachability, not age: none is reached from a live task, the deck
  builder or its tests, the keepers and guards started at boot, the launcher watchdog's list, the git hooks, README or the ops jobs.
  Older readers that current ones still import (e.g. `tools/t108_analysis.py`) stayed.

* **The reinforcement-learning line** (until late September): the environment, agents and learned policies (`rl_env.py`,
  `rl_agent.py`, `learned_policy.py`, `bandit_gate.py`, `warm_policy.py`, `tools/rl_train*.py`, `tools/stage*_train.py`) and the
  simulators they trained on (`sim_tier_bound.py`, `sim_bayesian_ties.py`, `belady_oracle.py`, `baselines.py`, `tier_tracker.py`).
* **Our own vLLM disk tier before LMCache**: `bounded_fs_tier.py`, `rlkv_engine_ext.py`, `pcie_hook/`, `run_baseline.sh`,
  `serve_env.sh`.
* **The experiments before T108**: their runners (`scripts/t<N>_*.sh`, `scripts/gated_t<N>_launch.sh`, `scripts/legacy/`),
  readers (`tools/t<N>_*.py`), tests and notes, and the arm files of the pre-LMCache tier (`results/prefetch_ceiling/`, the
  files not named `lm_*`).
* **Older decks, guides and analyses**: `tools/fig_0908.py`, `fig_0914.py`, `fig_0921.py` and their tests, `docs/guide/`, the
  RL-era `docs/paper/` (architecture, write-up, spec), early `docs/analysis/` and `docs/notes/`.

* **11-24 revision -- the rest of the finished or retired tasks of the T92-T264 era**: 25 tools, 94 scripts, 33 tests, 248 notes,
  and the workload manifests, schedules and data nothing current uses (41 files).
* **12-03 revision** (only what is needed in the main tree, everything named by what was tested): the current experiments'
  runners and launchers moved to `experiments/<what>/`, the current readers, tests and notes got descriptive names
  (`docs/NAMES.md`), and the finished tasks' files still in the main tree moved here (62 scripts and tools in a first pass, then
  T239, T241, T242 and the T215-T274 readers, tests and notes nothing current reaches). T237's held launcher, its runner, reader
  and registration keep their numbered names and paths in the main tree because the launcher watchdog starts them by path.

**The habit since 11-10:** when a task is done and nothing current reaches its files -- no live task, deck, keeper, hook, ops job
or the launcher watchdog's list -- they move here with `git mv` at a quiet point, with the full suite run and the READMEs and
`tools/README.md` (kept complete by `tests/test_tools_index.py`) updated in the same commit. A moved file that finds the
repository root from its own path climbs one more folder (`tests/test_scripts_find_the_repo_root.py` pins it).

No current code imports from here, except that a few tests read an older runner here to check a lineage diff and import some
retired readers, and `bench_client.py`'s warm-policy option and `tools/treatment_preflight.py` without `--lmcache` need this
folder on `PYTHONPATH`. The tests here are not part of the suite (`python -m unittest discover -s tests` runs only `tests/`).
Some of them, and the old runners, still name the original paths and would need `outdated_code/` on `PYTHONPATH` (or their
paths adjusted) to run again.
