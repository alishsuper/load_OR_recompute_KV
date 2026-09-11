# LMCache on our SSD tier — TTFT by experiment

All arms: LMCache 0.5.4, Crucial, `PYTHONHASHSEED=0`, 1,000 requests per arm, all arms of a set in the
same session. TTFT in milliseconds. **Δ vs control** is the paired mean difference on the common request
indices, + meaning the arm is SLOWER than its set's control.

## T44 — the cap gate on LMCache
*Llama-2 TP2, LMCache disk 2 x 400 GB. runner printed FAILED from its own verify bug; analysis by hand (09-05)*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | no | no | 1,000 | 7,664 | 9,147 | 9,928 | 10,038 | 10,917 | 0 | 0 | — **this is the baseline** |
| + disk tier | no | no | 1,000 | 12,374 | 13,494 | 19,663 | 21,440 | 23,890 | 1,388 | 1,799 | **+4,710 ± 127** |
| + fixed 256 MB cap gate | no | no | 1,000 | 12,180 | 13,482 | 18,866 | 20,704 | 24,826 | 1,322 | 1,936 | **+4,516 ± 125** |
| + adaptive cap rule | no | no | 1,000 | 12,125 | 13,177 | 18,971 | 20,772 | 24,265 | 1,327 | 1,932 | **+4,461 ± 128** |

## T46 — THE WAIT RULE on LMCache
*Llama-2 TP2, LMCache disk 2 x 400 GB. banked set is w9; registered FAIL condition met on t3*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | no | no | 999 | 7,605 | 9,074 | 9,879 | 9,956 | 10,779 | 0 | 0 | — **this is the baseline** |
| + disk tier | no | no | 1,000 | 12,541 | 13,787 | 19,497 | 21,270 | 23,886 | 1,471 | 1,799 | **+4,946 ± 127** |
| + disk + OUR WAIT RULE | **yes** (90% declined) | no | 999 | 8,699 | 9,782 | 11,698 | 12,127 | 15,976 | 82 | 2,966 | **+1,095 ± 40** |

## T49c11 — capacity-matched to our own tier
*Llama-2 TP2, LMCache disk 2 x 200 GB. the 400 GB footprint question: does the tier cost survive a fair budget*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | no | no | 1,000 | 7,587 | 9,002 | 9,822 | 9,870 | 10,831 | 0 | 0 | — **this is the baseline** |
| + disk tier | no | no | 1,000 | 10,832 | 11,496 | 17,366 | 18,810 | 20,945 | 901 | 2,233 | **+3,245 ± 106** |
| + disk + OUR WAIT RULE | **yes** (86% declined) | no | 1,000 | 8,121 | 9,363 | 10,851 | 11,126 | 14,203 | 65 | 3,049 | **+534 ± 34** |

## T54 — STORE ADMISSION inside LMCache
*Llama-2 TP2, LMCache disk 2 x 400 GB. both arms carry the wait rule; the only difference is touch>=2 admission*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| disk + wait rule | **yes** (90% declined) | no | 1,000 | 7,946 | 9,237 | 10,211 | 11,127 | 16,394 | 86 | 2,782 | — **this is the baseline** |
| + OUR STORE ADMISSION | **yes** (1% declined) | **yes** (73% declined) | 1,000 | 7,596 | 8,206 | 11,781 | 13,483 | 15,653 | 796 | 586 | **-350 ± 79** |

## T62 — admission ALONE (no wait rule)
*Llama-2 TP2, LMCache disk 2 x 400 GB. CONTROL HAS 111 of 1,000 REQUESTS WITH NO RECORDED TTFT (no errors); paired on the 889 that have one*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| disk, no admission | no | no | 889 | 11,045 | 11,151 | 17,972 | 20,506 | 24,376 | 938 | 1,942 | — **this is the baseline** |
| + OUR STORE ADMISSION | no | **yes** (74% declined) | 1,000 | 7,509 | 8,269 | 11,057 | 12,605 | 15,857 | 783 | 571 | **-3,793 ± 162** |

## T76 — THE FULL LADDER on Llama-2 (five rungs, one session)
*Llama-2 TP2, LMCache disk 2 x 200 GB. banked 09-11 05:38; every verdict and gate PASS; parity with no disk once both mechanisms run (t4 +20 +/- 63)*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | no | no | 1,000 | 7,624 | 9,071 | 9,891 | 9,958 | 10,857 | 0 | 0 | — **this is the baseline** |
| + disk tier | no | no | 999 | 10,995 | 11,965 | 17,038 | 18,693 | 21,003 | 906 | 2,232 | **+3,373 ± 105** |
| + disk + OUR WAIT RULE | **yes** (84% declined) | no | 1,000 | 8,138 | 9,390 | 10,906 | 11,285 | 14,143 | 66 | 3,168 | **+514 ± 31** |
| + disk + OUR STORE ADMISSION | no | **yes** (73% declined) | 1,000 | 7,566 | 8,160 | 11,694 | 13,259 | 16,067 | 745 | 602 | **-58 ± 64** |
| + disk + BOTH | **yes** (1% declined) | **yes** (72% declined) | 1,000 | 7,644 | 8,336 | 11,785 | 12,904 | 16,003 | 763 | 621 | **+20 ± 63** |

## T53 — THE FULL LADDER on Qwen2.5 (five rungs, one session)
*Qwen2.5-7B TP1, LMCache disk 1 x 400 GB. banked 09-11 13:27; every verdict and gate PASS; the tier HELPS as shipped, the rule is inert, admission hurts*

| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | read GB | wrote GB | Δ vs control |
|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | no | no | 1,000 | 6,068 | 6,794 | 8,628 | 8,902 | 9,834 | 0 | 0 | — **this is the baseline** |
| + disk tier | no | no | 999 | 3,677 | 3,746 | 6,661 | 7,462 | 8,816 | 20 | 170 | **-2,388 ± 60** |
| + disk + OUR WAIT RULE | **yes** (0% declined) | no | 999 | 3,657 | 3,729 | 6,631 | 7,418 | 8,853 | 20 | 170 | **-2,415 ± 59** |
| + disk + OUR STORE ADMISSION | no | **yes** (74% declined) | 1,000 | 4,711 | 5,016 | 7,405 | 8,103 | 8,785 | 0 | 59 | **-1,357 ± 46** |
| + disk + BOTH | **yes** (0% declined) | **yes** (74% declined) | 999 | 4,691 | 5,034 | 7,396 | 8,053 | 8,796 | 0 | 59 | **-1,381 ± 45** |

## Arms deliberately excluded

| arms | why they cannot be shown |
|---|---|
| `lm2_*, lm3_*, lm_cpuonly/lm_disk/lm_disk_gated` | 0 hit tokens -- PYTHONHASHSEED unset (risk 14, 09-04) |
| `lm_c9_disk, lm_c10_disk` | engine died at request ~890 on LMCache 0.5.4's eviction bug (risk 19) |
| `lm_w8_*` | superseded: an earlier build of the wait rule than the one T46 banked as w9 |

