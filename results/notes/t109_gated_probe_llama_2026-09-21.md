# T109 — gated admission on Llama-2, third run: the bounded probe, then the skip-existing put (2026-09-21)

**Session:** Mon 09-21 01:03–03:22, Crucial, LMCache 0.5.4, Llama-2-7B TP2, 2 × 200 GB, 1,000 requests per arm, conc 8, one session,
control first. T107's gated env byte for byte plus ONE fix per arm: `RLKV_LMCACHE_WAIT_PROBE_STALE_S=60` (arm 2), then
`RLKV_LMCACHE_SKIP_EXISTING_PUT=1` beside it (arm 3). Three arm verdicts PASS, every effect gate PASS (300 / 600 / 900, including
"the rule declines and the probe fires"), every arm stamped a clean tree (arm files committed between arms). Pairing WARN:
`one_variable` (the client's provenance cannot see the engine's env). Analysis: `tools/t109_analysis.py lm_g3`.

| arm | mean TTFT | cpu-only → arm | device read / wrote | writes vs store-all (2,232 GB) |
|---|---|---|---|---|
| `lm_g3l_cpuonly` (parity reference) | 7,621 ms | — | 0 / 0 GB | — |
| `lm_g3l_probe` (gated + probe) | 7,761 ms | **+141 ± 67** (t +2.1, n = 998) | 586 / **1,352 GB** | 61 % (T107: 94 %) |
| `lm_g3l_probe_skip` (gated + probe + skip-existing) | 8,056 ms | **+435 ± 69** (t +6.3, n = 1,000) | 761 / **957 GB** | 43 % |

**Registered verdict (T102's Llama bars, unchanged): both arms INCONCLUSIVE.** Probe arm: latched on every rank, parity met (+141,
bar ±300), writes missed (61 %, bar 30 %). Probe + skip arm: latched, parity missed by 135 ms (+435; the FAIL bar of +500 is not
met), writes missed (43 %). The registration stated before the run that ~1,000 GB (45 %) was the floor the opening and admission
imply; the skip arm landed on it.

## What worked: the rule keeps measuring

T107's rule took one 201 MB/s sample, declined 215 of 216 priced hits and never measured again. Here (`tools/wait_arm_trace.py`):

| arm | priced | declined | probes | reads | rate, lowest → final | state |
|---|---|---|---|---|---|---|
| `lm_g2l_gated` (T107) | 216 | 215 | — | 13 | 201 → 201 MB/s | FROZEN |
| `lm_g3l_probe` | 563 | 84 | 4 | 6,676 | 720 → 2,634 MB/s | MEASURING |
| `lm_g3l_probe_skip` | 677 | 184 | 8 | 7,198 | 822 → 1,766 MB/s | MEASURING |

Both ranks probed the same hits (identical read counts on the two ranks in both arms — the wall-clock slot works), and both arms
went UNDER the 873 MB/s break-even (720 and 822 MB/s; arm 3 sat at 869 MB/s at request 300 — exactly where six earlier sessions
froze for good) and came back. After the latch the rule declined 58 of 490 priced hits (12 %) and 163 of 597 (27 %); T107: 185 of 185.

## What admission does to the reads — the footprint, seen live

With admission on, a one-document load took **0.91 s on average against 1.00 s to recompute** (median 0.41 s; 22 % of loads slower
than recompute) in the probe arm, where the same load took 2.03 s under store-all in T108. By quarter of the run, cpu-only → probe
arm: **+909 ± 140 / −817 ± 82 / −322 ± 135 / +791 ± 139**. The first quarter is the store-all opening; in the middle half the
tier is FASTER than cpu-only; the last quarter loses again (cause not
established: eviction at the 2 × 200 GB cap and the return of write pressure are the candidates). The skip arm: +1,237 ± 177 /
−111 ± 55 / −282 ± 134 / +895 ± 135.

## What did not: the write bar, and the skip arm's TTFT

- **The opening alone is ~70 % of the write bar.** The gate needs 30 priced hits with half of the last 60 losing; the early hits WIN
  (the drive is not saturated yet), so it latched at priced hit 72 and 80, about seven minutes after the engine came up. Device
  writes before the latch: ~511 GB and ~467 GB (5-minute samples, interpolated) against a bar of 670 GB. After it: ~841 GB (probe)
  and ~491 GB (probe + skip). The bar cannot be met by this design without a shorter opening.
- **Skip-existing saves writes and the arm was slower.** 2,782 re-offered chunks per rank were not written again (957 vs 1,352 GB, −29 %),
  and probe → probe + skip is **+296 ± 81 ms (t +3.6)**. Cause not established — one session, sequential arms, no interleaved
  control; the skip arm read more (761 vs 586 GB) and its loads were slower (one-document mean 1.15 s vs 0.91 s). A candidate worth
  testing before anything else: a dropped re-put also drops whatever refresh of the key's recency the put performed, so hot chunks
  may be evicted sooner. Needs a replicate before it is believed in either direction.

## What this does to the claims

- **Novelty 2 (C11):** one latch per engine holds (third session), and with the probe the read path stays alive after the latch. Parity
  met in the probe arm (+141 ± 67). The write saving is real but half of what was registered (61 % → 43 % of store-all); the
  registered bar (30 %) is not met, so the Llama half stays **INCONCLUSIVE** and the deck's "not yet shown: the saving in writes
  under the gate" stays exactly true.
- **Novelty 1 (C10):** the bounded probe does what §5.3 of the proposal says a probe should — it costs a handful of loads (4 and 8
  in ~33 minutes) and un-freezes the rule twice from under the break-even. It stays "open, not claimed" in the proposal, as agreed.
- **Owed:** a shorter opening (latch on the first N priced hits of which half lose, or seed the gate from the previous run's sign);
  a replicate of the skip arm with the recency question instrumented; T110 (running next) tests the corrected wait estimate, which
  rides on this probe.
