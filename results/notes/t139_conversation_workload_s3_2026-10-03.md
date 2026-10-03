# T139 session 3 (suffix v3) — the rule on the conversation workload, 2026-10-03 17:41–21:14

Llama-2 (TP=2), workload `sgchat1200` (ShareGPT-shaped, 150 interleaved conversations), B=4, disk on, timers on; arms shipped /
K=4096 / the scheduler-side rule at the anchor load (8 offered) and under deep waiting (32 offered); 1,000 requests per arm.
Reader: `tools/t118_analysis.py lm_v3 --phase llama --p-floor 100`. **VALID** — every arm banked with hits, timers on, joins
intact, the rule acting only where named; 6 of 6 arms; the effect gate PASSED at 300/600 on every arm.

| arm | load | n_ok | TTFT mean | P50 | P95 | decisions (rec / all / tie) | p_us | worst decision |
|---|---|---|---|---|---|---|---|---|
| shipped | anchor | 991 | 3,343 | 2,956 | 7,888 | — | — | — |
| K=4096 | anchor | 1,000 | 3,205 | 3,172 | 5,903 | — | — | — |
| rule | anchor | 997 | 3,177 | 3,226 | 6,062 | 691 (583 / 108 / 116) | 569 | 17.3 ms rtt |
| shipped | deep | 996 | 17,352 | 17,836 | 30,019 | — | — | — |
| K=4096 | deep | 1,000 | 17,967 | 18,712 | 29,087 | — | — | — |
| rule | deep | 998 | 17,869 | 20,013 | 25,968 | 691 (612 / 70 / 52) | 435 | 18.9 ms rtt |

Registered predictions: **(a) MET** — rule − K = −29 ms at the anchor (P50 +54, P95 +159), −99 ms under deep waiting (P50 +1,301,
P95 −3,119); **(b) MET** at the anchor (gain on acted −17.9 s over 583 requests vs loss on unacted −19.5 s over 105 — the
loaded class costs +186 ms/request, the recomputed −31); **(c) NOT MET** (worst decision 25.95 ms end to end vs 10; p read 569 /
435 µs/token vs T114's 341–427 — this workload's prompt mix); **(d) NOT MET** (CPU reads 0 on five arms, 19 on the rule's deep
arm — the two-way rule on this stack, as every session).

## Three sessions together (s1 10-03 morning, s2 afternoon, s3 evening)

| | s1 | s2 | s3 | mean |
|---|---|---|---|---|
| rule − K, anchor | +31 | −122 | −29 | −40 |
| rule − K, deep waiting | +361 | −460 | −99 | −66 |
| shipped − K, anchor | +1,222 | +338 | +138 | +566 |

The rule TIES K=4096 on the conversation workload at both loads (within ±300 ms in 3/3 sessions, both signs appear under deep
waiting); its only repeatable movement is the deep-waiting tail (P95 −3.1 s in s3). The s1 reading "an engine-wide effect under
deep waiting (+361)" is WITHDRAWN (s2 reversed it; within-arm drift of 3–8 s — see the queue look, `queue_look_2026-10-03.md`:
the waiting queue drifts 23 → 18 over an arm and TTFT follows it at ~0.5 s per waiting request). Shipped − K shrinks across
sessions at the anchor (+1,222 → +138); the anchor sessions vary in level by ~1 s between them. Deep waiting: shipped beat
K=4096 by 615 ms in s3 (loading every hit was no worse than declining the short ones under this queue).

What this adds to the deck: the rule's anchor behaviour generalises from the synthetic hiloc workloads to a conversation
workload (a tie, never a loss, in 3/3 sessions); the externality-aware term (T92) must be designed within-arm and stratified
by the waiting queue — between-arm pairing cannot see ±300 ms under this drift.
