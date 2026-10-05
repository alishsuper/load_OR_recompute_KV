# T97 — the rule on a production-shaped trace, all four sessions (2026-10-05): a tie at the anchor load, no stable sign under deep waiting; the registration's bar is NOT passed

Registration: `docs/notes/t97_trace_workload_2026-10-03.md`. Workload `mcconv1000s` (the Mooncake FAST'25 conversation
trace's prefix-block structure, our text; 197 session hits per 1,000 requests, the rest of the hits a 512-token system prompt
the GPU keeps). Llama-2, B=4, disk on; shipped / K=4096 / the rule at the anchor load and under deep waiting. Sessions p1 and
p2 (10-04, `results/notes/t97_production_trace_p1p2_2026-10-04.md`) each lost one rule arm to the price band's old ceiling of
700; sessions p3 and p4 (10-05 11:55–19:39) ran under the ceiling of 1,000 and banked 6 of 6 each, both VALID. Reader:
`tools/t118_analysis.py lm_p3` / `lm_p4 --phase llama --p-floor 100 --p-ceil 1000`.

## What banked in p3 and p4 (mean / P50 / P95 TTFT, ms)

| arm | load | p3 | p4 |
|---|---|---|---|
| shipped | anchor | 4,365 / 3,919 / 10,316 | 4,385 / 4,080 / 10,482 |
| K=4096 | anchor | 3,910 / 3,601 / 9,536 | 3,918 / 3,562 / 9,822 |
| rule | anchor | 4,017 / 3,842 / 7,916 | 4,021 / 3,910 / 8,158 |
| shipped | deep waiting | 23,650 / 24,737 / 38,141 | 23,685 / 23,576 / 41,266 |
| K=4096 | deep waiting | 20,984 / 21,458 / 34,628 | 21,323 / 21,506 / 36,447 |
| rule | deep waiting | 19,478 / 20,912 / 30,644 | 21,833 / 22,736 / 35,704 |

## The rule against K=4096, every pair that exists

| load | session | rule − K, mean | P50 | P95 | shipped − K, mean |
|---|---|---|---|---|---|
| anchor | p1 | **+165** | +329 | −1,907 | +386 |
| anchor | p2 | (rule arm not banked) | | | +504 |
| anchor | p3 | **+107** | +241 | −1,620 | +455 |
| anchor | p4 | **+104** | +348 | −1,665 | +467 |
| deep waiting | p1 | (rule arm not banked) | | | +1,611 |
| deep waiting | p2 | **−822** | −664 | −5,629 | +1,808 |
| deep waiting | p3 | **−1,505** | −546 | −3,984 | +2,666 |
| deep waiting | p4 | **+510** | +1,230 | −743 | +2,362 |

Means over the three pairs per load: anchor **+125 ms**, deep waiting **−606 ms**.

## The reading

* **The registration's bar is not passed.** It asked for rule − K ≤ +300 ms on the mean at both loads in both complete
  sessions. p3 passes (+107, −1,505); p4 does not (+104, then +510 under deep waiting).
* **At the anchor load the rule ties the fixed threshold**, three sessions of three: +104 to +165 ms on the mean, the median
  a little worse (+241 to +348), the P95 better in every session (−1,620 to −1,907).
* **Under deep waiting the mean has no stable sign**: −822, −1,505, +510. The P95 is lower in all three sessions (−5,629,
  −3,984, −743); the median moved from −664 and −546 to +1,230. One session against two is not a direction.
* **The rule did different things in p3 and p4 under deep waiting.** p3: 155 decisions, 123 recompute / 23 cut at the
  CPU-resident prefix / 9 load-all. p4: 152 decisions, 49 / 88 / 15. Same workload and schedule; what differed is
  the state the rule read (the price it measured was 590 µs/token in p3 and 651 in p4; the anchor arms read 651 and 795). On
  this workload about 150 requests in 1,000 are decided at all, so the arm's mean is carried by the other 850 and by whatever
  those ~150 decisions do to them.
* **LMCache as shipped is behind K=4096 in every session at both loads**: +386 to +504 ms at the anchor, +1,611 to +2,666
  under deep waiting.
* The other registered predictions, both sessions: (b) the gain on the requests the rule acted on does not exceed the loss on
  the rest at the anchor — NOT MET; (c) the worst decision took 21.76 ms (p3) and 26.27 ms (p4) against 10, and the price read
  (590–795) is outside T114's 341–427, as expected for short mixed prompts — NOT MET; (d) the CPU counter did not move on any
  arm — NOT MET.

## What it means for the claims

On two-document prompts with long hits the rule is ahead of the fixed threshold in five sessions of five (T133). On
conversations (T139) and on this production-shaped trace it ties at the anchor load. Under deep waiting the trace gives no
stable sign on the mean, only a consistently shorter tail. The supported sentence is: **the rule wins on long hits, most
under deep waiting, and ties the fixed threshold on mixed, shorter hits.** "Ahead under deep waiting on the production
trace" is not supported and leaves the deck (slide 11, the user's go 10-05).

## Caveats

Arm-against-arm differences under deep waiting are differences of two ~21-second means from separate arms: the within-arm
coin (T136, T137, T142) exists because of that. Sessions p1/p2 contribute one pair per load each; the three-pair means mix
them with p3/p4. The trace is one conversation trace's structure with our text, not the trace's own tokens.
