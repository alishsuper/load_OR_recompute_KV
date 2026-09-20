# T110 — the corrected rule against the fixed threshold, on both models: the wait measured from finished loads (2026-09-21)

**Session:** Mon 09-21 04:10–06:54, Crucial, LMCache 0.5.4, 1,000 requests per arm, conc 8, one session per model, control first in
each pair. Llama-2-7B TP2 on 2 × 200 GB, Qwen2.5-7B TP1 on 1 × 400 GB. Mode A, chosen by the launcher at T109's marker from T109's
own probe arm (3 effect gates passed, 0 failed, arm verdict PASS). Four arm verdicts PASS, every effect gate PASS (including "whole
loads are timed"), every arm stamped a clean tree (arm files committed between arms). User 09-21 01:10: "go A".
Analysis: `tools/t110_analysis.py lm_f1 --mode A`; rule state and load times: `tools/wait_arm_trace.py`.

**The change under test** (`RLKV_LMCACHE_WAIT_FINISHED=1`, default off): the hook times every whole load (`LMCacheEngine.retrieve`,
the span of LMCache's own "Retrieved … cost" line), subtracts the transfer time of the disk bytes read inside it, keeps an EMA of
what is left — the wait — and prices a hit with that wait + own bytes ÷ rate wherever that is the larger price. T109's bounded
probe (60 s) keeps it measured once it declines. This is the definition of Q the 09-21 deck and proposal §5.1 state.

| arm | mean TTFT | device read / wrote |
|---|---|---|
| `lm_f1l_minret` (Llama, LMCache's `min_retrieve_tokens=4096`, the control) | 8,395 ms | 249 / 2,239 GB |
| `lm_f1l_fin` (Llama, corrected rule) | 8,305 ms | 38 / 3,140 GB |
| `lm_f1q_disk` (Qwen, as shipped, the control) | 3,647 ms | 20 / 170 GB |
| `lm_f1q_fin` (Qwen, corrected rule) | 3,655 ms | 20 / 170 GB |

Second minus first, negative = second faster:

| pair | delta | t | registered bar |
|---|---|---|---|
| Llama K = 4,096 → corrected rule | **−90 ± 91** | −1.0 | ≤ +300 (FAIL if > +300 at t ≥ +3) |
| Qwen as shipped → corrected rule | **+8 ± 12** | +0.6 | within ±100 (FAIL if > +100 at t ≥ +3) |

**Registered verdict: PASS** — *one rule, right on both models*: on Llama-2 it ties the fixed threshold that beat it in T108 (−90 ms, t −1.0); on Qwen it is silent (+8 ms, t +0.6) where the same K cost +1,625 ± 39 (T108). Validity met on both models (finished loads sampled: 33 and 580; Llama hits priced with their wait: 257). Pairing WARN on both pairs: `one_variable` (the client cannot see the engine's env) and `tier_temp` (arms started 3 °C apart, limit 2).

**One session — a headline needs three.**

## Llama-2: the fixed threshold no longer beats the rule

In T108 the fixed threshold beat the rule by +2,248 ± 122 ms; the rule had priced bytes in flight, loaded 561 of 569 priced hits and
recovered 311 ms. With the wait measured from finished loads the same comparison is −90 ± 91 ms: a tie.

| | T108 `lm_k1l_wait` (bytes in flight) | T110 `lm_f1l_fin` (finished-load wait + probe) |
|---|---|---|
| priced / declined | 569 / 8 (1 %) | 248 / 212 (85 %) on rank 0; 258 / 221 on rank 1 |
| probes | — | 23 and 24 |
| finished loads sampled | — | 33 (0 overlapping, 4 without disk bytes) |
| the wait it priced with | 330 ms (its last price) | EMA median 2.9 s, range 0–4.3 s |
| K → this arm | +2,248 ± 122 | **−90 ± 91** |

By quarter, K → corrected rule: +42 / +293 / −977 / +276 ms. The probes are not free here: under full writes a probe load takes
5–7 s, and ~23 of them in one arm is of the order of 100–150 ms of mean TTFT — inside the band, and the price of staying measured.

## What it costs: writes

The corrected arm wrote **3,140 GB against the K arm's 2,239 GB (+40 %)**. A hit the hook declines reads as a MISS, so LMCache
recomputes the chunk and stores it again (T107's finding); LMCache's own threshold keeps the hit count and skips the re-save. T109's
skip-existing put was NOT on in this arm (one variable per arm). This is the concrete reason to integrate the rule at LMCache's
`min_retrieve_tokens` decision point rather than at `contains()`: same decision, no re-write.

## Qwen: silent and free, with the correction on

The corrected rule priced 630 hits and declined **0**; it sampled 580 finished loads and its wait EMA never exceeded 23 ms (whole loads take 0.02 s against 0.8 s to recompute; rate 8.6–11.6 GB/s); no probe was ever needed. As shipped → corrected rule: **+8 ± 12 ms**. This is the fourth banked "silent and free" on Qwen (T53 −23 ± 13, T96 +19 ± 11, T102 +14 ± 11) and the first with the finished-load wait. The fixed threshold that ties the rule on Llama-2 costs Qwen +1,625 ms (T108, skipping 76 % of hits that would all have won).

## Known limits, stated before the run and seen in it

- Each TP rank keeps its own wait EMA: the ranks priced 248 and 258 hits and declined 212 and 221 — they split on a handful of hits
  and the engine followed the declining rank. One decision per engine (as the admission latch has) is owed for the fetch rule too.
- The EMA weight is the rate's (0.9 / 0.1); under probes alone it follows a recovering drive slowly. That is the alternating-load
  experiment's question, not this one's.
- One session. A headline needs three.

## What this does to the claims

- **Novelty 1 (C10):** the pair T108 + T110 is the cross-model evidence the proposal's §7 asks for first: a fixed token count is right on one model (T108 Claim A), the measured rule is right on both (T110) — once the wait is measured from finished loads. The inequality and its threshold form were never the defect; the estimator was (T108), and this is its fix.
- **What it is NOT:** not a win over the best fixed threshold on Llama-2 (a tie: −90 ± 91), not shown across time on one model (the alternating-load experiment), not replicated (one session), and it writes 40 % more than LMCache's own threshold until it is integrated at `min_retrieve_tokens`' decision point or run with the skip-existing put.
- **Owed, in order:** two more sessions of this pair; the rule at LMCache's threshold point (no re-write); one decision per engine for the fetch rule; the alternating-load experiment.
