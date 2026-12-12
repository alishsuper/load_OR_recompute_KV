# The preload started just in time: does it keep TTFT where CPU memory is tight? (T283) -- REGISTRATION

**Status: BINDING since 2026-12-10 04:35, after the pilot (section 5a) and before any registered session. Settings and bars as drafted (margin 4 s; the tight tier 2 GB a worker; R2's bars unchanged). The first start runs the tight pair (h2, j2) in both sessions (`RLKV_T283_ARMS="h2 j2"`): R1 and R2 at 2 GB; the 4 GB pair (R2 at 4 GB, R3) runs by a later start.**

## 1. The question
Decision 2 preloads a waiting request's KV from the local SSD tier into CPU memory. Today the preload starts at the request's
ARRIVAL and its bytes stay pinned in CPU memory for the whole wait: 18-20 s in the published runs, for a read of about a second.
**Where CPU memory is tight -- a CPU tier of 2 GB a worker instead of the registered 4 GB -- does a preload started JUST IN TIME
(so that its read ends 4 s before the predicted admission) keep TTFT, or gain, where the preload at arrival runs out of pinned
room? And how much pinned memory does it free at each size?**

## 2. Why (the case from the logs, before any run)
The log replay of 11-30 (`~/rlkv_ops/step26_replay/REPLAY.md`, not in the repository; six published full-system sessions, the
logged promotions re-timed by a simulator that reproduces the logged no-room counts within 4-8 %) on Llama-3.1-8B, per worker:

| | pinned GB x s a run | no room (pf_no_room) | never started (admitted first) | estimated change of TTFT |
|---|---|---|---|---|
| the preload at arrival (as published) | 2,065 / 2,097 | 259 / 272 | 0 | 0 |
| started to end 4 s before the predicted admission | 743 / 763 (-64 %) | 40 / 37 | 157 / 166 | 0 to -1 ms |

At the registered tier the budget (2 GiB pinned) is full all the time and one preload in three or four finds no room, yet the
estimated effect on TTFT is nil: far below the 0.04 s by which the two published Llama sessions differ. So at 4 GB the replay
predicts **less memory, the same TTFT** -- a run there alone could show the memory but could not resolve a TTFT effect. The TTFT
question has a chance only where memory binds: at 2 GB a worker the budget is 1 GiB, about two hits of this request set (a hit's
SSD part is 0.44 GB a worker), against a demand of about 1.9 GB when every accepted preload is held for its whole wait (in the
published session lm_dx1: 862 accepted preloads in 3,614 s, 0.24 a second, x 0.44 GB x 18 s) and about 0.5 GB when each is held for
its read plus the margin (about 5 s). The replay did not simulate the 2 GB tier; that is what this run measures.

## 3. What runs
- **Setting:** the published table's on Llama-3.1-8B -- the RAG request set `data/workload/hiloc4800T3L` (2,000 requests), the arrival
  load `stoch_a_w16`, at most 4 running, the local SSD tier of 200 GB a worker on `/mnt/tier`, the full system's switches
  (`config/decision1.env` + `config/decision2.env`: arm s of `experiments/ttft_under_changing_load`).
- **Runner:** `experiments/just_in_time_preload/run_just_in_time_preload.sh`, a copy of
  `experiments/real_data_loader/run_real_data_loader.sh` (T278) with named changes only
  (`tests/test_run_just_in_time_preload.py` diffs the two).
- **Phases:** ten phases of 200 completions, **q c q c q c q c q c** -- q quiet, c the CPU busy with the published table's synthetic
  job (`tools/cotenants/cpu_cotenant.py`, 44 workers copying 256 MB buffers). No SSD-busy phase: the driver's writer command is
  `false`. The engine itself writes the SSD tier through LMCache, so the run stops at `logs/DRIVE_HOLD` like every SSD run.
- **Arms** (four a session; every arm carries `RLKV_PREFETCH_PIN_ACCT=1`, accounting only):

  | arm | CPU tier a worker | pinned at most | the preload |
  |---|---|---|---|
  | **h4** | 4 GB (registered) | 2 GiB | at arrival -- the published full system |
  | **j4** | 4 GB | 2 GiB | h4 + `RLKV_PREFETCH_JIT=1`, `RLKV_PREFETCH_JIT_MARGIN_S=4` |
  | **h2** | 2 GB (tight) | 1 GiB | at arrival |
  | **j2** | 2 GB | 1 GiB | h2 + `RLKV_PREFETCH_JIT=1`, `RLKV_PREFETCH_JIT_MARGIN_S=4` |

- **The just-in-time start** (`lmcache_hook/rlkv_prefetch.py`, `jit_start_at`): a preload the tests at arrival accept (it pays, it
  fits, headroom) is started at max(arrival, arrival + predicted wait - estimated read time - 4 s). The predicted wait is the one
  the fit already uses (the requests ahead plus one over the admission rate of the last 60 s); the estimated read time is the
  drive's wait plus the hit's bytes over the rate the preload was just priced at (k x D: a preload's full rate). A predicted wait
  shorter than read time + margin starts at once. A held preload is in no book of the drive's queue and holds no CPU memory; at its
  start it joins the same deadline queue (earliest deadline first, two promoters). A request admitted before its preload's start
  gets no preload.
- **Sessions,** fixed before any data: **lm_jt1** (forward: h4 j4 h2 j2) and **lm_jt2** (reverse: j2 h2 j4 h4). Arm files
  `results/prefetch_ceiling/lm_<session>v{h4,j4,h2,j2}_s16b4.json`. `RLKV_T283_ARMS` may select one tier's pair for a night (an arm
  never runs without its pair at the same tier); a pair is read on its own arms.
- **Launcher:** `experiments/just_in_time_preload/launch_just_in_time_preload.sh`, held until `logs/T283_GO`; it waits while any other
  experiment launcher runs, refuses on `logs/ARM_ALERT` or `logs/DRIVE_HOLD`, runs the launch gate (room on the tier, the drive
  check, the full suite). The full mode refuses while this note reads DRAFT.
- **Cost:** about 75 min an arm, about 5-6 h a session of four arms with the cool-downs, both GPUs.

## 4. The readings (`tools/analysis/analyze_just_in_time_preload.py`; TTFT per request joined by index within a session; the
25-request block bootstrap standard error, over all the sessions' blocks when two sessions exist)
- **R1, the tight tier, TTFT:** j2 - h2 over the whole run. **HELPS** if below -2 SE, **HURTS** if above +2 SE, **LEVEL**
  otherwise. The claim "just in time keeps TTFT where memory is tight" **fails if** R1 reads HURTS.
- **R2, pinned memory:** a worker's pinned MB x s a request (the integral of its pinned bytes over time, over the requests
  served), j against h at each tier. At 4 GB: **FREES** if j4 <= 0.75 x h4 in every session (the replay predicts 0.36); the
  claim **fails if** it reads NOT FREED. At 2 GB: **FREES** if j2 is below h2 in every session; **fails if** it is not.
