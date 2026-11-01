# T84: the stock-vLLM anchor on Qwen -- the same +/-640 ms as Llama, with the sign flipped (2026-09-12 05:30)

Three arms, Crucial, LMCache 0.5.4, Qwen2.5-7B TP1, disk 1 x 400 GB, 1,000 requests each, ONE session, all three
verdicts PASS, every effect gate PASS; the stock arm verified native at runtime (no tier, no LMCache, no connector).

    lm_qn1_stock     (native vLLM, GPU prefix cache only)   6,704 ms   read   0 GB  wrote   0 GB   0 hit tokens
    lm_qn1_cpuonly   (LMCache, CPU backend only)            6,055 ms   read   0 GB  wrote   0 GB   1.05 M hit tokens
    lm_qn1_both      (LMCache disk + wait rule + admission) 4,719 ms   read   0 GB  wrote  59 GB   2.53 M hit tokens

    t_a stock -> cpu-only    -649 +/- 32   t -20.3    LMCache's CPU tier is worth 649 ms against native vLLM on Qwen
    t_b cpu-only -> both   -1,336 +/- 45   t -29.4    T53's headline replicates (-1,381 yesterday): VALID, EXPECTED
    t_c stock -> both      -1,985 +/- 46   t -42.9    the whole configuration is 1,985 ms better than running nothing

## What this settles
1. THE SAME NUMBER, THE OPPOSITE SIGN. Llama (T81): LMCache's CPU tier +641 +/- 19 WORSE than native. Qwen (T84):
   -649 +/- 32 BETTER. The magnitude is a coincidence; the sign is not. It is set by the model's KV bytes per token
   (Llama-2 MHA 0.5 MB, Qwen2.5 GQA 56 KB): the same 16 GB CPU backend holds ~9x more Qwen context, the connector's
   lookup cost is paid per request either way, and vLLM's own GPU prefix cache is already catching most of Llama's
   reuse. The paper's two-model figure now has the native bar on both sides, and it is the cleanest single picture
   of the thesis: the tier's value is a property of the model's KV size, not of the tier.
2. ON QWEN THE DEVICE SEES NO READS. 0 GB read from the device in the both arm (59 GB written): Qwen's working set
   at 400 GB fits in the page cache, so the "SSD tier" is served from host RAM. That is why the tier helps -- and
   it is the regime IMNS/Dual-Blade describe, not a saturated device. Say so beside every Qwen number.
3. ADMISSION'S COST ON QWEN REPLICATES BY IMPLICATION. T53: disk alone -2,388 vs cpu-only, both -1,381. T84: both
   -1,336. Where reads are free, the counter's declined writes are lost hits (C11's gated statement: admit only
   where (recompute - read) < 0). T87 (the load rung) is the last Qwen cell.

## For the register
C5: the native anchor on both models (+641 / -649). C11: the Qwen cost of admission replicates. C10: the rule is
inert on Qwen (0% declines, T53) and costs nothing here either.
