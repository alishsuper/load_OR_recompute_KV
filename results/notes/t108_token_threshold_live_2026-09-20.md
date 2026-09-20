# T108 — the token-size rule, run live: LMCache's own `min_retrieve_tokens` on both models (2026-09-20)

**Session:** Sun 09-20 19:23 – Mon 09-21 00:15, Crucial, LMCache 0.5.4, 1,000 requests per arm, conc 8, one session per model, control
first. Llama-2-7B TP2 on 2 × 200 GB, Qwen2.5-7B TP1 on 1 × 400 GB. K = 4,096 tokens (`LMCACHE_MIN_RETRIEVE_TOKENS`): a hit here is
one document (3,328 tokens) or two (6,656), so 4,096 is the only threshold that is a policy of its own. Six arm verdicts PASS, every
effect gate PASS, every arm file committed between arms so each arm stamped a clean tree. Pairing WARN: `one_variable` (the client's
provenance cannot see the engine's env). Analysis: `tools/t108_analysis.py lm_k1`.

| arm | mean TTFT | device read / wrote |
|---|---|---|
| `lm_k1l_cpuonly` (Llama, LMCache cpu-only) | 7,634 ms | 0 / 0 GB |
| `lm_k1l_disk` (Llama, LMCache as shipped) | 10,799 ms | 899 / 2,236 GB |
| `lm_k1l_minret` (Llama, K = 4,096) | 8,238 ms | 252 / 2,233 GB |
| `lm_k1l_wait` (Llama, our measured rule) | 10,485 ms | 875 / 2,263 GB |
| `lm_k1q_disk` (Qwen, LMCache as shipped) | 3,662 ms | 22 / 170 GB |
| `lm_k1q_minret` (Qwen, K = 4,096) | 5,287 ms | 20 / 172 GB |

Second minus first, negative = second faster:

| pair | delta | t |
|---|---|---|
| Llama cpu-only → disk | +3,165 ± 101 | +31.4 |
| Llama disk → K | **−2,561 ± 111** | −23.0 |
| Llama disk → our rule | −311 ± 96 | −3.2 |
| Llama K → our rule | **+2,248 ± 122** | +18.4 |
| Qwen disk → K | **+1,625 ± 39** | +41.8 |

(Plain text for the queue and the claims register: -2,561 +/- 111, +2,248 +/- 122, -311 +/- 96, +1,625 +/- 39.)

## Claim A — PASS: one threshold, two signs

The same K skipped 914 of 1,000 hits on Llama (91 %) and 757 of 1,000 on Qwen (76 %) — both inside the 5–95 % validity band. It
recovered 2,561 ms where loads lose and cost 1,625 ms where every load wins. A token count typed in before serving cannot be right
on both models. This is the half of novelty 1 that was registered as a pass bar, and it held.

## Claim B — reported as registered: the fixed threshold BEAT our rule on Llama, by 2,248 ms

The stated expectation was a tie within ±300 ms. It was not a tie. Our rule priced 569 hits and **declined 8**; it loaded 561 and
recovered 311 ms of the tier's 3,165 ms cost. The threshold declined 91 % and recovered 2,561 ms.

## Why: the rule as built has two defects, and the earlier wins came from the first

**1. Decline is an absorbing state, and the earlier sessions fell into it.** The rate the rule prices with is an average of the
throughput of the reads it ALLOWS. Once it declines everything it has no reads, so the rate never moves again. A one-document hit
breaks even at 873 MB/s per rank (872 MB against 998 ms of prefill; the tool derives 874 from the arm's own lines). `wait_svc_mbps` in every banked wait-only Llama arm
(`tools/wait_arm_trace.py <arm>`, last stats line per rank):

| arm | priced | declined | reads | final rate, MB/s (rank 0 / rank 1) |
|---|---|---|---|---|
| `lm_w9_disk_wait` | 481 | 435 | 650 | 866 / 870 |
| `lm_c9_disk_wait` | 258 | 1 and 217 | 572 | 881 / 871 — the ranks split either side of 873 |
| `lm_c10_disk_wait` | 260 | 221 | 546 | 866 / 860 |
| `lm_c11_disk_wait` | 274 | 235 | 546 | 843 / 831 |
| `lm_s1_disk_wait` (T76) | 251 | 211 | 559 | 858 / 860 |
| `lm_s1_rule` (T76) | 529 | 478 | 715 | 865 / 867 |
| `lm_m1_disk_wait` (T82) | 261 | 221 | 572 | 866 / 859 |
| `lm_g1l_gated` (T102) | 265 | 1 and 213 | 728 | 882 / 847 — split again |
| `lm_g2l_gated` (T107) | 216 | 215 | 13 | 201 / 201 — one sample |
| **`lm_k1l_wait` (tonight)** | 569 | **8** | **8,241** | 2,416 / 2,422 (lowest 1,032 / 1,056) |

In every earlier session the average slid just under 873 MB/s within the first ~550–730 reads and froze there; the rule then
declined every hit for the rest of the run. **Those sessions measured "never load after the first minutes", not a rule that follows
the drive.** Tonight the dip bottomed at 1,032 MB/s, never crossed the line, and the rule kept loading. The result of a wait arm has
been decided by which side of a knife-edge one average landed on.

**2. The rule under-measures the wait.** LMCache's own per-load timing (`Retrieved … cost … ms`, same tool), one-document
loads, per rank:

| arm | n | mean | median | p90 | slower than recompute |
|---|---|---|---|---|---|
| `lm_k1l_wait` | 926 | 2.03 s | 0.99 s | 5.50 s | 49 % |
| `lm_k1l_disk` | 952 | 2.04 s | 1.02 s | 5.18 s | 51 % |

A one-document load took **2.0 s against 1.0 s** to recompute, on average, in both arms — yet the rule priced almost every one of
them as a win, because it prices `(bytes in flight + own bytes) / per-chunk throughput` and the wait that loads actually suffer
(behind writes, and behind the other rank's reads) is not in "bytes in flight". Fitting wait + bytes ÷ rate to the means of the one-
and two-document loads gives 1,041 MB/s per rank and **1.19 s of wait per load** (as-shipped arm: 960 MB/s, 1.13 s). Put into the
proposal's threshold h* = Q / (R·p − k) with k = 256 KiB per token per rank and p = 0.3 ms: **h* ≈ 24,800 tokens** (as-shipped arm:
42,200), against a context of 8,192. The correctly measured rule says "never load" in this regime — which is what K = 4,096 nearly does, and why it won.

## The drive is not the cause

The as-shipped arm's load times, device totals and TTFT are the same tonight as in c11, s1 and m1 (+3,165 tonight; +3,373 in T76).
What changed between "the rule works" and "the rule does nothing" is only whether the average crossed 873 MB/s.

## What this does to the claims

- **Stands:** the rule as an inequality (Proposition 1, and its threshold form h*), and Claim A — no fixed token count is right on
  both models. Qwen: the rule is silent and free (three banked runs).
- **Withdrawn as evidence:** "the measured rule recovers 2,859 of 3,373 ms" (T76) and its siblings. The recovery is real, but it
  is what never-load recovers; the rule reached it by freezing, not by measuring. Do not cite it as the adaptive rule working.
- **Owed before novelty 1 can be called shown:** (a) measure the wait from FINISHED loads (what LMCache already logs per load),
  not from bytes in flight; (b) keep measuring after a decline — T109's bounded probe; (c) the alternating-load experiment, where no
  fixed threshold can be right. Until then novelty 1 is a design with one half shown (Claim A), which is how Monday's deck states it.

## How to read any wait arm from now on

Before reading its TTFT, read its last stats line per rank: `wait_decisions`, `wait_defer`, `reads`, `wait_svc_mbps`. A rate parked
just under 873 MB/s with a few hundred reads means the rule froze and the arm is a never-load arm. Ranks either side of 873 means the
engine followed the declining rank (the lookup takes the minimum over ranks).
