# The network tier: the slower of the twin's view and the host's own rate -- does it help when the CPU is busy? (T289) -- REGISTRATION

**Status: BINDING (2026-12-12; the user approved the fix and its run on 12-11). One session, lm_wd1 forward, arms s, so, e, eo on the CPU-busy schedule, read as the sections below say. No arm had run when this line was written.**

## 1. The question
With the network twin (NDTwin) both decisions price the remote tier at one constant, the calibrated 540 MB/s a worker, for as long
as the twin reads the path quiet. The twin sees the link and nothing else. In the CPU-busy session (lm_uc1,
`docs/notes/network_cpu_busy_phases_2026-12-11.md`) another job on 44 of the 48 CPU cores made a remote read six times slower (a
preloaded chunk 57-64 MB/s instead of 310-370) with the link FREE, and the twin read quiet. **Does pricing the remote tier at the
slower of the twin's view and the host's own fresh rate help (so - s, eo - e)?** A busy drive behind the cache server would be the same blind spot; it is not tested here.

## 2. The case (replayed on banked runs, read-only, before anything was built)
Every decision of lm_uc1 (p, h: the CPU-busy schedule) and lm_ud1 / lm_ud2 (s, e: quiet, steady busy, on-off) priced again. The replay
rebuilds decision 1's logged choice for every hit with a remote part (837 to 848 a run in lm_uc1, 612 to 742 in the others) and
decision 2's number for every arrival priced at the constant.

| run | phases | hits with a remote part | priced while the twin read quiet | loaded | the load took longer than recomputing (measured) | load -> recompute with the own rate |
|---|---|---|---|---|---|---|
| lm_uc1 p / h | CPU busy | 193 / 204 | 191 / 202 | 179 / 185 | 178 / 185 | **166 / 174** |
| lm_uc1 p / h | link + CPU | 256 / 200 | 67 / 48 | 65 / 46 | 65 / 46 | **65 / 44** |
| lm_uc1 p / h | quiet | 277 / 308 | 50 / 67 | 49 / 64 | 3 / 3 | 1 / 1 |
| lm_ud1 s / e, lm_ud2 s / e | quiet + on-off | 393 / 413, 408 / 472 | 49 / 74, 59 / 66 | 47 / 72, 55 / 64 | 2 / 12, 6 / 9 | **0 / 0, 0 / 0** |

- The loads that change (means): predicted 0.4-0.5 s, measured 2.7-3.0 on the slower worker, recomputing their remote part 1.05-1.4. Every one in the CPU-busy
  and the link + CPU phases took longer than its recompute. None changes the other way. (The steady-busy phases price nothing at
  the constant: unchanged.)
- **Decision 2 hardly changes:** 17 of 318 arrivals cut in the CPU-busy phases (7 to nothing), 3 of 71 in link + CPU, none elsewhere.
- **The rate must be the FASTEST read of a window, not the mean.** A worker has one connection, so one read can wait behind a store
  or another read; with the CPU busy every read is slow (after a phase's first 25 s none in lm_uc1 ran above 222 MB/s; the fastest
  of a quiet phase are 550 to 1,070). The mean of 20 s -- the rate the rule publishes today -- would have turned 19 to 38 quiet and
  on-off loads a run into recomputes, nearly all wrongly; the median of the last five 18 to 38; the fastest of the last four 13 to
  29; the fastest of 20 s 3 to 7; **the fastest of 30 s none**, keeping 166 and 174 of the CPU-busy ones. 30 s is longer than the
  20 s the on-off traffic stays on, so the window always holds reads of the free path.
- **The lag:** up to 30 s after the CPU job starts (of phases of 750-850 s); after it ends, one fast read (0 to 2.5 s in lm_uc1, once
  14.5 s).
- **The bound on the gain,** from the closed-loop work model of T286 (a second of load removed is worth 0.9 s to each waiting request,
  a second of recompute added costs 0.9 to 1.55 s; 9-10 admissions during a wait): the CPU-busy phases 2.8 to 6 s, link + CPU 0.6 to
  2.4 s, **the whole run 0.7 to 1.6 s**.

