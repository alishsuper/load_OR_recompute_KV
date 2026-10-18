# T175: the Llama-3 control, clean -- on the same two GPUs as Llama-2, does loading still beat recomputing? (registered 2026-10-18, before any arm ran)

## Why

Qwen2.5 runs on one GPU, Llama-2 on two: comparing them, the KV per token (57 KB against 512 KB) and the GPU count change together.
Llama-3-8B runs on the same two GPUs as Llama-2 (TP=2, the same 65,536-token GPU cache) with a quarter of its KV per token (GQA,
128 KB). T142 found loading faster on Llama-3 at every hit length (-211 to -261 us per SSD token), the opposite of Llama-2 on the
same GPUs -- but with the page cache on (some loads may have come from memory) and LMCache's copy (T162: broken on the fused layout).
The user, 10-18: "go with B, run the clean Llama-3 control" (and asked: "will we run on the fixed version?" -- yes).

## Step 0: the answer check (our copy has not been checked on Llama-3)

T163 checked our copy on Llama-2 and Qwen2.5 only. `scripts/t162_output_check.sh llama3 fix` (a `llama3` phase added: T142's
model, TP=2, 4 GiB of KV per GPU, hiloc4800T3L): engine A = vLLM + LMCache CPU tier with RLKV_FUSED_COPY_FIX=1, engine B = vLLM's
own prefix cache (the control), 16 prompts sent twice, greedy. T162's verdict unchanged: CORRECT if the loaded answers' median
leading match is >= 16 of 32 tokens and their exact share >= the control's - 0.25. Valid only if engine A's serve log carries the
fix's banner. **Not CORRECT: the launcher runs no timing arm.**

## Step 1: the timing cell

`scripts/t175_llama3_ssd.sh llama3 <suffix> <seed>` is `scripts/t173_ssd_rest.sh` verbatim except the named lines (Llama-3 only, as
T142 ran it; one cell; its workload). T166's SSD cell: the coin at 0.5 per hit, disk on, the page cache evicted for the whole arm,
the CPU tier 16 GB per rank, RLKV_FUSED_COPY_FIX=1. Llama-3-8B TP=2, the busy load (stoch_a, up to 8 offered), B = 4, hiloc4800T3L
(long hits), 1,000 requests. Two sessions: u9 (seed 651) and v9 (seed 652) -- names no file carries. Arms `lm_u9t_s8b4`,
`lm_v9t_s8b4`. Launcher `scripts/gated_t175_launch.sh`, after T174's FINISHED marker.

## What is read (fixed now) -- `tools/t175_analysis.py lm_u9 lm_v9`

**The measure, T142's:** on hits with SSD chunks, d = mean TTFT(loaded) - mean TTFT(recomputed), ms, with its 95 % interval;
g = d per hit token, us. **CONFIRMS** "loading is faster on Llama-3 on the same two GPUs" if d's interval lies wholly below zero in
both sessions; **REFUTES** if wholly above zero in both; **INCONCLUSIVE** otherwise.

**Valid per arm:** T173's checks (banked; the evictor ran; the device served >= 0.80 of the loaded SSD bytes; >= 15 loaded SSD hits;
no Errno 28; the fix's banner) and T142's (>= 15 hits with SSD chunks on each coin side).

**Reported beside it, not judged:**
- the same d and g on Llama-2 in the same set-up -- T166's busy arms (the coin at 0.5, the page cache evicted, our copy), computed
  at this registration: `lm_c5l_s8b4` **+1,029 [+294, +1,764] ms, g +268**; `lm_d5l_s8b4` **+1,785 [+1,039, +2,531] ms, g +465**
  (recompute faster);
- the SSD load per token (mean / P90 / max) and the rule's recompute price on Llama-3;
- T142's gap on its page-cache-on arms: -211 to -261 us per token.

## Cost

About 3 hours after T174: the answer check about 40 minutes (two engines), two arms of about 45 minutes with their cool-downs. Drive
writes under 1 TB.
