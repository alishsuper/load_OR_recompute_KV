# T133 — the scheduler-side rule, session 5 (on T132's fixes), 2026-10-01

Written 10-05 from the banked arms (`tools/t118_analysis.py lm_z5 --phase llama` / `--phase qwen`); the session ran 10-01 on
the tree with T132's fixes (the CPU part priced at the host-to-GPU link rate; the estimator's per-request floor). Both halves
**VALID**: every arm banked with hits, timers on, joins intact, the rule acting only where named.

## Llama-2 (hiloc4800L, B=4, disk on): shipped / K=4096 / the rule

| arm | load | TTFT mean | P50 | P95 | decisions (recompute / cpu / all) | p read |
|---|---|---|---|---|---|---|
| shipped | anchor | 10,816 | 11,573 | 18,904 | — | — |
| K=4096 | anchor | 8,334 | 9,046 | 14,702 | — | — |
| rule | anchor | 7,705 | 9,108 | 10,441 | 557 (539 / 8 / 10) | 311 |
| shipped | deep waiting | 60,116 | 68,133 | 82,881 | — | — |
| K=4096 | deep waiting | 46,755 | 51,695 | 64,155 | — | — |
| rule | deep waiting | 42,644 | 50,219 | 53,703 | 562 (535 / 8 / 19) | 310 |

* **(a) MET** — rule − K=4096: anchor **−629 ms** mean (P50 +62, P95 −4,261); deep waiting **−4,110 ms** (P50 −1,476, P95 −10,453).
* **(b) MET** at both loads (the gain sits on the requests the rule acted on).
* **(c) NOT MET** — worst decision end to end 31.35 ms against the 10 ms bar; p read 311 / 310 against T114's 341–427.
* **(d) NOT MET** — CPU reads 0 on the shipped arms (26 on K, 143 / 130 on the rule's).

## Five sessions (T118, T127, T129, T131, T133): rule − K=4096, ms of mean TTFT

| load | s1 | s2 | s3 | s4 | s5 | mean |
|---|---|---|---|---|---|---|
| anchor | −498 | −799 | −589 | −587 | −629 | **−620** |
| deep waiting | −3,787 | −3,634 | −4,190 | −3,809 | −4,110 | **−3,906** |

The sign is the same in 5 of 5 sessions at both loads; the anchor P50 is flat in all five (+39 / +19 / +8 / +45 / +62) — the gain
is in the tail (P95 −4,261 at the anchor, −10,453 under deep waiting in this session).

## Qwen2.5 (hiloc4800, B=4): shipped / the rule

rule − shipped: anchor +37 ms (P50 +66, P95 +19), deep waiting +26 ms (P50 +23, P95 −187): a tie, as in every Qwen session — the
rule loads every hit there (769 / 728 decisions, 0 recompute), which T137 and T140 later showed is the right policy on Qwen.
