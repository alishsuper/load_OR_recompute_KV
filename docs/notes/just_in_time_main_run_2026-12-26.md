# The preload started just in time, in the main run (T291) -- REGISTRATION

**Status: BINDING (2026-12-26; the user's standing go of 12-23 for the queued tasks). No arm had run when this line was written.**
Two sessions, lm_jr1 forward (s, j, n) and lm_jr2 reverse (n, j, s), read as the sections below say.

Words: *the preload* is the read of a waiting request's SSD part into CPU memory before its admission; *load or recompute* is the
choice made at admission; *never load* recomputes every prefix. The repository's code and older notes number the two decisions; this
note does not.

## 1. The question
In the main run the preload starts when a request arrives and its chunks stay pinned in CPU memory for the whole wait (17-18 s at up
to 16 clients, for a read of about a second). Preloads together may pin at most half of the CPU tier, 2 GB of 4 GB a worker, and the
limit is applied chunk by chunk when a preload's turn comes. **Does starting each preload just in time -- its read planned to end
4 s before the request's predicted admission -- let more preloads complete in the main run, without a cost in TTFT where another
job also reads the SSD?**

## 2. The case (from logs; every number re-read at its source on 12-26)
- **The loss in the main run.** One worker's preloads in the two main runs of 12-17, each request's last `RLKV-PF-W` line
  (`logs/serve_lmcache_lm_cn{1,2}vs_s16b4.log`, rank 0; the write-up's table): started 882 / 934, complete 615 / 657 (69.7 / 70.3 %),
  cut short by the limit 102 / 120, nothing arrived 148 / 139, admitted while reading 17 / 18. **The limit cut short or emptied
  28.3 / 27.7 % of the started preloads** (250 of 882, 259 of 934); the counter of refusals for no room
  (`pf_no_room`) reads 251 / 259. The sweep's 16-client session of 12-25 (lm_k16vs) reads the same: 868 started, 593 complete, 29.6 % cut short or
  empty.
- **The fix, measured in a simpler run** (T283, `docs/notes/just_in_time_preload_2026-12-09.md`, sessions lm_jt1 / lm_jt2: the same
  model, request set, clients and tier, but ten phases quiet / CPU busy only, no SSD-busy phase, on the earlier SSD): the just-in-time start at the margin 4 s was **0.51 +- 0.12 s faster** over the run than the preload at arrival (j4 - h4;
  quiet -0.06 +- 0.14, CPU busy -0.97 +- 0.18), held **34 %** of the pinned MB x s a request (793 / 2,312), and refusals for no
  room fell from 540 to 53-62 a worker.
- **The same classification on those logs** (rank 0, lm_jt1 / lm_jt2): at arrival 1,600 / 1,593 started, 1,048 / 1,038 complete
  (65.5 / 65.2 %), 33.8 / 34.0 % cut short or empty. Just in time: 1,345 / 1,356 started and 261 / 258 never started (the request
  was admitted before the planned start), 1,226 / 1,227 complete -- 76.3 / 76.0 % of the accepted preloads (started + never
  started), 91.2 / 90.5 % of the started ones; 4.5 / 4.1 % cut short or empty. More preloads completed in absolute number although a
  sixth never started.
- **What is not known.** The main run has two SSD-busy phases and two both-busy phases. A preload started late reads the SSD nearer
  to the admission; where another job reads the SSD, its read takes longer than estimated and may not end in time. No just-in-time
  arm has run beside the SSD-busy job, on this SSD, or against never load.
- **The run-to-run size of arm s in this setting** (the same arm in two sessions, lm_cn1 - lm_cn2;
  `tools/analysis/analyze_client_count_sweep.py --noise`): +0.16 s over the run; the sweep's floors are 0.25 s over the run,
  0.40 s in the SSD-busy phases, 1.30 s in the both-busy phases. Here s and j run in the same session in both orders and are read
  per request by index; a difference that passes 2 SE but sits inside these floors is reported as "within the run-to-run floor".

## 3. What changes (no hook change: both switches exist since T283)
- `experiments/just_in_time_preload/run_just_in_time_main_run.sh`: the sweep's runner
  (`experiments/client_count_sweep/run_client_count_sweep.sh`) at its 16-client level with the named changes T291-1..5 of its header:
  the level fixed at 16; three arms; T283's preflight proof and per-arm check for the two preload kinds at the 4 GB tier; its own
  names. The setting is otherwise the sweep's, line for line.
- `experiments/just_in_time_preload/launch_just_in_time_main_run.sh`: held by `logs/T291_GO`; the sweep launcher's checks and gate;
  it refuses to start unless this note reads BINDING.
- `tools/analysis/analyze_just_in_time_main_run.py`: the reading below.
- `tools/guards/effect_gate.py` and `tools/analysis/arm_verdict.py` are unchanged: both key the just-in-time and accounting checks
  on the arm's banners, not on the schedule of the other jobs.

## 4. Arms and sessions
| arm | policy | environment |
|---|---|---|
| s | both decisions, the preload started at arrival | the sweep's arm s + `RLKV_PREFETCH_PIN_ACCT=1` (accounting only: the pinned bytes integrated over time; it decides nothing) |
| j | the same, the preload started just in time | s + `RLKV_PREFETCH_JIT=1 RLKV_PREFETCH_JIT_MARGIN_S=4` (T283's arm j4) |
| n | never load | the sweep's arm n, untouched |

Sessions **lm_jr1** (forward: s, j, n) and **lm_jr2** (reverse: n, j, s); arm files `results/prefetch_ceiling/lm_jr{1,2}v{s,j,n}_s16b4.json`.
Llama-3.1-8B at tensor-parallel 2, request set hiloc4800T3L, 2,000 requests an arm, arrivals `stoch_a_w16` (up to 16 clients),
4 running slots, CPU tier 4 GB a worker (2 GiB for preloads), local SSD tier 200 GB a worker on the T500, ten phases of 200
completions q s c b q c s q b q (s: the reading job, 128 threads; c: the CPU job, 44 workers; b: both). About 1.5 h an arm with its
checks and cool-down; about 9 h for the two sessions.

Always-load and the offline estimate are not run again: both ran in this setting on 12-25 / 12-26 (the sweep's 16-client level,
lm_k16: 30.98 s and 30.04 s against s 20.70 s and n 24.88 s) and neither changes with the preload's start.

## 5. Readings
Per request by index, pooled over both sessions, the paired 25-request block bootstrap (`analyze_just_in_time_main_run.py`).
One worker's preloads (rank 0) by each request's last `RLKV-PF-W` line: complete (pinned = chunks on the SSD), cut short
(0 < promoted < chunks), empty (promoted = 0), admitted meanwhile; never started = the worker's `pf_jit_never`; accepted = started +
never started.
- **J1 "more preloads complete"**: the complete preloads as a share of the accepted ones, j above s in every session.
  **Fails if** j's share is not above s's in either session. The share of the started ones is printed beside it and is not the
  reading: it rises by construction when a preload never starts.
- **J2 "TTFT no worse over the whole run"**: j - s. HELPS if below -2 SE, HURTS if above +2 SE, else LEVEL. **Fails if** HURTS.
- **J3 "the SSD-busy parts"** (a late start meets a busy SSD): j - s in the SSD-busy phases and in the both-busy phases, each read
  as J2. **Fails if** either is above +2 SE.
- **J4 the memory held**: pinned MB x s a request, j / s by session -- described, no bar. Refusals for no room, the mean and peak
  pinned bytes, and the just-in-time counters (held, never started, done / not done at admission) beside it.
- **s - n and j - n**, whole run and per phase kind -- described. They tie these sessions to the sweep's 16-client level
  (s 20.70 s, n 24.88 s, s - n -4.17 +- 0.51 s).
- An arm that fails a check (its banners or switches, the pinned budget, the just-in-time banner on the wrong arm, no preload held
  or none done at admission on j, the other jobs off the schedule, fewer than 98 % of 2,000 served) is not read; nor is its pair.

## 6. Expected
- J1 CONFIRMS: about 70 % of the accepted preloads complete on s (the three earlier sessions: 68-70 %); on j more, by how much is
  open -- the simpler run gave 65 % -> 76 %.
- J2 LEVEL or HELPS; a gain, if any, smaller than the simpler run's 0.51 s is likely, because that gain sat in the CPU-busy phases
  and the main run has two CPU-busy and two both-busy phases in ten against five CPU-busy ones.
- J3 is the open one: no earlier run measures it. A preload that starts late and reads slowly beside the reading job may not end
  before the admission (admitted meanwhile). LEVEL is expected; HURTS would mean the planned start must take the SSD's state
  into account.
- J4: a third to a half of s's pinned MB x s.

## 7. Limits
One model, one SSD, one request set, one client level (up to 16); the margin 4 s only (6 s was 0.17 +- 0.06 s faster in the simpler
run, with the two sessions disagreeing: not carried here); two sessions; the predicted wait the start is planned on is the hook's
own estimate, not tuned for this run.

## RESULT (12-27 17:50; lm_jr1 forward, lm_jr2 reverse; 6 of 6 arms banked, every effect check and arm verdict passed, 2,000 of 2,000 served)
Mean TTFT over the run, s (`analyze_just_in_time_main_run.py lm_jr1 lm_jr2`):

| arm | lm_jr1 | lm_jr2 | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|---|
| s, the preload at arrival | 20.43 | 20.06 | 10.33 / 10.11 | 20.82 / 21.04 | 22.45 / 22.44 | 38.19 / 36.59 |
| j, the preload just in time | 19.63 | 19.67 | 10.37 / 10.29 | 21.66 / 21.76 | 21.46 / 21.52 | 34.29 / 34.48 |
| n, never load | 24.88 | 24.82 | 16.80 / 16.65 | 21.01 / 20.96 | 30.04 / 30.06 | 39.74 / 39.78 |

Per request by index, both sessions pooled:

| difference, s | whole run | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|
| j - s | -0.59 +- 0.24 | +0.11 +- 0.13 | +0.78 +- 0.38 | -0.96 +- 0.26 | -3.01 +- 0.94 |
| s - n | -4.61 +- 0.33 | -6.51 +- 0.46 | -0.05 +- 0.19 | -7.60 +- 0.55 | -2.37 +- 0.55 |
| j - n | -5.20 +- 0.38 | -6.40 +- 0.48 | +0.73 +- 0.30 | -8.55 +- 0.70 | -5.38 +- 0.78 |

One worker's preloads (rank 0), lm_jr1 / lm_jr2:

| | accepted | started | never started | complete | cut short | empty | admitted meanwhile | refused for no room | pinned MB x s a request |
|---|---|---|---|---|---|---|---|---|---|
| s | 930 / 961 | 930 / 961 | 0 / 0 | 647 / 664 | 111 / 103 | 150 / 169 | 22 / 25 | 267 / 270 | 1,247 / 1,242 |
| j | 1,024 / 1,038 | 825 / 834 | 199 / 204 | 720 / 715 | 9 / 13 | 7 / 9 | 89 / 97 | 16 / 24 | 403 / 410 |

- **J1 "more preloads complete": FAILS.** Complete of accepted, s -> j: 69.6 % -> 70.3 % (lm_jr1), 69.1 % -> 68.9 % (lm_jr2): not above in lm_jr2.
  The preloads cut short or empty fell from 28 % to 2 % of the started ones, as in the simpler run, but a fifth of the accepted
  just-in-time preloads never started (the request was admitted before the planned start) and four times as many were still
  reading at admission. The share of the started ones (87.3 / 85.7 %) is not the reading.
- **J2 "TTFT no worse over the whole run": HOLDS, HELPS** (-0.59 +- 0.24, 2.5 SE; above the 0.25 s run-to-run floor). The sessions
  agree in sign (-0.80 +- 0.32, and 19.67 against 20.06). The gain sits where the CPU is busy: -0.96 +- 0.26 with the CPU job,
  -3.01 +- 0.94 with both jobs.
- **J3 "the SSD-busy parts": FAILS.** SSD busy +0.78 +- 0.38 (2.05 SE, above the 0.40 s floor): just in time is slower there in both
  sessions (21.66 / 21.76 against 20.82 / 21.04). Both busy HELPS (-3.01 +- 0.94). A late start beside the reading job costs TTFT in
  the SSD-busy phases, as section 6 named: the planned start must take the SSD's state into account.
- **J4 the memory held:** 32 % / 33 % of s's pinned MB x s a request; refusals for no room 267 / 270 -> 16 / 24.
- **Against never load:** s -4.61 +- 0.33, j -5.20 +- 0.38 over the run; n replicates the sweep's 16-client level (24.88 / 24.82
  against 24.88). In the SSD-busy phases s is level with n (-0.05 +- 0.19) and j is behind it (+0.73 +- 0.30).
- Not shown by these runs: why the both-busy phases gain 3 s (the simpler run had no such phase); a margin other than 4 s; a start
  planned from the SSD's state.
