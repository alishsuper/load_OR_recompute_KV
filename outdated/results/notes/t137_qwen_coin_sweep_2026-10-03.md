# T137: the coin sweep on Qwen2.5, two sessions -- loading wins at every length at the anchor load; the registered verdict CONFIRMS proposition 1 on weak points (2026-10-03 09:30)

32 arms, Crucial, LMCache 0.5.4, coin mode, Qwen2.5-7B TP=1: 16 cells (cached length ~1,700 / 3,400 / 6,800 / ~8,000 in Qwen
tokens x load stoch_a / stoch_a_w32 x B 4 / 8) per session; d1 (seed 136, forward, 10-02 13:22 -> 23:25), d2 (seed 137,
reversed, 10-02 23:52 -> 10-03 09:30). Every arm verdict and effect gate PASS; both sessions VALID. Reader:
`tools/t136_analysis.py lm_d1 lm_d2 --phase qwengrid`; registration docs/notes/t137_qwen_coin_sweep_2026-10-01.md.

## The anchor load: resolved (load - recompute, ms of median TTFT; - = load faster; * = 95 % interval clear of zero)

| hit length (workload) | d1, B=4 | d1, B=8 | d2, B=4 | d2, B=8 |
|---|---|---|---|---|
| 768 (QXS) | -109 | -155 * | -151 * | -157 * |
| 1,536 (QXS) | -278 * | -285 * | -466 * | -318 * |
| 1,536 (QS) | -313 * | -456 * | -360 * | -465 * |
| 3,328 (QS) | -657 * | -994 * | -979 * | -732 * |
| 3,328 (6,800) | -550 * | -888 * | -681 * | -908 * |
| 3,840 (Q8) | -523 * | -765 * | -446 * | -754 * |
| 6,656 (6,800) | -1,373 * | -1,685 * | -2,088 * | -1,603 * |
| 7,936 (Q8) | -1,645 * | -1,991 * | -2,540 * | -2,026 * |

Load is faster at every hit length in both sessions (30 of 32 intervals clear of zero): the break-even is BELOW 768 tokens at
the anchor load -- prediction (a) MET. The model's priced difference has the sign at every resolved point and the size within
~40 % (e.g. 7,936 tokens, B=4: predicted -1,880 / -1,826, measured -1,645 / -2,540).

## Deep waiting: the move, on unresolved points

| state | d1 | d2 |
|---|---|---|
| B=4 | n* = 1,017 (768: +69 [-347, +268]; 1,536: -143 / -79) | n* = 1,603 (768: -96; 1,536: -792 * / +56 [-549, +620]; 3,328: -1,434 *) |
| B=8 | below the range (768: -37 [-344, +313]) | n* = 783 (768: +15 [-272, +221]; 1,536: -765 *) |

At 768 tokens under deep waiting the two sides TIE in all four cells (+69, -37, -96, +15, intervals +/- ~300 ms) where at the
anchor load load wins by 109-157 ms; from 1,536 tokens load wins (resolved in d2, same sign in d1). That is the predicted
direction -- waiting makes loading dearer, so the break-even rises -- and it is what the REGISTERED reading calls CONFIRMS
(n* inside the range under deep waiting and below it at the anchor, in both sessions; B 4 -> 8 never moves it up). THE
WEAKNESS, stated with the verdict: every deep-waiting crossing rests on a 768-token point whose interval includes zero. By
resolved signs only, the deep-waiting break-even is "at or below 1,536 tokens" and the move is unresolved. The short-hit sweep
(hits 256-1,536, three loads, more requests under deep waiting) is the experiment that resolves it.

## Not replicated, not reported as findings
* d1's "larger gain at B=8" (8 of 8 rows) was 4 of 8 in d2.
* Offline (IPW, own footprint omitted): always-load is the best fixed policy in every anchor-load cell of both sessions, and the
  rule's would-choice was always-load -- consistent with the rule's five sessions on Qwen (0 recompute decisions).

## Caveats
* Hit lengths are in Qwen tokens (the QXS / QS / Q8 workloads were cut with Qwen's tokenizer from the same 4,800-request
  sequence); 6,800 is the banked Qwen workload.
* The 1,536-token rows come from two workloads (XS's two-document hits and S's one-document hits) and differ by 100-200 ms:
  the hit length alone is not the state (the tokens still to prefill differ), as on Llama.

## For the register
C10 / proposition 1: "on Qwen2.5 loading a cached prefix beats recomputing it at every length from 768 tokens up at the anchor
load (two sessions, 30/32 intervals clear of zero), and the 768-token advantage disappears under deep waiting in both sessions
(unresolved at +/- 300 ms)". Never "the break-even moves" without the second clause.
