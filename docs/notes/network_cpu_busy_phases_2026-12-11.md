# The network tier with CPU-busy phases: does deciding how much to fetch win when the CPU is scarce? (T287) -- REGISTRATION

**Status: BINDING (2026-12-11 10:50, amended the same day before any arm had run: the user decided that the sessions before the final one run with the twin only). One session, lm_uc1 forward, arms p then h; the pair without the twin (q, i) does not run in it, so the reading i - q and every line about it below is NOT registered for this session. The case below expects h - p LEVEL in the CPU-busy phases. A second session lm_uc2 in reverse order only if h - p reads beyond its bar.**

## 1. The question
On the network tier with the remote cache on a drive (stage 4, `docs/notes/network_cache_on_a_drive_2026-12-09.md`) decision 2
fetching what fits (`docs/notes/network_decision2_fetches_what_fits_2026-12-10.md`) only TIED always preload in two sessions
(lm_tz1, lm_tz2; phases quiet / link steadily busy / link on-off). On the local SSD, in the run whose load changes (2,000
requests; quiet / SSD busy / CPU busy / both), decision 1 + decision 2 led decision 1 + the plain preload by 1.0 s in the
CPU-busy phases and 2.3 s over the run. The network runs had no CPU-busy phase.
**With another job busy on the CPU, a fetched chunk must be received by scarce CPU time. Does deciding how much to fetch then
beat always fetching (h - p with the twin, i - q without)?**

## 2. The case, read before building (logs and code; nothing run)
- **The CPU job of the run whose load changes** (`tools/cotenants/cpu_cotenant.py`, driven by `tools/cotenants/cotenant_schedule.sh`,
  letter c): 44 workers (nproc - 4), each copying 256 MB back and forth, started and stopped with its phases. It is not pinned.
  The whole box was 99.8 % busy while it ran (lm_d1), 7-8 % outside; the network runs without it sit at 10-11 % (no 5 s sample
  above 16 %).