- **R3, the registered tier, TTFT:** j4 - h4 over the whole run, the same three words. The replay predicts **LEVEL**; the
  prediction **fails if** R3 reads HURTS or HELPS (HELPS would be welcome, and would still mean the replay missed an effect).
- **NOT READ:** an arm failed a check -- its banners at its tier, the pinned budget in its stats line, a j arm with no preload
  held or none done at admission, an h arm with a just-in-time counter, the other job against the schedule (no writer start, five
  CPU-job starts), the CPU under 85 % busy while its job ran, under 98 % of the requests served. **RUNNING:** a session or an arm
  is missing.
- **The noise these words sit in.** The standard error is within a run. Between runs of the same arm, the two published Llama
  sessions of the full system differ by 0.04 s over the whole run (0.16 s in the CPU-busy phases); the reader prints j - h for
  each session beside the pooled value, and a HELPS or HURTS that the two sessions do not share in sign is reported as such in
  the result note. The R2 bar at 4 GB (a quarter less) sits against the replay's two-session spread of the pinned GB x s, 1.5 %.

## 5. The pilot (before the status is BINDING)
`RLKV_T283_MODE=pilot`: session **lm_jtp1**, arms **h2** and **j2**, 600 requests each, the schedule **q c q**. It asks
(`analyze_just_in_time_preload.py --pilot`): P1 both arms served and passed their checks; P2 the tight tier binds for the preload
at arrival (pf_no_room > 0, the pinned peak within 10 % of the 1 GiB budget); P3 the just-in-time start acts (preloads held, and
preloads done at their request's admission); P4 how often LMCache's store path waited for room in a 2 GB tier (the full-system arms of
the two published Llama sessions, at 4 GB: never). It is the first time the engine runs with a 2 GB CPU tier under this load, and the first time the
just-in-time code runs in an engine. If the 2 GB tier does not serve (P1) or stalls the stores (P4), the tight size is chosen
again from what the pilot shows, written here, and piloted again. The pilot's TTFT difference is described, not read: 600
requests, one session.

## 5a. The pilot's outcome (12-10 03:27-04:25; lm_jtp1; 600 requests an arm, q c q of 200; NOT a result)
- P1 YES: both arms served and passed every check. P2 YES: at arrival the tight tier binds (h2: pf_no_room 207 a worker, the pinned
  peak at the 1.00 GiB budget). P3 YES: the just-in-time start acts (j2: 343 preloads held, mean delay 15.1 s, 49 started at once,
  340 finished before admission, 19 not finished, 31 never started). P4: the store path never waited for room at 2 GB (0 / 0).
- Pinned memory, a worker: h2 mean 0.76 GiB, 1,340 MB x s a request; j2 mean 0.30 GiB, 522 MB x s a request (0.39 of h2); the peak
  1.00 GiB in both. pf_no_room 207 -> 51 a worker. Hits in CPU memory at admission, of the preloaded requests: 46 % -> 69 %.
- TTFT (described; one session of 600): j2 - h2 whole -1.00 +- 0.25 s, quiet -0.37 +- 0.15, CPU busy -2.25 +- 0.46.
- Nothing changed from it: the tight size serves, the bars stand.

## 6. Checks in the run
The preflight proves each arm's banners at its tier before any engine (the accounting banner with half of the arm's tier as the
budget; the just-in-time banner on the j arms only; the full system's own env prints neither). At every check point (each 300
requests) and at the arm's end: the same from the live serve log (`t283_arm_check` in the runner);
`tools/guards/effect_gate.py` -- under the just-in-time banner, preloads held (pf_jit_delayed > 0) and preloads done at admission
(pf_jit_done_at_adm > 0); the other job against the schedule. An arm that fails is not saved and not retried.

