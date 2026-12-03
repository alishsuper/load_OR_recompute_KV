# T261 (BC3), registered 11-16 before any arm: the busy CPU with decision 2's pay test fixed, Llama-3.1-8B

The user, 11-16 ~16:05, after T260: "let's fix it asap, we can hold off other tasks until we get a good correct results on busy CPU cause
it's quite important task". T258 (the load sweep) was held before its first arm; T255 and T252 stay held. Built in ~/rlkv_wt/t261 (branch
t261_d2_quiet_pay).

## 1. The case (from T260's logs and the earlier rate-variant runs; no engine time was used)
- T260 (one session, the busy CPU with the CPU fix): R1 DECISION 1 HOLDS (x - a +0.07 +- 0.19 s); R2 BEHIND: s - h +0.76 +- 0.25 s on
  the whole run, +1.52 +- 0.41 on the busy requests, -0.00 +- 0.02 on the quiet ones. On the busy requests s started 233 preloads where h
  started 425 (T256's s: 416).
- The cause, from the counters: the rate rule refused 190 preloads as NOT PAYING (T256: 11). Its pay test asks whether the preload's drive
  time, bytes / (k x D), is under the prefill it saves, 0.9 x p x tokens. With the CPU busy, D (a preload's end-to-end rate) stays near
  390 MB/s (median of 116 samples, both runs) while the drive itself is quiet; T260's cheaper scheduler code lowered p (the decision lines'
  median 278 -> 247 us), so the bar rose (b / (0.9 p): ~386 -> ~468 MB/s) above D.
- Those preloads would have finished in time: of the 454 candidates on T260's busy requests (RLKV-PF lines: the hit and the predicted wait
  at arrival), all 454 fit 0.8 x the predicted wait at 390 MB/s (the wait's median 26.1 s, p10 8.7 s; the read's median 1.12 s, max 2.24 s);
  of the 344 on the quiet requests, all 344.
- On the busy SSD the same pay test is what holds the rate variant back, and it must stay: in every rate-variant arm beside the other job
  writing (T240 l8 / z8, T242 k5 / m5 / t4, T257 o2) every refusal was the pay test's (336-356 an arm on the Crucial, 304 on the Kingston)
  and the fit test refused none. Replacing the pay test by "only the part of the read beyond the wait" would start those preloads into a
  busy drive; that is not done.

## 2. The change (lmcache_hook/rlkv_prefetch.py, T261; tests/test_prefetch_quiet_drive_pay.py) -- one switch, off by default
**RLKV_PREFETCH_RR_DEVQ=1**: the engine core sends the scheduler's drive flag (T260 B: the drive's own read latency, quiet below 5 ms a
read for 3 s, busy at once above) in the preload's lookup id ("|q=1" / "|q=0", after "|p="). On q=1 the worker's PAY test prices the bytes
at max(D, the quiet drive's rate, RLKV_SCHED_DEVQ_RS_MBPS = 2,198 MB/s); the fit and headroom tests keep D. On q=0, or with no flag (the
scheduler's DEVQ off), exactly as before. Banner: "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE". Counters: pf_rr_q_quiet, pf_rr_q_busy,
pf_rr_pay_repriced (refused at D, paid at the quiet rate).
By the calibration (T260's registration, logs/tier_await.csv: 19-30 ms a read while the other job wrote, 0.2-0.9 ms with the CPU job on)
the flag stays busy while a writer runs, so the busy-SSD behaviour above is unchanged by construction; T259 / step 15 measure it.

## 3. What runs
T260's runner, setting, other job, checks and other-user look, unchanged (scripts/t261_busy_cpu_d2_llama31.sh), with ONE named change in
the arm list and one switch: four arms, forward order -- **a** always load, **h** always load + preload (CachedAttention-style; the fast
split), **x** decision 1 (the fast split + the quiet-drive pricing), **s** decision 1 + decision 2's rate variant (the same + T261's
quiet-drive pay). n and e are not run: their code is untouched and T260 measured them today (n 25.57 s, e 19.90 s); they are shown beside,
not read. One session lm_b3 (names unused); launcher scripts/gated_t261_launch.sh, held on logs/T261_GO, after T260's marker (armed by hand once T258's held
launcher has exited); it starts nothing after itself.

## 4. The bars (tools/t261_analysis.py's docstring is the registration the reader prints)
- **R2, the rate variant against CachedAttention-style (T260's bar)**: BEHIND if s - h is more than two standard errors above zero on the
  whole run or on the busy requests; AHEAD if more than two below zero on the whole run (and not BEHIND); LEVEL otherwise.
- **R1, decision 1**: HOLDS if x - a is not more than two standard errors above zero on the whole run and on the busy requests; LOSES
  otherwise (a is the better fixed policy: T260 a 19.79 s, n 25.57 s).
- **NOT READ**: T256's and T260's checks; the switches not as registered; in s, fewer than 80 % of the busy decisions with the drive read as
  quiet, or no preload repriced by the quiet-drive pay.

## 5. Expected, written before the run
s starts on the busy requests about as many preloads as h (T260: 425) and its pay refusals fall from 190 to near 0. R2: LEVEL about 70 %,
AHEAD about 10 %, BEHIND about 20 % (h never checks the fit; s still does, at D -- by the replay every candidate fits). R1: HOLDS about 75 %.

## 6. Cost and limits
About 4.3 h with the gate (four arms of about 54 minutes), both GPUs, 44 of 48 CPUs loaded during two stretches of every arm (the runner
looks for another user's CPU use before every arm). One session, one model. The busy-SSD side of the change is not tested here.
