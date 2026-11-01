# T97 — the rule on a production-shaped trace, sessions p1 and p2 (2026-10-04): 10 of 12 arms, the verdict not judged

Registration: `docs/notes/t97_trace_workload_2026-10-03.md`. Workload `mcconv1000s` (Mooncake FAST'25 conversation trace's
prefix-block structure, our text; 197 session hits per 1,000 requests, the rest of the hits a 512-token system prompt the GPU
keeps). Llama-2, B=4, disk on; shipped / K=4096 / the rule at the anchor load and under deep waiting. Reader:
`tools/t118_analysis.py lm_p1` / `lm_p2 --phase llama --p-floor 100`.

## What banked

| arm | load | p1: TTFT mean / P50 / P95 | p2: TTFT mean / P50 / P95 |
|---|---|---|---|
| shipped | anchor | 4,316 / 4,134 / 9,605 | 4,450 / 4,125 / 10,159 |
| K=4096 | anchor | 3,930 / 3,606 / 10,185 | 3,946 / 3,563 / 9,967 |
| rule | anchor | 4,095 / 3,934 / 8,278 | **not banked** (gate: p 745) |
| shipped | deep waiting | 22,896 / 23,447 / 35,640 | 23,670 / 24,296 / 37,524 |
| K=4096 | deep waiting | 21,285 / 21,959 / 34,934 | 21,862 / 22,227 / 40,056 |
| rule | deep waiting | **not banked** (gate: p 759) | 21,041 / 21,563 / 34,427 |

**Each session is INVALID by the registration (one arm missing), so the two-session verdict is NOT JUDGED.** The gate ended
one rule arm per session on the price band's ceiling: the rule's prefill-cost estimate read 759 (p1, deep) and 745 (p2, anchor)
against 100–700; the two rule arms that banked read 659 and 637. On this trace the true price sits around 650 µs/token (short,
mixed-length prompts). The ceiling was raised to 1,000 on the user's go (10-04 22:05) for sessions p3 and p4.

## The pairs that exist (one per load)

| | rule − K=4096 | shipped − K=4096 |
|---|---|---|
| anchor | **+165 ms** (p1; P50 +329, P95 −1,907) | +386 (p1), +504 (p2) |
| deep waiting | **−822 ms** (p2; P50 −664, P95 −5,629) | +1,611 (p1), +1,808 (p2) |

147 and 151 decisions per rule arm (the registration predicted ~200, not ~700): at the anchor 32 recompute / 100 cut at the
CPU-resident system prompt / 15 load-all; under deep waiting 62 / 76 / 13. The rule declined the SSD part of about nine session
hits in ten. One pair per load is not a result; it has the shape seen on the other workloads — a tie at the anchor inside the
registered +300 ms bar, the rule ahead under deep waiting with the gain in the tail.

## Not run

Sessions p3 and p4 (two complete six-arm sessions under the 1,000 ceiling) were refused twice on 10-04: at 17:14 by the alert
the gate failure left, and at 22:18 by the drive probe (see T120: the probe ran with the drive 85 % full). The drive hold stands.
