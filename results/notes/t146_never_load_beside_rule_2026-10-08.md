# T146 — never-load beside the rule: CONFIRMS on both models (2026-10-08, sessions w1 and w2, 16 arms VALID)

Registration: `docs/notes/t146_never_load_beside_rule_2026-10-07.md` (fdbc0a8, before any arm ran). Runner
`scripts/t146_never_load.sh` (T118's machinery verbatim except the unit name), launcher `scripts/gated_t146_launch.sh`; reader
`tools/t146_analysis.py lm_w1 lm_w2 --phase llama|qwen`. Session w1 10-07 14:11–20:15 (cells forward), w2 20:41–02:45 (reverse).
Every arm banked with its effect gate PASS at every check and its arm verdict PASS; the never-load arms skipped every hit and loaded
none (the device read 0.0 GB in each). Sessions w3 and w4 keep running after this note (the user's 10-07 decision).

## The registered verdicts

| model | load | session w1: rule − never-load, mean TTFT | session w2 | verdict |
|---|---|---|---|---|
| Llama-2-7B | anchor | **+6 ms** (P50 −5, P95 +16) | **+28 ms** (P50 −43, P95 +77) | |
| Llama-2-7B | deep waiting | **−51 ms** (P50 −463, P95 +252) | **−253 ms** (P50 −371, P95 −25) | **CONFIRMS**: within +300 ms at both loads, every session |
| Qwen2.5-7B | anchor | **−3,055 ms** (P50 −4,329, P95 −1,451) | **−3,054 ms** (P50 −4,306, P95 −1,447) | **CONFIRMS**: the rule faster by more than 300 ms, every session |
| Qwen2.5-7B | deep waiting (reported) | −17,489 ms (P50 −24,503, P95 −10,167) | −17,377 ms (P50 −24,443, P95 −10,172) | |

Per request, joined by id (naive intervals; requests in an arm share their waiting): Llama-2 +6 [−21, +33] and +28 [−22, +79] at the
anchor load, −51 [−225, +123] and −253 [−459, −47] under deep waiting; Qwen2.5 −3,053 [−3,173, −2,934] and −3,052 [−3,172, −2,933]
at the anchor load.

## The arms (mean / P50 / P95 TTFT, ms; the rule's decisions)

| arm | never-load | the rule | the rule's decisions: recompute / CPU part / load all; p (us/token) |
|---|---|---|---|
| Llama-2 w1 anchor | 7,627 / 9,087 / 10,088 | 7,633 / 9,082 / 10,104 | 549 / 8 / 1 of 558; 313 |
| Llama-2 w1 deep | 42,604 / 50,584 / 53,211 | 42,553 / 50,121 / 53,464 | 540 / 8 / 18 of 566; 308 |
| Llama-2 w2 anchor | 7,705 / 9,166 / 10,207 | 7,733 / 9,123 / 10,284 | 541 / 8 / 12 of 561; 304 |
| Llama-2 w2 deep | 42,677 / 50,601 / 53,187 | 42,424 / 50,229 / 53,162 | 545 / 8 / 1 of 554; 311 |
| Qwen2.5 w1 anchor | 6,712 / 8,073 / 8,904 | 3,657 / 3,744 / 7,454 | 0 / 202 / 565 of 767; 285 |
| Qwen2.5 w1 deep | 38,051 / 45,163 / 47,235 | 20,562 / 20,660 / 37,068 | 0 / 201 / 573 of 774; 280 |
| Qwen2.5 w2 anchor | 6,714 / 8,070 / 8,903 | 3,660 / 3,764 / 7,456 | 0 / 202 / 565 of 767; 281 |
| Qwen2.5 w2 deep | 38,008 / 45,173 / 47,262 | 20,631 / 20,730 / 37,090 | 0 / 200 / 573 of 773; 280 |

## What it says

* **No single fixed policy is right on both models, and the rule matches the right one on each.** On Llama-2 the rule recomputed
  95–98 % of the hits it priced and its mean TTFT is within 300 ms of never-load at both loads in both sessions (the coin had said
  recompute is faster or ties in every state of this drive: T136, T144, T145). On Qwen2.5 it loaded every hit and never-load is
  3.1 s slower at the anchor load and 17.4–17.5 s slower under deep waiting (the coin had said loading wins at every length, from the
  device too: T137, T143). Beside T118's five sessions -- the rule against LMCache's threshold K=4096 on Llama-2 (−620 ms at the
  anchor load, −3,906 under deep waiting) and against LMCache as shipped on Qwen2.5 (a tie) -- the rule now sits at the best
  fixed policy measured on each model: never-load on Llama-2, always-load on Qwen2.5.
* **What the rule adds is not a gain over that best policy but not needing to know it.** The best fixed setting is opposite on the
  two models (and on two GPUs that share one drive); the rule found it on each from the measured state, without being configured.
  No run here shows the rule beating both fixed policies within one model; on this hardware no state makes loading win on Llama-2
  (T145: idle, the two paths tie), so a within-run switch has nothing to gain there. That remains the open test (slide 15).
* **The sessions replicate closely.** Qwen2.5's anchor difference is −3,055 and −3,054 ms in two sessions run in opposite cell orders.
* **The decision costs time and it did not show:** with the rule installed the lookup takes about 5 ms per request on Llama-2
  (results/notes/five_terms_estimates_2026-10-07.md), and the rule still ties never-load within +6 and +28 ms at the anchor load.

## Addendum 2026-10-08 07:15 -- session w3: the Llama-2 verdict over all valid sessions is INCONCLUSIVE

The CONFIRMS above was the reading of the first two sessions, the registration's minimum. The registration judges "every valid
session", and the launcher runs four; session w3 (VALID, all four Llama-2 arms PASS) reads:

| Llama-2, rule − never-load, mean TTFT | w1 | w2 | w3 |
|---|---|---|---|
| anchor load | +6 ms | +28 ms | **+13 ms** (P50 −16, P95 +136; per request +13 [−29, +54]) |
| deep waiting | −51 ms | −253 ms | **+445 ms** (P50 −328, P95 +539; per request +445 [+239, +650]) |

`tools/t146_analysis.py lm_w1 lm_w2 lm_w3 --phase llama` -> **INCONCLUSIVE**: +445 ms is past the +300 ms margin at deep waiting
in one session, and no load is past it in every session. Session w4 cannot restore CONFIRMS (w3 stays in the set); a REFUTES would
need every valid session past +300 at one load. The Qwen2.5 verdict is unaffected (w3's Qwen half is running).

**Where the +445 ms comes from: the few hits the rule loaded.** Per request, joined by id, deep waiting:

| session | median per-request difference | requests the rule loaded (load-all or the CPU part) | those requests: rule − never-load, mean |
|---|---|---|---|
| w1 | −85 ms | 26 | +1,215 ms |
| w2 | −167 ms | 9 | −3,075 ms |
| w3 | +15 ms | 20 | +3,009 ms |

On the typical request the rule ties never-load in all three sessions (medians −85, −167, +15 ms). The means differ because the
rule loads 9–26 of ~560 hits under deep waiting, and those loads are a gamble: about 3 s faster each in w2, 1.2–3.0 s slower in w1
and w3. In w3 the twenty largest per-request differences carry +325 ms of the +445 ms mean. The rule prices a load by its own
transfer and the drive's measured rate; under deep waiting the loaded request also waits behind the queue and the drive's write
stream (the wait term W and the externality, T138), which the rule does not price -- the same deep-waiting instability T97 showed
on the production trace. What stands for Llama-2: the rule ties never-load at the anchor load in three sessions of three, and on
the median request at both loads; under deep waiting its occasional loads can cost several seconds each.

## Addendum 2026-10-08 09:17 -- session w3: the Qwen2.5 verdict stands over three sessions

Session w3's Qwen2.5 half (VALID, four arms PASS) reads rule − never-load **−3,085 ms** at the anchor load (P50 −4,427, P95 −1,472;
per request −3,082 [−3,202, −2,962]) and −17,340 ms under deep waiting (P50 −24,399, P95 −9,980). Three sessions, two cell orders:
−3,055 / −3,054 / −3,085 ms at the anchor load, −17,489 / −17,377 / −17,340 under deep waiting.
`tools/t146_analysis.py lm_w1 lm_w2 lm_w3 --phase qwen` -> **CONFIRMS**. Session w4 runs after this (replication; the user's 10-07
decision), the Llama-2 half first.

## Addendum 2026-10-08 12:55 -- session w4's Llama-2 half: the anchor-load tie holds 4 of 4; the verdict stays INCONCLUSIVE

Session w4 (VALID, four arms PASS, cells reversed): rule − never-load **−16 ms** at the anchor load (P50 −54, P95 +38; per request
−16 [−63, +32]) and **−342 ms** under deep waiting (P50 −739, P95 −23; per request −342 [−550, −134]; the rule loaded 26 hits
there and they paid). Over four sessions:

| Llama-2, rule − never-load, mean TTFT | w1 | w2 | w3 | w4 |
|---|---|---|---|---|
| anchor load | +6 | +28 | +13 | −16 |
| deep waiting | −51 | −253 | **+445** | −342 |

`tools/t146_analysis.py lm_w1 lm_w2 lm_w3 lm_w4 --phase llama` -> **INCONCLUSIVE**, as the registration requires with w3 in the set.
What stands: at the anchor load the rule ties never-load in four sessions of four (within ±30 ms; T118's margin was 300); under
deep waiting three of four sessions are inside the margin and the fourth is +445 — the rule's few loads there (9–26 of ~560) are
a gamble it does not price, the symptom T92 is registered to measure.

## Addendum 2026-10-08 16:30 -- session w4's Qwen2.5 half: CONFIRMS holds four sessions of four; T146 is complete

Session w4 (VALID, four arms PASS, cells reversed) reads rule − never-load **−3,062 ms** at the anchor load (P50 −4,353, P95 −1,460;
per request −3,062 [−3,183, −2,942]) and **−17,363 ms** under deep waiting (P50 −24,494, P95 −9,965; per request −17,363
[−17,933, −16,793]). Over four sessions, two cell orders:

| Qwen2.5, rule − never-load, mean TTFT | w1 | w2 | w3 | w4 |
|---|---|---|---|---|
| anchor load | −3,055 | −3,054 | −3,085 | −3,062 |
| deep waiting | −17,489 | −17,377 | −17,340 | −17,363 |

`tools/t146_analysis.py lm_w1 lm_w2 lm_w3 lm_w4 --phase qwen` -> **CONFIRMS**: never-load is the wrong fixed policy on Qwen2.5 in
every session, by ten times the registered 300 ms margin at the anchor load. T146 is complete (32 arms, four sessions, both cell
orders; FINISHED 15:50). What stands over the whole task: the same rule, with no change between models, ties the best fixed policy
on Llama-2 (never load) at the anchor load in four sessions of four, and beats that policy on Qwen2.5 by 3 s at the anchor load and
17 s under deep waiting, where loading every hit is right. A rule that reads the state in-run matches the best fixed policy on each
model without being told which -- proposition 2's reading; under deep waiting on Llama-2 its few loads remain a gamble it does not
price (INCONCLUSIVE as registered; T92 measures that cost).