- **What a remote preload costs in CPU time:** one chunk at a time on the worker's promoter thread: LMCache's blocking GET
  (send, receive the header, allocate the chunk's buffer in the CPU tier, receive into it), then the put into the hot cache, the
  pin and the pinned-budget count. The serde is `naive`: nothing is unpacked or copied a second time. The work is the kernel's
  copy from the socket into the buffer, the allocation and the network stack's own processing -- memory copies, against a job
  that does nothing but memory copies.
- **Where the local lead came from.** The numbers: Llama-3.1-8B, sessions lm_dx1 / lm_dx2, s - q: whole -2.33 +- 0.50 s, quiet
  -0.45 +- 0.12, CPU busy -0.99 +- 0.22 (`results/notes/changing_load_our_arms_llama31_result_2026-11-19.md`). No written result
  names a mechanism for the CPU-busy part, and the banked runs argue against one that READS the CPU's load: the two arms
  preloaded the same bytes in the CPU-busy phases (141 / 145 GB against 142 / 142 GB); the relative lead is the same in the
  quiet and the CPU-busy phases (4.3 % and 4.2 %); in the earlier runs with only the CPU busy the two arms were level (+0.32 +-
  0.33 s; "behave alike everywhere measured"). What differs between them by construction (two promoters with a deadline queue,
  the fit to the predicted wait, whole-hit reads in batches) is not on the remote path: there decision 2 is the gate in fit
  mode and nothing else.
- **What the fit gate can see of a busy CPU.** K = the chunks n with (backlog + n x chunk) / R <= 0.8 x W, the smallest over
  the workers. The rate sample is taken on the worker around the whole GET of one chunk (request, the server's read, the link,
  the receive into CPU memory): it is end to end and slows when the CPU is busy. But:
  - **i (no twin)** uses the worker's own rate whenever its last remote read is under 60 s old (never above 540 MB/s): **it
    sees a busy CPU**, in the CPU-only phases too.
  - **h (the twin)** uses the calibrated 540 MB/s for as long as the twin reads the path quiet, and the twin reads the middle
    link only: **in a CPU-only phase h's gate has no input that sees the CPU.** In a link + CPU phase the path reads busy and
    the worker's own rate is used.
  - W, the predicted wait (requests ahead over the admissions of the last 60 s), GROWS when the engine slows: more fits.
- **Expected, stated before the run:** LEVEL for h - p in the CPU-busy phases (its gate cannot tell them from quiet ones);
  i - q is the pair that can move; a win for h would need its gate to take the smaller of 540 MB/s and the worker's own fresh
  rate while the twin reads quiet -- NOT built here.

## 3. Arms (stage 4's and the fit's, unchanged; `experiments/network_tier/run_network_cache_on_a_drive.sh`)
| arm | policy |
|---|---|
| p | decision 1 (the twin) + always preload, the arrival lookup in one exchange |
| h | decision 1 + decision 2 fetching what fits, both on the twin, the arrival lookup in one exchange |
| q | decision 1 on its own loads + always preload, the arrival lookup in one exchange (no twin) |
| i | decision 1 + decision 2 fetching what fits on the host's own measurements, the arrival lookup in one exchange (no twin) |
Each pair differs in decision 2 only (the runner's preflight compares the environments). Setup: stage 4's -- the three-switch
network, the 400 GB disk store behind the cache server, Llama-3.1-8B at TP 2, B = 4, hiloc4800T3L, 2,000 requests an arm, 8
competing flows, 540 MB/s a worker on the quiet path, the drive guard and every stop of stage 4.

## 4. The schedule (`RLKV_T282_SCHEDULE=cpu`; the default schedule and every earlier session are untouched)
Ten phases of 200 requests: **q t q c q x q c q x** -- quiet, link steadily busy, quiet, CPU busy, quiet, link + CPU, quiet,
CPU busy, quiet, link + CPU. Quiet between the loaded phases, so each starts from a drained queue; the CPU phases are the
question and get four of the five loaded phases; one link-busy phase ties the session to lm_tz1 / lm_tz2. On-off phases are not
run.
- **c, CPU busy:** the CPU job above, 44 workers x 256 MB, started and stopped by the same driver; no traffic on the link.
- **x, link + CPU:** the letter t's traffic (8 flows on the middle link, steady) and the CPU job together (a new letter of the
  driver; the two are its own c and t).
- **The cores.** The job of the local run floats over all 48 cores. Here the cache server stands for another machine and is
  pinned to cores 44-47, so the job runs under `taskset -c 0-43` (`RLKV_T282_CPU_CORES`): 44 workers on 44 cores, none on the
  cache server's. The runner reads the cache server's own affinity and refuses a list that meets it. The traffic generator's
  clients (cores 40-43) and the twin's processes, the switches and the poller (not pinned) do share cores with the job.
- **Checks.** Before the first arm: the job's selftest on those cores; another user's process above half a CPU for 60 s stops
  the session with a hold (again before every arm), as in the local run; and, with no engine, the job and the link's traffic
  together for 15 s -- the box at least 85 % busy, the middle link at 600 MB/s or more, the twin and the cache server
  answering -- or no arm starts. In the arm (at every 300 requests and at the end, an arm that fails is ended and not
  banked): the local run's check of the job against the schedule (it started in the phases 3, 5, 7 and 9 and in no other, did
  not die, the box at least 85 % busy while it ran), the driver's worker count on every start, the box under 30 % busy on
  average while no job ran, and stage 3's checks of the link (traffic in the t and x phases and in no other, 600 MB/s there).

## 5. Readings (`tools/analysis/analyze_network_preload.py --fit-session <prefix>`; DESCRIBED: one session)
Per request by index, the paired 25-request block bootstrap of stage 4, by phase type -- quiet / steady busy / CPU busy /
link + CPU -- and the whole run; HELPS below -2 SE, LEVEL within, HURTS above.
- **h - p** and **i - q**, per phase type and whole run.
- Noise to read them against, measured: the paired SE of one session over a run was 0.16-0.33 s; in a loaded phase type about
  0.5 s; identical arms differed by up to 0.5 s over a run between sessions and by more than 1 s in the steady-busy phases.
- "With the CPU busy, deciding how much to fetch beats always fetching" **fails if** the difference in the CPU-busy phases is
  not below -2 SE, or if it reads HURTS in the link + CPU phases -- for h - p and for i - q separately. A difference inside
  1.0 s in one loaded phase type (twice the 0.5 s) is reported as within the noise of one session whatever its word.
- "It costs nothing against always fetching" **fails if** the whole-run difference reads HURTS.
- "A busy CPU makes a fetch cost something" (the premise) **fails if**, in p and q, a preloaded chunk's rate (bytes over time
  from the workers' lines) in the CPU-busy phases is not below its rate in the quiet phases by more than a tenth; and if the
  wait before admission does not grow there. Read by hand from the logs, described.
