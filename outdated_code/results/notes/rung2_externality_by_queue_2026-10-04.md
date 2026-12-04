# Rung 2 — what one load costs the others, stratified by the waiting queue (2026-10-04, off-GPU, EXPLORATORY)

Follows `queue_look_2026-10-03.md` (the professors' brainstorm of 09-30: "check the waiting queue too"). Not a registered
reading: T138's estimator and null, with one addition — vLLM's waiting-queue length at the request's start (10 s stats lines)
enters the strata as a bin (q ≤ 12 / 13–24 / ≥ 25), and beta is also estimated inside each bin. Script: `results/notes/scripts/` (exploratory, kept beside the note); originally the session scratchpad
`rung2_externality_by_queue.py` (reuses `tools/t138_externality.py`'s units, neighbour windows and re-randomisation null).
beta = ms of TTFT per neighbour that LOADS instead of recomputing; interval = beta ± 1.96 × the null's SD; `*` = clear of zero.

## Deep waiting (32 offered) — the state T138 could not measure

| model (arms) | B | T138's strata | + q-bin in the strata | q ≤ 12 | q 13–24 | q ≥ 25 |
|---|---|---|---|---|---|---|
| Llama-2, T136 (8 arms) | 4 | +412 (−260..+1,084) | +369 (−251..+988) | +518 (−91..+1,126) | −538 (wide, n 309) | +360 (−349..+1,070) |
| Llama-2, T136 (8 arms) | 8 | +364 (−292..+1,021) | +380 (−87..+848) | +219 (−278..+716) | **+339 (+13..+664) \*** | +532 (−750..+1,814) |
| Qwen2.5, T137 (8 arms) | 4 | −354 (−857..+149) | **−331 (−617..−44) \*** | −18 (−324..+288) | −381 (wide, n 237) | **−377 (−695..−59) \*** |
| Qwen2.5, T137 (8 arms) | 8 | −368 (−838..+102) | **−330 (−565..−96) \*** | −218 (−460..+24) | **−268 (−475..−62) \*** | **−677 (−1,313..−41) \*** |

## Anchor load (8 offered; q never above 4) — T138's own states, for scale

| model | B=4 | B=8 |
|---|---|---|
| Llama-2 | **+307 (+183..+432) \*** | +36 (−53..+125) |
| Qwen2.5 | **−154 (−230..−78) \*** | **−133 (−180..−86) \*** |

Qwen short hits (T140's q11 arms, ~730-token CPU-tier loads): −20 to −120, no interval clear of zero at any load.

## Reading

1. **The queue is the drift variable, and conditioning on it works.** Adding the q-bin to the strata narrows the deep-waiting
   interval on every row (Qwen ±503 → ±287 and ±470 → ±235; Llama B=8 ±657 → ±468) and makes the Qwen externality
   measurable under deep waiting for the first time — T138's "not measurable" was the queue's drift, not an absent effect.
2. **The sign per model holds under deep waiting:** a neighbour's load HELPS on Qwen (−330 per neighbour, both batches) and
   COSTS on Llama (+370–380, point estimates; one bin clear of zero at B=8) — the same signs as at the anchor.
3. **Per neighbour the effect is at least as large under deep waiting as at the anchor** (Qwen −330 vs −145; Llama +375 vs
   +307 / +36), and on Qwen B=8 it grows across the bins (−218 → −268 → −677). And each load has MORE neighbours there: the
   schedule's window is i ± (c−1), 14 requests at the anchor, up to 62 under deep waiting. One load's TOTAL effect on the
   others ≈ beta × window: about −2 s (Qwen) / +4 s (Llama) at the anchor, an order of magnitude more under deep waiting —
   larger than the request's own load-vs-recompute gap in every state measured. The engine-wide term is not a correction;
   under waiting it is the bigger term.
4. **What it would change.** On Qwen the term says "load" — the rule already loads every hit, so nothing changes. On Llama it
   says "recompute" — the rule already recomputes 80–90 % of hits under deep waiting and the term would flip the rest
   (ties, short hits): the engine-optimal policy on Llama at these states is never-load. So the term pushes each model
   to its corner; its test needs a state where the corner changes (see the large-batch sweep) or a never-load arm beside the
   rule within one arm's blocks.

## For rung 3 (after the meeting, the user's go)

GO as a design: the term lambda(q) = (neighbours exposed) × beta is measurable per model with q in the strata, and its sign is
stable. The registered test should be within-arm (blocked on/off, q logged per decision) on Llama under deep waiting with a
never-load block beside the rule's, and judged within q strata. Caveats: exploratory reading; Llama's deep-waiting intervals
still include zero at B=4; the neighbour window is the schedule's, an upper bound on who actually shared the engine.
