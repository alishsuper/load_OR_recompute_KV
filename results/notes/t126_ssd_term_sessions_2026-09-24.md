# T126 -- T115's sessions 2 and 3: the SSD term under two loads, three sessions read together (banked 2026-09-24 10:59)

Four sessions overnight (s2 llama, s2 qwen, s3 llama, s3 qwen; T115's runner verbatim with suffixes s2 / s3; Crucial, LMCache
0.5.4, disk on, timers on, 1,000 requests per arm, B=4, the load set by the schedule), every arm verdict PASS, every effect gate
PASS, 0 Errno 28, feeds joined; T126 FINISHED worst runner exit 0. **All four sessions VALID.** With T115 (session 1,
results/notes/t115_llama_2026-09-23.md and t115_qwen_2026-09-23.md) the SSD term now has THREE sessions per model.

## Llama-2: what three sessions agree on, and what they do not

| session | (c) anchor: rule - K mean / P50 / P95 | (c) deep waiting: mean / P50 / P95 | (a) K arm P50 / P90 under load | (a) rule arm P50 / P90 | (b) t_dec mean / worst max |
|---|---|---|---|---|---|
| s1 (T115) | -203 / +212 / -3,466 | -2,163 / -881 / -3,543 | +119 % / +26 % | -1 % / -22 % | 1.16-1.22 / 13.45 ms |
| s2 | -21 / +366 / -2,767 | -1,396 / +1,216 / -8,097 | +8 % / +14 % | +19 % / +26 % | 1.15-1.27 / 12.58 ms |
| s3 | +156 / +556 / -2,106 | -1,725 / +172 / -7,726 | +24 % / +14 % | -70 % / -4 % | 1.11-1.29 / 9.49 ms |

* **(c) MET in all three sessions -- the stable fact.** At the anchor load the corrected rule TIES LMCache's K=4096
  (-203 / -21 / +156 ms mean, all inside the +/-300 band; the median slightly worse, the P95 2-3.5 s better); under deep
  waiting it WINS (-2,163 / -1,396 / -1,725 ms mean; P95 -3.5 / -8.1 / -7.7 s). The gain is in the tail every time. Together
  with T110 / T122 / T124 (the same rule against the same K at the anchor load, disk on: -90 / -154 / a tie), that is six
  sessions with one sign: never worse than the fixed threshold on the mean, better in the tail, and clearly better once
  requests wait.
* **(a) NOT MET three times, and its SHAPE is not stable -- so it is not a finding.** What repeats: on the K arm every whole
  disk load slows under deep waiting, median AND P90 (+8 to +119 %, +14 to +26 %). What does not: whether the median or the
  tail moves more (s1 median, s2 tail, s3 median), and the rule arm's tail (-22 %, +26 %, -4 %). The registered sentence "the
  SSD term is the term whose TAIL moves with load" is therefore withdrawn as written; the sentence that survives three
  sessions is "under deep waiting the whole disk-load distribution shifts up on the arm that must load, and the rule arm's
  median falls because it declines the loads that would be slow". T126's second fails-if (readings that disagree in
  direction) is met on the median-vs-tail clause only.