- The mechanism, described from the scheduler's lines: in the CPU-busy phases the rate i's gate used and its source, the
  chunks it kept of those asked; for h the same lines, expected at 540 MB/s from the quiet path (section 2).
- lm_tz1 / lm_tz2 (the same four arms, no CPU job) beside it for the quiet and steady-busy types: another day, not side by side.
With one session no word is a registered verdict. A reverse session (i q h p) is PROPOSED if the first shows a difference
outside its noise in a CPU phase type.

## 6. Disclosures
- **One session, one model, an emulated network on one machine.** Stage 4's limits stand.
- **The case does not predict a win** (section 2): the local lead is not shown to come from the CPU's load, and the twin's gate
  cannot see it in a CPU-only phase. The run tests the hypothesis; LEVEL would be reported as such.
- **The emulated machines share one CPU.** The job is kept off the cache server's cores, but the engine's own threads, pushed
  off the busy cores, can crowd onto them; the traffic generator, the switches, the twin and its poller share cores with the
  job. A CPU phase can therefore also slow the cache server's answers, thin the competing traffic or delay the twin's record
  (stale after 3 s: the flag then falls back to the host's own port). The checks above catch a starved link and a silent
  twin, not a slower cache server: its rate per phase is in the drive guard's file and is reported.
- **The job is the local run's, pinned.** There it floats over 48 cores; here it has 44. The engine is not pinned in either.
- **A phase is counted in completed requests**, so a CPU-busy phase lasts longer in time than a quiet one.
- **New on its first live run:** the driver's letter x, the job under taskset beside the network run, the check before the
  first arm, the reader's check of the job and its phase types.

## RESULT of the session (12-11 21:55; lm_uc1 forward, arms p, h; 2 of 2 runs banked, every effect check passed; the pair without the twin did not run)
Mean TTFT, s, and h - p per request by index (the 25-request block bootstrap); DESCRIBED, one session:

| phase type | p | h | h - p |
|---|---|---|---|
| quiet | 11.28 | 11.43 | +0.16 +- 0.13 LEVEL |
| link busy (one phase) | 23.26 | 24.95 | +1.68 +- 0.90 LEVEL |
| CPU busy | 40.77 | 41.04 | +0.27 +- 0.81 LEVEL |
| link + CPU | 41.68 | 38.20 | -3.48 +- 1.07 HELPS |
| whole run | 24.45 | 24.06 | -0.40 +- 0.34 LEVEL |

- **"With the CPU busy, deciding how much to fetch beats always fetching", the twin's pair: FAILS** as written (the CPU-busy phases
  are not below -2 SE). **"It costs nothing": STANDS.**
- **Where both the link and the CPU are busy h leads by 3.48 +- 1.07 s**, beyond the 1.0 s of one session's noise and in both such
  phases (-2.5, -4.5 s). There the twin reads the path busy, so h uses its own measured rate: it fetched 137 GB against p's 155.
  By the rule of section 5 a reverse session (h, p) is PROPOSED.
- **The premise stands, and by more than expected:** a preloaded chunk's rate falls from 310-370 MB/s in the quiet phases to 57-64
  with the CPU busy -- with the link FREE -- and the wait before admission grows from 8-15 s to 27-47 s.
- **The twin's blind spot, in both arms' decision 1:** in the CPU-busy phases the twin reads the path quiet (flag busy at 1 % of the
  hits with a remote part), so a remote load is priced at the constant 540 MB/s: 0.44 s predicted, 2.1 s measured (median; p90
  4.7 s; 181 / 187 loads), where recomputing a 3,328-token hit at the p of those phases (about 364 us) takes about 1.2 s. Pricing at
  the slower of the twin's quiet rate and the host's own fresh rate would see it. Not built.

## The second session, as registered (before any arm of it)
lm_uc2, reverse (h, then p), as section 5 proposes after lm_uc1; the same arms and schedule, the twin only. lm_uc1 chose the
reading, so lm_uc2 is read ALONE as its confirmation: "where the link and the CPU are both busy, deciding how much to fetch
beats always fetching" **fails if** h - p in lm_uc2's link + CPU phases is not below -2 SE. The pooled reading over both sessions
and the other phase types are described.

