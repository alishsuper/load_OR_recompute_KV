# T107 — T102's Llama pair again, with one admission latch per engine (2026-09-20)

**Session:** Sun 09-20 16:56–18:46, Crucial, LMCache 0.5.4, Llama-2-7B TP2, 2 × 200 GB, 1,000 requests per arm, conc 8, one session,
control first; T102's gated env byte for byte, on the T102b hook (the preflight demanded `admit_gate_published`). Both arm verdicts
PASS, every effect gate PASS (including the new "every rank that sees store offers is latched"), both arms stamped a clean tree.
Pairing WARN: `one_variable` (the client's provenance cannot see the engine's env) and `tier_temp` (44 °C vs 48 °C at start).

| | mean TTFT | device read / wrote |
|---|---|---|
| `lm_g2l_cpuonly` (LMCache cpu-only, the parity reference) | 7,621 ms | 0 / 0 GB |
| `lm_g2l_gated` (disk + wait rule + gated admission, one latch per engine) | 7,990 ms | 1.7 / **2,105 GB** |

**tL = +368 ± 18 ms (t +20.9, n = 1,000).** By quarter of the run: +197 ± 43 / +168 ± 23 / +582 ± 31 / +526 ± 33.
**Registered verdict: INCONCLUSIVE** — latched; parity missed by 68 ms (bar ±300; the FAIL bar of +500 is not met); writes 94 % of the
store-all arm (bar 30 %).

## What worked: one decision per engine

Both ranks latched at the same priced hit — 30, with 30 of 30 lost — at 18:17:53, and both published the marker. T102's rank split
(one rank latched at hit 81, the other never) is gone. The analysis read each rank's last stats line:
`{'Worker_TP1': True, 'Worker_TP0': True}`.

## What did not: the fetch rule went blind, after ONE sample

The registration predicted the write bar would be missed because of a ~7-minute store-all warm-up. **That was the wrong mechanism.**
The gate was open for under four minutes and stored only 2,977 offers in that time. What happened instead:

- The rule's one cold-start fetch (13 reads, 18:15) ran against the opening write burst and measured **201 MB/s**.
- At 201 MB/s every hit loses (a one-document load prices at ~4.3 s against 1.0 s to recompute), so every priced hit after it was
  declined: **215 of 216**, and **185 of 185 after the latch**.
- A declined hit is not read, so the rate was never refreshed: `reads` stayed at 13 and `wait_svc_mbps` at 201 **for thirty minutes**.
- Every reused chunk was therefore recomputed, offered to the store path again, admitted on its second sighting — and written again:
  **15,617 of 24,949 offers stored**, 2,105 GB. The second half of the run is also the slower half (+582 / +526 ms).

T76's ungated "both" arm (admission from the first request) reaches parity with 73 % fewer writes because there the drive never
saturates, the first samples are fast, the rule fetches 99 % of priced hits and therefore keeps measuring. The gate's store-all opening
is exactly what poisons the first sample.

## What it means

1. The one-latch-per-engine fix is validated.
2. **Gated admission needs a fetch rule that keeps measuring.** The bounded probe (proposal §5.3: fetch one priced hit when the held
   rate is older than a staleness window) is not an optional refinement: without it one bad early sample disables the tier's read path
   for the whole run, and with it disabled the counter re-writes every reused chunk. A cheaper companion: forget the held rate at the
   moment the latch closes, since it was measured in the regime the latch just ended.
3. Separately, declining a hit by reporting a MISS makes LMCache store the recomputed chunks again; LMCache's own `min_retrieve_tokens`
   path skips the retrieve but keeps the hit for the save-skip. That is the better integration point for the adaptive threshold, and it
   fits the framing of novelty 1 (their threshold, made dynamic).

**Next:** build the probe (behind an env flag, default off, with its counters in the effect gate) and run this pair a third time.
