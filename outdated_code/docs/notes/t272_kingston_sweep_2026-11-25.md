# T272 (step 10 on the Kingston), registered 11-25 before any arm: a load sweep at two levels, Llama-3.1-8B, the current implementation

The user, 11-25: "since we're just waiting for the meeting on Monday, maybe we can run step 10 on kingston? ... keep in mind that we need
to use the latest version of the implementation" -> "yes, run the pilot first" -> "can we first start with 2-level plan and if it's not
enough, extend it into 4-level?". T258 (step 10 as registered 11-16, on the Crucial, held for a new SSD) stays as it is: on the Crucial
one writer already drops reads far below the break-even, so its levels 1-3 cannot differ. T272 is the same question on the Kingston.

## 1. The case (the pilot, 11-25, no engine; ~/rlkv_ops/kpilot1125)
- tools/cotenant_probe.py's writer (the co-tenant every runner uses; max rate, 100 GB footprint) x L beside reads in LMCache 0.5.4's
  pattern (13 chunk files of 16 MiB = one GPU's half of a 3,328-token Llama-3.1-8B hit, 4 threads, buffered, page cache dropped before
  each load), and lmcache_hook/rlkv_sched_rule.py's own devq_step on /proc/diskstats for nvme0n1. Medians:

  | other writers | read MB/s (p25) | loads below 270 MB/s | busy flag (5 ms) | read latency | write MB/s |
  |---|---|---|---|---|---|
  | 0 | 4,990 (4,737) | 0 % | 0 % | 0.15 ms | 0 |
  | 1 | 1,936 (667) | 0 % | 1 % | 1.2 ms | 2,357 |
  | 2 | 985 (695) | 0 % | 1 % | 0.9 ms | 2,477 |
  | 3 | 251 (202) | 57 % | 38 % | 3.7 ms | 3,299 |
  | 0 again | 3,034 (2,954) | 0 % | 0 % | 0.26 ms | 0 |

  No throttling in the 3-minute phases (T1 / T2 unchanged; 61 C peak). The break-even for Llama-3.1-8B is 64 KiB / 243 us = 270 MB/s.
- So 0-2 writers all keep loading far cheaper than recomputing; only 3 reach the break-even. Level 0 and level 4 put the drive on the
  two sides of it: the better FIXED policy should change between them.
- The Crucial-calibrated busy threshold (5 ms) reads the Kingston quiet 62 % of the time at 3 writers, where loads are already at the
  break-even: a per-drive constant is needed (section 2, K3). The engine's quiet loads on the Kingston (T254 / T257 logs, rS before
  the writer): 2,631-3,047 MB/s.

## 2. What runs
scripts/t272_kingston_sweep_llama31.sh -- T257's Kingston runner (the identity by serial, K2_ROOT and k2_clear, the free-space guard
with its 100 GB floor, the user's GO and a window, the fstrim after each clear, the 8 GB reference, the throttling stamps, the
parent-disk fix: all kept) with named changes (its header lists them):
- (K1) THE LEVEL, 0 or 4 other writers (T258's drivers, one directory and log each; writer 1 keeps T241's names). T241's writer: 430
  GB a start, not paced, at completions 250 and 750, fixed work. The free-space guard stops every writer.
- (K2) FIVE ARMS a level, forward order n a e x s: n always recompute (LMCACHE_MIN_RETRIEVE_TOKENS=8192), a always load (LMCache as
  shipped), e the offline estimate (after Mooncake), x decision 1, s decision 1 + decision 2's rate variant. THE CURRENT
  IMPLEMENTATION as T262 / T269 / T270 / T271 run it: the cheaper side channel (RLKV_SCHED_FAST_SPLIT) on e x s; quiet-drive pricing
  (RLKV_SCHED_DEVQ) and no probe on a busy drive (RLKV_SCHED_DEVQ_NOPROBE) on x s; the quiet-drive pay test (RLKV_PREFETCH_RR_DEVQ) on s.
- (K3) THE KINGSTON'S CONSTANTS: DEVQ on nvme0n1 (the parent disk), RLKV_SCHED_DEVQ_LAT_MS=2.5 (between the ~1 ms read at 1-2 writers,
  where loads still pay, and 3.7 ms at the break-even), RLKV_SCHED_DEVQ_RS_MBPS=2800 (the engine's quiet loads on the Kingston); the
  estimate's constants p 243 us (the model's, T245) and 2,800 MB/s. The code is the current code; only these per-drive constants differ
  from the Crucial runs (5 ms, 2,198 MB/s).
- (K4) SPACE on the system disk at level 4: LMCache's disk 100 GB a rank (T257: 200; the cache holds the most recent ~100 GB a rank, the
  same for every arm) and each writer's footprint 75 GB (T257: 100): 2 x 100 + 50 + 4 x 75 + the 100 GB floor = 650 GB, against 750 GB
  free on 11-25. An arm that does not fit is NOT RUN, said in the log, and not retried.
- (K5) TWO SESSIONS in opposite orders (the 11-17 rule), four level blocks: kz10 (forward, level 0), kz14 (forward, level 4), kz24
  (reverse, level 4), kz20 (reverse, level 0); arms lm_kz{10,14,24,20}v{n,a,e,x,s}_s16b4 -- 20 arms. The names are unused.
- Launcher scripts/gated_t272_launch.sh: held on logs/T272_GO; the GPU clock lock checked under load before the gate and before every
  block; the chain gate (full suite) with the responder; a window RLKV_T272_WINDOW (proposed: 2026-11-25 18:00 to 2026-11-27 18:00);
  it stops at a closed window, a hold or an alert; nothing after itself.

