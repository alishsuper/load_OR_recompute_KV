# T144 — the coin on Llama-2 at a light load: CONFIRMS — the gap closes when the load is light (2026-10-07, two sessions, 6 arms VALID)

Registration: `docs/notes/t144_llama2_light_coin_2026-10-06.md` (before any arm ran). Sessions m1 (seed 151, forward,
10-06 19:16–22:30) and m2 (seed 152, reverse, 10-06 22:55 – 10-07 02:09). Llama-2-7B, two GPUs, B=4, the page cache
evicted in every arm (the device served 1.00 of the loaded SSD bytes in all six). Reader: `tools/t144_analysis.py lm_m1 lm_m2`.

## Loaded − recomputed per hit token on hits with SSD chunks, µs (95 % interval)

| cell | load | session m1 | session m2 | LMCache's retrieve, µs/token | recompute price, µs/token |
|---|---|---|---|---|---|
| s — hits 1,536 / 3,328 | light: one request in flight, issued ≥ 8 s apart | **−15 [−47, +17]** | **−21 [−49, +6]** | 145 / 146 | 146 / 147 |
| l — hits 3,328 / 6,656 | light, the same | **+91 [+71, +111]** | **+85 [+62, +109]** | 327 / 309 | 233 / 234 |
| l — the control | anchor: up to 8 offered (T136's cell) | +280 [+91, +469] | +339 [+154, +525] | 408 / 439 | 438 / 359 |

In ms: s light −27 [−86, +31] and −39 [−89, +11]; l light +346 [+269, +423] and +326 [+236, +416]; the control +1,074
[+350, +1,798] and +1,302 [+590, +2,015].

**VERDICT: CONFIRMS — on Llama-2 the gap closes when the load is light.** In both sessions both light cells lie wholly
below the registered bar of +130 µs per hit token, and the control beside them is wholly above zero, as in T136 (whose four
anchor estimates were 188, 249, 345 and 465).

## What it says

* **Llama-2's sign belongs to the state, not to the model.** At the anchor load recompute beats loading by about 300 µs per
  hit token; with one request in flight the short-hit cell is a tie in both sessions — a load costs 145 µs per token and
  recomputing 146.
* **The long-hit light cell closes most of the gap, not all of it** (+91 and +85 against +280 and +339 beside it). Its
  loads cost 327 and 309 µs per token, more than twice the short-hit cell's: a long-hit request stores up to 3.5 GB of new
  KV and the next request is issued 8 s after it, so the drive is still writing when the next load arrives. That cell is
  lighter, not idle. T145 runs it with 15 s between requests and the same coin seeds.
* **No flip**: no light cell has loading wholly faster. The registration reported a flip as the strong form and did not
  require it.
* The recompute price the engine read follows the batch as before: 146 at one in flight on 3,400-token prompts, 233 on
  6,800-token prompts, 359–438 at the anchor load.

## For the claims

Proposition 1 — the faster path depends on the state — now has a direct test on one model, one GPU pair and one drive: the
same hits, decided by the same coin, lose 300 µs per token to loading at the anchor load and tie at a light one. With
T143 (Qwen: loading wins with every load read from the device) and T142 (Llama-3: loading wins like Qwen), the picture is:
loading loses only where the tier's own write stream keeps the drive busy — Llama-2's 1 GB/s at the anchor load.

## Cost and caveats

About 4.4 TB of drive writes per session. Two sessions = two draws of the coin; the light cells agree closely across them
(−15 / −21 and +91 / +85). The anchor control was sized from T136 (1,000 requests); the light cells have about 100 SSD hits
per coin side. One machine, one drive at 82 % of its rated life.
