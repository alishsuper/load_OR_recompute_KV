# T127 -- T118 session 2 of 3: the scheduler-side rule against LMCache as shipped and against K=4096, both models, two loads (banked 2026-09-27)

Runner `scripts/t118_sched_rule.sh <phase> z2` (T118's runner verbatim, suffix z2), launched by `scripts/gated_t127_launch.sh`
Sat 09-26 22:40 after the chain gate passed alone (22:54); Llama half 23:21-04:39, Qwen half 05:05-07:20; `=== T127 FINISHED
(worst runner exit 0) ===`. Ten arms, every effect gate PASS, no Errno 28, no VOID, the tree clean at every arm's stamp.
Read with `tools/t118_analysis.py lm_z2 --phase {llama,qwen}` (the corrected reader of 09-25). Session 1 is
`results/notes/t118_llama_2026-09-25.md` and `t118_qwen_2026-09-25.md`.

**Both halves VALID.** Llama: (a) and (b) MET again, the same sign and the same place as session 1; (c) and (d) NOT MET again.
Qwen: a tie again to within tens of milliseconds; (d) MET again (the CPU tier is on the read path at TP=1); (b) and (c) NOT MET.

## Llama-2, against the registration

* **(a) MET** -- rule - K=4096: anchor -799 ms mean (P50 +19, P95 -6,335); deep waiting -3,634 ms (P50 -1,717, P95 -10,142).
  Against LMCache as shipped: -3,557 ms at the anchor load, -17,378 ms under deep waiting. Session 1 read -498 / -3,787 (vs
  shipped -3.1 s / -17.3 s). Two sessions, one sign at both loads; the mean gain under deep waiting agrees to 4 %.
* **(b) MET** -- V split by decision class at the anchor load: the requests the rule acted on gained +563.5 s over 555 requests,
  the 9 it did not act on lost 8.6 s. Under deep waiting +2,242.6 s over 549 acted, -45.5 s over 15 unacted. The gain sits where
  the rule acts, as in session 1.
* **(c) NOT MET** -- the worst decision end to end 38.75 ms against the 10 ms bar (session 1: 26 ms); the mean decision cost
  stays in the low milliseconds (rule_max 8.1 / 17.5 ms, side-channel round trip max 16.2 / 21.2 ms). The prefill cost the
  rule read was 299 / 308 us per token, below the registered 341-427 band (session 1: 267-317) -- the estimator's level is
  stable across sessions and the band, not the estimator, is what the registration got wrong.
* **(d) NOT MET** -- CPU reads: shipped 0 / 0, K 26 / 26, the rule 130 / 143 (session 1: 0 / 26 / 143-130). The CPU counter
  moves only where a wrap is installed; on Llama at TP=2 with the disk backend the CPU tier is essentially not on the read path.
* Decision mix: anchor 558 decisions = 541 recompute / 8 cpu-cut / 9 load-all (13 ties); deep waiting 562 = 538 / 9 / 15
  (66 ties). Session 1: 546 = 546 / 8 / 10 (44 ties) and 538 / 8 / 16 (18 ties).

## Qwen2.5-7B, against the registration

* **(a) MET** -- rule - shipped: anchor +9 ms mean (P50 +30, P95 +0); deep waiting +20 ms (P50 +138, P95 +444). Session 1:
  +6 / +1. A tie within the registered +/-300 in both sessions; the rule costs something on the P50 under deep waiting.
* **(b) NOT MET** -- the acted requests (the 202 / 194 loads the rule cut to their CPU prefix) gained -4.6 s / -0.4 s in total,
  i.e. nothing; the unacted 570 moved +4.6 s / +20.9 s. On Qwen the rule's action is inert and its footprint is the externality.
* **(c) NOT MET** -- worst decision 31.0 ms (session 1: 31 ms); rule_max 13.6 / 21.8 ms; p read 372 / 356 us per token
  (inside the 150-700 band).
* **(d) MET** -- CPU reads 3,257-3,296 on EVERY Qwen arm, shipped included (session 1: 3,129-3,283). At TP=1 with one 400 GB
  disk, 0.5.4 fetches CPU-resident chunks through the wrapped read path. Two sessions, the same count to within 5 %.
* Decision mix: anchor 771 decisions = 0 recompute / 202 cpu-cut / 569 load-all; deep waiting 729 = 0 / 194 / 535. No ties.
  The rule never recomputed a Qwen hit: with p ~360 us/token and an 8 GB/s tier the load wins every time on this model.

## Across the two sessions (what session 3, T129, has to show)

| Llama, rule - K=4096 | session 1 (T118) | session 2 (T127) |
|---|---|---|
| anchor load, mean / P50 / P95 | -498 / +39 / -3,563 ms | -799 / +19 / -6,335 ms |
| deep waiting, mean / P50 / P95 | -3,787 / -2,278 / -11,247 ms | -3,634 / -1,717 / -10,142 ms |
| worst decision end to end | 26 ms | 38.75 ms |
| p read by the rule (us/token) | 267-317 | 299-308 |

| Qwen, rule - shipped | session 1 | session 2 |
|---|---|---|
| anchor / deep waiting, mean | +6 / +1 ms | +9 / +20 ms |
| CPU cuts | 203 / 193 | 202 / 194 |
| CPU reads per arm (all arms) | 3,129-3,283 | 3,257-3,296 |

T129 (session 3, suffix z3) runs next on the same launcher pattern. The across-sessions bar registered for T129: the sign of
(a) agrees on Llama at both loads in 3/3, and the mean of the three rule - K differences is negative under deep waiting. The
(c) bar (10 ms on the max) has now failed twice on both models and is the registration's error, not a defect to fix in the
run: the deliverable is the measured distribution (mean low milliseconds, max 26-39 ms), as the professors asked -- never
"free".

## Log: how this session ran

* 09-25 14:15 first launch; 14:29 the chain gate REFUSED on `tests.test_engine_start_watchdog…INSIDE_the_deadline` -- a
  6-second subprocess test that ran while T128's accidentally started suite ran beside it (the watchdog starts any listed
  launcher whose marker is unwritten). The module passes alone (7 OK). The session that would have relaunched died at ~14:30;
  the alert kept the watchdog from restarting anything; the box idled 32 h. Relaunched 09-26 22:40; refused log kept as
  `logs/t127_launch.log.refused_0925_1429`. Lessons in memory and in the T129/T128 launchers (marker waits).
