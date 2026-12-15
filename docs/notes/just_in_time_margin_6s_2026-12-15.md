# The preload started just in time with a margin of 6 s instead of 4 s, at the registered CPU tier (T283-7) -- REGISTRATION

**Status: BINDING (2026-12-15; the user, after the log replay: "yes, build it, two sessions"). Two sessions, lm_jm1 forward (j4, k4) and lm_jm2 reverse (k4, j4), read as the sections below say. No arm had run when this line was written.**

## 1. The question
The just-in-time start (T283, `docs/notes/just_in_time_preload_2026-12-09.md`) plans each preload's read to end 4 s before the
request's predicted admission. At the registered 4 GB tier it was 0.51 +- 0.12 s faster than the preload at arrival over the run
(lm_jt1, lm_jt2) and held 34 % of the pinned memory. **Does a margin of 6 s, at the same tier, lower TTFT further (k4 - j4)?**

## 2. The case (a log replay of the four just-in-time arms, read-only; ~/rlkv_ops/step26c_replay/REPLAY.md, not in the repository)
- Per preload, the worker logged the predicted wait, the estimated read time and the planned delay (RLKV-PF-JIT), its read's own time
  (RLKV-PF-W) and the admission (RLKV-DEC admit_ms). A preload with margin m starts at max(0, predicted wait - estimated read - m);
  it is never started if its request is admitted first, late if its read has not ended by then, done otherwise.
- With the start 1.0 s after arrival (the worker's own lag), the replay reproduces each arm's counters at 4 s: never 274 / 276 against
  261 / 255 logged (4 GB), late 64 / 72 against 58 / 77, no room 51 / 42 against 61 / 53 (TP0).
- At 4 s, 14 % of the preloads needed more than 4 s (the wait was over-predicted). At 4 GB, 6 s halves the never-started preloads
  (550 -> 269 over the two sessions, TP0) and late ones (136 -> 71) for 121 more refusals for room, and leaves 20.5 s less drive
  loading to admission a session (62.3 -> 41.8 s, both sessions alike: 61.9 / 62.8 -> 43.3 / 40.3). At 2 GB, 4-6 s were flat
  (memory binds there): only the 4 GB tier is run.
- A margin that adapts to the recent error was replayed too and did not beat a fixed one (best: 47.9 s at 4 GB); it is not built.
- How much TTFT: the same direct count gave the just-in-time start's own gain (j4 against h4) as 7.5 ms a request, the runs measured
  0.51 s (others wait behind a blocking load; not modelled). Scaled alike, 6 s would gain roughly 0.45-0.7 s -- a ranking, not a
  forecast. With no start lag the replay misses a third of the never-started preloads and the gain shrinks to ~2 s a session.

## 3. What changes (no hook change: RLKV_PREFETCH_JIT_MARGIN_S is read by the hook since T283)
- `experiments/just_in_time_preload/run_just_in_time_preload.sh`: arm **k4** = j4 with `RLKV_PREFETCH_JIT_MARGIN_S=6` (kind SK, the
  4 GB tier), run only when RLKV_T283_ARMS names it; its control is j4 (a list naming k4 must name j4). The preflight proves the 6 s
  banner (and no 4 s one) when k4 is named; the arm check wants margin_s=6 on k4 and margin_s=4 on j4. Default runs are unchanged.
- `experiments/just_in_time_preload/launch_just_in_time_preload.sh`: k4 only in a full session and only on this note reading BINDING;
  its cells unused; after the sessions, the reading below.
- `tools/analysis/analyze_just_in_time_preload.py --margin lm_jm1 lm_jm2`.

## 4. Arms and sessions
| arm | policy |
|---|---|
| j4 | the preload just in time, margin 4 s, 4 GB a worker (T283's j4, unchanged): the control |
| k4 | the same with the margin 6 s |

Sessions lm_jm1 (forward: j4, k4) and lm_jm2 (reverse: k4, j4); 2,000 requests each; T283's setting otherwise (Llama-3.1-8B, its RAG
request set hiloc4800T3L, arrival load stoch_a_w16, ten phases of 200, q,c,q,c,q,c,q,c,q,c: quiet / the CPU job; the local SSD tier
on the same drive as lm_jt1 and lm_jt2). About 1 h 20 min an arm.

## 5. Readings
Per request by index, k4 - j4, pooled over both sessions, the paired 25-request block bootstrap.
- **M1 "the margin 6 s lowers TTFT"**: k4 - j4 over the whole run. HELPS if below -2 SE, HURTS if above +2 SE, else LEVEL.
  **fails if** the difference is not below -2 SE. By phase (quiet, CPU busy) described.
- **M2 "fewer preloads never start"** (the mechanism the replay names): a worker's pf_jit_never, k4 below j4 in every session.
  **fails if** k4's count is not below j4's in either session.
- **M3 the memory it costs**: pinned MB x s a request, k4 / j4 by session -- described, no bar (the replay: about +36 %).
- An arm that fails a check (its banners, its budget, the other job against the schedule, < 98 % served) is not read; nor is its pair.

## 6. Expected
M1 HELPS is the replay's ranking; its size is uncertain (section 2). M2: never-started preloads about half of j4's (j4 logged
255-261 a worker a session at 4 s). M3: up.

## 7. Limits
One model, one tier, one workload; the margin is not tuned beyond 4 and 6 s; the same drive as the published just-in-time pairs.

## RESULT (12-16 06:09; lm_jm1 forward, lm_jm2 reverse; 4 of 4 arms banked, every effect check passed, 1,999-2,000 of 2,000 served)
Mean TTFT over the run, s: lm_jm1 j4 17.21, k4 16.82; lm_jm2 j4 16.98, k4 17.02. Per request by index, k4 - j4
(`analyze_just_in_time_preload.py --margin lm_jm1 lm_jm2`):

| k4 - j4, s | whole run | quiet | CPU busy |
|---|---|---|---|
| both sessions | -0.17 +- 0.06 | -0.02 +- 0.10 | -0.33 +- 0.09 |
| lm_jm1 | -0.38 +- 0.10 | | |
| lm_jm2 | +0.03 +- 0.08 | | |

- **M1 "the margin 6 s lowers TTFT": HELPS** (-0.17 +- 0.06, 2.8 SE; the bar is -2 SE). The sessions DISAGREE: the gain is all
  lm_jm1's; lm_jm2 is level. The size is a third of the replay's 0.45-0.7 s; the gain sits in the CPU-busy phases.
- **M2 "fewer preloads never start": STANDS** -- pf_jit_never a worker k4 162 / 148 against j4 251 / 255 (about 40 % fewer; the
  replay said half). Not finished at admission 30 / 48 against 78 / 56.
- **M3 the memory it costs** (described): pinned MB x s a request 1,092 / 1,078 against 797 / 799 (+37 % / +35 %; the replay +36 %);
  refusals for room 134 / 130 against 56 / 57 a worker.
- Reading: the mechanism the replay named moved as predicted in both sessions; the TTFT it buys is small and only one session shows
  it, so a third session would be needed before calling 6 s better than 4 s.
