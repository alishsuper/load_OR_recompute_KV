# T81: the stock-vLLM anchor -- LMCache's own CPU tier is +641 ms WORSE than native vLLM (2026-09-11 21:40)

Three arms, Crucial, LMCache 0.5.4, Llama-2 TP2, disk 2 x 200 GB, 1,000 requests each, ONE session, all three
verdicts PASS, every effect gate PASS. The stock arm is the same binary, flags, scope and GPU-KV budget as the
LMCache arms with everything tiered removed (no --kv-transfer-config, no LMCACHE_*, no hook on PYTHONPATH); its
serve log carries the STOCK VLLM ARM banner and no tier, no LMCache and no connector lines (verified at runtime).

    lm_n1_stock     (native vLLM, GPU prefix cache only)   6,963 ms   read     0.0 GB  wrote     0.0 GB   0 hit tokens
    lm_n1_cpuonly   (LMCache, CPU backend only)            7,604 ms   read     0.0 GB  wrote     0.0 GB   215,296 hit tokens (~3% of prompt tokens)
    lm_n1_both      (LMCache disk + wait rule + admission) 7,312 ms   read   743.2 GB  wrote   605.5 GB   2,432,768 hit tokens (~36%)

    t_a stock -> cpu-only    +641 +/- 19   t +34.3    LMCache's CPU tier COSTS 641 ms against native vLLM
    t_b cpu-only -> both     -291 +/- 61   t  -4.8    the disk tier with both mechanisms BEATS cpu-only here
    t_c stock -> both        +350 +/- 62   t  +5.6    the whole LMCache configuration is still 350 ms worse than native

## What this changes
1. THE BASELINE IS NOT FREE. Every LMCache number in this project was anchored to LMCache's own cpu-only arm.
   Against what people actually run -- vLLM with its native GPU prefix cache and no connector -- LMCache's CPU
   tier costs 641 ms per request on this workload. The reason is visible in the hit counters: the 16 GB CPU
   backend serves ~3% of prompt tokens while the connector's lookup path is paid on every request. vLLM's own
   prefix cache is already catching most of hiloc4800L's 78% KV reuse, on the GPU, for free.
2. OUR MECHANISMS RECOVER PART OF IT, NOT ALL. disk + wait rule + admission serves ~36% of prompt tokens and
   takes back 291 ms of the 641, leaving +350 ms against native. The honest sentence is therefore
   "our two mechanisms remove the disk tier's cost and part of LMCache's own overhead" -- NEVER "the tier is free"
   in absolute terms.
3. t_b DISAGREES WITH T76 AND THE INTERVALS DO NOT OVERLAP. T76 (09-11 05:38): cpu-only -> both = +20 +/- 63.
   T81 (09-11 21:40): -291 +/- 61. Same configuration, same budget, same workload, 16 hours apart; the cpu-only
   arms agree (7,624 vs 7,604) and the both arms differ (7,644 vs 7,312) at similar hit volume (2.40M vs 2.43M
   hit tokens). Session-level variation of ~330 ms in the both configuration is the honest reading. Report both
   intervals side by side; the defensible joint statement is "between free and modestly better than cpu-only",
   never a single point estimate.

## For the deck
The five-bar LMCache ladder needs a sixth bar on its left: native vLLM. Without it a reader assumes cpu-only is
the floor, and it is not. T84 (Qwen, Sat ~01:30) asks the same question on the second model -- where the disk
tier already helps by 2.4 s, the anchor may well land the other way.