## 7. Described beside the readings (no bar)
Per arm and phase type (quiet, CPU busy) and whole run the mean TTFT with its block SE; j - h per phase type and per session; a
worker's mean and peak pinned bytes, and the same with the promoters' buffers in flight; pf_no_room; the share of hits in CPU
memory at admission (of the preloaded requests, and of the hit chunks in the decision lines); preloads accepted, finished before
admission, not finished at admission, never started; the mean delay; the store path's waits for room.

## 8. Disclosures fixed before any data
- **The prediction is the replay's.** It re-timed logged preloads; it did not re-run the decisions, did not model the drive's
  contention under the new timing, and did not simulate a 2 GB tier.
- **The two arms of a pair do not start the same set of preloads.** The tests at arrival (pays, fits, headroom) run in both, but
  they read the drive's rate and queue at that moment, and those differ once reads move later; a held preload is not charged to the
  fit's backlog until its start. The accepted, held and never-started counts are printed for each arm.
- **The decision is taken at arrival, the read happens later.** A preload accepted in a quiet phase may start after the CPU job
  began; the re-check at its start (does it still fit the time left) and the re-pricing between read batches are the existing ones.
- **The pinned memory is a worker's accounting, not the machine's.** It integrates the bytes the preload pins (and, beside it, the
  promoters' buffers in flight); the CPU tier's own contents are LMCache's and are not counted.
- **A smaller CPU tier changes more than the pinned room:** the tier is also LMCache's store buffer and its hot cache, so h2
  against h4 is not a reading here; only j against h at the same tier is.
- **The co-tenant is synthetic** (memory copies on 44 of 48 cores), **there is no SSD-busy phase, and it is one model.**

## RESULT of the tight pair (12-10 10:58; sessions lm_jt1 forward, lm_jt2 reverse; arms h2, j2; 4 of 4 runs banked, every check passed)
Mean TTFT, s (`tools/analysis/analyze_just_in_time_preload.py`):

| | h2 at arrival, session 1 / 2 | j2 just in time, session 1 / 2 |
|---|---|---|
| whole run | 18.69 / 18.51 | 17.38 / 17.42 |
| quiet | 10.42 / 10.42 | 9.95 / 9.86 |
| CPU busy | 26.97 / 26.60 | 24.81 / 24.98 |
| pinned memory, a worker, mean | 0.75 / 0.74 GiB | 0.36 / 0.35 GiB |
| pinned MB x s a request | 1,373 / 1,351 | 619 / 617 |
| no room (pf_no_room), a worker | 1,104 / 1,075 | 424 / 410 |
| hits in CPU memory at admission | 33 / 34 % | 53 / 54 % |

- **R1 (the tight tier, TTFT): HELPS.** j2 - h2 = -1.20 +- 0.14 s over the whole run, pooled (-1.31 +- 0.21 and -1.09 +- 0.18 by
  session: the same sign in both); quiet -0.51 +- 0.17, CPU busy -1.88 +- 0.20. The claim "just in time keeps TTFT where memory is
  tight" stands, and more: it lowers it.
- **R2 at 2 GB (pinned memory): FREES.** j2 holds 45 % and 46 % of h2's pinned MB x s a request in the two sessions; the peak is the
  1.00 GiB budget in both arms.
- R2 at 4 GB and R3 (the registered tier): NOT RUN YET (the 4 GB pair is a later start).
- Mechanism: a preload held until just before its request's admission occupies the pinned budget for a shorter time, so far fewer are
  refused for room (1,104 -> 424 a worker) and more hits are in CPU memory at admission (33-34 % -> 53-54 % of the preloaded requests).
  The cost: per session ~260 preloads never started (their request was admitted first; mean hold 13 s) and 62 were not finished at
  admission, against 10-13 unfinished at arrival. The gain is net of those.
- The replay (step 26) predicted the memory saving and no TTFT change at 4 GB; it did not simulate 2 GB. Where the budget binds, the
  saving turns into TTFT.
- Limits: one model; a synthetic CPU co-tenant; no SSD-busy phase; the 2 GB tier also halves LMCache's store buffer (the store path
  never waited for room).

