# T136: the length x batch x load sweep in coin mode, Llama-2 -- no break-even inside the range; at the anchor load recompute wins from ~3,300 tokens, twice (2026-10-02 12:56)

34 arms, Crucial, LMCache 0.5.4, coin mode (merged bce3475): every hit loaded or recomputed by a coin keyed on the request,
P(load) = 0.5. Session c1 (seed 136, cells forward, 10-01 09:51 -> 23:13) and c2 (seed 137, cells reversed, 10-01 23:40 ->
10-02 12:56); 16 Llama cells per session (cached length ~1,700 / 3,400 / 6,800 / ~8,000 x load stoch_a / stoch_a_w32 x B 4 / 8)
plus one Qwen control cell. Every arm verdict PASS, every effect gate PASS (the coin's load share 0.48-0.53 in every arm); both
sessions VALID. Reader: `tools/t136_analysis.py lm_c1 lm_c2 --phase llama`; registration: docs/notes/t136_sweep_design_2026-09-30.md.

## The registered verdict: INCONCLUSIVE

No (B, load) has a break-even that is resolved inside 768-7,936 tokens. At the anchor load recompute is faster at every long
hit ("above the range"); under deep waiting the point estimates change sign several times inside intervals of seconds, so the
"crossings" the reader prints there are noise. Proposition 1's moving break-even is neither confirmed nor refuted on Llama.

## What IS resolved: the anchor load (load - recompute, ms of median TTFT; + = recompute faster; * = 95 % interval clear of zero)

| hit length (workload) | c1, B=4 | c1, B=8 | c2, B=4 | c2, B=8 |
|---|---|---|---|---|
| 768 (XS) | +26 | +60 | -13 | +39 |
| 1,536 (XS) | +66 | +136 | -126 | +28 |
| 1,536 (S) | +361 * | +169 * | +422 * | +261 * |
| 3,328 (S) | +2,400 * | +212 | +818 | +623 * |
| 3,328 (L) | +1,411 * | +1,592 * | +694 | +1,082 * |
| 3,840 (L8) | +2,765 * | +1,106 * | +1,442 * | +1,170 * |
| 6,656 (L) | +735 | +1,020 | +420 | +1,470 |
| 7,936 (L8) | +2,965 | +2,712 | +1,657 | +1,871 * |

* From ~3,300 tokens up recompute is faster in all 20 anchor-load groups of both sessions, 10 of them with the interval clear
  of zero (with the 1,536-token hits of the 3,400-token workload: 24 groups, 14 clear); the two longest hit lengths have ~40
  requests a side (two-document hits are rare) and wide intervals.
* The rule's priced difference (logged per lookup, pr_load - pr_rec) has the measured SIGN at every one of those points, and
  the size within about a factor of two (e.g. 3,328 tokens, B=4: predicted +1,387 / +1,224, measured +1,411 / +694).
* The same hit length gives different differences in different workloads (1,536 tokens: tie in XS, +170-420 in S), so the hit
  length alone is not the state: the tokens still to prefill after the hit and the KV in play differ.
* The batch direction is mixed (at 3,840 tokens the gap is smaller at B=8 in both sessions; at 3,328 it is not consistently).

## What is NOT resolved: deep waiting

TTFT there is 25-70 s, mostly waiting; the median difference of the two sides has intervals of +/- 2-7 s in every long cell of
both sessions. Session c1's offline means had never-load 6-9 s ahead of always-load in the four long cells; session c2 has
them within ~1 s (55,632 vs 55,768; 47,671 vs 48,693; 64,618 vs 63,847; 61,404 vs 60,593). That mean gap is NOT replicated
and is not reported as a finding.

## Offline scores from the same arms (IPW, each policy's own footprint omitted; reported, not judged)

At the anchor load never-load is the best fixed threshold in every S / L / L8 cell of both sessions, and the rule's
would-choice lands between 4 % better and 5 % worse than it (c1: 4,422 vs 4,235; 1,957 vs 1,858; 9,050 vs 8,776; 5,027 vs 4,785; 10,307 vs 10,163;
7,268 vs 7,129 -- c2: 4,370 vs 4,457; 1,822 vs 1,897; 9,257 vs 9,226; 5,255 vs 5,207; 10,639 vs 10,542; 7,450 vs 7,268).

## The Qwen control cell (6,800 tokens, deep waiting, B=4): the other regime

Load is FASTER: -248 ms [-1,443, +410] / -1,394 [-2,342, +234] at 3,328 / 6,656 tokens in c1 and -261 [-1,415, +842] /
-2,658 [-4,111, -1,005] in c2 (model: -829 / -1,648 and -836 / -1,647). Coin mode behaves on Qwen (share 0.50, p 283).
T137 runs the full grid there.

## Caveats, recorded

* One registered bar changed during the run (the price band's floor 150 -> 100 us/token, the user's go, 10-01 12:12): no arm's
  verdict depends on it (every final p is inside both bands).
* The registered readout reads a crossing from point estimates even when their intervals include zero; under deep waiting
  that produces spurious "n*" values (flagged NON-MONOTONE). This note reports the registered verdict and, beside it, only
  the signs that are resolved.
* The reader first called "no crossing anywhere" a refutation; fixed to the registration's INCONCLUSIVE on 10-01 (b76c97a),
  before any verdict was read.
* The longest registered length was 10,200 tokens; Llama-2's window is 8,192, so ~8,000 replaced it before the run.

## For the register
C10: on Llama-2 on this machine, at the anchor load, loading a cached prefix from the SSD loses to recomputing it from ~3,300
tokens up (two sessions); the rule's prices predict the sign. Proposition 1's moving break-even is not shown on Llama -- T137
(Qwen) is its test. Never write "the break-even moves" from T136.
