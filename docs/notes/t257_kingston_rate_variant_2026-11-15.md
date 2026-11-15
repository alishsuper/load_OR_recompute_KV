# T257 (K3), registered 11-15 before any arm: the rate variant of decision 2 on the second SSD (the Kingston), Llama-3.1-8B

The user, 11-15 about 23:20, of T254's result on the Kingston: "oh but can we show the results if it was drive rate?" -- and "yes"
to queueing a four-policy Kingston session, HELD until the user gives a time window (the Kingston is the box's system disk; other
users may work on it on Monday). Built, not run; nothing is armed.

## 1. The case (from T254's logs; no engine time was used)
- T254 (session k8, one session, described -- TOO UNSTABLE TO READ by its own rules; results/notes/t254_result_2026-11-15.md): on
  the Kingston a preload still completes while the other job writes (q: 352 preloads at 474 MB/s in the writing phases, 249 at
  1,114 MB/s when quiet). Preloading every hit (q) ended 1.94 +- 0.36 s ahead of decision 1 (x); today's decision 2 (j: the drive
  gate at 500 ms and the outcome gate) ended 0.81 +- 0.27 s BEHIND q, having started 274 preloads in the writing phases.
- The 500 ms threshold and the 80 % outcome threshold were chosen on the Crucial (its wait: 20-200 ms quiet, above 1,000 ms beside
  the other job). On a faster drive they refuse preloads that would have paid.
- The rate variant (the throughput rule; arm s in T242 and T256) has no such threshold: a preload starts if decision 1 would load
  at the drive's current rate (it pays), if it fits in 0.8 x the request's predicted wait at that rate with the preloads already
  queued, and if it leaves the queued ones their deadlines.
