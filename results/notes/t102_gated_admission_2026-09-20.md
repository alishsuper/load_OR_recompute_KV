# T102 — gated store admission on LMCache: one configuration for both models (2026-09-20)

**Session:** Sun 09-20 13:08–16:15, Crucial, LMCache 0.5.4, 1,000 requests per arm, conc 8, one session (Llama-2 TP2 2 × 200 GB, then
Qwen2.5 TP1 1 × 400 GB), one gated env on both models (`RLKV_LMCACHE_ADMIT_GATED=1` + wait rule + touch ≥ 2; only the measured
prefill constant differs). Every arm verdict PASS, every effect gate PASS, every arm stamped a clean tree (each arm's file was
committed before the next arm started). Pairing: WARN on both pairs — `one_variable` (the client's provenance cannot see the
engine's env, so a gated pair reads as A/A; the banners and counters in the serve logs are the evidence of the treatment) and
`tier_temp` (arms started 4 °C apart, limit 2).

**Registered verdict, as printed by the session: FAIL CONDITION MET (Qwen PASS, Llama FAIL).** Both halves are reported as registered;
the Llama half is then shown to have measured a defect of the build, not the mechanism, and is re-run as T107.

## The Qwen half (lm_g1q_disk → lm_g1q_gated): PASS — the gate stays open where reads win, and costs nothing

| | mean TTFT | device read / wrote |
|---|---|---|
| `lm_g1q_disk` (LMCache as shipped) | 3,644 ms | 20.8 / 169.6 GB |
| `lm_g1q_gated` (disk + wait rule + gated admission) | 3,653 ms | 21.0 / 169.6 GB |

**tQ = +14 ± 11 ms (t +1.3, n = 996).** The gate sampled 627 priced hits, **0 lost**, it never latched, and all 11,882 store offers
were stored, as LMCache ships. The ungated counter cost **+1,033 ms** on this model (T53) and +625 (T87): the failure the gate exists
to prevent did not happen. (This session did not bound the page cache — the device served 21 GB of reads; T96 is the run that did,
and the rule was silent there too, 0 of 627.)

## The Llama-2 half (lm_g1l_cpuonly → lm_g1l_gated): a defect measured, not the mechanism

| | mean TTFT | device read / wrote |
|---|---|---|
| `lm_g1l_cpuonly` (LMCache cpu-only, the parity reference) | 7,631 ms | 0 / 0 GB |
| `lm_g1l_gated` (disk + wait rule + gated admission) | 8,310 ms | 87.2 / **2,677.5 GB** |

**tL = +680 ± 50 ms (t +13.5, n = 1,000 paired).** By the registration that is past the fails-if bar (+500). By quarter of the
run: **+1,168 ± 188 / +189 ± 37 / +671 ± 41 / +691 ± 21**.

**What actually ran.** The gate latched — on ONE of the two tensor-parallel ranks.

| rank | priced hits | lost before the latch | latched | after the latch | store offers → stored |
|---|---|---|---|---|---|
| Worker_TP1 | 265 | 30 of 81 | **at hit 81 (14:34:55)** | 183 of 183 lose | 24,024 → 16,166 (7,858 declined) |
| Worker_TP0 | 256 | **1 of 255** | **never** | — | 23,545 → **23,545** (0 declined) |

Each rank runs the hook in its own process, prices its own reads and kept its own latch. Their measured per-read service rates
followed each other down as the store stream built up (4,653 MB/s at 14:29:45 → 882 / 847 MB/s at 14:33:45) and then FROZE, 4 %
apart, either side of the break-even for a one-document hit (871 MB in 998 ms = **873 MB/s**): rank 0 at 882 (wait 988 ms < 998:
fetch), rank 1 at 847 (wait 1,029 ms > 998: decline). LMCache serves a chunk only when every rank holds it, so rank 1's declines
decided every lookup — and from then on nothing was read, so neither rank's rate was ever refreshed. Rank 1 saw every hit lose and
latched; rank 0 saw none lose, never latched, and went on writing every block of chunks the engine could no longer serve from rank 1's
admitted set alone. Half the write stream, for nothing: 2,677 GB, between the rule-alone arm (3,168 GB, T76 `lm_s1_disk_wait`) and
admission (621 GB, `lm_s1_both`).

**The effect gate passed this arm three times** (300 / 600 / 900 requests): it reads the counters' maxima over processes, so
"latched = 1, declined > 0" was true. Its note even called 183 of 183 post-latch losses "admission's own footprint" — the opposite
of what happened.

**Two things this run taught, both now in the proposal (§4.2, §8):**

1. **One decision per engine.** A latch is a fact about the tier, not about a worker. Fixed in T102b: the first rank to latch
   publishes it (a marker named for the ranks' common parent process and its start time), every peer adopts it on its next offer or
   priced hit; the effect gate now FAILS an arm whose ranks still disagree 60 s after one latched, and the analysis reads each
   rank's last line instead of a maximum. 31 new tests; the fix flags this arm's log correctly.
2. **A measured rule must keep measuring.** The rate is sampled by the reads the rule allows, so "decline" is an absorbing state: 3 %
   under the break-even, on a rate last measured at 14:33, the rule declined everything for the remaining 26 minutes. On Llama-2 this
   costs nothing in TTFT (the tier's best outcome there is parity with no tier) but it is a limit of the rule as built. The remedy is a
   bounded probe; it is NOT built, because it changes the fetch rule every banked arm used and needs its own three-arm test.

## What goes where

- **T107** (same evening): the Llama pair again with one latch per engine — `results/notes/` will carry its own note.
- Proposal §5.2 (the two design rules) and §9 (the starved estimator); the deck's slide 6.
- C11's status: the gate is proven on the side that motivated it (Qwen); on Llama the first run is void as a test of the mechanism.
