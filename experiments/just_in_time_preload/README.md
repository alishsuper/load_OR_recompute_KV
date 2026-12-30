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

## The main run (T291, built 12-26; `docs/notes/just_in_time_main_run_2026-12-26.md`)

The same switch in the main run, where another job also reads the SSD: does starting the preload just in time let more preloads
complete under the pinned-memory limit (in the two main runs of 12-17 the limit cut short or emptied 27-28 % of the started
preloads), and what does it do to TTFT in the SSD-busy phases?

- **Setting:** the sweep's 16-client level (`experiments/client_count_sweep/`): Llama-3.1-8B, `data/workload/hiloc4800T3L`, 2,000
  requests, `stoch_a_w16`, ten phases `q,s,c,b,q,c,s,q,b,q` (the reading SSD-busy job, the synthetic CPU job), CPU tier 4 GB a
  worker with 2 GiB for preloads, the T500.
- **Arms:** `s` both decisions with the preload at arrival (+ `RLKV_PREFETCH_PIN_ACCT=1`, accounting only); `j` = s +
  `RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4`; `n` never load.
- **Sessions:** `lm_jr1` (forward: s j n) and `lm_jr2` (reverse); arm files `lm_jr<k>v{s,j,n}_s16b4`; about 4.5 h a session.
- **Run** (the registration must read BINDING):
  `touch logs/T291_GO; setsid nohup bash experiments/just_in_time_preload/launch_just_in_time_main_run.sh &`
  -- `RLKV_T291_SESSIONS="llama31 jr1 forward"` runs one session; `logs/T291_RESUME` lets a session with banked arms resume. The
  launcher waits for any other experiment launcher, refuses on `logs/ARM_ALERT` or `logs/DRIVE_HOLD`, runs the launch gate, then
  the sessions. Launch log `logs/t291_launch.log`; chain logs `logs/t291_jit_main_run_<suffix>llama31_chain.log`; hold file
  `logs/T291_HOLD`.
- **A refused start stops everything (12-30, as the trace runs on two models).** A GPU preflight that refuses an arm's start, or
  GPUs that cannot be freed after a failed start, set `logs/T291_HOLD` and `logs/ARM_ALERT`. The runner reads `logs/T291_HOLD`,
  `logs/ARM_ALERT`, `logs/GPU_HOLD` and `logs/DRIVE_HOLD` before every arm, stops there and exits 3; the launcher starts no
  session after a runner that did not exit 0, nor while one of the four files exists. An arm that is started again under the
  same name first loses the void marker of its earlier attempt, so the GPU keeper and the drive keeper judge it again.
  Tests: `tests/test_refused_start_stops_the_two_older_launchers.py`, `tests/test_runners_clear_the_void_marker.py`.
- **Runner:** `run_just_in_time_main_run.sh`, a copy of `experiments/client_count_sweep/run_client_count_sweep.sh` with named changes
  only (`tests/test_run_just_in_time_main_run.py` diffs the two): the level fixed at 16, the three arms, the preflight proof and
  the per-arm check of the two preload kinds, its names.
- **Reader:** `tools/analysis/analyze_just_in_time_main_run.py [--json FILE]`, `--session lm_jr1` -- per arm the mean TTFT (whole run
  and per phase kind), the wait and the time after it, one worker's preloads (accepted, started, never started, complete, cut
  short, empty, admitted meanwhile), refusals for no room, the pinned memory and the just-in-time counters; j - s, s - n, j - n
  with the pooled block SE; the readings J1 (more preloads complete), J2 (TTFT over the run), J3 (the SSD-busy parts), J4 (memory).