## RESULT of the 4 GB pair (12-13 03:58; lm_jt1 forward, lm_jt2 reverse; arms h4, j4; every effect check passed)
`tools/analysis/analyze_just_in_time_preload.py`, both sessions:

| reading | session 1 | session 2 | pooled | word |
|---|---|---|---|---|
| **R3, the registered tier: j4 - h4, TTFT over the run** | -0.60 +- 0.15 | -0.43 +- 0.17 | **-0.51 +- 0.12 s** | **HELPS** |
| j4 - h4 quiet / CPU busy | | | -0.06 +- 0.14 / -0.97 +- 0.18 | |
| **R2 at 4 GB: pinned MB x s a request, j4 / h4** | 793 / 2312 (34 %) | 794 / 2311 (34 %) | | **FREES** (bar 75 %) |
| R1, the tight tier (j2 - h2), from the first sessions | -1.31 | -1.09 | -1.20 +- 0.14 s | HELPS |

- Mean TTFT: h4 17.67 / 17.67 s, j4 17.07 / 17.24 s. Pinned memory a worker, mean: h4 1.32 GiB, j4 0.46 GiB (budget 2 GiB).
- **Against the replay's prediction (LEVEL at 4 GB):** the just-in-time start is 0.51 s faster at the normal tier too, almost all of it
  in the CPU-busy phases (-0.97 s). Preloads refused for no room fall from 540 to 53-62 a worker; 256-258 a run never start (the
  request is admitted first) and 62-76 are not finished at admission -- the gain is net of those.
- All three registered readings stand: R1 HELPS, R2 FREES at both tiers, R3 HELPS.
