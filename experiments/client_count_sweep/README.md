# T290 -- the sweep over the number of clients

**What it tests.** Every changing-load run so far offered up to 16 clients to 4 running slots, so a request waited about 17 s
before it ran. What do the two rule-based decisions do when the wait is short? The latest changing-load run (Llama-3.1-8B, the RAG
workload, 2,000 requests, ten phases q s c b q c s q b q, the T500 with the reading SSD-busy job) is repeated at up to **4, 8 and
32** clients, five arms a level: `s` both decisions (ours), `x` load or recompute only (ours), `e` the offline estimate, `a`
always load (LMCache as shipped), `n` never load. Predictions (the registration, section 5): at up to 4 clients the preload is
not asked (no request waits) and s is level with x; at 8 and 32 the preload is ahead in the quiet phases; load or recompute is
ahead of never load at every level.

**Runner** `run_client_count_sweep.sh <llama31> <suffix> <forward|reverse> <4|8|16|32>` -- the T276 runner with six named
changes (its header): the level as the fourth word (schedule `stoch_a_w<level>`, arm tag `_s<level>b4`), the five arms, the
T500's constants refused if changed, the preflight over the five arms, the offered load declared for the checks, its own names.
**Launcher** `launch_client_count_sweep.sh` (go marker `logs/T290_GO`; waits for any other launcher and a quiet machine).
**A refused start stops everything (12-30, as the trace runs on two models).** A GPU preflight that refuses an arm's start, or GPUs
that cannot be freed after a failed start, set `logs/T290_HOLD` and `logs/ARM_ALERT`. The runner reads `logs/T290_HOLD`,
`logs/ARM_ALERT`, `logs/GPU_HOLD` and `logs/DRIVE_HOLD` before every arm, stops there and exits 3; the launcher starts no session
after a runner that did not exit 0, nor while one of the four files exists. An arm that is started again under the same name
first loses the void marker of its earlier attempt, so the GPU keeper and the drive keeper judge it again.
Tests: `tests/test_refused_start_stops_the_two_older_launchers.py`, `tests/test_runners_clear_the_void_marker.py`.
**Sessions** lm_k08 (up to 8), lm_k04 (up to 4), lm_k32 (up to 32), in that order, each `s x e a n`; about 9-10 h a level.
`RLKV_T290_SESSIONS="llama31 k16 forward 16"` runs the 16-client level (only arm s exists there in this setting: lm_cn1, lm_cn2).

**Schedules** `data/sched/stoch_a_w4.json` (4 / 2 / 1 clients in burst / mid / drain segments) and `stoch_a_w8.json` (8 / 4 / 1,
identical to `stoch_a.json`), made by the rule of the 16- and 32-client ones.

**Checks aware of the level.** The preload is asked only for a request that will wait. At up to 4 clients for 4 slots none does,
so the effect gate and the arm verdict read a zero in the preload's counters as a note -- only when the runner declared such a
load (`logs/.offered_load_<arm>`) and the arm's own counters agree (arrivals counted, at most 10 % sent a lookup). Nothing
changes at 8, 16 and 32.

**Registration** `docs/notes/client_count_sweep_2026-12-23.md`. **Reader** `tools/analysis/analyze_client_count_sweep.py`
(`--level N`, `--session PREFIX LEVEL`, `--noise`). **Tests** `tests/test_run_client_count_sweep.py`,
`tests/test_analyze_client_count_sweep.py`, `tests/test_effect_gate_offered_load.py`.

Status 12-23: built and registered, nothing run.