## RESULT of the second session (12-12 10:23; lm_uc2 reverse, h then p; 2 of 2 runs banked, every effect check passed)
lm_uc2 alone, h - p per request by index (the 25-request block bootstrap): whole run -0.98 +- 0.28; quiet +0.15 +- 0.10; link busy
(one phase) -2.63 +- 0.69; CPU busy +0.10 +- 0.35; **link + CPU -4.06 +- 0.91**. Mean TTFT: h 23.61, p 24.59 s.
- **The registered confirmation PASSES:** h - p in lm_uc2's link + CPU phases is below -2 SE (-4.06 +- 0.91), as in lm_uc1 (-3.48).
- Both sessions pooled (described): whole run -0.69 +- 0.23 (both sessions negative: -0.40, -0.98); link + CPU -3.77 +- 0.71
  (all four such phases negative: -2.5, -4.5, -5.8, -2.3); CPU busy alone +0.19 +- 0.46; quiet +0.15 +- 0.08.
- With the twin, deciding how much to fetch beats always fetching where the link and the CPU are both busy; where only the CPU is
  busy the twin reads the path quiet and both arms load at a price the busy CPU makes wrong (the next registration, T289).

## The third session, as registered (2026-12-17, before any arm of it): ours and the baselines on the same schedule
lm_wg1, forward: **eo l n so w a**, the schedule and setup of section 4, 2,000 requests an arm. Asked for by the user on 12-17: no
session on this schedule has run the decisions without the twin, always recompute or always load.

| arm | policy |
|---|---|
| eo | decision 1 + decision 2, both using the twin, on top of the host's own rate (T289) |
| l | decision 1 + decision 2 on the host's own measurements, no twin (T288) |
| n | always recompute (stage 3's n; named in this runner from 12-17) |
| so | decision 1 using the twin, on top of the host's own rate + always preload (T289) |
| w | decision 1 on its own loads + always preload, no twin (T288) |
| a | always load (LMCache as shipped) |

Readings, per request by index, the 25-request block bootstrap, whole run: HELPS below -2 SE, HURTS above +2 SE, LEVEL otherwise.
- **eo - l** (the twin's worth to both decisions), **eo - so** (decision 2 against always preload), **eo - n** and **eo - a** (the
  baselines); w only has l - w and so - w, described.
- "Both decisions using the twin are the best of the six" **fails if** any of eo - l, eo - so, eo - w, eo - n, eo - a is not below -2 SE.
  A lowest mean without that is reported as the lowest mean, not as the best.
- By phase type: described. All six arms are reported whatever they read; no arm is added, dropped or repeated on its result.
- Expected: eo - so LEVEL (lm_wd1 / lm_wd2: -0.31 +- 0.34); eo - l unknown, LEVEL likely (both time their own loads); n unknown: it
  spares the loads a busy CPU slows, and can lead in those phases.
- **Limits:** one session in one order, so a drift over the night is not separated from the policies; the tier drive is the T500 (the
  earlier sessions on this schedule ran on another drive), so no arm is compared with theirs. The offline estimate is not run.
- The drive guard's thresholds are its defaults. Step 29's second session (lm_wf2) was ended before its first arm to make room for this one.

## RESULT of the third session (12-17 23:30; lm_wg1 ended by the user after 2 of its 6 arms)
| phase type | eo | l | eo - l |
|---|---|---|---|
| quiet | 10.59 | 10.43 | +0.16 +- 0.17 |
| link busy (one phase) | 19.73 | 19.95 | -0.22 +- 1.09 |
| CPU busy | 37.72 | 31.59 | +6.13 +- 1.54 |
| link + CPU | 36.39 | 32.60 | +3.75 +- 1.00 |
| whole run | 22.09 | 20.04 | **+2.03 +- 0.48 HURTS** |

- **"Both decisions using the twin are the best of the six": FAILS** (eo - l is above +2 SE). n, so, w and a were not run: the user ended
  the session on this result.
- **Both arms missed one check:** the middle link's median in its busy phases was 596 (eo) and 563 MB/s (l), below 600. In the link-only
  phase it was 1,197 in both; the link + CPU phases pull the median down. After eo and before l had a result the user decided to keep a
  run whose only miss is this one, the same for every arm, and to name it. One request of l returned no token and is not in the means.
- **Why eo lost:** with the CPU busy the twin reads the link free, so eo priced the path as quiet: at the fastest own read of 30 s (median
  174 MB/s; l priced 23) and 50 ms of wait (l measured 2.4 s). It loaded 93 hits whole where l loaded 3, and a worker waited 273 s for
  such loads against 41. The earlier sessions' eo did the same (111 and 80 loads). The change that follows from it:
  `docs/notes/network_twin_or_own_flag_2026-12-17.md`.
