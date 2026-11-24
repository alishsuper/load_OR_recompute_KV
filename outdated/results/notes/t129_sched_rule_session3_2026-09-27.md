# T129 -- T118 session 3 of 3: the scheduler-side rule against LMCache as shipped and against K=4096, both models, two loads (banked 2026-09-27)

Runner `scripts/t118_sched_rule.sh <phase> z3` (T118's runner verbatim, suffix z3), launched by `scripts/gated_t129_launch.sh` at T127's
FINISHED marker (07:12), chain gate passed alone 07:36; Llama half 08:05-13:20, Qwen half 13:47-15:53; `=== T129 FINISHED (worst runner
exit 0) ===` at 15:53. Ten arms, every effect gate PASS, no Errno 28, no VOID, the tree clean at every arm's stamp. Read with
`tools/t118_analysis.py lm_z3 --phase {llama,qwen}`. Sessions 1 and 2: `results/notes/t118_llama_2026-09-25.md`, `t118_qwen_2026-09-25.md`,
`t127_sched_rule_session2_2026-09-27.md`.

**Both halves VALID. The across-sessions bar registered for T129 is MET:** the sign of (a) agrees on Llama at both loads in 3 of 3
sessions, and the mean of the three rule - K differences is negative under deep waiting (-3,870 ms). Qwen is a tie for the third time.

## Llama-2, against the registration

* **(a) MET** -- rule - K=4096: anchor -589 ms mean (P50 +8, P95 -3,910); deep waiting -4,190 ms (P50 -2,057, P95 -11,690). Against
  LMCache as shipped: -2,984 ms at the anchor load, -17,696 ms under deep waiting.
* **(b) MET** -- at the anchor load the acted requests gained +438.8 s over 556 requests, the 10 unacted lost 8.0 s; under deep waiting
  +2,571.8 s over 542 acted, 10.8 s lost over 20 unacted. The gain sits where the rule acts, as in sessions 1 and 2.
* **(c) NOT MET** -- worst decision end to end 29.33 ms against the 10 ms bar (sessions 1-2: 26 / 38.75); rule_max 11.1 / 9.9 ms,
  side-channel round trip max 18.3 / 15.0 ms; p read 304 / 327 us per token (the registered 341-427 band was wrong, as before).
* **(d) NOT MET** -- CPU reads shipped 0 / 0, K 26 / 26, the rule 143 / 130: the same counts as sessions 1-2 to the read.
* Decision mix: anchor 561 = 543 recompute / 8 cpu-cut / 10 load-all (52 ties); deep waiting 553 = 525 / 8 / 20 (10 ties).

## Qwen2.5-7B, against the registration

* **(a) MET** -- rule - shipped: anchor +13 ms mean (P50 +8, P95 -49); deep waiting -13 ms (P50 -49, P95 +493). A tie within the
  registered +/-300 for the third session.
* **(b) NOT MET** -- the 201 / 204 CPU cuts gained +1.5 s / -0.9 s in total: nothing; the rule's action is inert on this model.
* **(c) NOT MET** -- worst decision 35.38 ms (sessions 1-2: 31 / 31); rule_max 16.8 / 26.6 ms; p read 372 / 342 us per token.
* **(d) MET** -- CPU reads 3,246-3,296 on every Qwen arm, shipped included (sessions 1-2: 3,129-3,296).
* Decision mix: anchor 771 = 0 recompute / 202 cpu-cut / 569 load-all; deep waiting 775 = 0 / 204 / 571. No ties, no recompute.

## Three sessions together (the reading for the deck's confirmation slide)

| Llama, rule - K=4096 | session 1 (T118) | session 2 (T127) | session 3 (T129) | mean of three |
|---|---|---|---|---|
| anchor load, mean | -498 ms | -799 ms | -589 ms | -629 ms |
| anchor load, P95 | -3,563 ms | -6,335 ms | -3,910 ms | -4,603 ms |
| deep waiting, mean | -3,787 ms | -3,634 ms | -4,190 ms | -3,870 ms |
| deep waiting, P95 | -11,247 ms | -10,142 ms | -11,690 ms | -11,026 ms |
| rule vs shipped, mean (anchor / deep) | -3.1 / -17.3 s | -3.6 / -17.4 s | -3.0 / -17.7 s | -3.2 / -17.5 s |
| worst decision end to end | 26 ms | 38.75 ms | 29.33 ms | -- |
| p read by the rule (us/token) | 267-317 | 299-308 | 304-327 | -- |

| Qwen, rule - shipped, mean (anchor / deep) | +6 / +1 ms | +9 / +20 ms | +13 / -13 ms | +9 / +3 ms |
|---|---|---|---|---|
| CPU cuts (anchor / deep) | 203 / 193 | 202 / 194 | 202 / 204 | -- |
| worst decision | 31 ms | 31 ms | 35.38 ms | -- |
| CPU reads per arm, all arms | 3,129-3,283 | 3,257-3,296 | 3,246-3,296 | -- |

What the three sessions license, in the outline's terms (docs/proposal/outline_2026-09-27.md): P1 confirmed on the tier-bound model
(three sessions of one sign at both loads, the gain on the acted requests); P2 confirmed on the GPU-bound model (nothing to save, the
rule does not act, the tie is the cost of deciding and it is within noise); the decision cost is real (mean low milliseconds, worst 26-39
ms) and the registration's 10 ms bar on the maximum was the registration's error. What they do NOT license: any sentence about the P50
at the anchor load (+39 / +19 / +8: flat), "beats K" flat (it ties at the anchor on the median), or the externality (unpriced in all three).

## Log

Launched at T127's marker 07:12; gate 07:14-07:36 (alone this time); Llama arms 65 min, Qwen arms 37 min; cool-downs 20 min to <= 48 C.
Queue-only and docs-only commits inside cool-downs (07:37, 09:57, 10:32-10:48, 14:41, 14:49); the tree clean at every arm's start.
