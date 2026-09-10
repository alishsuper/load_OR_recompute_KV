# LMCache on our SSD tier — TTFT by experiment

All arms: LMCache 0.5.4, Crucial, `PYTHONHASHSEED=0`, 1,000 requests per arm, all arms of a set in the
same session. TTFT in milliseconds. **Δ vs control** is the paired mean difference on the common request
indices, + meaning the arm is SLOWER than its set's control.

## T44 — the cap gate on LMCache
*Llama-2 TP2, LMCache disk 2 x 400 GB. runner printed FAILED from its own verify bug; analysis by hand (09-05)*

| arm | n | mean | p50 | p90 | p95 | p99 | max | hit tokens | Δ vs control |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | 1,000 | 7,664 | 9,147 | 9,928 | 10,038 | 10,917 | 13,981 | 218,624 | — (control) |
| + disk tier | 1,000 | 12,374 | 13,494 | 19,663 | 21,440 | 23,890 | 25,098 | 3,211,520 | **+4,710 ± 127** (n=1000) |
| + fixed 256 MB cap gate | 1,000 | 12,180 | 13,482 | 18,866 | 20,704 | 24,826 | 36,107 | 2,941,952 | **+4,516 ± 125** (n=1000) |
| + adaptive cap rule | 1,000 | 12,125 | 13,177 | 18,971 | 20,772 | 24,265 | 34,063 | 2,948,608 | **+4,461 ± 128** (n=1000) |

## T46 — THE WAIT RULE on LMCache
*Llama-2 TP2, LMCache disk 2 x 400 GB. banked set is w9; registered FAIL condition met on t3*

| arm | n | mean | p50 | p90 | p95 | p99 | max | hit tokens | Δ vs control |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | 999 | 7,605 | 9,074 | 9,879 | 9,956 | 10,779 | 13,966 | 215,296 | — (control) |
| + disk tier | 1,000 | 12,541 | 13,787 | 19,497 | 21,270 | 23,886 | 28,117 | 3,211,520 | **+4,946 ± 127** (n=999) |
| + disk + OUR WAIT RULE | 999 | 8,699 | 9,782 | 11,698 | 12,127 | 15,976 | 18,462 | 354,048 | **+1,095 ± 40** (n=998) |

## T49c11 — capacity-matched to our own tier
*Llama-2 TP2, LMCache disk 2 x 200 GB. the 400 GB footprint question: does the tier cost survive a fair budget*

| arm | n | mean | p50 | p90 | p95 | p99 | max | hit tokens | Δ vs control |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu-only (no disk) | 1,000 | 7,587 | 9,002 | 9,822 | 9,870 | 10,831 | 14,039 | 218,624 | — (control) |
| + disk tier | 1,000 | 10,832 | 11,496 | 17,366 | 18,810 | 20,945 | 23,088 | 2,379,520 | **+3,245 ± 106** (n=1000) |
| + disk + OUR WAIT RULE | 1,000 | 8,121 | 9,363 | 10,851 | 11,126 | 14,203 | 20,385 | 341,504 | **+534 ± 34** (n=1000) |

## T54 — STORE ADMISSION inside LMCache
*Llama-2 TP2, LMCache disk 2 x 400 GB. both arms carry the wait rule; the only difference is touch>=2 admission*

| arm | n | mean | p50 | p90 | p95 | p99 | max | hit tokens | Δ vs control |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| disk + wait rule | 1,000 | 7,946 | 9,237 | 10,211 | 11,127 | 16,394 | 23,517 | 364,288 | — (control) |
| + OUR STORE ADMISSION | 1,000 | 7,596 | 8,206 | 11,781 | 13,483 | 15,653 | 19,075 | 2,469,376 | **-350 ± 79** (n=1000) |

## T62 — admission ALONE (no wait rule)
*Llama-2 TP2, LMCache disk 2 x 400 GB. CONTROL HAS 111 of 1,000 REQUESTS WITH NO RECORDED TTFT (no errors); paired on the 889 that have one*

| arm | n | mean | p50 | p90 | p95 | p99 | max | hit tokens | Δ vs control |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| disk, no admission | 889 | 11,045 | 11,151 | 17,972 | 20,506 | 24,376 | 26,221 | 2,789,120 | — (control) |
| + OUR STORE ADMISSION | 1,000 | 7,509 | 8,269 | 11,057 | 12,605 | 15,857 | 18,321 | 2,502,656 | **-3,793 ± 162** (n=889) |

## Arms deliberately excluded

| arms | why they cannot be shown |
|---|---|
| `lm2_*, lm3_*, lm_cpuonly/lm_disk/lm_disk_gated` | 0 hit tokens -- PYTHONHASHSEED unset (risk 14, 09-04) |
| `lm_c9_disk, lm_c10_disk` | engine died at request ~890 on LMCache 0.5.4's eviction bug (risk 19) |
| `lm_w8_*` | superseded: an earlier build of the wait rule than the one T46 banked as w9 |

