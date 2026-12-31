# Stand-ins for the two closest policies, in the December setting (T293) -- REGISTRATION

**Status: BINDING (2026-12-31; the user's go of 12-31 for one session of the two arms with ours as the same-day control). No arm had run when this line was written.**
One session, lm_si1 forward (s, h, q), read as the sections below say.

Words: *the prefetch* is the read of a waiting request's SSD part into CPU memory before its admission (older notes and the code
call it the preload); *load or recompute* is the choice made at admission; *ours* is both together, each with its checks. The
repository's code and older notes number the two choices; this note does not.

## 1. The question
The two works closest to ours (WicketKV and Cascade v2, `docs/RELATED_WORK.md`) have no public code. Replayed on our saved logs
(12-31, no GPU time), each makes the choices of an arm we have already run:

| the policy | at arrival | at admission | our arm with the same choices |
|---|---|---|---|
| Cascade-style | prefetches every hit (its budget covers the whole hit at every TTFT target we tried, down to 2 s) | loads at least 98 % of the hits with a part on the SSD (its speeds are fixed before the run) | **h**: always load + prefetch |
| WicketKV-style, tight TTFT target | prefetches every hit | differs from our rule on 0.1 to 4.6 % of all requests | **q**: load or recompute (ours) + prefetch without checks |

Both arms ran in November only, where the other job on the SSD wrote to it. In the December setting (the T500 as the tier drive,
the other SSD job reads with 128 threads) neither has a run. **In the December setting, does either stand-in lead ours -- over the
whole run, or in the phases where both other jobs are busy?**

## 2. The case (from logs; every number re-read at its source on 12-31)
- **November, the same model and request set, two sessions** (`lm_dw1`, `lm_dw2`; paired by request, +- the block-bootstrap
  standard error): h - s over the run **+15.74 +- 2.64 / +16.08 +- 2.63 s** (SSD busy +51.0 / +50.5, both busy +25.7 / +27.2);
  q - s over the run **+1.24 +- 0.53 / +1.08 +- 0.41 s** (SSD busy +1.81 / +1.85, both busy +3.50 / +2.47). Ours led both.
- **December, the 12-25 session** (`lm_k16`): ours 20.70 s over the run, always load 30.98, the offline estimate 30.04, never load
  24.88. Always load - ours: whole +10.29 +- 2.31, SSD busy +50.24 +- 3.53, **both busy -2.90 +- 0.57**. In the both-busy phases the
  drive gave about 300 MB/s to a load while our rule kept the 67 to 150 MB/s it had read at the start of the busy spell, and so
  recomputed hits that were cheaper to load (3 of 351 hits with an SSD part loaded there).
- **Why h may lead there too:** it loads every hit, as always load does, and its prefetch moves part of the read before admission.
  **Why q is open there:** its choice at admission is ours, with the same kept reading; but its unchecked prefetch keeps reading
  the drive through the busy spell, and every read is a fresh sample for the rule.
- **Ours on different December days** (five sessions of s: `lm_cn1`, `lm_cn2`, `lm_k16`, `lm_jr1`, `lm_jr2`): 20.06 to 20.70 s over
  the run; the largest difference between two of them is 0.64 s over the run, 0.29 quiet, 0.57 SSD busy, 0.36 CPU busy and
  2.59 s both busy. So a baseline of another day can be read against today's arms only loosely, and only if today's s is in range.

## 3. What changes (no hook change: every switch exists)
The runner is the sweep's (`experiments/client_count_sweep/run_client_count_sweep.sh`, T290) at its 16-client level with named
changes only (`experiments/closest_policies_stand_ins/run_stand_ins_december.sh`, T293-1 to T293-5): the level is fixed; the arm
list is s h q; the checks before the session prove each arm's switches on its final environment; a per-arm check
(`t293_arm_check`) reads the arm's kind from its server log at every check point of the run and at its end; names. The sweep's
runner already builds h and q with the December switches (the fast split on both; the quiet-drive pricing and no probe on a busy
drive on q); its arm list did not run them.

## 4. Arms, session and bars
| arm | what | environment |
|---|---|---|
| `lm_si1vs_s16b4` | both decisions (ours): the sweep's arm s, unchanged -- **the same-day control** | `ENV_S` |
| `lm_si1vh_s16b4` | always load + prefetch: every hit loaded at admission (`RLKV_SCHED_COIN=1.0`), the plain prefetch at arrival, half of the 4 GB tier for prefetched chunks | `ENV_H` |
| `lm_si1vq_s16b4` | load or recompute (ours) + the plain prefetch at arrival with no check, the same half of the tier | `ENV_Q` |

Setting: Llama-3.1-8B, TP 2, request set hiloc4800T3L, 2,000 requests an arm, up to 16 clients (`stoch_a_w16`), B = 4, ten phases
of 200 requests `q s c b q c s q b q` (quiet, SSD busy, CPU busy, both busy), the T500, the reading SSD-busy job, CPU tier 4 GB a
worker. One session, forward order (s, h, q), held by `logs/T293_GO`. Never load, always load and the offline estimate are **not**
re-run: they are the 12-25 session's (`lm_k16`).

