# The sweep over how busy the SSD is (T294) -- REGISTRATION

**Status: BINDING (2027-01-01; task 3 of the plan of 12-28, run under the user's standing go of 12-23 for the plan's tasks). No arm had run when this line was written.**
Three sessions, one a level of the other job on the SSD. The first is `lm_sl064`; the level of each next one is given by the
rule of section 4 from the sessions read before it. Read as the sections below say.

Words: *load or recompute* is the choice made at admission for a hit that has a part on the SSD; *the prefetch* is the read of a
waiting request's SSD part into CPU memory before its admission; *ours* is both together, each with its checks. *The reading job*
is the other job of the SSD-busy phases (`tools/cotenants/read_cotenant.py`: random 1 MiB direct reads from 64 GB of its own); *a
level* is the number of its threads. The repository's code and older notes number the two choices; this note does not.

## 1. The question
Every changing-load run since 12-16 had one strength of the other job on the SSD: 128 reading threads in the phases s and b.
Beside it a load from the SSD is slower than recomputing; with no other job a load is faster. **At which strength of the other
job does loading stop paying against recomputing, and does load-or-recompute switch from loading to recomputing there?**

## 2. The case (from logs; every number re-read at its source on 12-31)
- **128 threads, the 12-25 session (`lm_k16`), SSD-busy phases:** always load 71.35 s, the offline estimate 66.12, never load
  21.08, ours 21.10. Always load - never load **+50.27 +- 3.30 s**. A load got 114 MB/s there (quartiles 87-149: the read speed
  the offline estimate's arm measured on its 342 hits with a part on the SSD) while recomputing cost 306 us a token, so a load
  paid only above 214 MB/s (the 65,536 bytes of a token on one worker over the price). Ours loaded 1 % of its 320 such hits.
- **No other job, the same session, quiet phases:** always load - never load **-5.28 +- 0.65 s**. Loading pays.
- **Between the two, one point exists already.** In the both-busy phases of the same session the CPU job slows the reading job:
  a load got 295 MB/s (quartiles 277-312) against a break-even of 239 MB/s, and always load - never load was **-3.57 +- 0.41 s**.
  Loading paid. Ours loaded 1 % of its 352 hits there and was 2.90 +- 0.53 s behind always load: its rule kept the low speed it
  had read at the start of the busy spell (`docs/notes/closest_policies_stand_ins_2026-12-31.md`, section 2).
- So the crossing lies between a load at about 114 MB/s and one at about 295 MB/s, near the break-even of 214 to 239 MB/s. No
  run has its SSD-busy phases there.
- **The level check without the GPU (12-31, 23:30 to 23:59; no engine).** A worker's part of a hit -- 13 files of 16 MiB, read
  with 4 threads, dropped from the page cache before each read -- repeated for 60 s beside the reading job at each level, as in
  the calibration of 12-16 (`docs/notes/ssd_busy_by_reads_2026-12-16.md`, section 2); then the same with two workers reading at
  once, as the two GPU workers of a run do. MB/s of one worker, median (p10-p90):

| reading threads | one worker alone | two workers at once | of those, under 213 MB/s | the job moves, MB/s | the drive's mean read, ms |
|---|---|---|---|---|---|
| none | 4,790 (4,668-4,919) | 3,037 (2,969-3,154) | 0 % | 0 | 0.3 |
| 4 | | 1,116 (1,096-1,131) | 0 % | 4,758 | 0.7 |
| 8 | | 595 (586-602) | 0 % | 5,182 | 1.4 |
| 16 | 428 (419-437) | 435 (417-444) | 0 % | 4,563 | 2.9 |
| 32 | 413 (279-431) | 396 (260-434) | 3 % | 4,634 | 6.0 |
| 48 | 409 (229-431) | 351 (195-433) | 14 % | 4,690 | 9.3 |
| 64 | 281 (154-424) | 286 (150-429) | 28 % | 4,731 | 12.5 |
| 80 | 221 (110-405) | | | | |
| 96 | 189 (84-422) | 262 (91-423) | 36 % | 4,791 | 19.1 |
| 112 | 191 (95-422) | | | | |
| 128 | 178 (68-428) | 205 (74-426) | 54 % | 4,839 | 25.7 |

  The reading job takes the whole drive at every level; more threads lengthen the queue. A load's speed falls steeply up to 16
  threads; from 32 threads up a growing share of the loads drops to 70-150 MB/s while the rest stay near 425, so the medians of
  the upper rows are not sharp. The reading job alone moves 4,605 to 4,612 MB/s at 32, 64 and 96 threads (its own start check
  wants 3,000).
- **The check orders the levels; it does not place the crossing.** In a run a load got about half of what the check gives at
  the same level: at 128 threads 114 MB/s on 12-25 and 99 MB/s on 12-31 (always load + prefetch, session `lm_si1`) against 205
  here; the cause was not looked for. If that factor holds at every level the crossing lies near 16 threads; if a run gets the
  check's speed, near 96 to 128. The levels are therefore not fixed in advance: section 4.

## 3. What changes (no hook change: every switch exists)
The runner is the client-count sweep's (`experiments/client_count_sweep/run_client_count_sweep.sh`, T290) with named changes only
(`experiments/ssd_level_sweep/run_ssd_level_sweep.sh`, T294-1 to T294-4): the number of clients is fixed at 16; the fourth word is
the reading job's threads, exported as `RLKV_COTENANT_READ_THREADS` (T290 refused every value but 128); the arm list is s e a n;
names. The other-job driver (`tools/cotenants/cotenant_schedule.sh`) already starts the reading job with that number of threads,
and the schedule check (`tools/analysis/analyze_changing_load_pilot.py`), called at every check point of an arm and at its end,
already compares the driver's start line with it. The reader is `tools/analysis/analyze_ssd_level_sweep.py`.

**One change to that check: the reading job's lowest rate follows the level.** The check wants at least 3,000 MB/s in every
start of the reading job, a floor set on 12-16 for 128 threads. Beside the CPU job the reading job is slower with fewer threads
(01-01, 00:04 to 00:14, no engine, the CPU job at 44 workers): 4,424 MB/s at 128 threads, 4,141 at 64, 3,509 at 32, 3,248 at 16,
3,505 at 8 and 2,605 at 4; in a run it is about a tenth lower (3,867 to 3,992 MB/s in the both-busy phases of 12-31 at 128
threads). At 32 threads or fewer the old floor would have refused arms whose other jobs ran as registered. The check now reads the
floor from `RLKV_COTENANT_READ_MIN_MBPS` (unset: 3,000, as before), and the runner exports the level's: 3,000 at 128 threads,
2,800 at 64 to 112, 2,200 at 8 to 48, 1,700 at 4 -- 0.68 of the measured rate, as 3,000 is of 4,424, the levels between taking
the lower one. In the same test a worker's load beside both jobs got 247 MB/s at 128 threads (a run: 241 to 295), 284 at 64,
305 at 32 and 319 at 16: where both other jobs are busy loading is expected to pay at every level.

## 4. Arms, sessions and bars
| arm | what | environment |
|---|---|---|
| `lm_sl<level>vs_s16b4` | both decisions (ours) | `ENV_S` |
| `lm_sl<level>ve_s16b4` | the offline estimate: load or recompute from the speeds measured before the run (2,733 MB/s, 243 us a token) | `ENV_E` |
| `lm_sl<level>va_s16b4` | always load (LMCache as shipped) | `ENV_A` |
| `lm_sl<level>vn_s16b4` | never load | `ENV_N` |

Setting: Llama-3.1-8B, TP 2, request set hiloc4800T3L, 2,000 requests an arm, up to 16 clients (`stoch_a_w16`), B = 4, ten phases
of 200 requests `q s c b q c s q b q` (quiet, SSD busy, CPU busy, both busy), the T500 (its quiet read rate 2,733 MB/s, counted
busy at 5 ms a read), CPU tier 4 GB a worker, the CPU job of 44 workers. A session is forward (s, e, a, n), is named
`lm_sl<threads in three digits>`, is held by `logs/T294_GO` and is started as `RLKV_T294_SESSIONS="llama31 sl064 forward 64"`.

**The levels: three sessions, by one rule.** The bracket is [the highest level where recomputing does not pay; the lowest level
where it pays], read by L1 below. It starts as [0, 128]: with no reading job loading pays (the quiet phases), and at 128 threads
recomputing pays (the 12-25 session `lm_k16`, which is **not** re-run: it is shown beside the sweep's levels as another day and
never pooled with them). **Each session runs at the middle of the bracket on the grid 16, 32, ..., 112 threads:** the first at
64; the second at 32 if recomputing pays at 64, at 96 otherwise; the third at 16, 48, 80 or 112 in the same way. A level read
as LEVEL counts as "recomputing does not pay". After three sessions the bracket is one grid step wide. A session that is NOT
READ is repeated (a letter after its suffix) before the next level is chosen. The reader prints the next level by this rule
(`next_level`). A fourth session, or a level under 16 threads (the runner takes 4 and 8), needs the user's word.

The arm "load or recompute alone" of the 12-25 session is not part of the sweep.

**Bars.** A difference between two arms of one session is AHEAD / LEVEL / BEHIND at the larger of two standard errors (25-request
block bootstrap) and the run-to-run floor of that kind of pair, as in the client-count sweep
(`docs/notes/client_count_sweep_2026-12-23.md`, section 4):

| floor, s | whole | quiet | SSD busy | CPU busy | both busy | from |
|---|---|---|---|---|---|---|
| ours against never load | 0.25 | 0.10 | 0.40 | 0.30 | 1.30 | the largest same-arm difference between `lm_cn1` and `lm_cn2`, rounded up |
| a pair with always load or the offline estimate | 0.80 | 0.20 | 2.20 | 0.30 | 2.20 | the two November sessions of those arms (`lm_dw1`, `lm_dw2`) |

## 5. Readings
An arm is NOT READ if its server log does not show its registered switches, if the other jobs did not follow the schedule, if the
reading job ran with another number of threads than the session's level, or if it did not serve 2,000 requests (the effect gate
and the arm verdict). A reading is RUNNING while one of its arms is missing. Per level:

- **L1 which choice pays while the SSD is busy:** always load - never load in the SSD-busy phases. LOADING PAYS (always load
  AHEAD), LEVEL, or RECOMPUTING PAYS (always load BEHIND). No bar to fail: this is the measurement the sweep is for, and it
  chooses the next level.
- **L2 ours follows the better baseline while the SSD is busy:** ours against the fastest of never load, always load and the
  offline estimate in the SSD-busy phases. FOLLOWS unless ours is BEHIND it. **fails if** ours is BEHIND.
- **L3 the rule's choice agrees with L1:** the share of its hits with a part on the SSD that ours loaded in the SSD-busy phases.
  AGREES if it is at least half where loading pays, at most half where recomputing pays, and either where L1 is LEVEL.
  **fails if** it DISAGREES.
- **L4 ours follows the best baseline over the whole run:** FOLLOWS unless ours is BEHIND the fastest of the three.
  **fails if** ours is BEHIND.
- Over the levels, described, with the 128-thread session beside: per level the speed a load got and the break-even (the offline
  estimate's arm measures both), each arm's TTFT in the SSD-busy phases, and **the crossing** -- between the highest level where
  recomputing does not pay and the lowest where it does.
- Described beside them: the both-busy phases at each level (the CPU job changes what the reading job does there), and the SSD
  speed the rule held against the speed a load got.

## 6. Expected
At 64 threads recomputing pays (a run's load at about half of the check's 286 MB/s is under the break-even), so the second
session is at 32 threads; which way 32 falls is open. Where recomputing pays ours recomputes and follows never load, as at 128
threads: L2, L3 and L4 hold there. **The reading most at risk is L3 (and with it L2) at a level where loading pays only
narrowly:** from 32 threads up a part of the loads is several times slower than the rest, the rule keeps the SSD speed of its
last load until it loads again, and one slow load can therefore hold it at recomputing while loading pays -- the limit seen in
the both-busy phases of 12-25 and 12-31. If L3 fails at such a level, that is this limit at a second place, and it supports the
fix replayed on saved logs on 12-31 (a kept SSD speed that expires). If L2 or L4 fails where recomputing pays clearly, the claim
that ours follows the better choice has to be narrowed to what holds.

## 7. Limits
One model, one request set and one session a level: a difference near its bar is a tie, and the floors come from other sessions.
The cells of a session run in one order; in the December pairs of sessions a later run of a prefetching arm was 0.1 to 0.2 s
faster than an earlier one, which is small against the bars of the SSD-busy phases. The level is the number of threads of one
kind of other job (random 1 MiB direct reads) that takes the whole drive at every level; a job that takes a part of the drive,
or one that writes, is not tested. The levels after the first depend on what the sessions before them read: a wrong L1 word
sends the next session to the other half, and the 128-thread end of the bracket is of another day. The SSD-busy phases are 400
of 2,000 requests.

## 8. Result (2027-01-01, 21:52; sessions `lm_sl064`, `lm_sl032`, `lm_sl016`; 12 arms, each PASS at its effect gate and its arm verdict)
Read by `tools/analysis/analyze_ssd_level_sweep.py`. Mean TTFT in s over 2,000 requests an arm; a difference is the first arm minus the
second, paired by request, with its standard error. The 128-thread rows are the session of 12-25 (`lm_k16`), another day.

While the SSD is busy (the reading job alone):

| reading threads | session | a load got, MB/s | a load pays above, MB/s | always load | offline estimate | never load | ours | always load - never load | L1 | ours loaded |
|---|---|---|---|---|---|---|---|---|---|---|
| 16 (01-01) | `lm_sl016` | 380 | 235 | 18.73 | 18.70 | 20.98 | 14.00 | -2.25 +- 0.26 | LOADING PAYS | 100 % of 138 |
| 32 (01-01) | `lm_sl032` | 263 | 221 | 25.64 | 25.44 | 21.06 | 19.94 | +4.59 +- 0.49 | RECOMPUTING PAYS | 1 % of 316 |
| 64 (01-01) | `lm_sl064` | 146 | 225 | 40.32 | 41.72 | 21.01 | 20.49 | +19.31 +- 1.46 | RECOMPUTING PAYS | 1 % of 316 |
| 128 (12-25) | `lm_k16` | 114 | 214 | 71.35 | 66.12 | 21.08 | 21.10 | +50.27 +- 3.30 | RECOMPUTING PAYS | 1 % of 320 |

The whole run:

| reading threads | always load | offline estimate | never load | ours | ours - the fastest baseline | that baseline | always load - never load |
|---|---|---|---|---|---|---|---|
| 16 (01-01) | 19.45 | 19.46 | 24.13 | 17.13 | -2.32 +- 0.23 | always load | -4.68 +- 0.31 |
| 32 (01-01) | 20.86 | 21.04 | 24.20 | 18.29 | -2.57 +- 0.24 | always load | -3.34 +- 0.49 |
| 64 (01-01) | 24.11 | 24.56 | 24.25 | 19.10 | -5.00 +- 0.79 | always load | -0.15 +- 1.04 |
| 128 (12-25) | 30.98 | 30.04 | 24.88 | 20.70 | -4.17 +- 0.46 | never load | +6.12 +- 2.31 |

- **L1, which choice pays while the SSD is busy.** 64 threads RECOMPUTING PAYS (+19.31 +- 1.46 s); 32 threads RECOMPUTING PAYS (+4.59 +- 0.49 s); 16 threads LOADING PAYS (-2.25 +- 0.26 s).
- **L2, ours against the fastest baseline while the SSD is busy.** 64 threads FOLLOWS (-0.52 +- 0.20 s against never load); 32 threads FOLLOWS (-1.11 +- 0.50 s against never load); 16 threads FOLLOWS (-4.70 +- 0.26 s against the offline estimate).
- **L3, the rule's choice against L1.** 64 threads AGREES (ours loaded 1 % of the hits with a part on the SSD); 32 threads AGREES (ours loaded 1 % of the hits with a part on the SSD); 16 threads AGREES (ours loaded 100 % of the hits with a part on the SSD).
- **L4, ours against the fastest baseline over the whole run.** 64 threads FOLLOWS (-5.00 +- 0.79 s against always load); 32 threads FOLLOWS (-2.57 +- 0.24 s against always load); 16 threads FOLLOWS (-2.32 +- 0.23 s against always load).
- **The crossing.** Recomputing does not pay at 16 reading threads and pays from 32 on. No further session by the registered rule: the 3 registered sessions are read: the crossing lies between 16 and 32 threads.

- **Where our rule switches.** Our rule counts the SSD as busy when a read of the tier drive takes 5 ms or more (section 4). In the
  SSD-busy phases of our arm a read took 3.29 ms at 16 threads (every sample under 5 ms), 6.43 ms at 32 (2 % under 5 ms) and
  13.46 ms at 64 (none). At 16 threads the rule therefore held the drive's quiet rate, 2,733 MB/s, and loaded every hit with a part
  on the SSD; at 32 and 64 it held a measured rate (216 and 114 MB/s, each under the rate where a load pays) and recomputed. Both
  choices agree with L1. At 16 threads the held rate is about seven times what a load got there (380 MB/s): the choice is right, the
  number is too high.
- **What this does not show.** No level between 16 and 32 threads was run, so where in that range loading stops paying, and
  whether the 5 ms limit lies on the same side of it, is open. At 32 threads a load got 263 MB/s, above the 221 MB/s where a load
  pays by its bytes alone, and always load is still 4.59 s behind never load there: the bytes alone do not explain that level (the
  reader's break-even column counts nothing else). One session a level; the 128-thread row is of another day.