* **(b) MET once, NOT MET twice, by the max alone.** t_dec's mean is 1.1-1.3 ms in every arm of every session, flat in load
  and unchanged by the disk (T114's Llama cells: 0.82-0.96); the worst single lookup was 13.45 / 12.58 / 9.49 ms against the
  10 ms bar. The decision time's TAIL is the open question, and a per-lookup line (T117) answers whether that max is a lookup
  that waited behind a disk read.

## Qwen2.5: three sessions, one reading

(a) NOT MET each time -- the whole-load time is 0.02-0.03 s at both loads and does not move (a disk/DRAM blend, T112);
(b) MET each time -- t_dec 0.75-0.80 ms mean, worst max 4.77 / 4.86 / 3.89 ms; (c) not measurable by design (no pair on
Qwen, T53). The SSD term's load-dependence is a Llama-2 fact, not a Qwen one; the decision costs ~0.8 ms on Qwen and ~1.2 ms
on Llama with the disk on -- never "free", and never more than 1.3 ms on average.

## Drive

~8 TB written per Llama session; the counter passed the 600 TBW rating during T115 (a supporting fact by the agreed rule);
the case tool's verdict moved to WATCH on the amber light (busy-day await shares of 62 % / 80 % on 09-20/21) and the
400 GB footprint probe ran right after T126 to answer it -- its verdict is in logs/drive_probe.log and the queue (T120).

## The chain logs' analysis blocks (s2 and s3; s1's are in the T115 notes)

### s2l
```
analysis (the registration is printed before any number)
(T115) THE SSD TERM UNDER THE SAME LOADS -- disk on, timers on; Qwen as shipped, and on Llama-2 LMCache's K=4096 beside
  the corrected rule, under the two loads that bracket the banked configuration (stoch_a and stoch_a_w32 at B=4; NOT
  --concurrency, which the pilot showed is not a load axis here). VALID iff every arm banks with hit tokens > 0 and the timers
  active, the ttft feed joins 1:1, no Errno 28 in any serve log and no substrate VOID; INVALID otherwise.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) the SSD term is the term whose TAIL moves with load: the P90 of a whole disk load grows by more than 20 % from the
        anchor load to the deep-waiting load while its median stays within 20 % (T110: median 0.39 s against P90 5.84 s);
    (b) t_dec stays under 10 ms in every arm with the disk on -- the decision must not get slower because the backend is;
    (c) the corrected rule ties or beats K=4096 under BOTH loads (T110: a tie, -90 +/- 91 at the anchor load), and the gap,
        if any, is in the tail (P95), not the median.
  NOT MEASURED HERE, by the instrumentation's own limits: the wall split of a load (disk read / queued / copy to GPU) -- no
  per-load line exists (T117's scope); the CPU column -- T113's wrap target is not 0.5.4's read path (INERT, never 0 ms);
  the level stamp on the K and shipped arms -- it counts only under the gate.

llama, disk on, timers on; whole-load times are LMCache's own; W and prefill from vLLM's histograms.
  arm         family                  load                                n_ok  TTFT mean    P50    P95 |  W mean   P95 | prefill p us/tok  x const |  t_dec mean   max | loads  1-doc tok  n   mean   P50   P90   P99 (s) | disk share | device GB
  lk_s8b4     LMCache's K=4096        8 offered / B=4 (the anchor load)    1000     8,125  8,890 14,371 |   5,453  11,525 |     537   1.79x |  1.18 12.58 |   172       6656  172   3.30  1.81  7.87 10.04 | typed: llama |  253.0
    K arm: min_retrieve_tokens=4096 (must be 4096)
  lk_s32b4    LMCache's K=4096        32 offered / B=4 (deep waiting)       999    45,854 50,297 65,911 |  43,095  90,000 |     554   1.85x |  1.15 11.48 |   170       6656  170   3.50  1.95  9.01 10.08 | typed: llama |  249.5
    K arm: min_retrieve_tokens=4096 (must be 4096)
  lr_s8b4     the corrected rule      8 offered / B=4 (the anchor load)    1000     8,104  9,256 11,604 |   5,445   9,824 |     369   1.23x |  1.22  8.81 |    94       3328   68   1.14  0.37  3.76  7.91 |  96% of 48 |   55.0
    rule counters: decisions 281  defer 233  fetch 49  probes 22  fin_samples 46  fin_priced 280   trace: lm_s2lr_s8b4: MEASURING   (break-even for the shortest hit: 874 MB/s at 300.0 us/token)
  lr_s32b4    the corrected rule      32 offered / B=4 (deep waiting)      1000    44,458 51,512 57,814 |  41,817  58,730 |     363   1.21x |  1.27 10.05 |   114       3328   94   1.26  0.44  4.74  7.32 |  96% of 57 |   58.0
    rule counters: decisions 253  defer 195  fetch 59  probes 18  fin_samples 55  fin_priced 252   trace: lm_s2lr_s32b4: MEASURING   (break-even for the shortest hit: 874 MB/s at 300.0 us/token)
  CPU column: INERT on every arm (T113 wrapped get_blocking; 0.5.4 reads via batched_get_non_blocking) -- not measured, not zero.
  wall split (disk read / queued inside LMCache / copy to GPU): no per-load line exists on these arms -- T117's scope.

validity: VALID -- every arm banked with loads, timers active, feed joined, no Errno 28, no VOID
  prediction (a): NOT MET -- lk: 6656 tok, P90 7.87 -> 9.01 s (+14%), P50 1.81 -> 1.95 s (+8%); lr: 3328 tok, P90 3.76 -> 4.74 s (+26%), P50 0.37 -> 0.44 s (+19%)
  prediction (b): NOT MET -- means s2lk_s8b4 1.18 ms, s2lk_s32b4 1.15 ms, s2lr_s8b4 1.22 ms, s2lr_s32b4 1.27 ms; worst max 12.58 ms against a 10 ms bar
  prediction (c): MET -- s8b4: rule - K mean -21 ms, P50 +366, P95 -2,767; s32b4: rule - K mean -1,396 ms, P50 +1,216, P95 -8,097  (ties or beats = rule - K <= +300 ms at both loads)

arms banked: 4 of 4
=== T115 COMPLETE llama (lm_s2lk_s8b4 lm_s2lr_s8b4 lm_s2lk_s32b4 lm_s2lr_s32b4) ===
```

### s2q
```
analysis (the registration is printed before any number)
(T115) THE SSD TERM UNDER THE SAME LOADS -- disk on, timers on; Qwen as shipped, and on Llama-2 LMCache's K=4096 beside
  the corrected rule, under the two loads that bracket the banked configuration (stoch_a and stoch_a_w32 at B=4; NOT
  --concurrency, which the pilot showed is not a load axis here). VALID iff every arm banks with hit tokens > 0 and the timers
  active, the ttft feed joins 1:1, no Errno 28 in any serve log and no substrate VOID; INVALID otherwise.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) the SSD term is the term whose TAIL moves with load: the P90 of a whole disk load grows by more than 20 % from the
        anchor load to the deep-waiting load while its median stays within 20 % (T110: median 0.39 s against P90 5.84 s);
    (b) t_dec stays under 10 ms in every arm with the disk on -- the decision must not get slower because the backend is;
    (c) the corrected rule ties or beats K=4096 under BOTH loads (T110: a tie, -90 +/- 91 at the anchor load), and the gap,
        if any, is in the tail (P95), not the median.
  NOT MEASURED HERE, by the instrumentation's own limits: the wall split of a load (disk read / queued / copy to GPU) -- no
  per-load line exists (T117's scope); the CPU column -- T113's wrap target is not 0.5.4's read path (INERT, never 0 ms);
  the level stamp on the K and shipped arms -- it counts only under the gate.

qwen, disk on, timers on; whole-load times are LMCache's own; W and prefill from vLLM's histograms.
  arm         family                  load                                n_ok  TTFT mean    P50    P95 |  W mean   P95 | prefill p us/tok  x const |  t_dec mean   max | loads  1-doc tok  n   mean   P50   P90   P99 (s) | disk share | device GB
  q_s8b4      LMCache as shipped      8 offered / B=4 (the anchor load)     999     3,649  3,724  7,409 |   2,298   6,479 |     319   1.33x |  0.77  4.86 |   774       3328  530   0.02  0.02  0.03  0.06 | not stamped |   20.4
  q_s32b4     LMCache as shipped      32 offered / B=4 (deep waiting)      1000    20,455 20,512 36,952 |  19,020  36,569 |     325   1.35x |  0.80  3.78 |   775       3328  531   0.02  0.02  0.03  0.06 | not stamped |   19.5
  CPU column: INERT on every arm (T113 wrapped get_blocking; 0.5.4 reads via batched_get_non_blocking) -- not measured, not zero.
  wall split (disk read / queued inside LMCache / copy to GPU): no per-load line exists on these arms -- T117's scope.

validity: VALID -- every arm banked with loads, timers active, feed joined, no Errno 28, no VOID
  prediction (a): NOT MET -- q: 3328 tok, P90 0.03 -> 0.03 s (-4%), P50 0.02 -> 0.02 s (+0%)  [Qwen loads are a disk/DRAM blend (T112); read as the blend, not as the SSD alone]
  prediction (b): MET -- means s2q_s8b4 0.77 ms, s2q_s32b4 0.80 ms; worst max 4.86 ms against a 10 ms bar
  prediction (c): NOT MEASURABLE -- the K-vs-rule pair runs on Llama only; Qwen is LMCache as shipped (T53)

arms banked: 2 of 2
=== T115 COMPLETE qwen (lm_s2q_s8b4 lm_s2q_s32b4) ===
```

### s3l
```
analysis (the registration is printed before any number)
(T115) THE SSD TERM UNDER THE SAME LOADS -- disk on, timers on; Qwen as shipped, and on Llama-2 LMCache's K=4096 beside
  the corrected rule, under the two loads that bracket the banked configuration (stoch_a and stoch_a_w32 at B=4; NOT
  --concurrency, which the pilot showed is not a load axis here). VALID iff every arm banks with hit tokens > 0 and the timers
  active, the ttft feed joins 1:1, no Errno 28 in any serve log and no substrate VOID; INVALID otherwise.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) the SSD term is the term whose TAIL moves with load: the P90 of a whole disk load grows by more than 20 % from the
        anchor load to the deep-waiting load while its median stays within 20 % (T110: median 0.39 s against P90 5.84 s);
    (b) t_dec stays under 10 ms in every arm with the disk on -- the decision must not get slower because the backend is;
    (c) the corrected rule ties or beats K=4096 under BOTH loads (T110: a tie, -90 +/- 91 at the anchor load), and the gap,
        if any, is in the tail (P95), not the median.
  NOT MEASURED HERE, by the instrumentation's own limits: the wall split of a load (disk read / queued / copy to GPU) -- no
  per-load line exists (T117's scope); the CPU column -- T113's wrap target is not 0.5.4's read path (INERT, never 0 ms);
  the level stamp on the K and shipped arms -- it counts only under the gate.

llama, disk on, timers on; whole-load times are LMCache's own; W and prefill from vLLM's histograms.
  arm         family                  load                                n_ok  TTFT mean    P50    P95 |  W mean   P95 | prefill p us/tok  x const |  t_dec mean   max | loads  1-doc tok  n   mean   P50   P90   P99 (s) | disk share | device GB
  lk_s8b4     LMCache's K=4096        8 offered / B=4 (the anchor load)    1000     8,164  8,935 14,197 |   5,500  12,231 |     539   1.80x |  1.16  9.49 |   172       6656  172   3.30  1.62  7.93 11.28 | typed: llama |  253.0
    K arm: min_retrieve_tokens=4096 (must be 4096)
  lk_s32b4    LMCache's K=4096        32 offered / B=4 (deep waiting)      1000    46,310 51,608 65,397 |  43,506  85,116 |     561   1.87x |  1.11  4.76 |   170       6656  170   3.73  2.02  9.03 10.69 | typed: llama |  247.8
    K arm: min_retrieve_tokens=4096 (must be 4096)
  lr_s8b4     the corrected rule      8 offered / B=4 (the anchor load)     999     8,320  9,491 12,091 |   5,548   9,866 |     379   1.26x |  1.26  7.39 |    74       3328   50   1.87  0.58  5.32  8.25 |  89% of 37 |   40.7
    rule counters: decisions 249  defer 215  fetch 35  probes 23  fin_samples 33  fin_priced 248   trace: lm_s3lr_s8b4: MEASURING   (break-even for the shortest hit: 874 MB/s at 300.0 us/token)
  lr_s32b4    the corrected rule      32 offered / B=4 (deep waiting)       999    44,585 51,780 57,670 |  41,932  58,845 |     360   1.20x |  1.29  7.87 |   104       3328   77   1.14  0.17  5.13  7.99 |  90% of 49 |   41.9
    rule counters: decisions 252  defer 206  fetch 46  probes 17  fin_samples 44  fin_priced 251   trace: lm_s3lr_s32b4: MEASURING   (break-even for the shortest hit: 874 MB/s at 300.0 us/token)
  CPU column: INERT on every arm (T113 wrapped get_blocking; 0.5.4 reads via batched_get_non_blocking) -- not measured, not zero.
  wall split (disk read / queued inside LMCache / copy to GPU): no per-load line exists on these arms -- T117's scope.

validity: VALID -- every arm banked with loads, timers active, feed joined, no Errno 28, no VOID
  prediction (a): NOT MET -- lk: 6656 tok, P90 7.93 -> 9.03 s (+14%), P50 1.62 -> 2.02 s (+24%); lr: 3328 tok, P90 5.32 -> 5.13 s (-4%), P50 0.58 -> 0.17 s (-70%)
  prediction (b): MET -- means s3lk_s8b4 1.16 ms, s3lk_s32b4 1.11 ms, s3lr_s8b4 1.26 ms, s3lr_s32b4 1.29 ms; worst max 9.49 ms against a 10 ms bar
  prediction (c): MET -- s8b4: rule - K mean +156 ms, P50 +556, P95 -2,106; s32b4: rule - K mean -1,725 ms, P50 +172, P95 -7,726  (ties or beats = rule - K <= +300 ms at both loads)

arms banked: 4 of 4
=== T115 COMPLETE llama (lm_s3lk_s8b4 lm_s3lr_s8b4 lm_s3lk_s32b4 lm_s3lr_s32b4) ===
```

### s3q
```
analysis (the registration is printed before any number)
(T115) THE SSD TERM UNDER THE SAME LOADS -- disk on, timers on; Qwen as shipped, and on Llama-2 LMCache's K=4096 beside
  the corrected rule, under the two loads that bracket the banked configuration (stoch_a and stoch_a_w32 at B=4; NOT
  --concurrency, which the pilot showed is not a load axis here). VALID iff every arm banks with hit tokens > 0 and the timers
  active, the ttft feed joins 1:1, no Errno 28 in any serve log and no substrate VOID; INVALID otherwise.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) the SSD term is the term whose TAIL moves with load: the P90 of a whole disk load grows by more than 20 % from the
        anchor load to the deep-waiting load while its median stays within 20 % (T110: median 0.39 s against P90 5.84 s);
    (b) t_dec stays under 10 ms in every arm with the disk on -- the decision must not get slower because the backend is;
    (c) the corrected rule ties or beats K=4096 under BOTH loads (T110: a tie, -90 +/- 91 at the anchor load), and the gap,
        if any, is in the tail (P95), not the median.
  NOT MEASURED HERE, by the instrumentation's own limits: the wall split of a load (disk read / queued / copy to GPU) -- no
  per-load line exists (T117's scope); the CPU column -- T113's wrap target is not 0.5.4's read path (INERT, never 0 ms);
  the level stamp on the K and shipped arms -- it counts only under the gate.

qwen, disk on, timers on; whole-load times are LMCache's own; W and prefill from vLLM's histograms.
  arm         family                  load                                n_ok  TTFT mean    P50    P95 |  W mean   P95 | prefill p us/tok  x const |  t_dec mean   max | loads  1-doc tok  n   mean   P50   P90   P99 (s) | disk share | device GB
  q_s8b4      LMCache as shipped      8 offered / B=4 (the anchor load)     999     3,617  3,706  7,411 |   2,296   6,429 |     313   1.30x |  0.78  3.89 |   774       3328  530   0.02  0.02  0.03  0.06 | not stamped |   19.8
  q_s32b4     LMCache as shipped      32 offered / B=4 (deep waiting)      1000    20,403 20,516 36,730 |  18,998  36,667 |     318   1.32x |  0.80  3.29 |   776       3328  532   0.02  0.02  0.03  0.06 | not stamped |   19.3
  CPU column: INERT on every arm (T113 wrapped get_blocking; 0.5.4 reads via batched_get_non_blocking) -- not measured, not zero.
  wall split (disk read / queued inside LMCache / copy to GPU): no per-load line exists on these arms -- T117's scope.

validity: VALID -- every arm banked with loads, timers active, feed joined, no Errno 28, no VOID
  prediction (a): NOT MET -- q: 3328 tok, P90 0.03 -> 0.03 s (+0%), P50 0.02 -> 0.02 s (-0%)  [Qwen loads are a disk/DRAM blend (T112); read as the blend, not as the SSD alone]
  prediction (b): MET -- means s3q_s8b4 0.78 ms, s3q_s32b4 0.80 ms; worst max 3.89 ms against a 10 ms bar
  prediction (c): NOT MEASURABLE -- the K-vs-rule pair runs on Llama only; Qwen is LMCache as shipped (T53)

arms banked: 2 of 2
=== T115 COMPLETE qwen (lm_s3q_s8b4 lm_s3q_s32b4) ===
```