**Bars, fixed here from the noise between sessions** (`tools/analysis/analyze_stand_ins_december.py --noise` reprints them):
- A same-session difference (h - s, q - s) is AHEAD / LEVEL / BEHIND at the larger of two standard errors (25-request block
  bootstrap) and the arm's run-to-run floor. The floor is the larger of the sweep's floor for that kind of pair and the arm's own
  difference between its two November sessions:

  | floor, s | whole | quiet | SSD busy | CPU busy | both busy | from |
  |---|---|---|---|---|---|---|
  | h | 0.80 | 0.20 | 2.20 | 0.75 | 2.20 | the sweep's floor for a pair with always load; CPU busy from h `lm_dw1` - `lm_dw2` (-0.71) |
  | q | 0.25 | 0.25 | 0.60 | 0.30 | 1.60 | the sweep's floor for ours; quiet, SSD busy, both busy from q `lm_dw1` - `lm_dw2` (-0.22, -0.60, +1.56) |

- The day-to-day range of s (the largest of the ten differences above, rounded up): whole 0.65, quiet 0.30, SSD busy 0.60,
  CPU busy 0.40, both busy 2.60 s.

## 5. Readings
An arm is NOT READ if its server log does not show its registered switches, if the other jobs did not follow the schedule, or if
it did not serve 2,000 requests (the effect gate and the arm verdict). A reading is RUNNING while one of its arms is missing.

- **S0 the control.** s today - s of 12-25, paired by request. WITHIN if the whole-run difference is inside the day-to-day range
  (0.65 s); otherwise THE DAY DIFFERS, and the three baselines of 12-25 are not compared with today's arms. S1 to S4 are
  same-session readings and stand either way.
- **S1 over the whole run, ours is not behind always load + prefetch** (h - s). **Fails if** h is AHEAD.
- **S2 over the whole run, ours is not behind load or recompute + prefetch without checks** (q - s). **Fails if** q is AHEAD.
- **S3 where both other jobs are busy, always load + prefetch leads ours** (h - s in the both-busy phases), as always load did on
  12-25. SEEN if h is AHEAD. **Fails if** h is LEVEL or BEHIND there (NOT SEEN).
- **S4 where both other jobs are busy, q - s:** described, with its word. No prediction.
- Described beside them: each arm's mean TTFT per phase kind, the engine's wait in the queue and time after it, the classes
  decided at admission, the prefetch counts; and, if S0 reads WITHIN, each of today's arms against the three baselines of 12-25.

## 6. Expected
S1 and S2 hold: h pays for loading from the busy SSD in the two SSD-busy phases (always load lost 50 s a request there on 12-25),
and q's unchecked prefetch costs it about a second over the run as in November. S3 is seen: h leads ours by one to four seconds in
the both-busy phases. S4 is open. If S3 is seen, the result supports the fix tested on saved logs on 12-31 (a kept SSD speed that
expires); if S1 or S2 fails, the write-up's claim against the closest policies has to be narrowed to what holds.

## 7. Limits
One session and one model: a difference near its bar is a tie. h and q are our arms with the two policies' choices, not the
authors' systems: their own constants, their eviction and their code are not reproduced. The three baselines are of another day.
The both-busy phases are 400 of 2,000 requests, and their run-to-run range is the widest (2.6 s for ours).

## 8. Result (2026-12-31, 23:29; session `lm_si1`, three arms, each PASS at its effect gate and its arm verdict)
Read by `tools/analysis/analyze_stand_ins_december.py --session lm_si1`. Mean TTFT in s; a difference is the stand-in minus ours.

| arm | whole | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|
| s both decisions (ours), the same-day control | 19.91 | 10.27 | 21.21 | 21.74 | 36.08 |
| h always load + prefetch | 26.28 | 10.19 | 57.64 | 21.80 | 31.57 |
| h - s | +6.37 +- 1.92 BEHIND | -0.07 +- 0.33 LEVEL | +36.43 +- 4.36 BEHIND | +0.06 +- 0.60 LEVEL | -4.50 +- 0.68 AHEAD |
| q load or recompute (ours) + prefetch without checks | 20.61 | 9.94 | 31.68 | 21.30 | 30.18 |
| q - s | +0.69 +- 0.84 LEVEL | -0.33 +- 0.25 LEVEL | +10.47 +- 2.57 BEHIND | -0.45 +- 0.31 LEVEL | -5.90 +- 0.86 AHEAD |

- **S0 THE DAY DIFFERS.** Ours today minus ours of 12-25: -0.79 +- 0.20 s over the run against a range of 0.65 s (quiet and
  SSD busy within their ranges; CPU busy -0.78 +- 0.22 and both busy -3.10 +- 0.64 outside). The three baselines of 12-25 are
  therefore not compared with today's arms.
- **S1 HOLDS.** h is 6.37 +- 1.92 s behind ours over the run.
- **S2 HOLDS.** q is level with ours over the run (+0.69 +- 0.84 s).
- **S3 SEEN.** Where both other jobs are busy h leads ours by 4.50 +- 0.68 s (bar 2.20 s).
- **S4 AHEAD.** Where both other jobs are busy q leads ours by 5.90 +- 0.86 s.

Described beside them. Of the 372 first decisions in the both-busy phases, ours served 86 from CPU memory, loaded 32 and
recomputed 254; q, with the same choice at admission, served 272 from CPU memory, loaded 20 and recomputed 80: its prefetch
had moved the hit before admission (over the run q started 1,445 prefetches, ours 923). The SSD speed our rule keeps from the
start of a busy spell (section 2) is the likely cause on both sides of ours, the choice at admission and the check before a
prefetch; the prefetch counts per phase were not read. In the SSD-busy phases the same unchecked prefetch costs q 10.47 s a
request (108 served from CPU memory, 230 recomputed, against 24 and 314 for ours), and loading every hit costs h 36.43 s. One
session, one model, one order of arms: section 7 applies.
