# just_in_time_preload

Decision 2 preloads a waiting request's KV from the SSD into CPU memory when the request ARRIVES and keeps it pinned for the whole
wait. This experiment starts each preload **just in time** instead -- so that its read ends 4 s before the predicted admission -- and
asks: where CPU memory is tight (a CPU tier of 2 GB a worker instead of 4 GB), does that keep TTFT where the preload at arrival runs
out of pinned room, and how much pinned memory does it free? Task T283; registration (a DRAFT until the pilot):
`docs/notes/just_in_time_preload_2026-12-09.md`.

- **Setting:** the published table's on Llama-3.1-8B (`data/workload/hiloc4800T3L`, 2,000 requests, `stoch_a_w16`, the local SSD tier of
  200 GB a worker on `/mnt/tier`, the full system's switches: `config/decision1.env` + `config/decision2.env`).
- **Schedule:** ten phases of 200 completions, `q,c,q,c,q,c,q,c,q,c` (quiet / the CPU busy with the synthetic job
  `tools/cotenants/cpu_cotenant.py`). No SSD-busy phase. The engine writes the SSD tier through LMCache, so the run stops at
  `logs/DRIVE_HOLD` like every SSD run.
- **Arms** (all with `RLKV_PREFETCH_PIN_ACCT=1`, accounting only): `h4` the preload at arrival, CPU tier 4 GB a worker (the published
  full system); `j4` = h4 + `RLKV_PREFETCH_JIT=1` (margin 4 s); `h2`, `j2` the same two at 2 GB a worker. The pinned share stays 0.5.
- **Sessions:** `lm_jt1` (forward: h4 j4 h2 j2) and `lm_jt2` (reverse); arm files `lm_jt<k>v{h4,j4,h2,j2}_s16b4`; about 5-6 h a session.
  The pilot: `lm_jtp1`, arms h2 and j2, 600 requests, the schedule `q,c,q`.
- **Run the pilot:** `touch logs/T283_GO; RLKV_T283_MODE=pilot setsid nohup bash experiments/just_in_time_preload/launch_just_in_time_preload.sh &`
- **Run the sessions** (only once the registration reads BINDING):
  `touch logs/T283_GO; setsid nohup bash experiments/just_in_time_preload/launch_just_in_time_preload.sh &`
  -- `RLKV_T283_ARMS="h2 j2"` runs one tier's pair; `RLKV_T283_SESSIONS="llama31 jt1 forward"` one session. The launcher waits for
  any other experiment launcher, refuses on `logs/ARM_ALERT` or `logs/DRIVE_HOLD`, runs the launch gate (the full test suite), then
  the sessions. Launch log `logs/t283_launch.log`; chain logs `logs/t283_jit_preload_<suffix>llama31_chain.log`.
- **Runner:** `run_just_in_time_preload.sh`, a copy of `experiments/real_data_loader/run_real_data_loader.sh` with named changes only
  (`tests/test_run_just_in_time_preload.py` diffs the two): the synthetic CPU job, the CPU tier as an arm's own setting, the four
  arms, the per-arm check of banners and budget, the pilot.
- **Reader:** `tools/analysis/analyze_just_in_time_preload.py [--json FILE]`, `--session lm_jt1`, `--pilot [lm_jtp1]` -- per arm and
  phase type the mean TTFT with its block SE; j - h at each tier (HELPS / LEVEL / HURTS at two standard errors); a worker's mean and
  peak pinned bytes and pinned MB x s a request; `pf_no_room`; the share of hits in CPU memory at admission; preloads finished
  before / after admission and never started.
- **The code under test:** `lmcache_hook/rlkv_prefetch.py` (`jit_start_at`, `_jit_queue`, `jit_release_due`, `_acct_tick`);
  `tests/test_prefetch_just_in_time.py`.
- **The margin 6 s (T283-7, 12-15; `docs/notes/just_in_time_margin_6s_2026-12-15.md`):** arm `k4` = j4 with `RLKV_PREFETCH_JIT_MARGIN_S=6`,
  4 GB, beside its control j4; sessions `lm_jm1` (forward: j4 k4) and `lm_jm2` (reverse):
  `touch logs/T283_GO; RLKV_T283_SESSIONS="llama31 jm1 forward|llama31 jm2 reverse" RLKV_T283_ARMS="j4 k4" setsid nohup bash experiments/just_in_time_preload/launch_just_in_time_preload.sh &`.
  Reader: `tools/analysis/analyze_just_in_time_preload.py --margin lm_jm1 lm_jm2`.
