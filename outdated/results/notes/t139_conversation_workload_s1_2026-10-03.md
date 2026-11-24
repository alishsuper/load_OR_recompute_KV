# T139, session 1: the rule on the conversation workload -- a tie with K=4096 at the anchor load, a FAIL under deep waiting, and the reason is engine-wide (2026-10-03 13:32)

> **WITHDRAWN 10-03 (sessions 2 and 3):** the deep-waiting reading below (+361 ms, 'an engine-wide effect') did not replicate -- s2 -460, s3 -99; three sessions read as a TIE at both loads, see `t139_conversation_workload_s3_2026-10-03.md`.

Six arms (T118's Llama half on data/workload/sgchat1200: LMCache as shipped / K=4096 / the scheduler-side rule at the anchor
load and under deep waiting, B=4, 1,000 requests each), Crucial, LMCache 0.5.4, one session (suffix v1, 10:22 -> 13:32). Every
arm verdict and effect gate PASS; VALID (`tools/t118_analysis.py lm_v1 --phase llama --p-floor 100`). Registration:
docs/notes/t139_conversation_workload_2026-10-03.md.

## The workload, as served
690-691 of 1,000 requests had a hit (1.97 M hit tokens in the shipped arm); K=4096 declined 824 and loaded 176 (the long hits);
every hit sat on the SSD (hC = 0 on 691 / 691 of the rule's lookups at the anchor load) -- prediction (c) MET, by construction.

## Paired by request id (ms of mean TTFT; +/- = standard error)

| load | rule - K=4096 | shipped - K | rule - shipped |
|---|---|---|---|
| anchor | +31 +/- 37 (t 0.8; P50 +68, P95 -205) | +1,222 +/- 60 | -1,189 +/- 53 |
| deep waiting | **+361 +/- 79 (t 4.6; P50 +819, P95 -1,781)** | +1,756 +/- 231 | -1,391 +/- 182 |

Registered bar: PASS needs rule - K <= +300 at BOTH loads; FAIL if > +300 at t >= 3 at either. **Anchor: the bar met. Deep
waiting: the FAIL condition met.** Against shipped the rule wins at both loads by 1.2-1.4 s.

## Why: the split by what each arm did with the request (rule - K, ms)

| requests | both arms do the same? | anchor | deep waiting |
|---|---|---|---|
| no hit (309) | yes: both recompute | +129 +/- 43 | **+377 +/- 105** |
| hit < 4,096 tokens (512-514) | yes, except the 91 the rule loaded at the anchor | -66 +/- 54 | +315 +/- 118 |
| hit >= 4,096 (175-176) | no: K loads, the rule recomputes (anchor: 78 recompute / 97 load; deep: 176 recompute) | +139 +/- 120 | +467 +/- 213 |

Under deep waiting the rule arm is slower on requests both arms serve IDENTICALLY. The rule recomputed the 176 long hits that K
loaded -- ~1 M tokens of prefill added to a saturated GPU -- and every other request waited for it. The long hits themselves
(+467) were barely worse off than the no-hit requests (+377): the per-request price was right for the request and wrong for the
engine. At the anchor load, with the GPU unsaturated, the same effect is +129 and the arms tie.

Decisions: anchor 485 recompute / 191 load-all / 121 ties (p 438 us/token); deep 632 recompute / 26 cpu-prefix / 1 load-all
(p 295). Decision cost: rule arithmetic max 7.1 ms, round trip max 11.8 ms (16.1 ms end to end at worst: the 10 ms bar not met,
as in every session).

## What it means
* The rule's result HOLDS on a second reuse structure at the anchor load (tie with K, 1.2 s better than shipped), where the
  document workload gave it a 0.6 s win over K.
* Under GPU saturation the per-request rule UNDER-LOADS: a recompute's cost to the other requests (D_GPU, proposition 3's
  term) is what K's loads of the long hits avoided. This is the first measured case where the per-request rule and the engine's
  interest disagree -- the case proposition 3 is about. T92 in its simple form (price a recompute's delay to the waiting
  requests when the GPU is saturated) is the test; it is registered before any run.
* Not a replicated result until session 2 (v2, running).

## Caveats
* 9 / 4 / 3 requests in the arms that LOAD (shipped anchor, rule anchor, shipped deep) ended with an EMPTY completion -- the
  model's first token was end-of-sequence, and bench_client stops the TTFT clock only on a chunk with text -- and have no TTFT;
  the K arms had 0. The pairing by id excludes them. Why loaded KV favours an empty first token on 1-2 % of chat prompts is not
  explained (the document workload never showed it: its prompts end "Answer:"); a client fix (stop the clock on the first
  response chunk) is a serving-path change for a session boundary.
* The reader prints T118's predictions (a)-(d); T139's own bars are the ones above. (c) and (d) are T118's and NOT MET here as
  there (worst decision 16 ms; the controls read no CPU).
* One session.

## For the register
C10: "on a ShareGPT-shaped conversation workload the rule ties LMCache's K=4096 at the anchor load (+31 +/- 37 ms) and beats
shipped LMCache by 1.2 s; under deep waiting it loses 361 +/- 79 ms to K, an engine-wide effect of recomputing long hits on a
saturated GPU (one session)". Proposition 3: this is the measured case for the engine-wide term.