* Cool-downs: 20 min to <= 48 C before every arm (one started at 49 C after the floor). Llama arms 65 min, Qwen arms 37 min.
* Queue-only commits inside cool-downs (01:52, 05:59), the tree clean at every arm's start.

## The analysis block, Llama (tools/t118_analysis.py lm_z2 --phase llama)
```
validity: VALID -- every arm banked with hits, timers on, joins intact, the rule acting only where named
  prediction (a): MET -- s8b4: rule - K=4096 mean -799 ms, P50 +19, P95 -6,335; s32b4: rule - K=4096 mean -3,634 ms, P50 -1,717, P95 -10,142
  prediction (b): MET -- s8b4: gain on acted +563.5 s over 555 req, loss on unacted +8.6 s over 9 req [all: n=9 mean -952 ms, cpu: n=8 mean +1,918 ms, recompute: n=547 mean +1,002 ms]; s32b4: gain on acted +2,242.6 s over 549 req, loss on unacted -45.5 s over 15 req [all: n=15 mean +3,035 ms, cpu: n=9 mean +3,994 ms, recompute: n=540 mean +4,086 ms]  (judged at the anchor load; the deep load is re
  prediction (c): NOT MET -- worst decision end to end 38.75 ms against 10; p read {'z2lz_s8b4': 299, 'z2lz_s32b4': 308} against 341-427
  prediction (d): NOT MET -- CPU reads z2l0_s8b4=0, z2l0_s32b4=0, z2lk_s8b4=26, z2lk_s32b4=26, z2lz_s8b4=130, z2lz_s32b4=143

arms banked: 6 of 6
  arm         family                  load                                n_ok  TTFT mean    P50    P95 | decisions  rec  cpu  all  tie  miss | p_us  rule_max  rtt_max (ms) | worker dec  fin | CPU reads
  l0_s8b4     LMCache as shipped      8 offered / B=4 (the anchor load)     999    11,156 12,240 18,905 |         0    0    0    0    0     0 |    0     0.00     0.00 |          0    0 | 0
  l0_s32b4    LMCache as shipped      32 offered / B=4 (deep waiting)      1000    59,476 67,100 83,924 |         0    0    0    0    0     0 |    0     0.00     0.00 |          0    0 | 0
  lk_s8b4     K=4096                  8 offered / B=4 (the anchor load)    1000     8,398  8,949 16,368 |         0    0    0    0    0     0 |    0     0.00     0.00 |          0    0 | 26
  lk_s32b4    K=4096                  32 offered / B=4 (deep waiting)       998    45,732 51,057 63,112 |         0    0    0    0    0     0 |    0     0.00     0.00 |          0    0 | 26
  lz_s8b4     the scheduler-side rule 8 offered / B=4 (the anchor load)    1000     7,599  8,968 10,034 |       558  541    8    9   13     0 |  299     8.07    16.18 |          0    9 | 130
  lz_s32b4    the scheduler-side rule 32 offered / B=4 (deep waiting)      1000    42,098 49,341 52,970 |       562  538    9   15   66     0 |  308    17.54    21.21 |          0   15 | 143
```