## 3. What changes
`RLKV_SCHED_NET_TWIN_OWN=1` (off by default; needs the twin active and `RLKV_SCHED_RATE_NOW=1`). While the busy flag reads quiet:
1. **Decision 1** prices the remote part at min(540 MB/s, the worker's own rate). The own rate is the fastest of that worker's remote
   reads -- loads, probes, a preload's chunks -- that ended in the last 30 s (`RLKV_SCHED_NET_TWIN_OWN_WINDOW_S`), at least two of
   them. The worker publishes it beside its rates at each lookup, just before the decision.
2. **Decision 2's gate** prices a chunk the same way, at each worker's own rate from its book.

No fresh own rate, or the flag reads busy: exactly as before. The rest of decision 2 is unchanged, also its second look at a queued
preload's start (it acts only on a busy record of the twin).

## 4. Arms
| arm | policy | settings |
|---|---|---|
| s | decision 1 (the twin) + always preload, on the better path | T288's s |
| **so** | s + the host's own rate | s + `RLKV_SCHED_NET_TWIN_OWN=1` |
| e | decision 1 + decision 2, both using the twin, on the same path | T288's e |
| **eo** | e + the host's own rate | e + `RLKV_SCHED_NET_TWIN_OWN=1` |

so and eo differ in decision 2 alone, as s and e do (`docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md`). The runner's
preflight compares the environments before the first engine.

## 5. The session
ONE session first, lm_wd1, forward, each arm beside its control: **s, so, e, eo**, 2,000 requests each, on the CPU-busy schedule of T287
(ten phases of 200: q t q c q x q c q x -- quiet, link busy, quiet, CPU busy, quiet, link + CPU, quiet, CPU busy, quiet, link + CPU).
Setup: T287's and T288's, unchanged (three switches, the 400 GB store behind the cache server, Llama-3.1-8B at TP 2, 8 competing
flows, the CPU job on cores 0-43). A second session in reverse order (lm_wd2: eo, e, so, s) is PROPOSED if a primary reading of the first is beyond its bar.

```bash
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=cpu RLKV_T282_SESSIONS="wd1 forward" RLKV_T282_ARMS="s so e eo" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_wd1
```

## 6. Readings
Per request by index, the paired 25-request block bootstrap; HELPS / LEVEL / HURTS at 2 SE; by phase type, over the CPU-busy and the
link + CPU phases together (800 requests), and the whole run.
- **Primary: so - s and eo - e, each on (a) the whole run and (b) the CPU-busy and the link + CPU phases together.** "The host's own
  rate helps" **fails if** the difference is not below -2 SE -- said separately for each of the two pairs and for (a) and (b).
- "It costs nothing where the CPU is idle" **fails if** so - s or eo - e reads HURTS in the quiet or the link-busy phases.
- eo - so (does decision 2 beat always preload, both with the own rate) and e - s (both without it): described, with the same words.
- The mechanism, described: per arm and phase type the hits with a remote part, loaded / recomputed, how many were priced at the own
  rate and what the quiet price would have chosen, the loaded ones' predicted time against the measured one and the recompute's.
With one session no word is a registered verdict across sessions.

**Expected, written before the run.** so - s and eo - e about -0.8 s over the whole run (the bound is -0.7 to -1.6) and -2 to -4 s over
the CPU-busy and link + CPU phases together; one session's SE was 0.34 s over the run and 0.8-1.1 s in one of those phase types, so
about 0.7 s over the two: HELPS is the likely word in (b) and possible in (a). LEVEL in the quiet and link-busy phases. eo - so near
e - s: the own rate hardly changes decision 2. In so and eo the remote loads of the CPU-busy phases should nearly vanish (some 180 a
run in lm_uc1), the own rate used at nearly all of the decisions priced while the twin reads quiet there.

## 7. Checks (`tools/guards/effect_gate.py`; a failed arm is ended and reported, not retried)
T287's (the CPU job ran in its phases and in no other) and T288's, and: an arm with the own rate's banner counts it and, by the end
of a run with CPU-busy phases, has priced at least one remote part at it; NOT ACTIVE fails; the own rate in an arm without the banner fails.

## 8. Limits
- **The window and the estimator were chosen on the logs the case is computed from.** One run banked after that (lm_vb1's s, the default
  schedule) was read once: at most one of its 53 quiet-priced decisions changes (24 with the mean). For a busy CPU the session is the
  first test.
- **The replay changes one decision at a time.** The queue, the batch and the reads that follow do not react. s and e have never run on
  the CPU-busy schedule: the case is from p and h, whose lookup at admission still held the engine about a second a decision there.
- **With the loads gone, fewer reads feed the own rate.** Without the loads' reads the replay keeps 145 and 152 of the 166 and 174; where
  the window is empty the price is today's again, until a probe (one chunk, when the last read is older than 15 s) or a preload reads.
- A recompute also runs on the busy CPU: the price uses the engine's own measured cost a token (364 us there, 240 quiet).
- Decision 1 reads one worker's record; the two workers' rates differ.
- One session, one model, one kind of load on the CPU, an emulated network on one machine; T287's and T288's limits stand.
- **First live run** of the switch; s and e on the CPU-busy schedule for the first time.

## RESULT of the session (12-12 18:10; lm_wd1 forward, arms s, so, e, eo on the CPU-busy schedule; 4 of 4 runs banked, every effect check passed)
Mean TTFT over the run, s: s 23.65, so 22.13, e 23.22, eo 22.12. Per request by index, the 25-request block bootstrap, one session:

| reading | whole run | quiet | link busy (one phase) | CPU busy | link + CPU |
|---|---|---|---|---|---|
| so - s (the own rate, always preload) | -1.52 +- 0.41 | -0.15 +- 0.16 | -2.95 +- 2.39 | -3.53 +- 1.08 | -2.20 +- 0.90 |
| eo - e (the own rate, decision 2) | -1.10 +- 0.52 | +0.17 +- 0.47 | -6.07 +- 3.23 | -1.70 +- 1.02 | -1.19 +- 0.74 |
| eo - so (decision 2, with the own rate) | -0.01 +- 0.53 | +0.53 +- 0.50 | -1.14 +- 3.13 | +1.33 +- 1.13 | -2.12 +- 1.06 |
| e - s (decision 2, the twin alone) | -0.43 +- 0.47 | +0.20 +- 0.22 | +1.96 +- 3.70 | -0.50 +- 0.36 | -3.13 +- 0.93 |

- **"The own rate helps": STANDS for always preload** (-1.52 +- 0.41, 3.7 SE) **and for decision 2** (-1.10 +- 0.52, 2.1 SE), one session.
  The mechanism: so priced 294 of 346 quiet-flag remote parts at the host's own rate and changed 240 choices (eo: 169; its gate 379).
  The quiet phases do not move (-0.15 +- 0.16, +0.17 +- 0.47).
- **Decision 2 against always preload with the own rate: LEVEL over the run** (-0.01 +- 0.53); where the link and the CPU are both busy
  it leads by 2.12 +- 1.06 (2.0 SE). Without the own rate it leads there by 3.13 +- 0.93 (e - s), a third session with that sign
  after lm_uc1 / lm_uc2 (on the earlier path).
- Described: eo - s (both changes against the twin alone, always preload) -1.53 +- 0.43 over the run.

## RESULT of both sessions (12-15 23:15; lm_wd2 reverse, arms eo, e, so, s, the same schedule and setup; 4 of 4 runs banked, every effect check passed)
Mean TTFT over the run, s, lm_wd2: s 22.78, so 22.05, e 21.82, eo 21.44 (lm_wd1: 23.65, 22.13, 23.22, 22.12). Per request by index,
the 25-request block bootstrap over both sessions' blocks (`analyze_network_preload.py --port-session lm_wd1 lm_wd2`):

| reading | whole run | quiet | steady busy | CPU busy | link + CPU | CPU busy + link + CPU |
|---|---|---|---|---|---|---|
| so - s (the own rate, always preload) | -1.12 +- 0.26 | -0.07 +- 0.09 | -1.32 +- 1.54 | -2.77 +- 0.68 | -2.02 +- 0.60 | -2.40 +- 0.46 |
| eo - e (the own rate, decision 2) | -0.74 +- 0.35 | +0.10 +- 0.23 | -0.66 +- 2.74 | -2.70 +- 0.69 | -0.90 +- 0.53 | -1.80 +- 0.44 |
| eo - so (decision 2, with the own rate) | -0.31 +- 0.34 | +0.33 +- 0.25 | -0.76 +- 2.33 | -0.19 +- 0.77 | -1.80 +- 0.71 | -0.99 +- 0.51 |
| e - s (decision 2, the twin alone) | -0.69 +- 0.29 | +0.17 +- 0.12 | -1.42 +- 2.39 | -0.26 +- 0.21 | -2.92 +- 0.60 | -1.59 +- 0.37 |

By session, whole run: so - s -1.52 +- 0.40 / -0.73 +- 0.31; eo - e -1.10 +- 0.53 / -0.38 +- 0.48 (the sessions agree in sign).
- **"The host's own rate helps": STANDS on all four primary readings** -- always preload over the run (-1.12 +- 0.26, bar -0.52)
  and over the CPU-busy and link + CPU phases (-2.40 +- 0.46, bar -0.93); decision 2 over the run (-0.74 +- 0.35, bar -0.69) and over
  those phases (-1.80 +- 0.44, bar -0.89).
- **"It costs nothing where the CPU is idle": STANDS** -- no HURTS in the quiet or the link-busy phases for so - s or eo - e.
- Described: decision 2 against always preload with the own rate is LEVEL over the run (-0.31 +- 0.34) and leads by 1.80 +- 0.71 where
  the link and the CPU are both busy; without the own rate it leads there by 2.92 +- 0.60 (e - s), the fourth session with that sign.