- A replay of that arithmetic over the reads T254's arms made (`.venv_lmcache/bin/python ~/rlkv_ops/d2rate/replay.py ARM
  /home/alisher/RL_KV`, re-run 11-15 23:3x; rank 0; INDICATIVE -- the rule's own refusals would change the reads; saved in
  ~/rlkv_ops/t257/):

  | arm | phase | current rate D, median | preloads the arm started | the rule would start | refuse: does not pay |
  |---|---|---|---|---|---|
  | q (lm_k8vq) | quiet, before the first write | 2,699 MB/s | 108 | 93 | 14 (and 1 with no rate yet) |
  | q | the first write | 637 MB/s | 196 | 196 | 0 |
  | q | quiet, between the writes | 812 MB/s | 150 | 150 | 0 |
  | q | the second write | 310 MB/s | 180 | 128 | 52 |
  | q | the whole arm | | 634 | 567 of 634 | 66 |
  | j (lm_k8vj) | the whole arm | 2,671 / 539 / 851 / 234 MB/s | 519 | 466 of 519 | 53 (52 in the second write) |

  So on this drive the rule is expected to behave like q through the first write and to cut back only when the throttled drive
  falls to about 300 MB/s.

## 2. What runs
- T254's runner, drive, model, workload and other job, unchanged (scripts/t257_kingston_rate_variant_llama31.sh is that file with
  its own names): every Kingston guard is kept -- the identity by serial, the one scratch directory and its guarded clear, the
  free-space guard at 100 GB, the time window, the fstrim after each clear, the 8 GB reference before each arm, the throttling
  stamps before and after each arm.
- ONE named change, the arm list: x decision 1; q = x + the plain preload; j = x + the drive gate and the outcome gate, 2 GB pinned;
  s = x + the throughput rule, pinned share 0.5 (ENV_S as T242 and T256 run it). Forward order x q j s. Arms n, a and e are not run
  (T254 has them; the question here is among the preload policies), so this run does not carry the three baselines: it is a
  comparison of decision 2's versions, and it says so wherever it is shown.
- One session, lm_o2 (arms lm_o2vx_s16b4, lm_o2vq_s16b4, lm_o2vj_s16b4, lm_o2vs_s16b4; the name is unused in results, logs and
  every other registration). The throughput rule's preflight (kept from T241's runner) proves arm s's banner alone before any arm.
- Launcher scripts/gated_t257_launch.sh: nothing goes before it; it holds for logs/T257_GO (the user's word), needs
  RLKV_T257_WINDOW="YYYY-MM-DD HH:MM|YYYY-MM-DD HH:MM", 650 GB free on / and SMART critical warning 0, then a quiet box and the chain
  gate. It ends with its own marker and starts nothing.

## 3. The bars, the outcome, and what is expected
In tools/t257_analysis.py's docstring (the registration the reader prints). In short: R1, s - q not more than two standard errors
above zero; R2, s - j more than two below zero. RATE VARIANT KEEPS THE PRELOAD'S GAIN if both; LEVEL WITH THE CURRENT RULE if s - j
is inside two standard errors; BEHIND if s - j is more than two above; AHEAD OF THE CURRENT RULE, BEHIND THE PLAIN PRELOAD if R2
holds and R1 does not. TOO UNSTABLE TO READ by T254's rules, unchanged (the reference 1.5 x apart; a bar's pair throttled more than
120 s apart in total or 60 s of T2 apart; a missing stamp).

**This session is expected to be too unstable to read.** T254's was (throttled 628-1,298 s an arm with both GPUs at full load, the
reference write speed 1.56 x apart) and nothing about the drive has changed. Registered in advance: in that case the differences are
printed and not read as an outcome, and what is reported is the description -- per phase, the preloads of q, j and s and their MB/s,
the throughput rule's counters, and the pairs s - q, s - j and j - q with their standard errors, beside each arm's throttled
seconds and the other job's seconds a start. Expected by the author: readable about 20 %; s - q inside two standard errors about
60 %; s - j below zero about 65 %.

## 4. Cost and conditions
- About 3.5 h with the gate (four arms of about 45 minutes with the 20-minute cool-down, which this drive never ends early),
  both GPUs, about 3.4 TB of the other job's writes to the SYSTEM DISK (19 % wear), up to about 470 GB of scratch on / during an arm.
- The drive throttles under this run (68-73 C in T254) and the system disk is at full load during the other job's writes: every
  user on the box feels it. The window is the time they agreed to; the user gives it.
- A safety watch like T254's (~/rlkv_ops/t254/kingston_safety.sh) is started by hand beside it.

## 5. What this run is not
Not a registered result for the main table (one session, one drive that throttles unequally, no baselines). T253 remains the
registered test of the rate variant beside the heavy writer on the Crucial; T256 (a busy CPU) and T255 (more CPU memory) carry the
rate variant's first runs outside T242.

## 6. Amendment 11-16 ~06:25, before any arm: the cell order is REVERSE (s j q x)
- Why: T256 runs later than planned (its eight arms take about 55 minutes each; it ends about 07:20, not 06:00). The runner starts
  no arm with under 60 minutes left before the window's end (09:45), so a start at about 07:20 fits TWO arms (the gate, then two
  arms of the 20-minute cool-down plus about 27 minutes; the third is checked at about 09:05 with about 40 minutes left). In the
  forward order those two are x and q, which T254 already has, and both bars (s - q, s - j) need arm s: the session would answer
  nothing.
- Change: the session runs with the runner's own reverse switch (inherited from T254's runner; RLKV_T257_SESSIONS="llama31 o2
  reverse", set by ~/rlkv_ops/t257/chain2.sh, which replaced chain.sh at 06:03 while chain.sh was still waiting and had acted on
  nothing). The arms that fit are s, then j: the pair of bar R2 (s - j). R1 (s - q) is NOT READ unless q also runs. Nothing else
  changes: the window, the guards, the safety watch, no start if another user is logged in, T255 released after. The chain starts
  T257 only before 07:45 (both arms fit); later, T257 is not started and T255 is released at once.
- Caveat, stated in advance: s runs first, on a drive idle since 23:05; j second, after s's writes and a 20-minute cool-down. A
  position effect, if any, favours s. The session was already expected to be too unstable to read (section 3), and it is reported
  as the description registered there, with the order and this caveat beside every number.
