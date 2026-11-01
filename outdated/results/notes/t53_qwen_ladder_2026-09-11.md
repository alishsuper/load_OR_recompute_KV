# T53: the LMCache ladder on Qwen -- the tier helps, the rule is inert, admission hurts (2026-09-11 13:27)

Five rungs, Crucial, LMCache 0.5.4, disk 1 x 400 GB, Qwen2.5-7B TP1, conc 8, 1,000 requests per rung, one session,
all five verdicts PASS, every effect gate PASS. Numbers from the runner's analysis block
(logs/t53_lmcache_qwen_chain.log) and the banked arms lm_q1_*.

    THE 2x2 (mean TTFT, ms)     no admission    + admission        cpu-only (no disk): 6,065
      no fetch rule                  3,677          4,711
      + fetch rule                   3,657          4,691

    t1 cpu-only -> +disk            -2,388 +/- 60   t -40.1     the tier HELPS as shipped
    t2 disk -> +rule                   -23 +/- 13   t  -1.8     the rule is INERT (declined 0% of disk hits, alone and beside admission)
    t3 cpu-only -> disk+rule        -2,415 +/- 59   t -40.6     the registered headline: PASS -- but -2,388 of it is the tier's own
    t6 disk -> +admission           +1,033 +/- 36   t +28.6     admission HURTS: it declines writes whose reads would have won
    t7 cpu-only -> +admission       -1,357 +/- 46   t -29.2     still better than no disk, worse than plain disk
    t5 rule -> both                 +1,035 +/- 37   t +28.2
    t8 admission -> both               -24 +/- 13   t  -1.8

## Reading
1. The tier's SIGN is model-dependent, and the two ladders now bracket it. Llama-2 (MHA, 64 MB chunks per rank, a
   read loses to recompute under queueing): the tier costs +3,373 as shipped (T76). Qwen2.5 (GQA, small KV per token,
   reads win): the tier gains -2,388 as shipped. Same drive, same LMCache, same client.
2. Novelty 1 is harmless where the queue never forms: 0% declines, -23 ms. That is what a zero-constant rule should
   do on a tier that wins -- it has nothing to decline. Its LMCache claim stays the Llama one (recovers 85% of a
   harmful tier's cost).
3. Novelty 2 is WRONG here, and its own price says why. C11's criterion values a write at P(reuse) x (recompute - read);
   on Qwen (recompute - read) is positive, so every reusable block is worth storing and touch>=2 throws hits away
   (+1,033 ms). The counter is the right rule only where reads lose to recompute (Llama). The paper must state
   admission as "the counter, gated on the measured read-vs-recompute sign" -- the sign is exactly the quantity
   novelty 1 measures live, so the two mechanisms are one principle after all: price the asymmetry, then act on the
   side where it pays.
4. For the scenario table: Llama cell = admission (parity, -73% writes; the rule when the write path is not yours);
   Qwen cell = neither (the tier as shipped; the rule is free to leave on). T87 (Sat) asks whether Qwen's cell
   changes under load; T85 (Sat) whether Llama's changes with reuse.

## What it does not show
Whether the rule would bind on Qwen at higher load (T87), and whether a price-form admission that admits when
(recompute - read) > 0 would recover Qwen's plain-disk number (it should, by construction; T55 on our own tier found
the price loses to the counter -- a different tier, and the T55 price used our tier's measured read, not LMCache's).
