# Substrate versions — every bug, how it was found, and how we know v4 is sound

Companion to `experiment_ledger.md`. The ledger is chronological; this file is
per-version. Written 2026-08-22 after the night-run verification of the first five v4 arms.

**Can we be 100% sure v4 is bug-free? No — absence of bugs is not provable.** What we can
show: every failure mode that ever affected a result is now instrumented with its own
counter; all of them read zero across five v4 arms; and the core invariant the broken
versions violated (every hit the tier reports is actually loaded) holds exactly.

## Version history

| version (dates) | what was wrong | how we found it | fix |
|---|---|---|---|
| **v0 — stock engine** (08-11 → 08-19 14:14; Eras 0–3) | (a) `_build_store_jobs` **assertion**: on re-query the scheduler cleared `block_ids` while the chunk count still derived from tokens → engine assertion → request errors, engine "sickens" mid-run. (b) Earlier **lookup wedge** (fixed 08-16, `memfix`). (c) **`q_busy` instrument broken ~480×** (load-sweep premise built on it). (d) `4a_none_deadssd` was not a dead-read-path arm | (a) error counts rising late-run (s2_none died at 3,947; clairv2 198 assertions); tracebacks in engine log; root-caused by reading the OffloadingConnector scheduler. (c) instrument audit 08-18. (d) telemetry: it moved *more* load bytes than the "live" arm | `storable_chunks` clamp (`min(n, len(block_ids)//bpc)`) → v3 |
| **v3 — "fx" engine** (08-19 14:14 → 08-21; Eras 4–5) | assertions gone, but **600 s deferral stalls** from stuck transfer jobs (9×600 s = 267 min in trough_fx); errored requests were excluded from pairing so the stalls were invisible; arms reached the same index hours apart → **traversal divergence** (trough 3 h behind on stoch_a, 82 min ahead on shift) → +4,159 inflated, −914 spurious | the **shift replication failed** (−889 vs +1,595) → A/A′ across the driver reboot cleared the driver (+563 drift only) → per-index wall-time forensics found the divergence → stall census found the 600 s gaps. `tools/check_pairing.py` built as a gate | guard #4 (owner-side release of stuck store jobs after 60 s) + #4b (age out `_chunks_being_loaded`) → v3.1 |
| **v3.1 — guarded** (08-21 08:20 → 19:46; Era 6) | the guards treated symptoms: trough_v3 still degraded (errors 3→40, 65 stall-min at 21%) **with the guards nearly silent** | **trap #6 — un-normalized counters**: guard #3's "timeout #138,150" looked like noise; per request it was **~29 forced lookup timeouts per request in every arm** — the async lookup protocol (RETRY one-step deferral, starved worker) was chronically saturated by design and each timeout discarded a real DRAM hit. Store queue found to be an unbounded deque | **substrate v4**: synchronous in-memory `lookup()` (never RETRY; TTL hit-pin) + store backpressure (4 GiB in-flight cap, decline with synthesized failed JobResult); `tests/test_v4_tier.py`, `tests/test_guards.py`; expected impact pre-registered in the commit |
| **v4.0** (08-21 21:01 → 08-22 15:50; Era 7) | **defect #1 — inert control**: `RLKV_TIER_READ_BYPASS` lived only in the async lookup override; the new sync `lookup()` ignored it, so `bypass_v4` was an A/A′ of the baseline while printing the bypass banner. Does **not** affect any flag-off arm (the five banked v4 arms) | the **hit == load invariant check** on the arm's engine counters (`sync_hits = loads = 681,196`, identical to baseline) — the TTFT number alone (−149 ± 214) would have read as "the tier is TTFT-neutral", a wrong and interesting-sounding conclusion | `lookup()` honours the flag; `TestReadBypassOnSyncPath` (flag-on suppresses, flag-off unchanged) → **v4.1** |
| **v4.1 — current** (08-22 15:50 →) | no known defect | — | guards #1–#4b left installed as tripwires |

**Lesson (trap #7 — banner ≠ behaviour).** A control arm must be verified by the counter
that proves the control acted (`loads=0` / `read_bypass_suppressed>0`), never by its
startup banner or its TTFT delta. The pre-v4 `readbypass` arm *was* verified by `loads=0`;
the v4 launch check only looked for the banner. The launch check now requires the counter.

## Evidence that v4 is healthy (five arms: none_v4, trough_v4, clairv2_v4, s2_none_v4b, s2_trough_v4)

| invariant | v0 / v3 / v3.1 | v4 |
|---|---|---|
| engine assertions / tracebacks | up to 198 per arm (v0); 0 (v3+) | 0 in every arm |
| forced lookup timeouts (guard #3), per request | ~29 in every arm through v3.1 (~138k/run) | 0 — the protocol that produced them no longer exists |
| stuck-transfer guard firings (#4/#4b) | firing, yet stalls persisted | 0 (installed, never trips) |
| `storable_chunks` clamp firings | firing (v3) | 0 |
| stalls > 60 s | 9×600 s in trough_fx; 3×601 s in belady_live | 0 in every arm |
| request errors | 198 / 40 / 25 | 8 / 1 / 9 / 0 / 3 (0.0–0.2%), all client-side `ServerDisconnectedError` at the same schedule indices across arms (stale keep-alive after a pause) |
| traversal divergence between paired arms | 99–180 min (gate FAIL) | 2.1–7.3 min (limit 30; gate PASS on every pair) |
| late-run degradation (errors and gaps growing monotonically) | signature of every sick arm | flat — worst inter-request gap 39 s, no trend |
| **hit == load** (every hit the tier answers is actually loaded) | violated by construction (forced timeouts turned hits into recomputes) | `sync_hits` = `loads`: 683,397 vs 683,186; 673,279 vs 673,279; 678,228 vs 678,228 — exact or within 0.03% (remainder = aborted requests) |
| hit rate | 23–30% | 40.6% |
| throughput (wall per 4,800 requests) | 205 min | 165 min (+24%) |
| cost of the new mechanism | — | store declines under backpressure ≈ 7,000 of ≈ 510,000 = 1.4%, measured and bounded |
| test suite | — | 255+ tests green (`scripts/run_tests.sh`), incl. the v4.1 bypass regression |
| behaved as pre-registered? | sick substrates flattered the hypothesis (+4,159) | refused to: "warming grows on v4" was falsified; result is boring, replicated, slightly negative on both schedules |

Launch hygiene per arm: preflight pass; `/dev/shm` 100% free with 0 leftover mmap files;
`SYNC LOOKUP ACTIVE` (and `TIER READ BYPASS ACTIVE` where applicable) confirmed in the
engine log before a launch is counted.

## Residual risk (what cannot be ruled out)

1. **Unknown unknowns.** Each fix in this project revealed the next layer. The defence is
   structural: per-request-normalized counters on every path, the pairing gate on every
   pair, tripwire guards, the stop-early rule. A sixth failure mode would have to pass all
   of them without moving any counter.
2. **1.4% declined stores** → a few would-be hits are recomputed. Bounded, measured; the
   paper must state it.
3. **0.2% `ServerDisconnectedError`** — harness nit (stale HTTP keep-alive after a pause).
   Fix in the client at the next set boundary so the Qwen set runs at 0 errors.
4. Chain-log "stuck-releases=3" is a cosmetic miscount of the three startup banners (true
   count 0). Fix at the boundary.