## The analysis block, Qwen (tools/t118_analysis.py lm_z2 --phase qwen)
```
validity: VALID -- every arm banked with hits, timers on, joins intact, the rule acting only where named
  prediction (a): MET -- s8b4: rule - LMCache as shipped mean +9 ms, P50 +30, P95 +0; s32b4: rule - LMCache as shipped mean +20 ms, P50 +138, P95 +444
  prediction (b): NOT MET -- s8b4: gain on acted -4.6 s over 203 req, loss on unacted +4.6 s over 570 req [all: n=570 mean -8 ms, cpu: n=203 mean -23 ms]; s32b4: gain on acted -0.4 s over 203 req, loss on unacted +20.9 s over 570 req [all: n=570 mean -37 ms, cpu: n=203 mean -2 ms]  (judged at the anchor load; the deep load is reported)
  prediction (c): NOT MET -- worst decision end to end 31.00 ms against 10; p read {'z2qz_s8b4': 372, 'z2qz_s32b4': 356} against 150-700
  prediction (d): MET -- CPU reads z2q0_s8b4=3,259, z2q0_s32b4=3,285, z2qz_s8b4=3,257, z2qz_s32b4=3,296

arms banked: 4 of 4
  arm         family                  load                                n_ok  TTFT mean    P50    P95 | decisions  rec  cpu  all  tie  miss | p_us  rule_max  rtt_max (ms) | worker dec  fin | CPU reads
  q0_s8b4     LMCache as shipped      8 offered / B=4 (the anchor load)    1000     3,644  3,705  7,422 |         0    0    0    0    0     0 |    0     0.00     0.00 |          0    0 | 3,259
  q0_s32b4    LMCache as shipped      32 offered / B=4 (deep waiting)       998    20,472 20,428 36,622 |         0    0    0    0    0     0 |    0     0.00     0.00 |          0    0 | 3,285
  qz_s8b4     the scheduler-side rule 8 offered / B=4 (the anchor load)     999     3,653  3,735  7,423 |       771    0  202  569    0     0 |  372    13.63     6.95 |          0  581 | 3,257
  qz_s32b4    the scheduler-side rule 32 offered / B=4 (deep waiting)      1000    20,492 20,566 37,067 |       729    0  194  535    0     0 |  356    21.76     9.24 |          0  577 | 3,296
```