## 3. The bars (tools/t272_analysis.py, its docstring printed before any number)
- CHECKS per arm: the result stamped with the Kingston (drive; the serial the runner logged, 50026B7686498AE0); each kind's banners
  (n: min_retrieve_tokens 8192, no rule; a: no rule, no probe, no preload, min_retrieve_tokens 0; e: the rule, the offline estimate,
  the fast split, no quiet-drive pricing, no preload; x: the rule, the current rate, the fast split, quiet-drive pricing on nvme0n1 at
  2.5 ms, no probe on a busy drive, no preload; s: as x plus the rate rule and the quiet-drive pay, neither the drive gate nor the
  outcome gate, pinned bytes above 0 and at most 2 GB); at level 4 every one of the four writers passed T241's check (2 starts, each
  430 GB +-2 %, no overlap); at level 0 no writer log. An arm failing a check is NOT READ.
- PER LEVEL, pooled over the two sessions (+- the block-bootstrap SE over both sessions' 25-request blocks): the better FIXED policy (n
  or a, the lower pooled mean) and the best OTHER policy (n, a, e or x).
  - **Q1** decision 1 FOLLOWS the better fixed policy if x - better is not more than two standard errors above zero; BEHIND otherwise.
  - **Q2** the full system FOLLOWS the best other if s - best is not more than two standard errors above zero; BEHIND otherwise.
  - **CROSSOVER**: the better fixed policy at level 0, then at level 4 ("a then n" expected).
- TWO SESSIONS: a third only on a TECHNICAL trigger (an arm NOT READ; or a level whose sessions differ by more than their own noise on
  x - better or s - best, |d1 - d2| > 2 sqrt(se1^2 + se2^2)), reported to the user, never on who won.
- THROTTLING: every arm's T1 / T2 seconds are reported; a level where two arms of one session differ by more than 120 s in total or 60 s
  of T2 (T254's bar) carries a THROTTLE NOTE beside its verdicts -- described, not a trigger (T254's bar made T254 unreadable; the two
  sessions' opposite orders balance the heat drift instead).

## 4. Expected, written before the run
- Level 0: a the better fixed policy (about 95 %); Q1 FOLLOWS (about 85 %: x loads nearly every hit); Q2 FOLLOWS (about 80 %).
- Level 4: n the better fixed policy (about 70 %: the pilot's 3 writers sat at the break-even, 4 should be past it); Q1 FOLLOWS (about
  70 %); Q2 FOLLOWS (about 75 %). CROSSOVER "a then n" about 70 %.
- If level 4 reads "a then a" (loads still pay at 4 writers), the 4-level plan (0, 2, 3, 4 or more writers) is the next step, on the
  user's word.

## 5. Cost and risks
- 20 arms: about 38 minutes an arm at level 0 (the 20-minute cool-down + ~15 minutes of requests) and about 55 at level 4 (four writers
  write 3.4 TB an arm), plus the gate (~40 min) and the quiet waits: about 16 h.
- Writes to the Kingston (the system disk): about 34 TB from the writers + about 4 TB of LMCache's stores and the references, ~38 TB:
  about 2 % of its rated 2,000 TBW (19 % used on 11-25; 0 media errors; 112 error-log entries).
- RISKS: (a) the Kingston throttles over long writes (T254: 630-1,300 s an arm with one writer) -- recorded per arm, noted per level;
  (b) the system disk is everyone's: the free-space guard stops the arm below 100 GB free (logs/ARM_ALERT, logs/T272_HOLD); no other user
  was logged in on 11-25; (c) the cache cap (100 GB a rank) evicts the oldest stored prefixes -- the same for every arm.

## 6. Amendment 11-25 21:50, before any level-4 number was read: 120 GB a writer a start at level 4 (K6)
- What happened: session kz10 (level 0) banked its five arms, every check PASS (16:52-20:10). At level 4, arm lm_kz14vn's four writers
  each wrote 429 GB in about 1,690 s: together ~1.0 GB/s, the Kingston's sustained write rate once its cache is full (the pilot's
  2.4-3.3 GB/s were three-minute phases). A writer's first start (at completion 250) was still writing when completion 750 came, so no
  writer started twice and the arm failed T241's writer check (2 starts of 430 GB +-2 %) by construction: NOT BANKED. Every level-4 arm
  would have failed it the same way. logs/T272_HOLD was set at 21:42; arm lm_kz14va was stopped by hand at request 82, before its writers
  started (no bytes written for it). Only the writer checks were looked at; no level-4 TTFT was read.
- The user, 11-25 ~21:50, chose (of three options): "Cap 120 GB per start". So at level 4 each of the four writers writes **120 GB a
  writer a start** (480 GB together, about 8 minutes at ~1 GB/s), twice an arm at completions 250 and 750, still not paced, still fixed
  work; the writer check reads 2 x 120 GB +-2 % at level 4. The drive is saturated while the writers run, as registered; about 1 TB of
  writes an arm instead of 3.4 TB.
- Level 4 is re-run under new names: **lm_kz15** (forward) and **lm_kz25** (reverse). lm_kz14 is VOID and is not read. Level 0 is
  unchanged (lm_kz10 banked; lm_kz20, reverse, to come). The bars, the expectations and everything else stand.
- Cost now: 15 arms (kz15, kz25, kz20) after the gate, about 13 h; ETA Thu 11-26 about 12:00.

## 7. Result (11-26 10:53)
`results/notes/t272_result_2026-11-26.md`. Q1 and Q2 FOLLOW at both levels; the crossover came as expected (always load at level 0,
always recompute at level 4). The reader's TECHNICAL TRIGGER fired at both levels; the deep dive traces it to the Kingston's own
run-to-run speed (writer seconds 465-1,585 an arm at level 4; slow-read bursts with no writer at level 0). A third session is the user's call.
