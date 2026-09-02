# Experiment Ledger — every arm, in order, with its outcome

One line per banked result (file mtimes are the bank times; all times local/Taiwan).
**Engine build**: `pre-fix` = before the storable_chunks clamp (2026-08-19 14:14) — the
vLLM 0.26 store-path defect fired differentially by policy and its damage accumulated over
each run; `clean` = clamp active, zero assertions. **Pre-fix magnitudes are superseded by
their clean re-runs; directions all survived re-measurement.**

## Era 0 — Qwen2.5-7B (GQA), eviction program (through ~2026-08-11)
Detailed in `docs/paper/WRITEUP.md` Parts 1–8. Verdicts that still stand: live windowed-
Belady eviction ceiling ≤0.27 s with ~7% practically recovered; PCR reproduced (1.87×)
and its eviction ≡ LRU; capture ≠ TTFT; policy compute is first-order. Warming headroom on
Qwen: +234 ms — the reason the project moved to Llama/MHA.

## Era 1 — Llama-2-7B (MHA): selection & budget (08-12 → 08-13)
| banked | arm(s) | outcome |
|---|---|---|
| 08-12 day | p0*–p2* probes | warming primitive bring-up on Llama; parking cost measured |
| 08-12 eve | bb0–bb2 pairs | oracle-warming pairs; byte-wall confirmed (~9× Qwen KV bytes) |
| 08-12→13 | bb3/bb4 nowarm, oracle, first8, rand8, deep (budget 3) | **conservation law**: selection ties at the mean — oracle ≈ first ≈ random (±0.06 s); selection lane closed |
| 08-13→14 | bbL smokes, bbL_nowarm, bbL_b3_oracle | periodic-schedule Llama pair: +1,262 ms; PCIe smoothing p90 15.8→6.3 GB/s |

## Era 2 — timing (4A program), pre-fix engine (08-14 → 08-17)
| banked | arm | outcome |
|---|---|---|
| 08-14 23:38/53 | q4a_trough, q4a_clair | smoke pair for the 4A harness |
| 08-16 05:46 | 4a_none_deadssd | **later DISCREDITED (08-18)**: not a dead-read-path arm — a pre-fix run whose lookup timeouts force-missed; the +2.163 s "SSD penalty" built on it was retracted, then re-established properly by `readbypass` |
| 08-16 13:22 | memfix_smoke | in-memory lookup fix validated (the wedge fix) |
| 08-16→17 | **4a_none / clair / trough / qthresh1** | **gate 1**: trough +2,889 ms beats clairvoyant +1,762 — the inversion, first sighting |
| 08-17 15:32 | 4a_blanket | dose-response completed; blanket +1,525 |
| 08-17 23:27 | s2_none (salvaged @3,947) | first shift baseline — engine sickened mid-run (the defect's slow-strangle signature) |
| 08-18 05:49 | s2_trough | shift trough; with v3 baseline → +1,595 ms t=11.0 |
| 08-18 06:07 | s2_none_v2 (400 rows) | killed by MY stale watchdog — process lesson |
| 08-18 11:26 | s2_none_v3 | clean full shift baseline; revised shift verdict 25.9% |
| 08-18 16:02 | load8 (400 rows, stopped) | load-sweep premise retracted same day: q_busy counter was broken ~480× (queue was real all along) |

## Era 3 — read-path & controls, pre-fix engine (08-18 → 08-19)
| banked | arm | outcome |
|---|---|---|
| 08-18 20:50 | **readbypass** | R1 designed control: +1,618 ms, `loads=0` verified — replaced the deadssd artifact |
| 08-19 01:53 | combined | +3,548 ms "42.4%, 79% additive" — **later withdrawn** (clean engine: no composition) |
| 08-19 05:49 | qthresh0 | **claim 2 reworded**: queue-empty bit is worth nothing (−439 ms); `in_pause` carries it |
| 08-19 14:12 | clairv2 (salvaged @3,600) | fair oracle, pre-fix: −3,077 ms clean-region — arm degraded (198 assertions), prompting the root-cause hunt |
| 08-19 14:23 | s2_bypass (discarded) | ran 1 minute on mixed engine builds — unusable by design |

**08-19 14:14 — THE ENGINE FIX** (`storable_chunks` clamp): root cause traced
(`block_ids` cleared on re-query vs token-derived chunk count), unit-verified, deployed.

## Era 4 — the clean set, fixed engine (08-19 14:25 → 08-20 13:29)
| banked | arm | outcome |
|---|---|---|
| 08-19 17:46 | **none_fx** | clean baseline 8.651 s; 0 errors; reproduces old baseline at full-run level (+135 ms, n.s.) |
| 08-20 00:25 | **trough_fx** | **+4,159 ms, 48.4%, t=19.2**; steady-state +2,904 ms t=13.6 → **claim 3's 89/11 falls to 65/35** |
| 08-20 04:08 | **clairv2_fx** | foresight on top of occupancy: **−1,753 ms, t=−10.3** → claim 2 confirmed causally |
| 08-20 07:39 | **bypass_fx** | claim 1 clean: **+1,985 ms, 22.9%, t=8.5**, `loads=0` |
| 08-20 07:51 | (combined_fx attempt) | aborted by preflight: NVIDIA driver upgraded under us (595.71→595.84); reboot |
| 08-20 13:29 | **combined_fx** | **+1,758 ms — R1+R2 do NOT compose**; 109 identical warm fires both arms ⇒ **warming is tier-mediated**; 42.4% headline withdrawn |

## Era 5 — post-reboot (driver 595.84; 08-20 →)
**08-20 ~10:30 — REBOOT** for the driver mismatch: NVIDIA 595.71 → 595.84. This is a new
comparability boundary (see rule below).

| banked | arm | outcome |
|---|---|---|
| 08-20 13:29 | combined_fx | +1,758 ms "no composition" — **⚠ cross-driver comparison, suspect** |
| 08-21 ~18:44 | s2_none_fx | clean shift baseline 7.273 s; 0 assertions; **+1,108 ms slower than its buggy twin** — evidence the old defect *shed* tier work |
| 08-21 ~22:00 | s2_trough_fx | **ANOMALY: −889 ms (t=−3.8)** vs +1,595 on the buggy engine; deficit grows monotonically, 0 errors/assertions; warming verified firing (~150 warms) |
| in flight | **trough_fx_v2 (A/A′)** | byte-identical re-run of the 48.4% arm on the new driver — separates driver-artifact from real replication failure |
| paused | belady_rec → belady_live | resumes after the A/A′ |
| queued | LMCache composition, online selector, Qwen pairs | **frozen for warm arms until the A/A′ verdict** |

## Comparability rules (each learned the hard way)

1. **Never compare across engine builds** (pre/post the storable_chunks clamp): the defect
   fired differentially by policy — magnitudes shifted seconds.
2. **Never compare across driver builds** (595.71 vs 595.84, the 08-20 reboot): both
   post-reboot warm arms are anomalous while no-warm looks normal; under investigation.
3. **Never compare sub-run index windows across runs**: same-config runs swing 2–5 s per
   window from traversal-speed differences; only full-run paired deltas are safe.
4. Oracle bounds are computed **within** a run or in a simulator, never as min-of-two-runs.

## Non-experiment events that changed conclusions
| date | event |
|---|---|
| 08-18 | instrument audit: q_busy broken (~480×), external-hit-rate note stale (14.5% → 23.6–34%), pairing + TTFT clock verified sound |
| 08-18 | min-of-two-runs trap caught: a "40% arbitration oracle" was pure noise (per-request SD 7× the mean) |
| 08-19 | deadssd discredited by telemetry (it moved MORE load bytes than the "live" arm) |
| 08-20 | source-verification of all 9 peers: PCR is three-tier (not DRAM-only), Tutti needs no GDS — 2 of 9 claims wrong on first pass |

## Era 6 — the stall family and substrate v3.1 (08-21)
| when | event |
|---|---|
| 08-21 05:12 | **A/A′ verdict**: trough_fx_v2 (new driver) +3,568 ms — substrate did not collapse; driver drift only +563 ms |
| 08-21 05:20–06:00 | forensics: shift deficit is **all bystander-inflicted, late-run**; SSD-churn and shm hypotheses killed; **traversal divergence found** (trough 3 h behind on stoch_a, 82 min ahead on shift — sign matches the measured benefit) |
| 08-21 ~05:45 | root cause: **600 s deferral stalls** (stuck transfer jobs; 9×600 s stalls, 267 min total in trough_fx); errors excluded from pairing hid it |
| 08-21 08:20 | **guard #4** (owner-side release) — committed MID-BELADY-PAIR (rule violation, owned; repair pair queued) |
| 08-21 13:40 | belady_live showed 3×601 s stalls WITH #4 → second head found: victim-side `_chunks_being_loaded` |
| 08-21 13:50 | **guard #4b** (chunk-set aging) → **substrate v3.1**; regression tests `tests/test_guards.py` |
| 08-21 14:12 | belady pair (provisional, cross-substrate): oracle headroom **+2,737 ms t=11.2** — pairing gate retro-FAILS it (99.6 min divergence); clean v3.1 pair Sat night; **even discounted, the Llama eviction ceiling looks ≫ Qwen's 270 ms** |
| 08-21 14:15 | **v3 core launched** (5 arms, v3.1): the TRUE warming numbers, lands Sat ~17:00 |
| 08-21 | `tools/check_pairing.py` gate + tests; user mandate: every fix ships with tests |

### Era 6b — the true root cause and substrate v4 (08-21 evening)
| when | event |
|---|---|
| 19:46 | trough_v3 degrading (errors 3→40, 65 stall-min at 21%) with guards nearly silent → chain stopped per the stop-early rule |
| ~20:00 | **the pivotal arithmetic**: guard #3's counter normalized per request = **~29 forced lookup timeouts/request in EVERY arm** — the async lookup machine is chronically saturated by design; store queue found to be an unbounded deque |
| 21:01 | **SUBSTRATE v4**: synchronous in-memory lookup (no RETRY protocol, TTL hit-pin) + store backpressure (4 GB cap, decline-with-failed-job); `tests/test_v4_tier.py`; expected impact pre-registered in the commit |
| 21:0x | v4 program queued: core (5 arms, Sat night) → ext (bypass_v4 + combined_v4, Sun AM — claim 1's re-test) → belady v4 pair (Sun PM) |
| — | v3 arms abandoned (none_v3 banked but superseded; trough_v3 invalid partial kept for forensics) |

**Trap #6 — un-normalized counters.** An absolute counter ("timeout #138,150") read as
background noise for a week; divided by work done ("29 per request") it was the loudest
number in the project. Normalize every counter per unit of work.

### Era 7 — the v4 verdict begins (08-22)
| when | event |
|---|---|
| 01:21 | **none_v4**: cleanest arm ever — 0 stalls, 8 errors, hit rate **40.6%** (was 23–30), wall **165 min** (was 205; ≈ **+24% throughput** from the fixes). Mean TTFT 10.9 s vs 7.4 s pre-v4 = accounting change: stalls used to park the client and hide queueing; v4 measures honest continuous-load queueing |
| 04:22 | **trough_v4: −863 ms (t=−3.8), −7.9% — warming HURTS on the healthy substrate.** Gate PASS (0 stalls both arms, 7.3 min divergence). Pre-registered prediction (warming grows) FALSIFIED |
| 04:23 | Session process tree SIGKILLed (exit 137) by a client-connection drop; chain unaffected (separate login scope). Kernel OOM, systemd-oomd, memory pressure all excluded by inspection |
| 07:04 | **clairv2_v4: +202 ms ± 200 (t=1.0) — zero.** Gate PASS (2.1 min divergence). The v3 "inversion" (foresight +1,090 ms worse than occupancy, t=5.0) does NOT reproduce: on v4 trough and clairv2 are indistinguishable from each other and from baseline → the inversion was a substrate artifact |
| 09:56 | s2_none_v4b (shift baseline): 4,800/4,800, 0 errors, mean 10.160 s |
| 12:50 | **s2_trough_v4: −364 ms ± 218 (t=−1.7), −3.6%** on the shift schedule. Gate PASS (4,797 paired, 0 stalls, 2.1 min). **Pooled over both schedules: −607 ms ± 156, t=−3.9.** Warming-hurts replicates in sign; the pre-v4 "schedule-dependent" puzzle (+4,159 stoch_a vs −914 shift) was the sick substrate manufacturing different slack per schedule |
| 12:51 | V4 CORE ANALYSIS COMPLETE; v4_ext (bypass_v4 → combined_v4) launched automatically |
| 15:46 | bypass_v4 lands at −149 ms ± 214 (t=−0.7) — and its engine counters read **sync_hits = loads = 681,196, identical to baseline**: the bypass flag lived only in the async `_batch_lookup_resident` override; the v4 sync `lookup()` ignored it. **v4 defect #1 (inert control), mine.** Caught by the hit==load invariant check, not by the TTFT number. Arm re-banked as **`none_v4_aa`** (a clean A/A′ of the v4 baseline: wall 165 vs 170 min, p50 6.64 vs 6.59). combined_v4 (10 min in, inert bypass = trough replicate) stopped; partial kept as `combined_v4_inert_partial` |
| 15:50 | **Fix**: `lookup()` honours `RLKV_TIER_READ_BYPASS` (MISS for resident keys, `read_bypass_suppressed` counter); `tests/test_v4_tier.TestReadBypassOnSyncPath` (flag-on suppresses + flag-off path unchanged); 255+ tests green. Flag-off behaviour is byte-identical, so the five banked v4 arms are unaffected |
| 15:55 | Housekeeping: killed four stale v3-era waiters (2× `belady_rec_v3.sh` waiting on a marker that can never appear, the v3 watcher, `v3_health.sh`); removed the orphaned 65 GB shm mmap the stopped engine left behind. Found and fixed a latent wait bug in `belady_v4_pair.sh` (grepped the v4-ext marker in the *v3* chain log → would have launched on poll-loop exhaustion) |
| 15:57 | **Chain re-ordered and relaunched**: `v4_ext_b` (bypass_v4b → combined_v4b, ~22:00) → `lowload_pair` (none_low2 → trough_low2, conc=2 of 4 slots, ~Sun 09:00) → `belady_v4_pair` (rec → live, ~Sun 15:00). Claim-deciding arms before the closure arm |
| 16:20 | User restated the four goals (TTFT improvement by novel means; RL off the table incl. KVP; both models; improve LMCache/SOTA). Gap found: claim A had no TTFT measurement (closed loop can't express it — stalls park the client). **combined_v4b dropped for the protocol open-loop pair** (`sync_ol` vs `async_ol` = `RLKV_SYNC_LOOKUP=0` + cap off, Poisson 0.40 req/s ≈ 82% of v4 capacity). KVP-derived offline RL pipeline made Llama-capable (`RLKV_ENV_*_BLOCKS` geometry, tests) and launched on CPU |
| 18:29 | **bypass_v4b (claim 1 on the clean substrate): +3,865 ms ± 184, t=21.0, −35.4% mean TTFT; p95 41.4→11.0 s, p99 61.8→12.9 s; wall 148 vs 165 min.** vs second baseline none_v4_aa: +4,008 ± 187. Gate PASS except traversal **WARN** 16.5 min (<30 limit; the bypass arm is faster, so it pulls ahead — the effect, not contamination). Control verified by counter throughout (`loads=0`, 3,273 suppressed). **Claim 1 survives, stronger than the contaminated +1,985.** Guard #4b tripped 5× in this arm only (211 stale keys once, then singles; 0 stalls, max TTFT 14 s) — leak, not stall; explain at boundary |
| 18:30 | Protocol open-loop pair started (`sync_ol` first) |
| 22:02 | `sync_ol` (ours, open loop 0.40 req/s): mean 24.25 s, p50 3.29, p95 106.5, p99 218; 15 errors (14 client timeouts); client kept up (max lag 0.017 s). Bimodal: bursts at 82% load build queues (waiting up to 44). First open-loop tripwires: 1 clamp deferral, 1 declined store, 3,275 upstream "cannot store chunks" allocation failures (pinned blocks during bursts) |
| **08-23 01:31** | **`async_ol` (shipped async protocol, cap off, same arrivals): mean 14.96 s, p50 3.27, p95 74.6; 13 errors. PROTOCOL PAIR: async − sync = −9,074 ms ± 924, t=−9.8 — the shipped protocol is FASTER at fixed load. Gate PASS (0.0 min divergence).** Pre-registered prediction falsified. Mechanism: the ~38 forced lookup timeouts per request are SSD-hit→miss conversions = an accidental partial SSD bypass, and bypass_v4b showed recompute beats SSD fetch on MHA. Three arms now agree (bypass_fx, bypass_v4b, async_ol). **Claim 1 strengthened; claim A re-scoped**: "sync lookup improves TTFT" is dead; store backpressure remains the validity fix; the +24% closed-loop throughput needs attribution between v4's two halves (candidate arm `async_bp`). Async arm also logged 15,066 allocation failures vs 3,275 (unbounded store queue holds tier space) |
| 01:32 | `none_low2` started (low-load pair) |
| 05:08 | `none_low2` banked: 4,800 rows, 1 error, mean 4.209 s, p50 2.70, p95 13.6 — a genuinely slack regime (2.6× below saturation on the same requests; 0 allocation failures). `trough_low2` started |
| **~08:16** | **POWER OUTAGE in the lab.** Box down until 14:07; came back on kernel **7.0.0-30** (package installed by unattended-upgrade Sat 07:01; the reboot activated it). Driver unchanged 595.84. `/dev/shm` now 150 GB (fstab). `trough_low2` died at 4,000/4,800; Belady pair and Qwen set never started; ~11 h GPU lost. **New comparability era (Era 8): kernel changed — no new arm may be paired with a pre-outage arm.** |
| 19:45 | **Low-load pair, salvaged @4,000 (gate PASS, 0 errors, 1.9 min divergence): trough_low2 − none_low2 = −60 ms ± 92, t=−0.7 — zero.** 257 warms fired unopposed (2 of 4 slots free); no quarter shows a benefit (−107/−189/+77/−20). Pre-registered +100–400 ms not reached. **With −607 ms at saturation: warming has a cost channel under load and no benefit channel at any load → claim 2 dead in every form.** Explanation = claim 1: on MHA a tier hit is a fetch that costs more than recompute, so adding hits cannot pay. Not re-running the last 800 rows |
| 19:40 | Belady v4 pair relaunched (rec → live; ETA ~02:00). Qwen v4.1 set to follow; Monday: LMCache fetch-cost probe, `async_bp` attribution pair (in-era baseline required) |
| **08-24 00:36** | **q_none banked** (Qwen2.5-7B GQA, block geometry = Llama, Era 8): 4,800/4,800, 0 errors, mean 4.595 s, p50 4.52, p95 8.80. Engine clean on every counter |
| 00:38 | q_bypass started (SSD reads off; banner verified). **Provisional @3,600: mean 6.24 s vs baseline 4.60 s — bypass HURTS on GQA, the pre-registered byte-rate crossover is appearing** |
| 02:48 | **q_bypass BANKED — THE BYTE-RATE CROSSOVER IS MEASURED: −1,434 ms ± 30, t=−48.3, −31.2%** (4,800/4,800, 0 errors; gate: all PASS except traversal WARN 29.5 min < 30 limit — the bypass arm is slower so it falls behind the baseline clock, the effect itself, as with bypass_v4b mirrored). On GQA (0.92 MB blocks) bypassing the SSD tier HURTS by 31%; on MHA (8.4 MB blocks) the same bypass HELPED by 35% (bypass_v4b t=+21). Same request sequence, same block geometry, same substrate v4.1 → **the fetch-vs-recompute decision flips with KV bytes per token. Claim 1 final form: a per-tier byte-rate rule, measured on both sides of the crossover** |
| 02:50 | q_trough started. Provisional @4,200: mean 4.591 vs baseline 4.595 — ≈ 0 on Qwen so far (even where tier hits ARE worth having, idle-gated warming adds nothing at saturation) |
| 04:31 | **q_trough BANKED: +56 ms ± 14, t=3.9, +1.2%** (4,800/4,800, 0 errors, gate full PASS, 1.4 min divergence). **Warming's sign flips with the same byte-rate crossover: −863 ms on MHA, +56 ms on GQA.** Where the tier's hits are worth fetching (GQA), warming pays a little even at saturation; where they are not (MHA), it costs. Claim 2 is not an independent claim — it is downstream of claim 1's fetch-vs-recompute asymmetry. QWEN V4 ANALYSIS COMPLETE; Belady live re-run starts |
| 07:16 | **belady_live_v4 BANKED — LIVE LLAMA EVICTION CEILING, matched v4.1 pair (Era 8): +749 ms ± 208, t=3.6** (n=4,786; gate PASS, traversal WARN 10.1 min). Inside the membership sim's 570–730 ms band; 3.7× below the contaminated +2,737 (the gate was right to retro-fail it). **Pre-registered KVP pricing: net ≈ 0.06 × 749 = +45 ms < +100 ms bar → no live learned arm. RL/KVP closed on BOTH models by measurement** (Qwen ≤270 ms ceiling, +19.5 ms net; Llama 749 ms ceiling, ~45 ms net). Goal 2 complete |
| 09:40 | **gpuonly_v4 BANKED (per-tier accounting, arm 1): native vLLM, NO tiers — mean 6.667 s, 0 errors. vs all-tiers baseline: +4,427 ms ± 199, t=22.2 — GPU-only beats the full three-tier stack by 40% on MHA.** Gate PASS except traversal WARN (the effect). Provisional vs bypass_v4c (GPU+DRAM, running): GPU-only ≈ 0.2 s faster → on MHA even the DRAM tier is ~neutral-to-negative. The brief's fallback position is materializing: "MHA wants GPU-only + gate" |
| 12:07 | bypass_v4c at 4,600/4,800 (guard #4b tripped 4× — same leak pattern as bypass_v4b, 0 stalls); q_gpuonly next; LMCache probe waiter armed |
| 14:28 | **q_gpuonly banked — PER-TIER TABLE COMPLETE ON BOTH MODELS.** Qwen: q_bypass vs q_none **−1,434 ms** (gate WARN 29.5); q_gpuonly vs q_bypass **−241 ms ± 11, t=−21.0**; q_gpuonly vs q_none **−1,675 ms ± 30, t=−55.2 — GATE FAIL (traversal 34.8 min > 30 limit)**. Mirror image of Llama: on GQA every tier PAYS (removing them costs 1.7 s); on MHA every tier COSTS (removing them saves 4.4 s). **Gate-fail disclosure: the divergence is the effect (the slower arm falls behind the clock), not contamination — but our rule blocks release, so the −1,675 number is reported WITH the failure or re-measured open-loop. The Qwen conclusion does not rest on it: it is corroborated by the gate-WARN q_bypass pair and the gate-clean q_gpuonly-vs-q_bypass pair.** Methodological note for the paper: a closed-loop pair whose treatment changes throughput >25% CANNOT pass a traversal gate — large effects and closed-loop pairing are in tension; the open-loop design (fixed Poisson arrivals, 0.0 min divergence measured) is the clean instrument for large effects |
| 14:30 | **gated_v4 started — the METHOD arm** (congestion-gated fetch, cap 256 MB in-flight load bytes). Banner verified; at 400 rows: `sync_hits = loads = 36,229` (invariant exact), `fetch_gate_deferred=82` — the gate is firing and only where intended |
| **16:35** | **gated_v4 BANKED — THE METHOD WORKS, and beats every static configuration.** (Llama, in-era, 4,800 rows, 10 errors = client keep-alive in 2 bursts, 0 shared with the tier-less arms.)
|  | | config | mean | p50 | p95 | p99 |
|  | | always fetch (full stack) | 11.09 s | 6.33 s | 44.5 s | 70.8 s |
|  | | never fetch (SSD off) | 6.85 s | 8.10 s | 10.6 s | 12.6 s |
|  | | no tiers (GPU only) | 6.67 s | 8.47 s | 9.4 s | 10.7 s |
|  | | **CONGESTION-GATED (ours)** | **6.18 s** | **4.66 s** | 15.1 s | 23.3 s |
| 16:35 | Pairs (+ = gated faster): vs always-fetch **+4,913 ms ± 207, t=23.8 (+44.3%)** [gate FAIL 37.3 min = the effect]; vs never-fetch **+667 ms ± 70, t=9.5 (+9.7%)** [WARN 12.8]; vs no-tiers **+479 ms ± 69, t=7.0 (+7.2%)** [WARN 10.4]. Gate fired 7,181 times; `sync_hits` 368,759 vs `loads` 368,548 (invariant holds). **Pre-registration scorecard: "beats both extremes on mean" CONFIRMED; "p50 near always-fetch (6.3–7.0 s)" BEATEN — 4.66 s, better than the always-fetch arm itself; "p95 near never-fetch (10–14 s)" MISSED slightly at 15.1 s.** The p50 surprise is mechanistic: always-fetch's congestion delays even the requests that get hits, so gating the fetches makes the surviving hits *faster* than serving all of them. The gate does not merely pick the better extreme — it beats both, because the externality was taxing the hits themselves |
| **18:31** | **q_gated BANKED — the method COSTS a little on GQA: −128 ms ± 17, t=−7.6 (−2.8%)** vs q_none (4,800 rows, 0 errors, gate PASS). Pre-registration said "~neutral"; **MISSED — the regression is small but statistically clear.** Diagnosis from counters: the gate fired **148 times on Qwen vs 7,181 on Llama** (0.03 vs 1.5 deferrals per request), i.e. the congestion signal correctly reports "not congested" because GQA transfers are cheap — yet the few deferrals are pure loss where fetching was worth it. Likely mechanism: a deferral is per BLOCK, and one missed block breaks prefix contiguity, forcing recompute of the prefix tail — cheap to absorb on MHA (where the fetch it replaces is far more expensive), pure cost on GQA. p50 identical (4.52 vs 4.52), p95 9.1 vs 8.8 |
| 18:31 | **Consequence for the paper (honest, and it tightens the logic rather than loosening it): the gate must be ENABLED BY the byte-rate rule, not run unconditionally.** Claim 1 says which side of the line a tier sits on; the gate is the mechanism to deploy only on the costly side. Reported as: gate ON where the rule says the tier costs (Llama: +667 ms over the best static, t=9.5); gate OFF where the rule says it pays (Qwen: leaving it on costs 2.8%). A byte-rate-derived cap would switch itself off on GQA — worth stating as the principled form, and testable cheaply if a slot appears |
| 12:11 | **bypass_v4c BANKED — THE PER-TIER TABLE IS COMPLETE (Llama, in-era, `loads=0` verified):**
|  | | config | mean | p50 | p95 | p99 |
|  | | GPU+DRAM+SSD | 11.09 s | **6.33 s** | 44.5 s | 70.8 s |
|  | | GPU+DRAM (SSD reads off) | 6.85 s | 8.10 s | 10.6 s | 12.6 s |
|  | | GPU only | **6.67 s** | 8.47 s | **9.4 s** | **10.7 s** |
| 12:11 | Pairs: bypass_v4c vs full **+4,238 ms ± 200, t=21.2** (gate WARN 25.5 min = the effect); gpuonly vs full **+4,427 ms ± 199, t=22.2**; **gpuonly vs bypass_v4c +187 ms ± 17, t=11.0 (gate full PASS, 3.0 min)**. **Per-tier accounting on MHA: each tier buys median and sells tail.** SSD: p50 −1.77 s (helps) but p95 +33.9 s (ruins); DRAM: p50 −0.37 s (helps) but mean +187 ms, p95 +1.2 s. Net on mean/tail both tiers are negative on MHA; on p50 both are positive. **Claim 1's precise form: tier hits pay the request that gets them and are charged to everyone else — a negative externality whose size scales with bytes/token** |
| 18:57 | **RL on Llama (KVP-derived, offline) complete**: stage 3 imitation capture **+21.1% ± 2.7** (3 seeds; Qwen era +27–30%); stage 4 RLOO **flat** — warm start +51.8 ms, best +52.2 ms at round 0, rounds 1–11 at +51.6–51.9 (Qwen pricing units). **Pre-registered pricing for the Llama verdict:** net ≈ 0.06 × live ceiling (gross 0.21 × ceiling; Qwen kept ~27% of gross after rank tax + fragmentation). Sim ceiling 570–730 ms → ~35–45 ms net (< +100 ms bar, no live arm); only a ceiling ≳ 1.7 s would earn one. Decided by belady_v4 (Sun) |

**Night-run verification (12:00):** all four arms re-checked from artifacts — 4,800 unique
indices each, `SYNC LOOKUP ACTIVE` in every engine log, 0 tracebacks / guard firings /
forced timeouts / clamps / mid-run restarts, preflight pass before every arm, warm policies
fired (109 trough, 136 clairv2, all ok). The 18 client errors are `ServerDisconnectedError`
at the *same schedule indices* across arms run hours apart (stale keep-alive after a pause),
excluded from pairing by the gate. Headline deltas recomputed independently from raw JSON:
identical. Known cosmetic: the chain log's "stuck-releases=3" counts the 3 guard-ACTIVE
startup banners, not firings (true count 0) — fix at the next set boundary.

**Mechanistic reading (now supported by clairv2_v4 and the s2 replication):** warming's measured benefit
all project long lived in the sick substrate's slack — stalls idled the engine
(manufacturing "troughs") and forced misses created rescue opportunities. On v4 the
closed loop saturates MAX_NUM_SEQS continuously: no spare capacity, so every warm steals
1:1 from live traffic (the conservation law with no idle to hide in), while warming's
old benefit channels (finding forced-missed blocks; filling idle windows) are gone.
**Implication: warming pays iff utilization leaves real slack — an operating-point
boundary, not a universal win.** Proposed experiment: low-load pair (reduced concurrency /
open-loop rate) to measure the boundary directly.

## Ops actions (2026-08-21)
| action | status |
|---|---|
| `apt-mark hold nvidia-driver-595` | **done** — the mid-chain driver upgrade (cause of the 08-20 reboot and driver-confound) cannot recur |
| `/etc/fstab`: `tmpfs /dev/shm tmpfs defaults,size=150G` | **done** — shm survives future reboots at 150G; live remount deferred to the LMCache set boundary (current 95G cap is unbinding: usage flat at 68GB) |
| substrate-change rule | engine-ext changes are staged and applied only at set boundaries, never mid-chain (learned via the belady mid-pair guard#4 commit) |

### 08-26 09:32 — Open-loop gate pair: THE 44% HEADLINE DOES NOT SURVIVE

| open loop, fixed 0.344 req/s, n=2,400 | mean | p50 | p95 | p99 | errors |
|---|---|---|---|---|---|
| ol_full (always fetch) | **2.059 s** | 1.75 | 4.0 | 6.0 | 0 |
| ol_gated (our gate) | 2.223 s | 1.76 | 4.9 | 7.3 | 0 |

**GATED vs ALWAYS-FETCH: −164 ms ± 22, t=−7.3 (−8.0%). The gate is WORSE.**
Gate verdict: **PAIRING PASS, traversal divergence 0.0 min** — the cleanest pair in the
project. Keep-alive fix held on both arms (0 disconnects, vs 0.2–0.6% previously).

**Consequence: the +4,913 ms / +44.3% closed-loop figure is WITHDRAWN as a headline.** Its
own pair FAILED the traversal gate (37.3 min) and the open-loop re-measure reverses the sign.
It may be reported only as a saturated-regime observation with both caveats attached.

**Design flaw in MY open-loop arm, stated.** For an open-loop pair to be valid both arms must
be stable, so I set the rate below the SLOWER arm's capacity: 0.344 req/s against
always-fetch's 0.468 req/s closed-loop capacity = **74% utilisation**, mean TTFT 2.06 s
versus 11.09 s at saturation. **That is precisely the regime where the congestion effect does
not exist.** The design that makes the pair gate-clean also removes the phenomenon it was
meant to re-measure. A valid saturated open-loop pair would need a rate above always-fetch's
capacity, which makes its queue grow without bound — so this comparison may not be cleanly
measurable in open loop at all.

**But it is a THIRD data point for the congestion hypothesis, and it was collected blind.**
The gate's benefit tracks congestion, not the model:

| setting | congestion | gate's effect |
|---|---|---|
| Llama, closed loop conc=8 | saturated (mean 11.09 s) | **+4,913 ms** (helps hugely) |
| Llama, open loop 0.344 req/s | 74% util (mean 2.06 s) | **−164 ms** (hurts) |
| Qwen, closed loop conc=8 | fires 0.03×/req | **−128 ms** (hurts) |

Three regimes, one ordering: the gate pays exactly where the transfer path congests. This
was measured before the congestion test ran and **predicts its outcome** — if congestion is
causal, Llama's tier at conc=2 should stop costing and start paying.

**What survives as the method's headline:** +667 ms vs the best static configuration
(t=9.5, gate WARN 12.8 min, inside limit) and +557 ms inside LMCache (gate PASS). Both are
saturated-regime results and must be scoped as such.

### 08-26 05:30 — Qwen TP=2 pair: the SECOND explanation falsified

| config | keep | bypass | tier value | t | gate |
|---|---|---|---|---|---|
| TP=1 | 4.60 s | 6.03 s | **+1,434 ± 30** | 48.3 | PASS |
| TP=2 | 4.19 s | 5.57 s | **+1,376 ± 26** | 52.2 | WARN 27.6 min |

Verified by effect: both arms logged `Worker_TP0 Worker_TP1` and `capacity=51200`. TP=2 made
BOTH arms ~0.44 s faster — prefill really did speed up — but the DIFFERENCE moved only 58 ms
(4%). Pre-registered threshold was a drop below ~+700 ms. **Recompute throughput is not the
discriminator.**

**Two pre-registered explanations, two falsifications:**

| candidate | test | share of tier value |
|---|---|---|
| bytes per block | 8× padding sweep | 13% — rejected |
| recompute throughput | Qwen TP=1 → TP=2 | 4% — rejected |

**LIMITATION OF THE PADDING INSTRUMENT, found 08-26 05:40.** A tier fetch is a TWO-leg path:
disk → host, then host → GPU over PCIe. `RLKV_TIER_PAD_FACTOR` inflates only the FIRST leg —
the filler is discarded before the block crosses PCIe, so the second leg carried unpadded
bytes in every sweep arm. The Llama/Qwen difference on that second leg is untouched and
still 9.5× (8.39 vs 0.88 MB per block). **So the sweep answered "does disk I/O volume drive
the decision?" (no, 13%) but never tested the PCIe leg**, which is where the architectural
byte difference actually lives. Padding cannot reach it losslessly: inflating the PCIe leg
would mean inflating the real KV tensor, which changes the model.

**Honest position.** The mechanism behind the 5.6 s Llama/Qwen gap is NOT identified. Two
candidates eliminated by pre-registered test; one (PCIe leg volume) untested because the
instrument cannot reach it. The FINDING and the METHOD stand on their own measurements and
do not depend on the mechanism being known.

### 08-25 — byte-dose sweep (the causal test of claim 1)

**Instrument defect caught before it reached a claim (13:58).** The runner scaled `SSD_BYTES`
by the pad factor, but the tier derives block capacity as `capacity_bytes / block_size` using
the UNPADDED block size — so padding doubled the CACHE as well as the bytes per fetch
(`capacity=102400` vs `51200`, confirmed in the engine log). The 2× keep-arm therefore got
FASTER (4.60 → 3.95 s) and the tier's apparent value ROSE (+1,434 → +2,083 ms). Caught by the
sanity check that padding can only ever slow an arm down. Fixed (capacity held at 51,200 at
every dose) plus a per-arm assertion that marks a dose CONFOUNDED if the engine reports
anything else. Bad arms quarantined as `*_CONFOUNDED_capacity102400.json`. Third instrument
defect this project has caught pre-claim, after the inert bypass flag and the inert
`RLKV_LIMIT`; same lesson each time — verify the control by its effect on the artifact.

| dose | MB/block | keep | bypass | tier value (bypass − keep) | t | gate |
|---|---|---|---|---|---|---|
| 1× | 0.88 | 4.60 s | 6.03 s | **+1,434 ± 30** (tier PAYS) | 48.3 | PASS |
| 2× | 1.75 | 4.68 s | 6.06 s | **+1,377 ± 30** (tier PAYS) | 46.4 | WARN 29.2 min |
| 4× | 3.50 | 4.75 s | 6.11 s | **+1,361 ± 30** (tier PAYS) | 44.7 | WARN 28.2 min |
| 8× | 7.00 | 4.86 s | 6.11 s | **+1,252 ± 40** (tier PAYS) | 31.0 | WARN 29.2 min |

**08-26 01:53 — SWEEP COMPLETE. THE BYTE-RATE LAW IS FALSIFIED, QUANTITATIVELY.**
All four arms verified at `capacity=51200`. Decline is monotone (direction as pre-registered)
but the magnitude is not: **8× the bytes costs 182 ms, 13% of the tier's value**, and the
tier still pays +1,252 ms at 7.00 MB/block. Linear fit: **−27.5 ms per MB/block, zero
crossing extrapolated at 53 MB/block** — 6.3× beyond Llama's actual 8.39 MB. The decisive
number: **the fit predicts Llama's tier should PAY +1,215 ms; it actually COSTS 4,238 ms — a
5.45 s miss, the entire size of the effect.** Bytes explain ~0% of the Llama/Qwen gap.

Consistent with the I/O arithmetic taken independently: at 129 SSD block-loads per request
Llama fetches ~1.08 GB = ~360 ms of NVMe time, against a 4,238 ms penalty — **~92% of the
penalty is not I/O time at all**. The dominant term is congestion (fetches occupying the
transfer path and delaying other requests), which is load-dependent, not byte-linear — and
which is exactly what the per-tier decomposition showed (SSD buys 1.77 s of median, sells
33.9 s of p95).

**Consequences.** Claim 1's MEASUREMENTS stand untouched (bypass −35.4% Llama / +31.2% Qwen;
per-tier accounting; the gate beating every static config on our stack and inside LMCache).
The byte-rate EXPLANATION is withdrawn. Claim 1 is restated as a per-deployment finding with
byte volume as a minor contributing term. The planned analytical model (bytes ÷ bandwidth vs
prefill rate) cannot be written in its byte-only form. **This strengthens claim 3**: a static
rule computed offline would be unreliable precisely because the dominant term is
load-dependent congestion — which is the argument for measuring congestion at runtime, and
the reason an adaptive gate beats any fixed threshold.

**Superseded reading below.**

**08-25 22:00 — THE PRE-REGISTERED PREDICTION IS FALSIFIED (pending 8×).** Declines:
1×→2× −57 ms, 2×→4× **−16 ms**. Quadrupling the bytes moved costs the tier **73 ms of
1,434 (5%)**, and the decline is DECELERATING. For 8× to cross zero it would have to shed
1,361 ms in one doubling after shedding 16 in the previous one. **Bytes-per-block are a
real but minor term; they do not explain the Llama/Qwen sign flip.** Claim 1's measurements
are untouched (bypass −35.4% on Llama / +31.2% on Qwen; per-tier accounting; the gate beating
every static config on our stack and on LMCache) — what falls is the byte-rate EXPLANATION
attached to them. Claim 1 must be restated as a per-deployment finding with byte volume as
one contributing factor, not a governing law. 8× runs to completion regardless: a
falsification test is not stopped early because its direction is visible.

**Leading alternative to test (arithmetic, not yet measured):** at 8× padding Qwen moves
3.16 GB of KV per request, essentially Llama's 3.55 GB — so if the tier still pays there,
fetch VOLUME is not the discriminator and the asymmetry sits on the RECOMPUTE side. Llama
runs TP=2 (prefill across two GPUs), Qwen TP=1, so Llama's recompute is ~2× cheaper, which
would make its fetches look correspondingly worse. Testable with one Qwen TP=2 pair (~3.5 h).
This is a confound in the original two-model comparison that padding cannot reach, because
padding only moves the fetch side.

**Earlier reading (superseded by the 4× point).** Direction matches the pre-registration
(decline) but the magnitude does not: doubling bytes costs the tier only **57 ms ± 42
(t ≈ 1.4)** of its value. Linear extrapolation puts 8× near **+1,250 ms — still paying**,
far from the pre-registered zero crossing between 4× and 8×. **If 4× and 8× confirm this
flatness, the runner's FALSIFIER triggers**: bytes alone do not explain the Llama/Qwen flip,
and claim 1 must be restated as a per-model empirical finding with bytes as one contributing
term rather than a byte-rate law. Caveat against over-reading: transfer cost often has a knee
rather than a slope, so a collapse between 4× and 8× remains possible.

### 08-25 — LMCache probe (goal 4, the SOTA leg)

| when | event |
|---|---|
| 00:10–02:52 | **lm_cpuonly banked**: 4,800 rows, 0 errors, mean 7.57 s. LMCache GPU+CPU baseline, clean |
| 03:30 / 04:37 / 05:41 | **lm_disk died three times** at requests 1,053 / 1,158 / 1,220. Cause each time: `FileNotFoundError` on a disk-tier file — **LMCache's disk LRU evicted a chunk while a read was in flight**; vLLM cannot tolerate a failed transfer so EngineCore died. Our own tier pins blocks during in-flight loads precisely to prevent this. My two contributing errors: (a) the 03:45 cap was set via `RLKV_LIMIT`, which only `run_baseline.sh` reads — this runner calls `bench_client` directly, so it was **inert** (trap #7 again: verify a control by its effect); (b) the 2,400 cap was a guess, not arithmetic |
| 05:44 | **Sized from measurement**: ~6,770 tokens/request = 26 LMCache chunks; at 78% reuse ~5.7 are new × 64 MB × 2 TP workers ≈ **730 MB of fresh disk per request**. Full 4,800-request workload needs **~3.5 TB**, so any large run overflows and the LRU race is inevitable. **1,000 requests ≈ 512 GB under an 800 GB cap** keeps the LRU dormant |
| 06:18 | **lm_disk banked** (1,000/1,000, 0 errors) |
| 06:51 | **lm_disk_gated banked** (1,000/1,000, 0 errors) |
| **06:52** | **RESULT — goal 4. Llama MHA, lmcache 0.5.3 / vllm 0.27.1, n=1,000 paired, both gates PASS:**
|  | | arm | mean | p50 | p95 | p99 |
|  | | lm_cpuonly (GPU+CPU) | 7.57 s | 9.62 | 10.6 | 12.3 |
|  | | lm_disk (+disk tier) | 8.34 s | 9.39 | 12.1 | 15.3 |
|  | | **lm_disk_gated (+our gate)** | **7.79 s** | **9.08** | 10.9 | 12.7 |
| 06:52 | **Q1 — does SOTA pay the fetch tax on MHA? YES: the disk tier costs LMCache +190 ms ± 79, t=2.4 (2.3%).** Same sign as our own stack, on a different codebase and a different vLLM. **Q2 — does our rule fix it inside LMCache? YES: +557 ms ± 82, t=6.8 (6.7%).** And **gated-disk beats no-disk-at-all by +367 ms ± 26, t=14.1** — the gate keeps the tier's capacity benefit (better p50 than cpuonly: 9.08 vs 9.62) while removing its tail cost (p99 12.7 vs 15.3). That is the strongest form of the claim: not "turn the tier off", but "keep it and gate the fetch" |
| 06:52–10:11 | **3h19m of idle GPU, unflagged.** The chain watchdog written the night before had a counting bug: `pgrep -c` prints 0 *and* exits 1 when nothing matches, so `|| echo 0` appended a second zero, `CHAIN` became `"0\n0"`, the `-eq` test errored and the idle branch was never taken. Fixed to `pgrep -f ... | wc -l`. The guard built to catch silent idleness was itself silently broken — it needed a test, like every other control |
| 10:13 | byte-dose sweep started (the novelty claim) |


---

## 2026-08-26 09:58 — AUDIT: the byte hypothesis was tested on the wrong leg (correction)

Triggered by "are the results correct and do they align with other papers?". Re-derived
every headline from the raw `kv_offload` counters instead of TTFT alone.

**Hardware check first.** All arms achieve 9.5–11.6 GB/s on CPU→GPU, consistent across
models and arms. `nvidia-smi` briefly showed GPU1 at PCIe gen 1 — that is idle
downclocking (0% util, 210 MHz SM), not a degraded slot. Both GPUs negotiate **x8 of a
max x16**, so the rig has half the PCIe width of an ideal one. Real caveat, not a defect,
and it does not differ between arms.

**The correction.** `RLKV_TIER_PAD_FACTOR=8` moved the PCIe leg by **1.04×**, not 8×:

| arm | CPU→GPU bytes | CPU→GPU time |
|---|---|---|
| q_none (pad 1×) | 0.641 TB | 56 s |
| q_pad8 (pad 8×) | 0.664 TB | 58 s |

The whole 8× dose landed on the **disk→host** leg; the engine only ever receives the real
block, so **host→GPU was unchanged by construction**. The limitation was noted when the
instrument was built and then wrongly forgotten when the null was read.

* What the sweep DID establish, cleanly: **disk I/O is not the bottleneck.** 8× the disk
  bytes cost 0.8% of throughput. Keep this result.
* What the sweep did NOT establish: that transfer bytes are not causal. **The byte
  hypothesis is UN-falsified and returns to the table**, now located on the PCIe leg.

**What the counters show instead.** Fetch *counts* are nearly equal (Llama 143
blocks/req, Qwen 130); fetch *bytes* are not (1,311 vs 133 MB/req = **9.9×**, matching the
8.39/0.92 MB MHA-vs-GQA block ratio). Legs are not symmetric: **loads are on the critical
path, stores are not.**

| Llama, tier ON vs OFF | |
|---|---|
| extra load (CPU→GPU) bytes | 5.62 TB |
| extra load TIME — on critical path | **+473 s** |
| extra store TIME — off critical path | −870 s |
| total transfer time | ON 1,761 s vs OFF 2,158 s (**favours the tier arm**) |
| wall-clock difference | +1,208 s (tier arm slower) |

Aggregate I/O time points the *wrong way*; only the critical-path leg explains the sign.
473 s is **39%** of the slowdown, the rest being queueing amplification (2.6× on wall
clock, **41×** on per-request TTFT).

**The metric caveat that must reach the paper.** In closed loop at N=8, TTFT is largely a
restatement of throughput. The tier costs **12–14% throughput** and **59–64% TTFT** — the
same effect, amplified ~5×. Report both; a reviewer reproducing at moderate load will see
the 12–14%, not the 4.2 s.

**Literature alignment (now good).** Qwen/GQA: tier PAYS +29.5% throughput, agreeing with
HCache, CacheTune, LMCache, Mooncake. Llama/MHA: tier COSTS 12–14%, agreeing with vLLM
issue #22605 (~10% throughput loss from offloading). We do not contradict the field — the
field and we sit on opposite sides of one axis, **critical-path KV bytes per token**, and
MHA vs GQA straddles it.

### PRE-REGISTERED 2026-08-26 09:58, while `bypass_low2` is running (0 requests served)

`none_low2` (banked): conc=2, TTFT 4.209 s, thr 0.376, **1,326 MB/req, 108 ms/req** of
CPU→GPU — i.e. transfer work per request is unchanged from conc=8 (1,311 MB, 99 ms).

The amplification model predicts the tier's cost collapses with load while the transfer
work does not:

* **Prediction:** `bypass_low2` TTFT lands within **±300 ms of 4.209 s**; the tier's value
  moves from −4,070 ms (conc=8) to roughly **−100 ms**, a ~40× collapse, because the
  amplifier falls toward 1× while the 108 ms/req of transfer stays.
* **Throughput prediction:** the two arms differ by <5% (thr ≈ 0.376), since at conc=2 the
  system is not capacity-limited.
* **FALSIFIER:** if `bypass_low2` beats `none_low2` by **more than 1 s** (TTFT < 3.2 s),
  the amplifier account is wrong — something other than queueing scales with load, and
  claim 1 loses its mechanism again.

### Consequent action
The decisive experiment is now a **PCIe-leg dose** (inflate host→GPU bytes on one model),
which no arm has yet run. Queued for design after `bypass_low2`.

---

## 2026-08-26 13:25 — Known benign artifact: `ServerDisconnectedError` on idle-gap arms

Diagnosed from `bypass_low2`'s 2 errors in 4,200 rows. **Client-side HTTP, not a system
fault** — the engine log contains no error, timeout or traceback at the moment it happens,
and the engine is healthy and idle.

**Mechanism.** vLLM's default HTTP keep-alive is **5 s**. The stochastic schedule idles
longer than that (`bypass_low2`: **64 gaps over 5 s, max 38.4 s**). After an idle gap the
client's pooled connections have already been closed server-side, so the next request(s)
on them fail; the client reopens and continues. The trace is unambiguous:

```
idx 3400  t=6561.0  gap +8.4s   ok
idx 3401  t=6569.3  gap +8.3s   ERROR   <- stale connection
idx 3402  t=6569.3  gap  0.0s   ERROR   <- stale connection
idx 3403  t=6569.3  gap  0.0s   ok      <- reopened, same timestamp
```

**Cross-arm evidence.** The arms carrying `VLLM_HTTP_TIMEOUT_KEEP_ALIVE=120` have zero:

| arm | flag | errors |
|---|---|---|
| ol_full, ol_gated | **set** | **0** |
| bypass_low2 | unset | 2 |
| q_pad8 | unset | 8 |
| gated_v4 | unset | 10 |
| bypass_v4c | unset | **0** |

`bypass_v4c` confirms the mechanism rather than contradicting it: no flag, but conc=8
saturation means the engine never idles long enough for a connection to go stale. Only
arms with real idle gaps are exposed — which makes the **conc=2 arms the most exposed**.

**Impact: nil.** 0.05% of rows, and `check_pairing`/the analysis scripts compare on the
index INTERSECTION, so the same indices drop from BOTH arms. No bias: a disconnect after
an idle gap is uncorrelated with request difficulty. `gated_v4`'s 10 are already reflected
in its reported n=4,790.

**Deliberately NOT fixed in the queued arms.** Adding the flag to `none_low2_v8` would
make it differ from `bypass_low2` (which ran without it), and to `trough_v8` would make it
differ from `belady_rec_v4`. Config identity inside a pair is worth more than 2 rows in
4,800. The flag goes to NEW pairs where both arms can carry it from the start — the same
reasoning that put it in `openloop_gate.sh`, where it was first diagnosed and then not
propagated.

**Do not re-diagnose this at 3 a.m.** An arm with a handful of `ServerDisconnectedError`
and a clean engine log is this, and it is harmless.

---

## 2026-08-26 14:45 — Analytical model, and a PRE-REGISTERED out-of-sample prediction

Built `tools/crossover_model.py` (7 contract tests) to answer the question a
per-deployment measurement cannot: **does the crossover transfer to hardware we do not
own?** Our box is two consumer 3090s on a PCIe gen4 **x8** link; HCache reports tiers
winning on A100 + enterprise NVMe. A rule in bytes, bandwidth and prefill rate can be
evaluated by a reader for their own machine. A measurement cannot.

**First-order rule, no fitted parameters.** Serving a hit costs a transfer; discarding it
costs a recompute:

    kappa = (bytes_per_token / bandwidth) / (1 / prefill_rate)

| model | B/token | BW GB/s | prefill tok/s | t_fetch | t_recompute | kappa | rule says |
|---|---|---|---|---|---|---|---|
| Llama-2-7B MHA | 512K | 11.5 | 3,723 | 45.5 us | 268.6 us | **0.169** | tier PAYS |
| Qwen2.5-7B GQA | 56K | 11.5 | 4,058 | 5.0 us | 246.4 us | **0.020** | tier PAYS |

**The rule is right on GQA and wrong on MHA**, and that is the finding, not a nuisance:

| model | marginal MB/req | predicted | measured | residual |
|---|---|---|---|---|
| Llama MHA | 1,176 | **+500** | **−4,238** | **−4,739** |
| Qwen GQA | 117 | +495 | +1,434 | +939 |

Both models have kappa far below 1, so first-order arithmetic says fetch on both and
cannot tell them apart at all. A second term is present, it is large, and it grows with
bytes moved. **This is why the byte-rate rule needed the PCIe dose and not more arms.**

### PRE-REGISTERED 2026-08-26 14:45, before q_pcie2 / q_pcie4 / q_pcie8 ran

Fitting the residual as `1569 − 5.36 x marginal_MB` on the two banked models — two points,
two parameters, so the fit is **exact by construction and proves nothing by itself**. Its
entire worth is the number it produces for doses nobody has run:

| dose | marginal MB/req | PREDICTED tier value |
|---|---|---|
| 1x | 117 | **+1,444** (banked: +1,434 — the anchor, and the check that caught a sign error) |
| 2x | 235 | **+814** |
| 4x | 470 | **−446** |
| 8x | 940 | **−2,966** |

* **The crossover falls between 2x and 4x**, and at 8x the tier should COST about
  **2,966 ms** — reproducing Llama's SIGN inside one model, on one box, with model,
  workload and fetch count held fixed.
* **FALSIFIER:** a measured 8x value that is still positive, or a non-monotone curve.
  Then the byte account is wrong, and claim 1 carries no transferable rule — it is
  reported as a per-deployment empirical finding, honestly and more weakly.

Dosing host->GPU bytes by N is equivalent to dividing effective bandwidth by N, so the
curve multiplies kappa by N without touching the model or the workload. That is what
makes it a bandwidth law rather than four more data points.

---

## 2026-08-26 16:53 — LOAD DEPENDENCE, Era-8 clean pair. Falsifier NOT tripped; magnitude wrong

`none_low2_v8` banked 4,800/4,800, 0 errors. **PAIRING WARN** (traversal 12.4 min, limit 30;
alignment 4,798 common, 0 errors both arms, 0 stalls).

| load | keep | bypass | tier value | t | throughput |
|---|---|---|---|---|---|
| conc=8 saturation | belady_rec_v4 11.088 s | bypass_v4c 6.854 s | **−4,238 ms** | −21.2 | 0.467 vs 0.551 = **−15.2%** |
| conc=2 slack | none_low2_v8 3.062 s | bypass_low2 2.217 s | **−845 ms** | −18.1 | 0.472 vs 0.508 = **−7.2%** |

**Pre-registered 09:58:** cost collapses ~40× to roughly −100 ms.
**Observed:** collapses **5.0×** to −845 ms. The **falsifier (>1 s) is NOT tripped**, but the
predicted magnitude is wrong by 8×. Load dependence is real and large; the amplifier does not
vanish.

    amplification = TTFT delta / extra critical-path transfer per request
      conc=8:  4,238 / (114 − 15 ms) = 42.8x
      conc=2:    845 / (107 − 13 ms) =  9.0x

Transfer work per request is confirmed constant across load, as pre-registered: tier ON
1,315 → 1,271 MB/req (114 → 107 ms); tier OFF 139 → 140 MB/req (15 → 13 ms). So the 5× swing
is entirely in the amplifier, not the work.

### CORRECTION — an earlier reading of this result was contaminated

At 13:42, using the only conc=2 arm then available (`none_low2`, **pre-outage**), the pair
read −1,992 ms with throughput −25.9%, and was reported as showing the tier costing MORE at
low load. **That was the era effect, not the signal.** Measured now:

    none_low2    (E7)  ttft 4.209 s  thr 0.376
    none_low2_v8 (E8)  ttft 3.062 s  thr 0.472
    era effect at conc=2: -1,147 ms, +25.3% throughput

My estimate of the era effect had been **+169 ms**, taken from the conc=8 pair
(`none_v4`/`belady_rec_v4`). At conc=2 it is **−1,147 ms** — 7× larger and the OPPOSITE sign.
The era rule was right to forbid the pairing; my sizing of the exposure was not, because I
assumed an era effect measured at one operating point transfers to another. **It does not.**
The corrected result reverses the earlier claim: the tier costs *less* at low load, in both
TTFT (−845 vs −4,238) and throughput (−7.2% vs −15.2%).

### The caveat that limits what this arm can settle
The tier-ON arm gets **0.472 req/s at conc=2 and 0.467 at conc=8** — the same throughput. It
is transfer-bound in both conditions, so conc=2 did not actually deliver slack *for that arm*;
only the bypass arm gained from concurrency (0.508 → 0.551). Its tail stays heavy at conc=2
(p99/p50 = 9.0× vs the bypass arm's 2.2×). So this measures load dependence over a narrower
range of true utilisation than the design intended, and the amplifier's residual 9.0× at
conc=2 may be a floor set by that, not by queueing.

**Standing:** disk I/O eliminated (0.8% at 8×), recompute throughput eliminated (4%),
queueing amplification **supported but insufficient** (5× of a 42.8× effect). Critical-path
bytes remain, tested tonight by the PCIe dose against a pre-registered −2,966 ms at 8×.

---

## 2026-08-26 20:51 — PCIe DOSE: the byte hypothesis is FALSIFIED on its own leg

The experiment the disk sweep was supposed to be. **Dose verified by effect on BOTH arms**,
so this is not another inert control:

| arm | CPU→GPU TB | time | MB/req | ms/req | × vs 1× |
|---|---|---|---|---|---|
| q_none (1× keep) | 0.641 | 56 s | 133 | 12 | 1.00× |
| **q_pcie8 (8× keep)** | 0.639 | **394 s** | 133 | **82** | **7.08×** |
| q_bypass (1× bypass) | 0.077 | 7 s | 16 | 1 | 1.00× |
| **q_pcie8_byp (8× bypass)** | 0.077 | **48 s** | 16 | **10** | **6.85×** |

Byte counters stay flat (real descriptors only) while transfer TIME scales ~7×, exactly as
designed. Compare the disk instrument's 1.04× on this leg.

### The result

| dose | tier value | t | n | throughput |
|---|---|---|---|---|
| 1× | +1,434 ± 30 | 48.3 | 4,800 | +29.5% |
| **8×** | **+1,316 ± 31** | **42.0** | 4,800 | **+27.3%** |

**PAIRING WARN** (traversal 27.8 min, limit 30; alignment 4,800 common, 0 errors both arms).

**Pre-registered 14:45: −2,966 ms. Observed +1,316 ms. FALSIFIER TRIPPED** (>+1,100 ms).
The tier still pays at 8×; the decline is **8% over an 8× dose**. The prediction was wrong
by 4,282 ms, and the residual model that produced it is wrong.

### What the null actually shows

Adding **70 ms/request** of verified critical-path transfer cost the keep arm **151 ms of
TTFT and 1.7% of throughput** — an amplification of **2.2×**. The same ~99 ms/request on
Llama produces **4,238 ms**, an amplification of **42.8×**. Same code, same tier, same
instrument. **Transfer time on Qwen is almost entirely overlapped with compute; on Llama it
is not.** Bytes are the input to something, but they are not the thing.

### Standing after four eliminations, each on its correct leg

| candidate | test | contribution |
|---|---|---|
| disk I/O | 8× disk dose | 0.8% throughput |
| recompute throughput | Qwen TP=1 → TP=2 | 4% |
| queueing amplification | conc=8 → conc=2 | 5× of a 42.8× effect |
| **critical-path PCIe bytes** | **8× PCIe dose, verified 7.08×** | **8%** |

Claim 1's MEASUREMENT is untouched and remains era-clean. Claim 1's MECHANISM is now
unidentified, and we report it that way.

### The interaction nobody has tested
Every elimination above is SINGLE-FACTOR: TP was varied on small blocks (Qwen), bytes on
TP=1 (Qwen). **Llama has never run at TP=1.** Under TP=2 both workers must receive their KV
shards before the batch proceeds — a synchronisation barrier that does not exist at TP=1 and
would defeat exactly the transfer/compute overlap that Qwen evidently enjoys. If the effect
is an interaction, every single-factor test would come back null exactly as these did.

---

## 2026-08-26 23:00 — NOVELTY SWEEP (no GPU): nearest prior art found, and a new mechanism lead

No arms run. Literature sweep triggered by the question "has anyone done RL for multi-tier KV
caching?" Answer: **no one has** — nearest are statistical (Bayesian priors, a Markov counter),
and KVP is single-tier and names multi-tier as its own future work.

**But the sweep found the nearest prior art to claim 3, and it narrows us.** **MTDS** (Springer,
*Complex & Intell. Syst.* 2025, DOI 10.1007/s40747-025-02200-4) is three-tier GPU→DRAM→SSD on
vLLM, peer-reviewed, and its Policy #3 declines to fetch *"if the transfer time for the match
exceeds the recomputation time."* **"Nobody decides fetch-vs-recompute" is now FALSE.** What
survives: per-hit-from-measurement vs their per-request-from-estimate; and our PCIe dose already
falsified that class of estimator (8× verified dose → 8% of tier value).

**Most protective fact for claim 1:** MTDS evaluates Llama-2-7B (MHA), Llama-3-8B and Qwen-3-14B
(GQA) side by side and **never compares their architectures**. The crossover was in their own
results, unlooked at.

**NEW MECHANISM CANDIDATE, offline and free.** MTDS reports that *"KV cache loading time exhibits
a non-linear slow-then-fast growth trend, while recomputation time grows linearly."* We have
assumed linearity. A knee would give a large asymmetry from a small byte ratio — **the exact
shape four dose tests failed to explain** — and no dose test could catch it, because doses scale
magnitude, not position on a curve. Checkable from banked transfer counters, no GPU.

**Pre-registration integrity:** `scripts/tp_interaction.sh` is UNCHANGED. Context found after it
was written lives in `scripts/tp_interaction.sh.notes`, dated.

Full handoff: `docs/notes/handoff_2026-08-26_novelty_and_mechanism.md`.
Full novelty read: `docs/analysis/NOVELTY.md` § "Fourth sweep (2026-08-26 22:39)".

---

## 2026-08-26 23:2x — Non-linearity lead (MTDS) tested offline and CLOSED

A parallel session read MTDS (Springer, DOI 10.1007/s40747-025-02200-4) and flagged its claim
that **KV load time grows non-linearly (slow-then-fast) in reusable tokens while recompute
grows linearly** — see `docs/notes/handoff_2026-08-26_novelty_and_mechanism.md` §3. A knee
would produce a large asymmetry from a small byte ratio, which is exactly the shape four dose
tests failed to explain, and **no dose test could have found it, because doses scale magnitude
rather than position on a curve.**

**Tested from the engines' own metric scrapes**, which report bytes AND seconds of CPU→GPU work
per window — more direct than the proposed token proxy, since it assumes nothing about how
tokens map to bytes. Effective bandwidth by quintile of window size:

| arm | window bytes Q1 → Q5 | GB/s Q1 → Q5 | Q5/Q1 |
|---|---|---|---|
| Llama MHA (928 scrapes) | 1,900 → 13,714 MB | 12.26 → 11.33 | **0.92×** |
| Qwen GQA (546) | 421 → 1,996 MB | 11.00 → 11.65 | 1.06× |
| Llama conc=2 (939) | 2,393 → 12,116 MB | 11.68 → 12.00 | 1.03× |

**Load time is linear in bytes across a 7× range of window sizes.** Llama's 8% droop is in the
knee's direction but is orders of magnitude too small to yield a 42.8× amplification; Qwen and
Llama-at-conc=2 show none at all.

**Caveat:** per-window aggregates, not per-transfer. A knee at single-transfer granularity could
be masked — but the windows span 7× with flat bandwidth, so any knee sits outside the range our
effect lives in.

**Fifth candidate examined and closed, at zero GPU cost — but scope the claim carefully.**
We tested the **bytes** axis; MTDS claims the **tokens** axis, and their storage is ~535 MB/s
against our NVMe. A non-linearity from storage queueing or read-ahead at that speed would not
appear on our stack at all. **Both results can hold.** State it as *we do not observe a knee on
a stack where disk is not the bottleneck*, never as a refutation of their measurement. The amplification asymmetry (42.8× Llama vs 2.2× Qwen)
remains unexplained, and Thursday's TP × bytes interaction is still the live candidate.

---

## 2026-08-26 23:30 — LOAD NON-LINEARITY: candidate ELIMINATED on the execution leg (offline)

The MTDS lead, tested. **No GPU used** — this is banked vLLM offloading counters only, so it
ran alongside `trough_v8` without contending for anything.

**The hypothesis.** MTDS reports *"KV cache loading time exhibits a non-linear slow-then-fast
growth trend, while the KV cache recomputation time grows linearly."* If load time knees, Llama's
transfers could sit past the knee and Qwen's before it — a large asymmetry from a small byte
ratio, which is the shape four dose tests failed to explain. No dose test could catch it: a dose
scales magnitude, not position on a curve.

**Instrument.** `tools/analyze_load_linearity.py` (+ `tests/test_analyze_load_linearity.py`,
26 tests). The counters give aggregate load bytes, load time, transfer count and an 11-bucket
size histogram per arm — but **no per-transfer (size, time) pairs**, so no curve can be fitted
within one arm. The lever is instead *across* arms: under linearity ms/MB is invariant to the
size distribution; under a slow-then-fast knee, arms with larger mean transfers must show
**higher** ms/MB.

**PRE-REGISTERED, with a disclosure.** Two arms (`none_v4`, `q_none`) were inspected before the
threshold was written — they read 0.0864 and 0.0869 ms/MB. The threshold is therefore **not
blind for those two**; it is pre-registered for the other 91 arms and for the within-model trend,
which is what carries the verdict.
* Supports the knee: ms/MB rises >= 1.5x across a mean-size range of >= 2x.
* Falsifier: ms/MB agrees within +/-20% across a >= 2x size range.
* Inconclusive: < 2 arms per model over the transfer-count floor, or size range < 2x.

### Result

| model | arms used | mean-size range | ms/MB ratio | verdict |
|---|---|---|---|---|
| **Qwen** | 32 (6 dropped, 8 dosed excluded) | **2.44x** | **0.879** | **LINEAR — eliminated** |
| Llama | 45 | 1.60x | — | **INCONCLUSIVE** (lever below the 2x floor) |

**Qwen fit over 32 arms: `time = 3.20 ms + 0.0738 ms/MB x size`, R^2 = 0.9678.**
One line, small positive intercept, 32 arms. A slow-then-fast knee cannot produce that. The
ms/MB ratio of 0.879 is *below* 1.0 — ms/MB **falls** slightly with size, which is the ordinary
fixed-overhead-plus-linear signature and the **opposite** of the hypothesised shape.

**Cross-model (confounded — different model, TP, geometry, so read as suggestive only):**
Qwen `q_tp2` at 113.67 MB/transfer reads 0.0971 ms/MB; Llama `4a_blanket` at 1043.84 MB/transfer
reads 0.0871. **Over a 9.2x size range ms/MB is flat to 10%, and lower at the big end.** Under
a knee the big end should be dramatically higher.

### Scope — this is one leg, and the verdict must be quoted with it

The counter times the **transfer execution**, not the requesting sequence's **wait** for it. This
eliminates the non-linearity candidate for execution and says **nothing about queueing**. Same
"each on its own leg" discipline as the other four eliminations. Llama remains formally
inconclusive within-model because no pair of banked Llama arms differs by 2x in mean transfer
size — that is a lever we could create, but the cross-model point makes it low-value.

**Standing: the mechanism is still UNIDENTIFIED.** The interaction test (`tp_interaction`,
Thursday AM) remains the last live candidate, and its pre-registration is untouched.

**Traps avoided, both already documented in this project.** (1) Dosed arms are excluded by name —
their byte counters tally real descriptors only while real volume is 8x larger, so including them
would manufacture a knee (`q_pcie8` reads 0.617 ms/MB against a population of ~0.087). This is
the instrument error that made the disk sweep read as a falsification of claim 1 for a day.
(2) A transfer-count floor of 200 — `q_tp2_byp` has 28 transfers and reads 0.874 ms/MB, a 10x
artefact of fixed per-transfer overhead at low n. Before the floor it was picked as an endpoint
and made every run AMBIGUOUS. Both are pinned by regression tests.

---

## 2026-08-26 23:32 — CLAIM 2's LLAMA LEG: FALSIFIER TRIPPED. Warming PAYS on Era 8

**Verified by effect first:** `logs/warm_trough_v8.json` holds **109 warm records**, exactly
matching the Era-7 run. The knob was active; this is not an A/A′.

| era | no-warming | warming | delta | t |
|---|---|---|---|---|
| Era 7 | none_v4 10.919 s | trough_v4 11.772 s | **warming COSTS 853 ms** | +3.8 |
| **Era 8** | belady_rec_v4 11.088 s | **trough_v8 9.834 s** | **warming PAYS 1,263 ms ± 207** | **−6.1** |

Throughput moves with it: **0.467 → 0.512 req/s (+9.6%)**; p99 70.34 → 48.76.
**PAIRING WARN** (traversal 14.6 min, limit 30; 0 errors both arms).

Pre-registered 11:51: *warming COSTS 400–1,300 ms, same sign as Era 7. FALSIFIER: warming PAYS
(t < −2) ⇒ claim 2's Llama leg does not survive the kernel change and the claim leaves the
paper.* Observed **−1,263 ms at t = −6.1**. **The falsifier is tripped, and by the terms
written before the arm ran, claim 2 as stated comes out.**

This is exactly the exposure the arm was built to test (11:51 entry): every one of claim 2's
Llama arms was pre-outage while only its Qwen arm was Era 8, so the sign-flip story compared an
E7 Llama delta against an E8 Qwen delta. Measured in-era, **the Llama delta reverses**. Both
models now show warming paying, so the crossover claim 2 rests on does not exist.

### CONFOUND — this result is not yet clean, and must not be reported as final

`belady_rec_v4` was banked **08-23 22:35**; `trough_v8` **08-26 23:32**. Same era by the kernel
rule, but **three days and substantial code churn apart** — the congestion gate, the byte-dose
instrument, the PCIe hook and the stock-tier branch all landed between them. Each is inert
unless switched on, and none should touch the `standard_lru` path, but "should" is not
"measured". `trough_v8` also ran with the idle sampler polling `nvidia-smi` every 250 ms, which
`belady_rec_v4` did not.

The numbers admit a second reading: `trough_v8` at 9.834 s is faster than **every** banked
Llama arm, including the Era-7 no-warming one (10.919 s). Either warming genuinely pays by
~1.2 s on Era 8, or the substrate got faster between 08-23 and 08-26 and the delta is drift.

**REQUIRED CONTROL, not yet queued:** re-run `belady_rec_v4`'s exact config **now** — Llama,
conc=8, tier ON, no warming — as `belady_rec_v8b`. ~2.9 h.
* lands near **11.1 s** ⇒ warming genuinely pays, claim 2's Llama leg is dead, falsifier stands.
* lands near **9.8 s** ⇒ the substrate drifted, the warming delta is spurious, and **every
  Era-8 comparison against `belady_rec_v4` needs re-examining** — including claim 1's headline
  −4,238 ms, which uses it as the keep arm.

The second branch is the one that matters, and it is why this control cannot wait: `belady_rec_v4`
is the baseline under claim 1 as well as claim 2.

---

## 2026-08-27 02:19 — CONTROL: claim 2 SURVIVES; claim 1's headline is now UNVERIFIED

`belady_rec_v8b` banked 4,800/4,800 on the first attempt, 0 errors, 0 faults, no warm
sidecar (correct for a no-warming arm). **PAIRING WARN** (traversal 24.7 min, limit 30).

| arm | banked | TTFT | thr | p99 |
|---|---|---|---|---|
| belady_rec_v4 | 08-23 22:35 | 11.088 | 0.467 | 70.34 |
| trough_v8 | 08-26 23:32 | 9.834 | 0.512 | 48.76 |
| **belady_rec_v8b** | **08-27 02:18** | **7.392** | **0.608** | **43.79** |

### Reading 1 — claim 2's falsification is REVERSED, and the claim gets stronger

Same-day pair, only warming differs:

    trough_v8 - belady_rec_v8b = +2,442 ms +/- 155, t = +15.8, thr 0.608 -> 0.512 (-15.7%)

**Warming COSTS 2,442 ms** — the same sign as Era 7's 863 ms and nearly 3x larger.
**Claim 2's Llama leg survives.** Last night's "falsifier tripped" was an artefact of pairing
against a stale baseline, and the confound flagged at 23:32 was the right call: it would have
removed a valid claim from the paper.

### Reading 2 — and this is the serious one

    belady_rec_v4 -> belady_rec_v8b = -3,710 ms +/- 210, t = -17.7, thr +30.1%

**The identical config is 3.7 s faster and 30% higher throughput than it was on 08-23.** Same
era by the kernel rule, and **no serving-path commits landed between belady_rec_v4 and
bypass_v4c** (checked: the first is 08-24 12:33, after bypass_v4c banked at 12:09). So this is
not a code change.

**The likely cause is the power outage.** Timing against recovery (08-23 14:07):

| arm | hours after recovery |
|---|---|
| belady_rec_v4 | **8 h** |
| gpuonly_v4 | 19 h |
| bypass_v4c | **22 h** |
| gated_v4 | 26 h |
| belady_rec_v8b | 84 h |

An unclean power loss triggers SSD garbage collection and filesystem recovery that degrade I/O
for hours to days. **Every Llama arm behind claim 1 and claim 3 was banked within 26 hours of
that recovery.** The "Era 8" rule was written to protect against the kernel change and does
exactly nothing about this.

### Consequence for claim 1

The headline is `belady_rec_v4` (11.088) vs `bypass_v4c` (6.854) = **tier costs 4,238 ms**.
If the keep arm's true value is nearer 7.392, the same subtraction gives **538 ms**. But
`bypass_v4c` is *also* a post-outage arm and may have drifted by a similar amount, in which
case the difference survives. **We cannot tell which from banked data.**

**Claim 1's magnitude is UNVERIFIED until a same-day bypass arm exists.** Not wrong —
unverified. The cross-model SIGN (MHA costs, GQA pays) is unaffected: the Qwen pair
(q_none/q_bypass, both 08-24) is same-day and internally clean, as are the gate pairs.

### REQUIRED, not yet queued
`bypass_v4c`'s config re-run now as **`bypass_v8b`** (~2.4 h). With `belady_rec_v8b` it
re-derives claim 1's Llama headline on two same-day arms.
* tier cost stays near 4,238 ms  => both arms drifted together, the headline stands.
* tier cost collapses toward 538 ms => the headline was inflated by post-outage I/O
  degradation and must be restated.

### Rule this establishes, and it should have existed already
**Comparability requires same-day arms, not merely same-era.** A 3.7 s drift over four days
in an identical config is larger than most effects in this paper. Going forward, every claim
pair must be run within one session, or carry a measured drift control.

---

## 2026-08-27 03:23 — Chain deadlock from an operator kill; 1 h of GPU lost

`chain_watchdog` raised **CHAIN_IDLE at 02:23** and was right. Cause, entirely self-inflicted:

`pcie_curve.sh` was killed at 08-26 23:36 to free the GPU for the `belady_rec_v8b` control.
That was the correct call on merit — `q_pcie2` was at 0 requests and tracing a dose curve
through an 8% null buys nothing — but **killing a script mid-chain removes the only writer of
its completion marker**, and `tp_interaction.sh` (plus `llama_pcie_dose.sh` behind it) blocks
on exactly that marker. The chain could not advance and would have sat until the wait loop
expired at ~19:00.

**The conditional-marker fix from 08-26 13:45 does not cover this.** That fix makes a runner
write COMPLETE-or-FAILED when *its own arm* fails. It cannot help when the runner is killed,
because a killed process writes nothing at all.

Released by writing the marker by hand, recorded in `logs/pcie_curve_chain.log` as
**"ABORTED (cancelled by operator, stage not run)"** so it can never be read as a result.
Each released script still runs its own preflight.

**A second fault surfaced on release:** TWO `tp_interaction.sh` instances were parked on that
marker (00:01:28 and 02:19:19 — the second launched by the control's completion path) and both
started within 9 seconds of each other. Their `while pgrep vllm serve` guard would have
serialised them rather than colliding, but the second would then have re-run the same two arms
and overwritten the first's results. Killed the older; one instance remains.

### Rules this establishes
1. **Killing a chained script requires writing its marker by hand**, or the chain deadlocks
   silently. Add it to any teardown that removes a runner rather than an arm.
2. **Before relaunching a chained script, check whether one is already parked.** The chain
   scripts are idempotent about the GPU but not about their results.
3. `chain_watchdog` did its job — CHAIN_IDLE fired 4 minutes after the GPU went quiet. The gap
   was that nobody was awake to read it, which is what the hourly check is for.

---

## 2026-08-27 07:00 — TP × BYTES INTERACTION REJECTED. Fifth null; we stop hunting

`q_tp2_pcie8_byp` banked 4,798 usable rows, 1 error, 0 faults. **Dose verified by effect on
the keep arm: CPU→GPU time 11 → 87 ms/req = 7.66× at TP=2** (TP=1 reached 7.08×), byte
counters flat by design. The hook reaches both TP=2 workers, so both arms are valid.

### The 2×2, complete, on one model

| cell | tier value | t | n | thr keep | thr byp |
|---|---|---|---|---|---|
| TP=1, 1× | +1,434 ± 30 | 48.3 | 4,800 | 0.801 | 0.618 |
| TP=1, 8× | +1,316 ± 31 | 42.0 | 4,800 | 0.787 | 0.618 |
| TP=2, 1× | +1,376 ± 26 | 52.2 | 4,799 | 0.877 | 0.673 |
| **TP=2, 8×** | **+1,361 ± 28** | 48.9 | 4,798 | 0.867 | 0.670 |

Pre-registered: *if the mechanism is TP × bytes, the fourth cell falls sharply out of the
+1,300..+1,450 band and plausibly turns negative.* **Observed +1,361 — dead centre of the
band. FALSIFIER TRIPPED. The interaction is rejected.**

The whole 2×2 spans **118 ms** (1,316 to 1,434) while doubling parallelism and multiplying
verified transfer time sevenfold. Neither factor, alone or together, moves the tier's value.

### Five candidates eliminated, each on its correct leg, each pre-registered

| candidate | test | contribution |
|---|---|---|
| disk I/O | 8× disk dose | 0.8% of throughput |
| recompute throughput | Qwen TP=1 → TP=2 | 4% of tier value |
| queueing amplification | conc=8 → conc=2 | 5× of a 42.8× effect |
| critical-path PCIe bytes | 8× PCIe dose, 7.08× verified | 8% of tier value |
| **TP × bytes interaction** | **the 2×2, 7.66× verified at TP=2** | **1% of tier value** |

**By the terms written before the arm ran, we stop looking.** Claim 1's mechanism is reported
as unidentified, with these five eliminations as the contribution — they are individually
useful negatives for anyone else chasing this.

### What survives, and it is the sharpest statement we have
The asymmetry is real and unexplained: **~100 ms/request of verified critical-path transfer
costs Qwen ~50-150 ms of TTFT (amplification 0.6-2.2×) and Llama 4,238 ms (42.8×)** — same
code, same tier, same instrument, both at TP=2. Whatever governs it is not disk, not compute,
not queueing, not bytes, and not parallelism.

The remaining lead is the **idle sampler**: `trough_v8` (Llama, tier ON) showed the GPU
neither computing nor moving data ~43% of the time, with `wait-xfer` at 0.0%. The Llama dose
pair now running samples both a keep and a bypass arm, which is the first direct test of
whether the tier causes that stall.

### Chain hygiene
Killed a duplicate `llama_pcie_dose.sh`: the instance parked since 08-26 22:37 and a second
launched by `tp_interaction`'s completion path both released on the same marker. Same fault as
03:23. **Each runner launches its successor unconditionally without checking whether one is
already parked** — that is a design flaw in the chaining, not a one-off, and it has now
produced two duplicates in four hours.

---

## 2026-08-27 11:40 — LANE 4's RL CLOSURE WAS NEVER MEASURED, and it has the most headroom

Raised by the user from the deck's own figure 3, which marks lane 4 ("fetch or recompute")
as **"ALL OF IT"** room left — while `RL_DIRECTIONS.md` marked the same lane **"~0"**. Both
could not be right.

**`RL_DIRECTIONS` was wrong.** Lanes 1, 2, 3 and 5 were each closed by *measuring an oracle
ceiling*. Lane 4 alone was closed by **asserting** the optimum is a constant — *"a constant:
don't fetch, room left ~0"* — with no ceiling measured. **Claim 3 disproves that assertion**:
the gate beats the never-fetch constant by 665 ms.

**The ceiling, computed offline from banked paired arms (no GPU), 4,781 common indices:**

| policy | mean TTFT |
|---|---|
| always fetch (`belady_rec_v4`) | 11.096 s |
| never fetch (`bypass_v4c`) — the "optimal constant" | 6.847 s |
| our hand-written gate (`gated_v4`) | 6.183 s |
| **per-request oracle** — min(keep, bypass) | **5.078 s** |

    ceiling over the best constant : +1,769 ms
    our gate over the best constant:   +665 ms   => the rule captures 38%
    ROOM LEFT for any better policy : +1,105 ms  (paired, +/-69, t=16.0)

**For scale: 1,105 ms is larger than lane 1's entire Llama eviction ceiling (749 ms)** — the
measurement we used to close RL. So the RL closure is incomplete precisely where the value is,
and **no learned policy has ever been tested on this lane.**

**Caveats, because the bound is loose.** The oracle picks per request from two SEPARATE runs, so
it ignores that a different choice changes queueing for every other request — the same caveat
Belady carries, which we already accept as a ceiling rather than a plan. The arms are 08-24,
inside the post-outage window, so absolute values move with the drift re-derivation; the ratio
should be stable.

### What must change in the paper
* **Retract** "we priced every lane and a learner has nothing to win." **False.** We priced
  four and asserted the fifth.
* **State instead:** four lanes measured and closed; the fifth has a 1,769 ms ceiling of which
  a one-line rule captures 38%; **the remaining 1,105 ms is untested for any policy, learned or
  otherwise, and we name it as future work.**
* This is also a *stronger* framing than the one it replaces: we identified the lane holding the
  value, built the first rule for it, and quantified what is left — rather than claiming the
  whole area is closed.

---

## 2026-08-27 11:55 — AUDIT: all five lanes re-read. Three sound, two need restating

Triggered by lane 4 turning out to have been closed by assertion. Each lane checked against
its banked evidence, not against the summary table.

### Sound — closed by a MEASURED oracle, learner priced against it

| lane | ceiling, how established | verdict |
|---|---|---|
| **2 · Prefetch selection** | `bb3_oracle` / `bb3_rand8` / `bb3_first8` all banked; perfect foresight, random and first-come tie within **±60 ms** | ✅ the oracle ties with RANDOM — the lane carries no signal at all |
| **3 · Prefetch timing** | `clairv2_v4` banked: **+202 ± 200, t=1.0** against the one-line `trough` rule | ✅ the clairvoyant arm ties the rule; ceiling reached by one line |

Both are genuine: an oracle was run live and it failed to beat a trivial policy.

### ⚠️ Lane 1 · Eviction — sound measurement, but the CLAIM is narrower than we say

The ceiling is properly measured (`belady_live_v4`, live, matched Era-8 pair, **+749 ms ± 208,
t=3.6, gate PASS**) and KVP's own recipe was ported and priced (**+45 ms net** against a
pre-registered **+100 ms** bar). That is a real closure — **of KVP**.

But **704 ms of the ceiling is unclaimed.** "The SOTA learned recipe nets 45 ms against a 100 ms
bar" is a statement about *that recipe*, not about every possible learner. **Word it that way.**
"RL is off the table" overstates what was measured; "the published learned recipe does not clear
our deployment bar, and 704 ms of the eviction ceiling remains unclaimed by anything we tested"
is what the data supports.

### ⚠️ Lane 5 · Store admission — closed in the WRONG CURRENCY

Its ceiling is **92.2% of writes avoidable**, its rule captures **85.4%**, residual **6.8 pp**.
Every other lane's ceiling is in **seconds of TTFT**; this one is in **percent of writes**. We
never measured what 6.8 pp of avoided writes is worth in latency, so the lane was never priced
in the currency the other four use.

**It is still defensible, and now we can say why with data.** The store leg is **off the
critical path**: switching the tier on adds **−870 s of store time** while the arm gets slower,
and the bypass arm spends MORE total time storing (2,088 s vs 1,218 s) yet is faster. So the
latency value of avoiding writes is bounded near zero, and lane 5's real value is **endurance**
(7.14 TB written per run, 80.4% never read) — a different proposition from TTFT, worth stating
separately rather than folded into the same table.

### Net effect on the RL closure
Four lanes are genuinely closed for TTFT purposes: two by oracles that tie with trivial policies
(2, 3), one against the published learned recipe (1, with 704 ms unclaimed by anything tested),
one because its currency is writes and its latency value is bounded ~0 (5). **Lane 4 is not
closed and holds 1,105 ms.** The paper must say four-and-a-half, not five.

---

## 2026-08-27 12:20 — LANE 4 OFFLINE CAPTURE: request features predict NOTHING. RL not recommended

Ran before proposing an agent, per the project's own rule. CPU-only, no GPU touched.
`tools/lane4_capture.py`, 4 tests.

| | |
|---|---|
| ceiling over the best constant | **1,770 ms** |
| fetching was the better call on | **2,300 / 4,789 = 48.0%** of requests — a coin flip |

**Cross-validated single-feature threshold rules, capture of the ceiling:**

| feature | capture |
|---|---|
| prefix reuse count | **0%** |
| recency of this prefix | **0%** |
| inter-arrival gap | **−3%** |
| output tokens | **0%** |
| **our live gate (bytes in flight)** | **38%** |

**Every request-level feature we have captures nothing.** The oracle's advantage comes from
picking correctly on a near-50/50 split, and nothing about the *request* says which side it
falls on. Our gate's 38% therefore does not come from predicting requests — it comes from
reading **live system state**.

### The verdict, and it matches lane 1 by a different route
On lane 1 a trained RL policy and a hand-picked heuristic independently plateaued at 6-7%, and
that convergence was the evidence the lane is information-limited. Here every available request
feature lands at **0%**. **An RL agent over request features would learn nothing.** Do not
propose one.

### What the result does NOT rule out, stated precisely
Our banked rows carry only `prefix_key`, timestamps and `output_tokens`. They do **not** record
per-request system state at decision time — queue depth, in-flight bytes, tier occupancy — so
this analysis cannot test the feature class our own gate actually uses. The honest boundary:

* **request-level features: measured, 0%.**
* **system-state features: our fixed-threshold gate gets 38% live; whether a richer or adaptive
  policy gets more is UNTESTED, and testing it needs instrumentation we do not have.**

So the next step for lane 4 is **instrumentation, not learning** — record system state per
decision, then re-run this capture analysis against it. That is a real piece of work and it is
future work, not a Monday deliverable.

### For the paper
"Lane 4 has a 1,770 ms oracle ceiling; a one-line rule on live system state takes 38%; request
properties predict none of the remainder. Whether the rest is reachable is an open question that
requires per-decision instrumentation to answer." That is a stronger and more useful sentence
than either "RL might help here" or "the lane is closed".

---

## 2026-08-27 12:35 — ⭐ THE TIER'S STALL COST DISCRIMINATES THE TWO MODELS

The first measured quantity in six experiments that separates Llama from Qwen in the right
direction. **Free** — collected by the idle sampler alongside arms already running.

| model | keep arm stalled | bypass arm | tier adds | ratio | tier value (TTFT) |
|---|---|---|---|---|---|
| Llama MHA (2× dose) | **36.9%** | 9.9% | **+27.0 pp** | 3.7× | **−1,426 ms** |
| Qwen GQA (8× dose) | **16.2%** | 9.9% | **+6.3 pp** | 1.6× | **+1,361 ms** |

**Both bypass arms sit at 9.9%** — an identical stall baseline across two different models,
which makes the difference attributable to the tier rather than to the model. The tier adds
**4.2× more stall on Llama than on Qwen**, in the same direction as the TTFT sign flip, on arms
matched except for the bypass flag and run the same day.

"STALLED" means **sm 0 AND mem-controller 0** — neither computing nor moving data. `wait-xfer`
(idle SMs while a transfer is in flight) is **0.0%** on every arm, so none of this is benign
waiting on I/O. The device is blocked on something off-GPU.

Dose response within Llama: tier ON at 1× stalls **27.8%**; a verified 2× dose raises it to
**36.9%**.

### A coherent account, for the first time
    tier value = (recompute avoided) − (stall induced)
Both models avoid comparable recompute. Llama's stall cost is 4.2× larger, which is enough to
flip the sign. That is consistent with every result we have, including the five nulls: **doses
and parallelism change the magnitude of transfer, not whether the pipeline stalls**, so each
single-factor test came back flat.

### What this is NOT, stated plainly
A **symptom**, not yet a mechanism. We know the GPU is blocked; we do not know **on what**.
Host-side scheduling, the offloading connector's synchronisation, and lock contention are all
consistent with "sm 0 and mem 0". Two model-points is a correlation, not a causal chain, and
the two pairs carry different doses (2× vs 8×), so they are matched *within* each pair but not
*across* models.

**Naming it before we know the cause would repeat the byte-rate mistake.** The next step is to
find what the engine is waiting on — profiling during a tier-ON arm (py-spy / nsys / connector
instrumentation), which is CPU-side work needing no new arms, only a running one to attach to.

---

## 2026-08-27 — RETRACTION: claim 1's headline was inflated ~11×

Executed under the decision rule pre-registered in `scripts/bypass_v8b.sh` **before the arm
ran**: *"if the new tier value differs from −4,238 ms by more than 1 s, the paper quotes the
NEW number and the old one is retracted."* Shift is **+3,864 ms**. Rule tripped.

| pair | banked | tier value | throughput (keep vs bypass) |
|---|---|---|---|
| `belady_rec_v4` vs `bypass_v4c` | 08-23 22:35 / 08-24 12:09, **14 h apart** | **−4,238 ± 200 ms** (t=−21.2) | 0.467 vs 0.551 |
| `belady_rec_v8b` vs `bypass_v8b` | both 08-27, **same day** | **−375 ± 113 ms** (t=−3.3) | **0.608 vs 0.543** |

The observed −375 ms sits inside noise of the pre-registered "only the keep arm drifted"
prediction (−540 ms). The old pair straddled the 08-23 power outage's recovery window; the
keep arm alone re-ran 3,710 ms faster with no serving-path commit in between.

**What survives.** The *sign* survives — on Llama (MHA) the tier still costs mean TTFT, and
the effect is still significant. Nothing about the sign flip between MHA and GQA depends on
the retracted magnitude.

**What changes, and it is not small.**
1. The headline is **375 ms, not 4.2 s**. Every figure, slide, and doc quoting 4,238 ms (or
   the 1.62× ratio derived from it) is wrong and must be restated.
2. **Throughput reverses.** On the same-day pair the tier arm is *faster* — 0.608 vs 0.543
   req/s, **+12%** — where the banked pair had it 15% slower. So the tier is no longer
   "costly on both axes" on Llama; it buys throughput and pays a little mean TTFT.
3. **The tail is where the cost actually lives**: p99 TTFT 43.79 s vs 13.52 s, a **3.2×**
   worse tail, against a mean gap of 375 ms. A 375 ms mean with a 30 s tail gap is a
   *variance* story, not a *bandwidth* story — and that is consistent with the stall finding
   (36.9% vs 9.9%) in a way the byte-rate framing never was.

**Why this was not caught for four days.** All four original gate checks PASSED on the bad
pair; nothing in the data said "these arms are 14 h apart across a system event". That gap is
now closed by check 5 (`check_comparability`, `tools/check_pairing.py`) plus the provenance
stamp — age gap >12 h is a **FAIL**, and it fails on the retracted pair retroactively.

Supersedes the 4,238 ms figure everywhere. See [[control-runs-beside-treatment]].

## 2026-08-27 15:30 — BACK-CATALOGUE AUDIT (tools/catalogue_audit.py, data/claim_pairs.json)

Re-ran the pairing gate — now 8 checks — over the 32 pairs the claims cite. Two things the
record had not said:

1. **Four boots, not one.** `last -x reboot`: 08-20 10:33 (kernel 28→29), 08-23 06:00 power
   loss → 14:07 recovery (kernel 30), and **08-24 19:41 / 22:30 / 22:52** (the wedge reboots).
   "Era 8" is two substrates: **8a** (08-23 14:07 → 08-24 19:41) and **8b** (08-24 22:52 →).
   Boots are in `data/system_events.json`; the gate now FAILs any pair straddling one.
2. **The 3,710 ms drift is a boot-8a → 8b effect, and it lives entirely in the tier-read path.**
   Same config, same code: keep arm 0.467 → 0.608 req/s (−3,710 ms, t=−17.7); bypass arm
   0.551 → 0.543 (+163 ms). Era 7 and 8a AGREE (keep 0.468–0.483, tier value −4,008 clean /
   −4,238); 8b is the outlier. Counters: loads, bytes, PCIe rate (11.5 GB/s), stores all
   identical across the boundary; **the async lookup wait fell 42,488 s → 24,870 s (14.5 →
   8.6 s per lookup)**. Something in the SSD→DRAM fetch wait changed at the 08-24 reboot
   (candidates: leaked-shm page-cache pressure — 3×65 GB regions were leaked that day; NVMe
   state after the unclean loss; the /dev/shm 95→150 GB remount). **Unidentified.**

Consequence for claim 1: the tier's cost on Llama is **−4.0 s on substrate 7/8a (clean 2.7 h
pair, t=−21.4) and −0.4 s on 8b (12.1 h pair, t=−3.3; −1.4 s at 2× PCIe dose, clean)**. The
sign never flips; the magnitude is at the mercy of a host variable we have not named. The
15:05 retraction stands as written for the *headline pair*, but "inflated ~11×" was the wrong
frame: 8a's number was real for 8a. What the paper can say today is a range and a sign.

Audit verdicts (details in the tool's output):
- Claim 1: **clean** — none_v4_aa→bypass_v4b (Era 7, −4,008), l_pcie2→l_pcie2_byp (8b 2×,
  −1,426), none_low2_v8→bypass_low2 (8b conc=2, −845). **FAIL** — the retracted pair; the
  current headline pair at 12.1 h; none_v4→bypass_v4b at 17 h; none_low2→bypass_low2 (straddle);
  lm_cpuonly→lm_disk (4,800 vs 1,000 requests — not a pair).
- Claim 2: **clean** — trough_v4 (+863, t=3.8), s2_trough_v4 (+364, t=1.7), **trough_v8 (+2,442,
  t=15.8, 8b)**; Qwen q_trough −56 ± 14 (t=−3.9, WARN: <24 h post-outage). **FAIL** — the two
  `_fx` pairings (traversal 82 / 190 min), none_low2→trough_low2 (straddle + truncated), and
  the **A/A′ noise-floor pair itself is 14.4 h apart** (+149 ± 214 — still the best within-boot
  drift bound we have: same boot, 14 h, t=0.7).
- Claim 3: Qwen side **clean at every dose** — +1,434 (t=48), +1,316 (t=42), +1,376 (t=52);
  all seven pairs WARN-only on traversal ≈ the effect. **FAIL** — the dose *curves* straddle the
  08-24 reboot (within-pair deltas unaffected; curve shape is), q_gpuonly and q_gated (>12 h).
- Gate: ol_full→ol_gated and sync_ol→async_ol clean; **belady_rec_v4→gated_v4 FAIL** (18 h +
  traversal) — the Llama gate number in NOVELTY.md and RL_DIRECTIONS.md is unsupported.
- Hygiene: `q_pcie2.json` is a 38-request Llama fragment mislabelled as a Qwen arm (23:50
  08-26 = the belady_rec_v8b worker death). Not cited anywhere; rename to `_invalid`.

## 2026-08-27 16:10 — STEP 1 (free part) DONE: the drift variable is localized, not named

Two candidates remain; everything else is eliminated from artifacts, not memory.

**Verified identical between `belady_rec_v4` (8a, 14.3 s/lookup) and `belady_rec_v8b` (8b,
8.6 s/lookup):** vLLM's own startup argument dump (byte-identical except `engine_id`); every
serving-path file — `bounded_fs_tier.py` changed twice on 08-24 but both changes are inert at
defaults (`RLKV_FETCH_GATE_BYTES` default `0`, pad instrument returns at factor 1, and neither
"ACTIVE" banner appears in the 8b log); nothing under `.venv/.../vllm` modified; kernel
7.0.0-30, microcode, 183.7 GB memory, 48 CPUs, PCIe links (NVMe 16 GT/s ×4), driver, ext4
mount, fstab — all from the journals (`logs/journal/boot_*.log`, dumped with sudo); no
packages installed between 08-22 07:02 and 08-26 06:12; no other user logged in; ppd running
in every boot; 8a's 134 memory-pressure events are all inside the 08-24 wedge, none during
the arm; free disk 1,167 vs 1,164 GB.

**Timeline correction (journal):** the outage ended boot 8a's predecessor at 08-23 08:15 (not
06:00); boot 8a ran 08-23 14:07 → 08-24 22:12; short boot 22:29–22:49; boot 8b from 22:52.
`data/system_events.json` to be corrected accordingly.

**The slow era is uniformly slow, not throttling-shaped:** per-minute SSD block loads in 10-min
windows, 8a median 1,733 / p10 676 vs 8b median 2,702 / p10 1,053 — a 1.56× steady ratio, no
windows collapsing toward zero.

**Candidate 1 — CPU power state.** `amd-pstate-epp`, governor powersave, EPP
`balance_performance` under profile `balanced` today; engine is 74% (EngineCore) / 89%
(workers) CPU. A GNOME session on seat0 exists only in boot 8b (labmate logged in at the
console at 22:52 08-24; he has since graduated, so the intent is unrecoverable). The EPP in
force during 8a is unknowable after the fact.

**Candidate 2 — drive state.** Tier drive is a Kingston SFYRD2000G (Phison E18, own DRAM,
`hmpre 0`), 12% endurance used, 27 unsafe shutdowns, and under an open-loop arm it reads
**composite 73–75 °C (throttle 83, crit 88) with sensor 2 at 88–89 °C**, 237 lifetime minutes
above the warning threshold. Root fs is ext4 without `discard`; the tier churns ~10 TB/arm;
`fstrim.timer` runs weekly (Mon ~01:00). Every slow clean arm sat 4.5–6.5 days after the
08-17 trim; every fast arm within 3 days of the 08-24 one. `belady_live_v4` (3 h after that
trim, still 13.5 s) is the one point that argues a trim's effect is not instant.

**Instrumented from now on:** `tools/nvme_temp_sampler.sh` logs all NVMe sensors every 5 s to
`logs/nvme_temp.csv` across arm boundaries (sysfs, no sudo). No banked arm carried a disk
temperature, so this question could not be asked of the back catalogue.

**Queued:** `scripts/drift_ab.sh` — three short `belady_rec_v4`-config arms (RLKV_LIMIT=1000,
~45 min each) after the gate sweep: A as-is, B under `power-saver` (EPP verified by effect,
restored on any exit), C after `fstrim -v /`. Pre-registered thresholds: B/A ≥ 1.3× names CPU
power; C/A ≤ 0.77× names drive state; neither ⇒ both eliminated, claim 1 stays a range.
C needs the `fstrim` sudoers line (pending).

## 2026-08-27 16:45 — SECOND TIER DRIVE: Crucial P5 Plus at /mnt/tier

The OS drive (Kingston SFYRD2000G) throttles at TMT1 76 °C / TMT2 79 °C composite
(`nvme get-feature -f 0x10`), against a 74 °C peak on a *light* open-loop arm; lifetime 346 h
in T1 + 84 h in T2 over 21,498 power-on hours, 440 TB written. The box's second NVMe — a
Crucial CT1000P5PSSD8, 66 °C idle, 406 s lifetime throttling, 1% worn — held a former
student's 2023 video datasets (Kinetics/UCF101 public copies and a `Swimming_IMG` set, last
touched July 2023); wiped with the user's explicit OK ("nobody's now").

Now: ext4, label `rlkv_tier`, mounted at **/mnt/tier** with `noatime,discard,nofail` via
fstab (continuous TRIM — the tier's delete churn is trimmed as it happens rather than weekly),
owned by alisher, 870 GB free. `run_baseline.sh` takes `RLKV_SSD_DIR=/mnt/tier/ssd_tier`
(default unchanged, guarded rm -rf). The two drives swap `nvme0`/`nvme1` names across boots
(seen in the 08-20 vs 08-23 journals), so everything addresses this disk by label, never by
device name. Tonight's drift arm D runs on it; if D names the drive, every arm after moves.
**This is a deliberate substrate boundary**: arms on /mnt/tier are not pairable with arms on
the OS drive, and `data/system_events.json` gets an entry the moment the first arm lands.

## 2026-08-27 18:20 — Llama-3-8B pair PREPARED (risk 5, step 1); runs Saturday on `touch logs/LLAMA3_GO`

- Weights: `NousResearch/Meta-Llama-3-8B` (ungated byte-identical mirror of Meta's base
  model; official repo is gated and no HF token is on the box), 16.1 GB on `/mnt/tier`,
  symlinked `models/llama-3-8b-hf`. Geometry 32 layers, 32 heads, **8 KV heads** (GQA) —
  per-token KV 131,072 B = ¼ of Llama-2-7B's 524,288.
- Tier sizes by the block rule every banked arm used (`tools/tier_geometry.py`, pinned to the
  Llama-2 and Qwen banked numbers by test): block 2 MiB → KV 4 GiB per GPU (TP=2), DRAM
  16.25 GiB, SSD 100 GiB.
- Tokenizer: the same 4,800 prompts are **5,694 tokens mean on Llama-3 vs 6,770 on Llama-2**
  (−16%; max 6,119, none over the 8,192 budget). So per-request KV bytes fall 4 × 0.84 = 4.75×
  and prefill compute falls ~16%. The comparison is *same text, same tier geometry*; state
  the token difference beside the result.
- Runner `scripts/llama3_pair.sh`: smoke (200 req, gates the pair by effect: banks, loads>0,
  no tracebacks) → `belady_rec_l3` → `bypass_l3` (verified `loads=0`), disk temperature and
  throttle clock per arm, pairing gate at the end. **Pre-registered:** tier value POSITIVE
  (pays, GQA side; κ ≈ 0.04); **falsifier:** costs at t < −2 ⇒ architecture attribution fails.

## 2026-08-27 17:56 — `ol40_gated` BANKED: the gate PAYS at 0.40 req/s (+1,753 ms, t=+7.5)

Open loop, Llama, 2,400 requests, pair `ol40_full` (14:26–16:10) vs `ol40_gated` (16:12–17:56),
PAIRING PASS (0.0 min traversal divergence, 0 errors, same boot, drive at 72 °C mean / 76 max
in both arms). Gate value = full − gated:

| rate | gate value (mean TTFT) | full: mean / p95 / p99 | gated: mean / p95 / p99 | gate deferrals |
|---|---|---|---|---|
| 0.35 (74% cap.) | **−164 ± 22 ms** (t=−7.3) | 2.06 / 4.0 / 5.9 s | 2.22 / 4.8 / 7.3 s | — |
| **0.40** (84%) | **+1,753 ± 233 ms** (t=+7.5) | 4.45 / **9.5 / 78.5 s** | 2.70 / **6.5 / 11.0 s** | 2,859 of 245,667 loads (1.2%) |

Pre-registered "value rises with rate and crosses zero between 0.35 and 0.467": **confirmed —
the crossing is between 0.35 and 0.40**. The median delta is −6 ms: the gate's entire value is
in the tail (p99 78.5 → 11.0 s, 7×), by declining 1.2% of fetches during bursts. Same achieved
rate (0.393) and zero errors in both arms, so this is not a throughput artefact — at fixed
offered load the gate removes the tail. The 0.44 point (falsifier: still losing) lands ~21:45.

Gate defect fixed on the way: `ol40_gated` is the first arm banked with a provenance stamp, and
the comparability check read "no config vs full config" as 10 differences → FAIL. One-sided
stamps are now a NOTE (regression test added).

## 2026-08-27 21:08 — `ol44_gated` BANKED: the gate PAYS at 0.44 req/s (+1,996 ms, t=+9.8) — sweep complete

| rate | gate value (mean TTFT) | full: mean / p95 / p99 · achieved | gated: mean / p95 / p99 · achieved | deferrals |
|---|---|---|---|---|
| 0.35 (74%) | **−164 ± 22** (t=−7.3) | 2.06 / 4.0 / 5.9 · 0.344 | 2.22 / 4.8 / 7.3 · 0.344 | — |
| 0.40 (84%) | **+1,753 ± 233** (t=+7.5) | 4.45 / 9.5 / 78.5 · 0.393 | 2.70 / 6.5 / 11.0 · 0.393 | 2,859 (1.2%) |
| **0.44 (92%)** | **+1,996 ± 204** (t=+9.8) | 4.96 / 18.7 / 61.2 · **0.432** | 2.96 / 7.0 / 11.5 · **0.431** | 1,139 (0.46%) |

Both arms achieved 0.432/0.431 — the capacity caveat feared at 17:14 did **not** materialise: the
tier-on arm kept up (it had run at 0.400 mid-arm, then caught up; max arrival lag 0.0 s in both).
So 0.44 is an equal-load point like 0.40, and the value is again the tail: p95 18.7 → 7.0 s, p99
61 → 11.5 s, median +10 ms, by declining 0.46% of fetches. Pre-registered "at 0.44 the gate
PAYS": **confirmed**; falsifier (still losing) not tripped. Curve: −164 → +1,753 → +1,996, zero
crossing in (0.35, 0.40); the 0.375 point (Sat) pins it. Drive 72 °C mean / 76–77 max in all arms.

Pairing gate on the pair: PASS on all checks except `code_version` FAIL (commits 1836712 vs
091de10) — a **stamp artefact, not a config difference**: the stamp is taken at bank time, and
between the two bank times only docs, scripts, tests and the inert `MAX_MODEL_LEN` default in
`run_baseline.sh` changed; both arms were launched before that edit and ran the same inode.
Fix (same evening): stamp at client *start*, and make code_version FAIL only when a
serving-path file differs between the commits.

## 2026-08-27 21:45 — QUEUED FOR NEXT WEEK: adaptive gate threshold (lane 4)

User's call. Not built yet on purpose: its design conditions on numbers landing this weekend
(the same-session closed-loop gate pair re-derives the oracle; the 0.375 point fixes the fixed
gate's operating threshold; the drift A/B may name the variable an adaptive rule should read).
Sizing: rule ~20 lines + test; adaptive-vs-fixed same-session pairs, Llama ~5 h and Qwen ~4 h.
Staged after it, only if warranted: contextual bandit on the decision log (~12–16 h GPU), then
full RL (~30–40 h GPU + a week). Each stage must beat the previous one, not the fixed gate.

## 2026-08-27 21:55 — QUEUED FOR NEXT WEEK: HotpotQA-derived workload (labmate's dataset list)

Of the seven datasets on the list (NQ, SQuAD, L-Eval-NQ, LongBench, RULER, PG19, HotpotQA), five
are accuracy benchmarks for lossy KV methods and measure nothing our lossless tier/gate changes;
SQuAD is already our query source; NQ is the same geometry. HotpotQA is the one that changes
the serving-trace geometry (several relevant + distractor passages per prompt). Plan: generator
gains a top-k knob (4–6 passages, same reuse/length targets, canonical order), then tier on/off
on both models same-session (~9 h), gate pair optional (~4 h). After the adaptive-threshold arm.

## 2026-08-27 23:17 — DRIFT A/B/D VERDICT: **CPU POWER STATE NAMED**; TRIM and the drive eliminated

Four short arms of `belady_rec_v4`'s config (1,000 requests, same boot, back to back), pre-registered
thresholds written before any ran. Readout: mean wait per secondary-tier lookup.

| arm | condition | s/lookup | thr | mean TTFT | Kingston T1 throttle clock during the arm | nvme0 / nvme1 composite |
|---|---|---|---|---|---|---|
| A | as-is (`balanced`, EPP balance_performance) | **9.3** | 0.661 | 7.75 s | +1,134 s of 28 min | 68 / 63 °C |
| B | `power-saver` (EPP=power, verified) | **14.7** | 0.548 | 10.52 s | +1,773 s | 70 / 66 |
| C | after `fstrim -v /` (1.2 TiB trimmed) | 9.7 | 0.648 | 7.83 s | +1,088 s | 68 / 64 |
| D | tier on the Crucial (`/dev/nvme1n1`, verified by df) | 13.5 | 0.607 | 9.40 s | +40 s (Kingston idle) | 62 / **70** |
| ref | boot 8a (`belady_rec_v4`) / 8b (`belady_rec_v8b`) | 14.3 / 8.6 | | | | |

- **B/A = 1.58× ≥ 1.3 → CPU power state is the variable.** Power-saver reproduces the slow
  boot almost exactly (14.7 vs 14.3 s/lookup), with the same throughput and TTFT signature
  (−17%, +2.8 s). The 8a → 8b drift was a change in the CPU's energy-performance state between
  boots — unknowable after the fact for 8a, but now recreated on demand. The tier's read path is
  CPU-bound (EngineCore 74%, workers 89%); the GPU-bound bypass arm never moved.
- **C/A = 1.04× → untrimmed drive state eliminated**, even though the trim reclaimed 1.2 TiB.
- **D/A = 1.46× → the drive itself eliminated — and the Crucial is the *slower* tier drive**
  (13.5 s/lookup) despite running 15 °C cooler and never throttling. The hot, throttling
  Kingston is the better tier disk on this box. The Kingston's throttle clock advanced in every
  arm it served (~19 min of T1 per 28-min arm) without changing the wait (A vs C), so throttling
  is real but not the driver.

**Protocol from 23:17:** profile pinned to `performance` (pre-registered mapping; the substrate
boundary is recorded in `data/system_events.json`). `tools/profile_keeper.sh` holds it across
runners whose exit traps restore `balanced`. `claim1_pair_v9` picked it up automatically
(`PROFILE='performance'`). Tier stays on the OS drive; `/mnt/tier` remains available for the
Llama-3 weights and as a spare.

Risk 1 (no portable mechanism) moves from "locus" to "named host variable": C3 can now be
stated as *the MHA cost is the secondary-tier lookup wait, which is CPU-bound and scales with
the CPU's power state* — the condition a reader can check on their own hardware.

## 2026-08-27 23:50 — Reference-corpus pass (parallel session, 21 papers) — what I take from it, and why

Read `docs/notes/handoff_2026-08-27_reference_corpus_pass.md` and the MTDS, LMCache, Cache-Craft
notes at source. Adopted, with my own check on each:

1. **LMCache §8.4/§8.7 becomes C6's "the field names this gap" citation.** Verified in the note's
   quotes: the incumbent calls the adaptive load-vs-prefill decision a needed capability and measures
   a crossover (32 Gbps: loading wins only above 256K tokens on B200) without implementing a rule.
   Their §8.8 (Company C, +22–32% from a 1 GBps store) is quoted beside it: our claim is *where* a
   hit fails to pay, never that it generally does.
2. **Cache-Craft's queue-slack rebuttal is retracted; the measured answer replaces it.** They say
   higher load masks the transfer. Our open-loop sweep is the experiment: 0.35 → 0.44 req/s took the
   always-fetch arm's p99 from 5.9 s to 61–78 s while the gated arm held 7–11 s. On this box load
   amplifies, it does not mask. Plus the scoping facts (their hot set fits GPU; lossy; deadline-miss
   fallback pays twice). Added as risk 7 with that mitigation.
3. **Load-shape question: already answered, and against MTDS.** `analyze_load_linearity` over 32
   arms: linear, 3.20 ms + 0.0738 ms/MB, R² 0.97, ms/MB ratio 0.88 across a 2.4× size range and
   0.90 across 9.2× cross-model. MTDS's region 3 (decline very large hits because load time is
   convex) has no basis on this path. Caveat kept: execution leg only; the *wait* per lookup is where
   our non-linearity lives, and tonight named its driver (CPU power state). Report the shape.
4. **MTDS-rule arm: not run, resolved by arithmetic.** Eq. 9 declines iff κ ≥ 1 and is linear in
   tokens, so the verdict is size-independent; κ = 0.169 / 0.020 here ⇒ it loads every hit on both
   models ⇒ identical to the banked always-fetch arms. Zero GPU; the table row is filled.
5. **Idea E (busy vs idle trigger)** queued for next week after HotpotQA, not promoted above the
   adaptive threshold: it is evidence for C2 on a lane already closed by measurement.
6. **Lane 4 design must cite MTDS's eviction section** (two-level adaptive thresholds, U1/U2,
   sliding-window LRU with weight ξ) as prior art for an adaptive threshold — noted in the
   next-week row.
Not adopted: nothing in the pass changes a banked number or a queued arm.

## 2026-08-27 23:55 — Corpus pass, second round (three refinements adopted after checking the source)

1. **MTDS Eq. 9 is monotone toward loading — verified in the PDF.** Eq. 7 `Ts = O(L·h·tc·t·(dk+dv) + …)` carries `tc·t`; Eq. 8 `V = O(L·h·tc·2·sizeof(fp16))` is linear in `tc`. So `Ts/V ∝ t`: κ falls as requests grow and the rule loads *more* readily at larger sizes. It therefore cannot produce their own Fig. 6 region 3 ("decline very large hits"); the analytical cold-start model and the empirical steady-state policy disagree in shape, unreconciled. One sentence in the paper's related work; the MTDS-rule "arm" stays a row filled by arithmetic.
2. **Load-shape verdict scoped to the execution leg, deliberately.** Their Fig. 6 measures *total* load time on 4× A10 sharing one PCIe root, so its convexity is plausibly contention — living where our non-linearity lives, in the wait. Both can be true. Wording adopted: *execution leg linear (R² 0.97, 32 arms); any convexity here lives in the per-lookup wait, which is the term bytes ÷ nominal bandwidth cannot express.* **Live risk noted:** region 3 could reappear as contention-driven wait growth with hit size. `ctx_sweep` (Sat) prints wait/lookup at 3,400 / 6,800 / 10,200 tokens — that is the readout; a superlinear wait vs hit size there would be a different mechanism than MTDS gives, and reportable as such.
3. **Risk 7 rebuttal sharpened.** "You didn't implement layer-wise preloading" is answered on two levels: pipelining hides transfer and our cost is a CPU-bound wait (A/B), and where a path is bandwidth-bound FusionRAG's own convergence statement says granularity stops mattering. Idea E stays queued last and optional — PBKV already makes the banked lane-3 result citable.

## 2026-08-28 00:10 — CORRECTION (user-caught): PCR evaluates both MHA and GQA; the "GQA-only" group row was wrong for it

The related-work figure and brief §3 listed PCR among papers "evaluated on GQA only". From the
PCR PDF (2603.23049): it evaluates Llama2-7B/13B (MHA) and Qwen2.5-7B/14B, Llama3.x (GQA) and
says so; it states that SSD loading *"can be slower than recomputation for large KV cache
sizes"*; and its TTFT gains vs SCCache are **36.4% (Llama2-7B), 50.9% (13B) vs 3.9% (Qwen2.5-7B),
14.2% (14B)** — larger on MHA because the transfer it hides (layer-wise overlap + queue-depth
prefetch) is larger there. So PCR saw the same MHA/GQA asymmetry and read it as "more to hide";
we read it as "more to decide". It belongs in the pipelining camp (risk 7) with Cache-Craft, and
its queue-depth prefetch trigger is the busy-trigger our lane-3 result contradicts (R2).
Fixed: PCR gets its own row (replacing KVP, which the 1:1 does not cover); the GQA-only claim is
narrowed to the two papers verified in PDFs (CacheTune, Tutti); HCache and Mooncake are marked
"per abstract — verify" because we hold no PDF for either. **Open item:** verify HCache and
Mooncake model lists before any paper text claims GQA-only.

## 2026-08-28 04:00 — CLAIM-1 PAIR v9 BANKED (same session, `performance` profile): tier value on Llama **−100 ± 105 ms, t=−1.0 — NULL on the mean**

`belady_rec_v9` (23:22–01:30) → `bypass_v9` (01:31–03:59), config verbatim from `belady_rec_v4`,
profile pinned `performance` (EPP verified), bypass verified `loads=0`, PAIRING WARN only
(traversal 20.2 min = the effect), n=4,797.

| | mean TTFT | p50 | p95 | p99 | throughput |
|---|---|---|---|---|---|
| keep (tier reads on) | 7.016 s | **5.50** | 16.85 | **44.39** | **0.636** |
| bypass (reads off) | 6.915 s | 8.11 | 10.90 | 12.82 | 0.547 |
| paired delta (bypass − keep) | **−100 ± 105 ms** (t=−1.0) | **+486 ms median** | | | **+16%** with the tier |

**Outside both pre-registered bands** (−300..−1,500 fast; −3,500..−4,500 slow). The falsifier
(positive at t>2) did not trip; neither did "negative". The mean is a wash because two large,
opposite effects cancel:
- **By phase:** first 1,000 requests (cache fill) the tier **costs −2,104 ± 361 ms**; middle
  1,000 it **pays +1,097 ± 118**; last 1,000 **+882 ± 97**. At steady state the tier pays ~+1 s on
  Llama at this CPU state.
- **By quantile:** the tier **pays the median** (5.50 vs 8.11 s, −2.6 s) and **costs the tail**
  (p95 16.9 vs 10.9; p99 44.4 vs 12.8, 3.5×). 823 requests were >5 s slower without the tier;
  390 were >5 s slower with it.

**The series across CPU power states, same config:** slow boot (14.3 s/lookup) −4,238 →
`balanced` (8.6) −375 → `performance` (7.9) **−100**. The MHA *mean* cost is a monotone function
of the CPU's power state and reaches zero on a well-powered host. What does **not** go away is
the tail: on Llama the tier trades a 2.6 s median gain for a 3.5× p99; on Qwen the tier pays the
median *and* leaves the tail alone (p99 10.05 vs 9.67). **That is the architecture effect once
the host is controlled: GQA pays everywhere; MHA pays the median and bills the tail.**

Consequences (to carry into the brief and Monday):
- **C1 restated.** "The tier's sign flips with architecture" holds for the mean only when the
  host is under-powered; on a controlled host it holds for the *tail*. Honest form: *GQA pays
  (+1.4 s mean, tail unchanged); MHA is neutral on the mean, pays the median, and costs the
  tail 3.5× — and at lower CPU power states the MHA mean cost grows to seconds.*
- **C3 unchanged and strengthened:** the lookup wait is the tail's origin, and it is what the
  CPU state moves.
- **C7 becomes the load-bearing result:** the gate's value *is* tail removal at equal
  throughput (p99 7× / 5× in the open-loop sweep). On MHA the tier's remaining cost is exactly
  the tail; the closed-loop gate pair (Friday #4, `belady_rec_g9` vs `gated_g9`, same profile)
  is now the decisive experiment — expectation: gate keeps the median win and cuts p99, turning
  the mean positive.
- The older Llama numbers (−4,008 Era 7; −1,426 at 2× PCIe; −845 at conc 2) are not wrong;
  they were measured at a lower CPU power state (Era 7 / boot 8a ≈ power-saver-like) or under
  dose; the paper reports the CPU-state series as the condition.
- `ctx_sweep`'s pre-registration assumed a negative ×1 value; the ×1 reference is now −100.
  Its readout (wait vs length, sign at S and XL) stands; interpret against −100, not −4,000.

## 2026-08-28 04:23 — INCIDENT: `stock_dram` was writing the OS disk at 42 GB/min; stopped 14 min before it filled

`run_baseline.sh`'s `STOCK_TIER=1` branch handed vLLM's own `TieringOffloadingSpec` a
capacity-less `fs` tier (`secondary_tiers: [{"type":"fs", ...}]`). vLLM's stock fs tier has no
capacity and no eviction; at 4,800 requests × ~2 GB of stores it needs ~10 TB. In 20 minutes it
wrote **870 GB** (disk 1.1 T → 599 G free, measured 42 GB/min) while the engine logged 3,585
`cannot store chunks`. The disk guard (`arm_health`, floor 100 G) only raises a flag — ~2 minutes
of margin at that rate — and a full root filesystem takes every runner, the logs and git down.

Action (04:23): ended the bench client (the runner's own teardown path; no engine kill, no
relaunch); engine down within 25 s; tier dir cleared (870 GB reclaimed, 1.49 T free); the
partial result renamed `stock_dram_invalid_unbounded_fs_partial.json`; the runner wrote its
COMPLETE marker with a PAIRING FAIL (600/4,800) that nothing cites. The Friday chain started
`lmcache_set` at 04:24 on schedule.

Fixes, with tests: (1) the STOCK_TIER spec is now **GPU + DRAM only** — what the arm was always
described as; (2) `arm_health` now **ends the bench client** at the disk floor, not just flags
it. Guard restarted. Open: the stock-vs-ours question is unanswered; re-queue `stock_dram` on the
fixed config only if there is a slot after the weekend's priority arms.

## 2026-08-28 06:08 — LMCACHE SET (equal length, same session, `performance`): the gate still fixes LMCache's disk tier; the tier's mean cost has gone, its tail cost has not

Three arms of 1,000 requests, back to back, LMCache 0.5.3 on its own vLLM 0.27.1, cpu tier 16 GB/worker,
disk tier 800 GB, gate hook verified (5 banner lines). All pairs PASS alignment / errors / stalls /
traversal (0.6 min) / age (0.6 h) / completeness.

| comparison | Δ mean TTFT | t | p99 |
|---|---|---|---|
| cpu-only → + disk tier | **−108 ± 34 ms** (disk *helps* the mean) | −3.1 | 11.66 → **14.38 s** (disk costs the tail) |
| disk → disk + our gate | **−195 ± 37 ms** | −5.3 | 14.38 → 12.42 s |
| cpu-only → gated disk | **−303 ± 28 ms** | −10.6 | 11.66 → 12.42 s |

Pre-registration: t2 < −2 and t3 < −2 **hold** (gate recovers; gated disk beats no-disk). The
first comparison **did not** hold as banked: at `performance` the disk tier no longer costs the
mean (+190 ms on 08-25 at the old CPU state → −108 now) — the same shape as our own tier at
04:00 (mean neutral, tail worse). The runner's summary line "all three signs as banked" is wrong
for t1 and is corrected here. Magnitudes are smaller than the 08-25 set (−557 → −195; −367 → −303)
for the same reason the MHA cost shrank: the CPU state.

C5 restated: *LMCache's disk tier on MHA costs the tail (p99 +2.7 s) even where it helps the
mean; our gate inside its `LocalDiskBackend` recovers 195 ms of mean and 2 s of p99, and gated
disk beats no disk by 303 ms (t=−10.6).* The length caveat is gone.

Gate notes: `code_version` FAIL between `lm2_cpuonly` (982624c) and `lm2_disk` (48348f2) is a
false positive — the only serving-path change was `run_baseline.sh`'s STOCK_TIER branch, which
LMCache arms never execute (they launch vLLM directly). `one_variable` WARN "configs identical"
is a stamp gap: the provenance config list does not include the `LMCACHE_*` / `RLKV_LMCACHE_*`
variables. Both noted for the tool; neither affects the pair.

## 2026-08-28 06:14 — `belady_rec_g9` died at startup (CUDA "invalid argument" in Worker_TP0); re-run queued same-session

The keep arm of the closed-loop gate pair failed in engine startup (transient TP=2 init failure
class; 4 error lines, no requests served). `gate_pair_llama.sh` has no retry and moved on to
`gated_g9`, which started cleanly at 06:15 (gate banner present). When `gated_g9` banks alone
(~08:40) the runner will write GATE PAIR LLAMA FAILED and raise ARM_ALERT.

Salvage, parked: `scripts/gate_pair_llama_rerun.sh` waits for that marker, takes over the alert,
re-runs `belady_rec_g9` (same config, `performance`, one retry) within a minute of the gated
arm, then runs the pair analysis — pair complete ~11:15, still same-session. It wins the quiet-box
race with `llama3_pair` by design (60 s vs 5 min), which then queues behind it (~+2.5 h).

Also found and fixed: `lmcache_set` left its 696 GB disk tier in place after finishing, leaving
392 GB free for the next arm's 400 GiB tier; reclaimed by hand (1.09 T free) and the runner now
removes it when the set completes (test added).

## 2026-08-28 11:35 — Closed-loop gate pair CONFOUNDED: the keep arm re-run fell back into the slow state with the profile pinned

`gated_g9` (06:15–08:38): 6.418 s mean, p50 4.71, p99 24.8, thr 0.568, **8.1 s/lookup**, 1,745 deferrals.
`belady_rec_g9` re-run (08:40–11:33, same config as `belady_rec_v9` 12 h earlier): **11.563 s mean**, p50
6.80, p99 66.2, thr 0.466, **15.6 s/lookup**, GPU fully stalled 42.2% (v9: 25.0%, gated: 21.7%); stores
499k vs 777k, sync_misses 3.2M vs 0.98M, store backpressure 7,096 vs 4,557 — the slow-state signature of
boot 8a and of the power-saver arm. Raw pair delta +5,145 ± 202 ms (t=25.4) is **not a gate value**: the
arms are in different substrate states. Not banked as a result.

Checked and cleared for this recurrence: CPU profile `performance` throughout (keeper log: re-pinned
08:38:56, no change after); EPP `performance`; CPU Tctl 62 °C, cores boosting 4.2 GHz right after the arm;
NVMe composite 69.9 °C mean (v9: 71.0), 2% of samples ≥ TMT1 (v9: 1%); no journal throttling/oom/pressure
messages; swap idle now (cumulative since boot: 2.7 GB out / 1.2 GB in, kswapd 15 min CPU — timing
unknown); `carina`'s port-7860 app idle (11 min CPU in 3.5 days); load average 28 (15-min) at the arm's
end vs 1.3 minutes later. **PSI io "full" = 111,253 s (30.9 h) since boot** — the system spends a large
fraction of its life with all tasks stalled on I/O; whether that differs between fast and slow arms is
unknown because nothing logged it. `tools/host_state_sampler.sh` (10 s: load1, PSI cpu/mem/io some+full,
swap in/out, mean CPU MHz, Tctl, EPP, profile, swap used) now runs continuously.

Conclusion: CPU power state is *a* reproducible cause of the slow state (A/B), not the only trigger.
C3's wording becomes "the wait is CPU-bound; the CPU power state moves it 1.58×; a second trigger with
the same signature recurs and is not yet named." Risk 1 returns to P1. Protocol: every Llama number is
reported with its per-lookup wait; a pair whose arms differ by more than ~1.3× in wait is confounded
(to be added to the pairing gate). The closed-loop gate pair must be re-run when both arms land in the
same state. Candidate for the second trigger, untested: sustained-write exhaustion of the Kingston's
pSLC cache (g9 followed 2.3 h of ~10 TB stores; v9 followed four light arms) — the store-throughput
drop (499k vs 777k stores) points at the write path.

## 2026-08-28 12:10 — A same-state closed-loop gate pair exists in the catalogue: +602 ± 120 ms (t=5.0), provisional

Check 9 (substrate state, `tools/check_pairing.py`) added: a pair whose arms differ by >1.3× in mean
SSD-lookup wait is confounded, judged only for lookup-path-neutral treatments (gate, A/A'); bypass,
warming, sync/async and dose treatments change the lookup path themselves (bypass arms sit at
3.1–3.6 s/lookup against keep arms at 8.6–14.5 on the same day) and get the ratio as a NOTE.

Applied to the catalogue it finds that `belady_rec_v4 : gated_v4` (the closed-loop gate value cited in
NOVELTY/RL_DIRECTIONS) is confounded the same way as today's pair: 14.3 vs 7.2 s/lookup, the keep arm
being a boot-8a slow-state arm. And it finds the reverse: `belady_rec_v9` (keep, 08-27 23:22–01:30,
claim-1 pair v9) and `gated_g9` (08-28 06:15–08:38) are the same config apart from the gate, both under
the pinned `performance` profile, 6.9 h apart, one boot, no events, 4,800/4,800 each, **7.9 vs 8.1
s/lookup (1.03×)**. Paired delta keep − gated = **+602 ± 120 ms, t=+5.0, n=4,791** — inside the
pre-registered +300..+1,200 band; median −18 ms; p99 44.4 → 24.8 s; means 7.016 → 6.418 s. By phase:
fill +876, 600–2,400 +2,096, 2,400–4,800 **−592 ms** — the gate pays in the late phase, when the tier is
fullest and deferred loads become recomputes. The 13-check gate passes except code_version:
`run_baseline.sh` changed between the arms' commits (ccc71d7 → 5366f8b) inside the `STOCK_TIER=1`
branch only (the 04:01 runaway fix), which neither arm executes — waived by inspection, recorded here.
Status: **provisional** — not same-session by the control-beside-treatment rule, one automated FAIL
waived by hand. It agrees in sign and band with the open-loop sweep and the LMCache set; the
same-session re-run stays queued and replaces it when it lands in one state.

## 2026-08-28 11:45–11:52 — Llama-3 smoke failed on GPU memory; ctx_sweep jumped the queue; two operator stops

`l3_smoke` (Llama-3-8B, TP=2) died 39 s after its engine started: vLLM's startup check found **16.3 of
23.56 GiB free on each GPU** against the requested 0.90 (21.2 GiB) — 7.2 GiB per GPU was in use at
11:44:59, right after NCCL init and before any RLKV code ran. The preflight at 11:44:20 checks compute
processes on GPU 0, not memory in use, and reported the GPU clear; belady_rec_g9's engine had been reaped
at 11:35 and the GPUs read 15/110 MiB at 11:50. Whatever held 7 GiB was transient and symmetric across
both GPUs. Nothing logged GPU memory over time; a 1 s `nvidia-smi` trace now runs (`logs/gpu_mem.csv`).
The pair did not run (smoke gate). Retry to be queued once the holder is identified.

`ctx_sweep` then started `bypass_S` at 11:46 — its 14 h cap on waiting for FRIDAY CHAIN COMPLETE expired
at 11:41 — while `gate_pair_qwen` (next in the agreed order) was already in its quiet wait. Two runners on
the same "5 quiet minutes" rule would have started engines within one 10 s tick of each other at the end
of the sweep (ol375_pair and gate_pair_qwen), the 08-24 wedge shape. Stopped ctx_sweep at 6 min, discarded
the bypass_S partial, relaunched it behind the marker. Its EXIT trap touched `OL375_GO` on the kill;
ol375_pair caught it in the 1 s before the file was removed and began its own quiet wait — killed with
SIGKILL (no trap) and relaunched. 11:52: gate_pair_qwen alone in the quiet wait; ctx_sweep waiting for
FRIDAY CHAIN COMPLETE; ol375_pair waiting for the real GO. Defect: a hand-off marker written from an EXIT
trap fires on a kill too; the trap must only hand off after a natural end.

## 2026-08-28 12:35 — RISK 1: the slow substrate state is the SSD's service latency at the tier's saturated queue; untrimmed churn is the leading trigger, now under test

**Where the trace came from.** `sysstat` has been sampling the whole host every 10 minutes all week
(`/var/log/sysstat/sa20–sa28`); nobody had read it. Plus the 250 ms GPU-idle traces (`logs/idle_*.csv`).

**Onset is an event, not a carried-over state.** GPU fully-stalled fraction per 15 min: `belady_rec_g9`
24, 22, then 50, 48, 46, 49 … (flip ≈ 09:10, 30 min in); `belady_rec_v8b` 22, 23, 17, 16, 13, then 38,
41, 40, 41 (flip ≈ 01:20 on 08-27); `belady_rec_v9` 26, 33, 37, 23, 12, 23, 25, 22, 21 (never). Journal at
09:10: nothing but `sysstat-collect`; no login, no timer, no apt; NVMe temperature unchanged.

**The drive is the variable.** Every Llama tier arm drives the Kingston at ~1,600 queued 127 kB requests
(sar `aqu-sz`, `areq-sz`), and Little's law reproduces the observed IOPS from queue ÷ await. Excluding the
first 20 min of each arm:
- fast keep arms (wait 7–10 s/lookup): await 121–163 ms, 7–12k IOPS, reads ≈ writes — v9 125 ms,
  12,091 IOPS, 751/747 MB/s; v8b 153; l_pcie2 159; belady_rec 163; none_v3 161; clairv2_fx 121.
- slow keep arms (wait 13–16): await 187–227 ms, 7–8k IOPS, reads 1.4–1.5× writes — g9 226 ms,
  7,178 IOPS, 523/369 MB/s; all seven boot-8a arms 211–227; trough_v8 195; belady_live_v4 187.
The drive delivers ~1.5 GB/s mixed in the fast state and ~0.9 GB/s in the slow one at the same depth and
request size; the lookup wait follows it (~1.7× await → ~1.9× wait). Stores fall and store backpressure
rises in the slow state (g9: 499k stores, 7,096 backpressure vs v9 777k, 4,557) — consequences, not
causes. Thermal is not the discriminator: T1 (76 °C) throttle time accrues ~7,000 s per 2.3 h arm in every
arm, fast or slow; T2 has not fired since before 08-27 (counter 303,503 s constant).

**The CPU power-saver arm produced the same drive signature.** drift_b (`power-saver`, 21:43–22:16):
await 230 ms, 7.4k IOPS, 559/370 MB/s at 22:00, from 119–150 ms / 11–13k IOPS under `performance` twenty
minutes earlier. So "CPU-bound wait" (08-27 23:17) was the wrong locus: the CPU power state reaches the
same place — the drive's per-I/O service — from the host side. C3 is restated: *the MHA cost lives in the
secondary tier's service latency at saturation; the host's power state and the drive's state both move it.*
Open anomaly: drift_d on the Crucial (`/mnt/tier`, ext4 `discard`) had a fast drive (await 127–140,
11–12k IOPS) and a slow wait (13.5 s) — online discard on unlink is the suspect; not pursued.

**Trigger candidate: untrimmed churn.** `/` is mounted `rw,relatime` (no discard); `fstrim.timer` is
weekly (last 08-24 01:40: 1.5 TiB; the A/B's manual pass 08-27 22:16: 1.2 TiB). Each keep arm fills a
400 GB tier and then evicts continuously: **v9 unlinked 6.0 TB of block files in 2.1 h, g9 3.7 TB** — two to
three drive capacities per arm, all stale to the drive until a trim, so its effective over-provisioning
collapses to ~0 and garbage collection competes with host I/O. Consistent with: slow onset hours into
sustained arms; recovery after light periods (l_pcie2 fast after 5 h of Qwen arms; v9 fast one hour after
the 1.2 TiB trim); the drive living in T1 throttle. The 08-27 verdict "drive state ELIMINATED: fstrim moved
the wait 1.04×" compared two arms both in the FAST state (A 9.3 → C 9.7) and says nothing about recovery
from the slow one; that elimination is withdrawn.

**Test, running on this chain.** `tools/trim_keeper.sh` (fstrim `/` every 30 min, every pass logged with
the bytes reclaimed; 5 tests) started 12:32 during `belady_rec_g10`'s fill phase (~340 requests, before any
hit). First pass 12:34: **977.9 GiB trimmed in 111 s**, 14 h after the previous trim; the arm was unaffected
(425 → 510 requests through the pass, wait 5.6 → 5.3 s/lookup). PRE-REGISTERED: with trims every 30 min no
arm in the chain (Llama pair v2, Llama-3, Qwen, ctx_sweep) enters the slow state — sar await < 170 ms and
lookup wait < 11 s/lookup throughout; the per-pass bytes measure the churn. FALSIFIER: an arm flips to
await > 190 ms / wait > 12.8 s while trimmed ⇒ untrimmed churn is not the trigger; the same-state guard in
the runner still catches it. A second, cleaner test needs the box: an arm deliberately in the slow state
(guard-detected), then fstrim + 10 min idle, then the same arm — recovery from the slow state itself.

## 2026-08-28 16:50 — Is the fetch-or-recompute decision learnable? Offline answer: yes — a policy on pre-decision features takes 59% of the ceiling, the fixed gate 26%

Context: the advisor (1:1, 08-28) asked for RL/ML on the gate — a smarter per-hit decision than
"recompute when more than 256 MB of fetches are in flight". Earlier RL lanes failed because their
targets were information-limited (KVP: +45 ms of a 749 ms eviction ceiling). The gate's ceiling is
large (per-request oracle), but it is a HINDSIGHT number; the question that decides the lane is what
share of it is PREDICTABLE from state the gate can see before deciding. `tools/gate_learnability.py`
(6 tests) answers it offline, no GPU: label = TTFT_bypass − TTFT_keep per request index (same sequence,
same session); features = requests since the prefix was last seen (tier-level proxy), hit size (prompt
chars, n_docs), requests in flight at start, sequence index (the clock), mean TTFT of the last 8
completed requests (the congestion signal a deployed policy can keep); model = gradient boosting,
5-fold out-of-fold predictions; policy = fetch iff predicted advantage > 0; scored by realised mean TTFT
against the oracle, the best constant, and the gated arm on the same sequence.

| pair | ceiling | learned policy | fixed gate |
|---|---|---|---|
| v9 triple (`belady_rec_v9` / `bypass_v9` / `gated_g9`, same state), all features | 1,944 ms | **1,147 ms (59%)** | 497 ms (26%) |
| same, hit features only (no congestion) | 1,944 | 343 (18%) | — |
| same, congestion only (in_flight, ema) | 1,944 | 985 (51%) | — |
| same, all but the clock | 1,944 | 1,041 (54%) | — |
| `belady_rec_v8b` / `bypass_v8b` (state flipped mid-arm) | 1,993 | 1,024 (51%) | — |
| `l_pcie2` / `l_pcie2_byp` (2× PCIe dose) | 1,813 | 737 (41%) | — |
| `belady_rec_v4` / `bypass_v4c` (keep arm in the slow state) | 1,770 | 341 (19%) | — |

Structure, from the raw splits: with 4–6 requests in flight fetching wins +1,561 ms (71% of requests);
with 7–8 in flight it loses −6,972 ms; SSD-resident hits (last seen > 600 requests ago) pay +850 to
+1,090 ms to fetch; the 600–1,200 phase (the SSD queue's first saturation) loses 4 s. The decision's
value depends on congestion the system observes, and one constant cannot track it — the professor's
case in numbers. The hit's own features carry little (18%); the congestion state carries most (51%);
together 59%. The slow-state pair is the least predictable (19%) — with the drive in its slow state
the advantage is dominated by the state itself, which the features do not see (another reason to give
a policy the drive's service latency as an input, and to close risk 1 first).

Caveats, stated plainly: (1) the counterfactual comes from two arms whose queue dynamics diverge —
"in flight" is measured in the keep arm; (2) a policy acting online changes the state it observes
(decisions interact through the queue), so this is an OFFLINE estimate, optimistic by an unknown
margin; (3) the gated arm's 497 ms is the provisional same-state pair, not same-session. None of these
change the conclusion that there is something to learn; they say the number must be earned online.

What this settles for the plan: the lane is worth GPU. Order: adaptive-threshold pair (a hand rule on
the congestion signal; if it reaches ~50% of the ceiling the learned part must beat that, not the
constant) → contextual bandit with in-flight, EMA TTFT, hit tier and the drive's service latency as
context, one same-session pair against the fixed gate → full RL only if sequencing headroom remains.
Falsifier for the lane: a learned policy that does not beat the adaptive rule by ≥ 300 ms at t > 3 on a
same-session pair ⇒ the contribution is "adaptive rule", reported as such.

## 2026-08-28 17:08 — CLOSED-LOOP LLAMA GATE PAIR BANKED, same session, same-state guarded: +957 ± 96 ms (t=+10.0)

`belady_rec_g10` (always fetch, 12:20–14:26) vs `gated_g10` (fetch gated at 256 MB in flight,
14:58–17:08), Llama-2-7B, conc 8, 4,800 requests each, one boot, pinned `performance`, drive trimmed
every 30 min, the runner's same-state guard watching both arms (keep milestones 4.6 → 9.1 → 8.1 → 7.1
→ 6.5 → 7.1 → 7.0 s/lookup; gated 3.6 → 5.2 → 5.1 → 5.1 → 5.0 → 5.0). Gate verified by effect: banner 1,
1,388 deferrals.

**Gate value (keep − gated, mean TTFT): +957 ± 96 ms, t=+10.0, n=4,800 — inside the pre-registered
+300..+1,200 band.** Always fetch 6.919 s mean, p99 34.87 s, thr 0.647 req/s, 7.8 s/lookup; gated
5.962 s, **p99 18.50 s**, thr 0.626 (**−3.4%**), 6.3 s/lookup. By phase: fill +291, 600–2,400 +1,016,
2,400–4,800 +1,079 ms — the late-phase loss of the provisional pair (−592) does not reproduce; the gate
pays in every phase once hits begin. Reported beside the throughput: the gate trades 3.4% throughput
(deferred fetches become recomputes) for −957 ms mean and a halved p99.

Pairing gate: 13 PASS, code_version NOTE (34 non-serving files between the arms' commits), substrate
WARN (7.8 vs 6.3 s/lookup, 1.24×: the gated arm's lookups are faster because fewer loads are in
flight — a treatment effect in the expected direction; the WARN band exists for exactly this case).
This pair REPLACES the provisional `belady_rec_v9 : gated_g9` (+602, 7 h apart) and the confounded
`belady_rec_v4 : gated_v4` (+667) as the closed-loop number behind C7; catalogue updated.

Risk-1 note: both arms ran on the trimmed drive in the fast state (sar await 94–172 ms during the keep
arm); the keeper's prediction held across the 4.8 h pair. The 08-27 same-state pair gave +602 — the
difference (+355) is within what two states of the drive and 7 h of drift produce; the same-session
number is the one to quote.

## 2026-08-28 17:19 — Llama-3 smoke was healthy; refused by a traceback count that included the runner's own shutdown

`l3_smoke` (Llama-3-8B, TP=2, geometry from tools/tier_geometry.py): 200/200 ok, 0 failed, TTFT mean
4.78 s, p99 9.5 s, 11,274 loads, GPUs empty at start (the 11:44 7 GiB holder did not recur; cause still
unknown). The only Traceback in its serve log is the API server's `EngineDeadError` at 17:19:16, raised
while the runner's SIGTERM teardown was force-killing the EngineCore ("[shutdown] API server: shutdown
triggered … force killing remaining processes"). The sanity check counted it and skipped the pair; the
chain moved on to gate_pair_qwen. Fix: the count stops at the shutdown line (contract test replays the
archived log: raw 1, bounded 0). Re-queued behind the queue's tail: `scripts/llama3_requeue.sh` waits
for the OL375 marker (~Sat 10:30) and hands to llama3_pair.sh (~5 h).

## 2026-08-28 20:05 — Learned-controller lane, step 1 built: the adaptive fetch gate (measured load rate × wait budget)

`bounded_fs_tier.py`: with `RLKV_FETCH_GATE_ADAPTIVE=1` the cap on in-flight load bytes is no longer
the constant but `measured load throughput (bytes completed over the last 2 s) × 0.5 s wait budget`,
clipped to 64 MB..2 GB, with the 256 MB constant as the fallback until the first loads complete. Same
decision as the fixed gate (defer when a fetch would queue too long), computed from a MEASURED rate:
slow drive → smaller cap → more recomputes; fast drive → the reverse. Pure helpers (`LoadRateWindow`,
`adaptive_cap`, `gate_config_from_env`) + stats (`fetch_gate_cap_bytes/min/max`, `fetch_gate_rate_bps`,
`fetch_gate_cap_updates`) so the arm can be verified by effect (the cap must MOVE, else A/A′). 11 tests;
the existing tier tests unchanged and green.

`scripts/adaptive_pair.sh` (derived from the guarded gate-pair runner; 6 tests): `gated_g11` (fixed
256 MB) first, `adaptive_g11` second, exactly one variable differs, same-state guard on both. Queued as
step 3 of the weekend chain (~Sat 05:45). PRE-REGISTERED 19:50: fixed − adaptive = +200..+600 ms at
conc 8; adaptive reaches ~40–50% of the 1,944 ms ceiling vs 26% for the constant. FALSIFIER: adaptive ≤
fixed at t > 2 ⇒ the congestion signal is not usable online as a hand rule; step 2 (bandit) still runs
but must beat the fixed gate.

Recovery test (risk 1, two-sided on the power-saver trigger) and the weekend chain: ledger entries above;
runners `scripts/recovery_test.sh`, `scripts/weekend_chain.sh` (12 tests), launched 19:27 behind the
running Qwen pair.

## 2026-08-28 20:49 — Qwen (GQA) closed-loop gate pair banked: −85 ± 17 ms (t=−5.2) — the gate is an MHA remedy, not a GQA one

`q_none_v2` (always fetch, 17:25–19:06) vs `q_gated_v2` (256 MB gate, 19:06–20:49), Qwen2.5-7B TP=1,
conc 8, 4,800 each, same session, one boot, pinned `performance`, trimmed drive. Gate verified by
effect: banner 1, 160 deferrals (on GQA the in-flight bytes rarely exceed 256 MB — 160 vs 1,388 on
Llama). **Gate value (keep − gated) −85 ± 17 ms, t=−5.2, n=4,798 — inside the pre-registered
−150..+150 band; the falsifier (< −300 at t<−2, "the gate HURTS the model it was not built for") did
not trip.** Always fetch 4.612 s mean, p99 10.17, thr 0.800; gated 4.697, p99 10.22, thr 0.785
(−1.9%). Pairing gate: all PASS, code_version NOTE (3 non-serving files).

Reading: on GQA the tier never saturates the drive (sar: 4–42 ms await, queue 27–600), so a deferred
fetch buys nothing and costs a recompute — a small, significant loss on mean, tail and throughput.
On MHA the same gate is worth +957 ms and halves p99. C7 is stated as an MHA result with the GQA side
measured and reported: *the gate pays where the tier saturates the secondary device; elsewhere it should
be off — or adaptive*, which is exactly the argument for the learned controller (the adaptive rule's cap
would sit at its 2 GB ceiling on Qwen and never defer). Catalogue updated.

## 2026-08-28 22:25 — Recovery test v1 VOID: a keeper defeated the experiment it guards; v2 queued first

`rec_a` (performance, keeper-trimmed): 10.81 s/lookup, 8.760 s TTFT, thr 0.615 — a 223 s trim pass
(484 GiB, the Qwen tier's delete) overlapped its last minutes. `rec_b` was meant to run at
`power-saver`: the runner set it at 21:24:51 and read EPP `power`; `tools/profile_keeper.sh` re-pinned
`performance` in the same second and the arm started at `epp=performance` → 9.10 s/lookup, 7.640 s,
thr 0.667 — a second reference, not the trigger. `rec_c` (fstrim 264 GiB + 10 min idle, performance)
runs as I write. The runner's own rule declares the test VOID (b/a < 1.4); nothing is banked as a result.

Lesson (memory `guards-need-hold-markers`): an enforcer that does not know an experiment wants another
state will undo it; verifying by effect once at set time is not enough. Fixes, with tests: both keepers
honour hold markers (`logs/PROFILE_HOLD`, `logs/TRIM_HOLD`); `recovery_test_v2.sh` holds both for its
duration, places its single trim itself, and re-verifies the EPP right before each arm's engine starts
(mismatch ⇒ the arm is VOID and never starts). `weekend_chain_v2.sh` waits for v1's marker and runs v2
first; the rest of the order is unchanged (+1.8 h on every ETA). Side observation worth keeping: three
identical 1,000-request reference arms in a row read 10.8 / 9.1 / (rec_c pending) s/lookup — short arms
are fill-phase-dominated and noisy; the 4,800-request pairs remain the unit of evidence.

## 2026-08-28 22:30 — Learned-controller lane, step 2 built: the contextual bandit at the gate (T8)

`bandit_gate.py` (7 tests) + tier integration (`RLKV_FETCH_GATE_MODE=bandit`; 4 tests; existing tier
and adaptive tests green): per tier hit the tier builds a context — in-flight load bytes (/256 MB),
in-flight load jobs, measured load rate (/1 GB/s), in-flight store bytes (/1 GB), bias — and a
Bayesian linear model of the FETCH DELAY is sampled (Thompson, σ 0.3 s); fetch iff the sampled delay
≤ the recompute cost c = 0.5 s; ε = 0.05 exploratory fetches keep feedback flowing when the model is
pessimistic; while cold (< 20 observations) the adaptive rule decides. Feedback: when a fetched job
completes, its measured delay (submit → finish) updates the posterior. A deferred decision yields no
observation — a ONE-SIDED bandit whose recompute arm has the known constant reward c.

Honest scope: the reward the tier can observe is the fetch delay, not the request's TTFT; a
TTFT-based reward needs plumbing from the API layer (a later step if the delay-based learner leaves
headroom). c = 0.5 s is the same budget as the adaptive rule; it will be revisited against the
adaptive arm's logged cap/rate when that pair lands. The "offline replay to choose exploration"
planned for T8 cannot be done faithfully — no banked arm logged per-lookup fetch delays — so the
learner is validated on a synthetic delay law (learns 0.2 + 1.5 s/256 MB within 0.08 s after 300
observations; decisions follow the learned law vs c; ε-exploration measured) and the first real data
comes from the arm itself. Verify by effect in the runner: BANDIT banner, updates > 0, and both
actions taken, else VOID.

`scripts/bandit_pair.sh` (5 tests): `adaptive_g12` (RLKV_FETCH_GATE_MODE=adaptive) first, `bandit_g12`
(mode=bandit) second — exactly one variable differs — same-state guard on both. PRE-REGISTERED
23:00: adaptive − bandit = +300..+900 ms at conc 8; bandit ≥ 55% of the 1,944 ms ceiling; p99 not
worse. FALSIFIER: not ≥ +300 ms at t > 3 ⇒ the contribution is "adaptive rule"; the learner is an
experiment, not a result. `logs/BANDIT_READY` set; the weekend chain runs it after the adaptive pair
(~Sat 11:35) and skips it cleanly if anything fails at startup (its FAILED marker, chain continues).

## 2026-08-28 22:45 — Recovery v1's third arm went slow AFTER a trim and idle: trim is not sufficient; onset is stochastic within arms

v1 (VOID as a test — see 22:25) still carries a readout. Three reference-state arms in a row (all
`performance`, all after a trim, 1,000 requests each): `rec_a` 10.81 s/lookup, `rec_b` 9.10, `rec_c`
**12.41** (TTFT 9.65, thr 0.557) — and `rec_c` ran right after `fstrim` (264 GiB) plus 10 idle minutes.
sar shows the onset inside the arm: 56 ms await in its fill (22:10), 136 at 22:20, **198 ms / 8.3k IOPS /
reads > writes at 22:30** — the slow signature — with GPU stall rising 34 → 47 → 62% in its last bins;
PSI io-full 1,193 s vs ~920 s in a and b; CPU at 2,547 MHz in all three; drive T1 throttle time
accrued LEAST in rec_c (878 s vs 966 / 1,213). So: the CPU is not it, thermal depth is not it, and a
trim + 10 min idle does not prevent the onset. The keeper's weekend record is now mixed — the two
4,800-request pairs stayed fast on the trimmed drive (g10, Qwen), the short arms drift anyway.

What survives: the drive's service latency is the variable (every onset is visible in await first);
onset is stochastic within an arm and preceded by sustained mixed I/O; the fast state lasts hours in
some arms and minutes in others with no host-side difference we can measure. Candidates still open:
drive-internal state (pSLC exhaustion / garbage collection under a 1,600-deep mixed queue), which no
host counter exposes. Protection unchanged: in-arm guard, check 9, every Llama number with its wait;
the learned controller reads the drive's latency directly. v2 (running since 22:41 with both keepers
held) will give the power-saver arm properly; its ratios are read with sar await beside them, because
short arms carry ±30% wait variance on their own.

## 2026-08-28 23:00 — T19 drive-state probe (no GPU): in the saturated regime the drive is bimodal all week; idle and TB-written explain little

`tools/drive_state_probe.py` (4 tests) reads sysstat's 10-min nvme0n1 series for 08-20..08-28 and
annotates each sample with the TB written since the drive's last ≥ 10-min idle and the minutes since
idle. Restricted to the saturated hit-phase regime (reads ≥ 200 MB/s, queue ≥ 1,000: the Llama tier
arms; 461 samples): await is **bimodal** — p25 ≈ 150 ms, p75 ≈ 235 ms — and the slow level (≥ 180 ms)
holds **55–70% of the time in every bin beyond 1 TB written since idle**; below 1 TB it is 36% (n=12).
By minutes since idle: 0–30 min 38% slow, then 48–69%. Twelve onsets in the week, at 3.4–12.8 TB since
idle and 80–690 min after idle — no threshold, a weak "fresh after rest" effect only. The 08-21 20:00 →
08-23 08:10 busy period (52 TB written, boot-8a era) was slow in 168 of 194 hit-phase samples.

Reading: the drive switches between two service-latency levels on its own under sustained mixed I/O at
~1.5 GB/s; host-side rest and trim shift the odds a little and do not control it. This is what a
consumer TLC drive's garbage collection / SLC-cache management looks like from outside; no host counter
exposes the state itself. Consequences: (1) "resolve" cannot mean "prevent" on this hardware; it means
detect (guard), never bank across it (check 9), characterise it (this), and make the controller read
it (adaptive/bandit gates use the measured latency); (2) a genuine lever exists that we have not
pulled: WRITE LESS — the tier stores every block (400–900 MB/s); store admission or rate-limiting would
keep the drive out of its slow regime more of the time and is itself a decision the controller could
own (T21, planned); (3) the datacenter/enterprise-SSD pair (T15) is the hardware answer.

## 2026-08-29 00:15 — Recovery test v2: power-saver reproduces (1.76×); after profile + trim + 10 min idle the wait comes back to the normal fast band but not to this run's reference — falsifier tripped by the letter, recovery by the drive's readout

Three 1,000-request arms, same session, keepers held, EPP verified before each engine start:
`rec2_a` performance 6.60 s/lookup (TTFT 6.559, thr 0.714) · `rec2_b` **power-saver 11.60** (8.896,
0.599) · `rec2_c` performance after fstrim + 10 idle minutes **9.05** (7.650, 0.673). Ratios b/a = 1.76
(≥ 1.4: the trigger reproduces), c/a = 1.37 (> 1.3: **the pre-registered falsifier tripped**).

Mechanism readouts beside the ratios: the drive (sar) during b: 105 → 155 → **186** → 133 ms; during
c: **147 ms / 10.3k IOPS** — the fast level; GPU fully-stalled per 5 min: a 33 4 36 2 10 83, b 34 **45**
28 31 9 21, c 33 3 16 40 17 25. So on the instrument that defines the two states (await), c is in the
fast state; its wait, 9.05, sits inside the band every other fast short arm has produced (drift A 9.3,
drift C 9.7, rec_b 9.1, rec_a 10.8) and above only one arm — this run's own reference, 6.60, the best
short-arm reading on record. The falsifier was written against that reference, so it tripped; the
honest statement is: *profile + trim + 10 min idle return the drive to its fast service level; the
wait recovers from 1.76× to within the normal fast band; the pre-registered 1.15 ratio was tighter
than the ±30% that identical 1,000-request arms show on their own.* Two further readings: (1) the
power-saver arm's drive latency peaked at 186, below drift B's 230, while its wait rose 1.76× — the
host's processing of the lookup path also slows under power-saver, not only the drive; (2) no re-run:
the two-sided question on the on-demand trigger is answered well enough, and the 4,800-request pairs
remain the unit of evidence. Risk 1 stays P1 pending T22 (running next) and the controller's
robustness step (T16, first in the post-weekend order).

## 2026-08-29 01:54 — T22 v1 (fio) FALSIFIER TRIPPED, and it means the raw device is not the limit: the tier's queue comes from the tier's own pattern

fio, random 128 kB O_DIRECT, 50/50, rate-capped at ~1.5 GB/s (the arms' delivered level), 400 GB of
preallocated files, 90 min, nothing else on the box: **540 of 540 windows fast — mean completion
latency 0 ms, queue depth 3, 12.2k IOPS, 760/760 MB/s** (sar 00:30–01:50). Pre-registered falsifier
tripped by design: one level only. Reading: at the throughput the arms deliver, the Kingston serves
that pattern with an empty queue; the 1,600-deep queue and the 120–230 ms await in the arms are
produced by the tier's own way of driving the disk, not by the device's raw capacity at 1.5 GB/s.
What the tier actually does (verified in vLLM's `fs/io.py` and `bounded_fs_tier.py`): 16 read + 16
write threads per worker, each STORE creates an 8 MB file and writes it whole with O_DIRECT
(`O_CREAT|O_EXCL|O_WRONLY|O_TRUNC|O_DIRECT`), each LOAD reads a whole file with O_DIRECT `readv`,
evicted files are unlinked, no rate cap; dirty pages stay at 26–133 MB (sar -r kbdirty — an earlier
"44 GB dirty" reading in this ledger was the *inactive* column, corrected here), so the page cache
is not involved. v2 (`tools/tier_replay.py`, `scripts/tier_replay.sh`) reproduces exactly that
pattern from 32 threads on a 400 GB footprint for 75 min, started 01:59; pre-registered: both
throughput levels (≥ 30% of windows ≤ 1.0 GB/s, ≥ 20% ≥ 1.3 GB/s); falsifier: one level only ⇒ the
switching needs something beyond the I/O pattern (then the tier's own per-load latency is the
next instrument). Candidate explanations if v2 reproduces the two levels: whole-file 8 MB O_DIRECT
writes with file creation/unlink (ext4 allocation and journal churn under discard-less operation)
versus fio's in-place 128 kB random I/O — the same drive, two very different workloads.

## 2026-08-29 03:14 — T22 v2 (the tier's exact pattern, no vLLM): FALSIFIER TRIPPED — the drive alone runs the tier's pattern at 3.3 GB/s; the slow state is not the drive's own regime

`tools/tier_replay.py`, 32 threads, 8 MB O_DIRECT file create/read/unlink, 400 GB footprint, 75 min,
nothing else on the box. **Mixed throughput 3.31 GB/s (p25 3.15, p75 3.67), queue depth ~1,870,
sar await 63–80 ms, read-op latency 74 ms mean, 97% of windows fast, 3% "slow"** — the latter are
five brief stalls (30 s each at +15 and +35 min: throughput to 0.05–0.09 GB/s, p99 op latency
700–1,200 ms), i.e. transient drive housekeeping, not a sustained level. Pre-registered falsifier
tripped: one level only.

What this settles. The queue depth is not a symptom: 32 threads each holding an 8 MB O_DIRECT op
in flight is ~2,000 × 128 kB block requests — the same ~1,600–1,870 seen in every arm AND in the
replay. What differs is the time the drive takes per 8 MB round: **~77 ms alone (3.3 GB/s), ~170 ms
under the engine in the fast state (1.5 GB/s), ~280 ms in the slow state (0.9 GB/s).** The device by
itself, under exactly the tier's pattern, never sat in the slow level for 75 minutes. So the slow
state is produced by something the engine adds — and the one trigger that reproduces it on demand
is host-side (power-saver, 1.76×). Working hypothesis, now the leading one: **host-side contention
between the engine's data movement (GPU↔CPU KV copies at up to 11.5 GB/s, DRAM-tier memcpy) and the
NVMe path (PCIe root complex / memory controller / the worker's I/O threads), modulated by the CPU's
power state.** It explains what the drive-regime story could not: bimodality only under the engine,
onset tied to the engine's traffic phases (after the fill, when loads, stores and GPU copies
coincide), no drive-internal signature, and the power-saver reproduction.

T19's characterisation stands as a description of the arms' await; its attribution to the drive's
own regime is withdrawn. The 08-28 12:35 sentence "the drive delivers 1.5 GB/s in the fast state" is
corrected to "the tier receives 1.5 GB/s under the engine; the drive can give 3.3".

Decisive next test (T22 v3, ~2.5 h, needs the GPU and no engine SSD traffic): run `tier_replay.py`
on the Kingston WHILE a GPU+DRAM-only arm runs (`stock_dram` / T11 — full GPU↔CPU copy traffic, no
SSD traffic from the engine). Pre-registration: the replay's mixed throughput falls from ~3.3 GB/s
toward the arms' 1.5 and shows the two levels while the engine's copies are active; falsifier: it
stays ≥ 3 GB/s ⇒ the contention is not on the shared data path and the tier's own threads (GIL /
scheduling inside the worker) are next. Proposed slot: after the bandit pair, before ol375
(Sat ~19:00); the user decides the ordering. Fix candidates if v3 confirms: pin the tier's I/O
threads / NUMA placement, cap concurrent 8 MB ops (fewer in flight, same throughput at lower
latency), move the tier to a drive on the other root complex — all host-side and cheap to test.

## 2026-08-29 08:20 — T3 Llama-3-8B pair (GQA, Llama family): the tier PAYS +1,496 ± 28 ms (t=54) — the sign follows KV geometry, not the model family; C1 now rests on three models

Banked 06:51 while the session was disconnected; recorded here at 08:20. `belady_rec_l3` (keep,
03:25–04:52) vs `bypass_l3` (`RLKV_TIER_READ_BYPASS=1`, 04:53–06:52), 4,800 requests each, same
session, back to back, TP=2, tiers in blocks (GPU 4,096 / DRAM 8,320 / SSD 51,200; Llama-3's block
is 2 MiB, so 4 GiB / 16.25 GiB / 100 GiB). Verified by effect: the bypass arm's engine reports
`loads=0` (the keep arm 559,559 loads); the smoke arm passed on the bounded traceback count
(03:24, 200/200, 11,350 loads, 0 tracebacks).

| arm | TTFT mean | p50 | p99 | throughput | lookup wait |
|---|---|---|---|---|---|
| keep (`belady_rec_l3`) | **3.894 s** | 3.69 | 8.90 | 0.927 req/s | 2.5 s/lookup |
| bypass (`bypass_l3`) | 5.389 s | 6.45 | 9.11 | 0.680 req/s | 2.7 |

**Tier value +1,496 ± 28 ms per request, t = +54.1, n = 4,792 paired; throughput +36%.** The
pre-registration of 08-27 18:10 (tier PAYS on Llama-3-8B, as on Qwen; falsifier: tier COSTS at
t < −2) is met. Beside the other two: Qwen2.5-7B (GQA, 4 KV heads) +1,434 ± 30 (t=48);
Llama-2-7B (MHA, 32 KV heads) −100 ± 105 on the pinned host (median +486, p99 3.5× worse) and
−375 … −4,238 at lower CPU power states. Llama-3-8B shares Llama-2's family, tokenizer lineage,
size class and every line of code and workload; it differs in KV geometry (8 KV heads, 4× fewer
bytes per token). The sign went with the geometry. Risk 5's "one model pair" half is retired; the
"single machine" half is T15 (A100).

Mechanism readout, same instrument as the Llama-2 arms (sar, nvme0n1, 10-min samples): under the
Llama-3 keep arm the drive ran at 0.23 GB/s read + 0.38 GB/s write with **queue 35 and 7 ms
await**; the bypass arm 0.28 GB/s write only, 8 ms. The Llama-2 arm running at the same hour
this morning (`gated_g11`, 06:58–08:10): 0.40 + 0.64 GB/s, **queue 1,532, 200 ms await**. GQA
never saturates the tier's service; MHA lives in it. That is C3's sentence measured on a third
model, and why Llama-3's lookup wait (2.5 s) is a third of Llama-2's same-state reference (8.0).

Pairing gate: 13 checks PASS, **traversal FAIL by the letter (31.3 min, limit 30)** — the wall
divergence is the treatment's own effect (the bypass arm runs 36% slower, 7,051 vs 5,170 s), as
in the 08-27 pair recorded at "traversal 20.2 min = the effect"; substrate NOTE 1.10× (the
treatment changes the lookup path, ratio reported not judged); code_version WARN only because
another session's untracked slide files made the tree dirty (`e610477` is the code). Recorded in
`data/claim_pairs.json` under "3 sign flip MHA vs GQA" as `belady_rec_l3 : bypass_l3`.

For Monday (slide 2): "three 7B models, two signs, one variable — KV heads". The figure session
adds the third bar to `tier_value_by_model` (HANDOFF 08312026).

## 2026-08-29 08:25 — T22 v3 QUEUED after the bandit pair (user's go): the tier's pattern on the Kingston while a GPU+DRAM-only engine runs

Session disconnect overnight: nothing on the box died (chain v4, four guards, two keepers, samplers
all kept their pids); only the session-local hourly cron was lost and is recreated. The Llama-3 pair
banked at 06:51 during the gap and is recorded above (08:20).

The user's go at 08:45 (their time; 08:25 on this clock's log): "queue T22 v3 after the bandit pair".
Built and queued: `scripts/tier_replay_v3.sh` runs vLLM's own `TieringOffloadingSpec` with a DRAM tier
and **no fs tier** (`STOCK_TIER=1`, no `SSD_BYTES` — the config `run_baseline.sh` gained after the
08-28 04:23 unbounded-fs incident; verified by effect in the runner: no RLKV hook banner, `data/ssd_tier`
empty) — the one engine on this stack that moves KV between GPU and DRAM at full rate and sends the SSD
nothing — and keeps `tools/tier_replay.py` (32 threads, 8 MB O_DIRECT create/read/unlink, 400 GB
footprint) running on the Kingston from the engine's "server ready" until 15 min after the engine is
gone. Same-session phases: *during* (engine up) vs *after* (drive alone). `tier_replay.py` gained
`--stop-file` (the runner ends the replay) and `analyze_phases` / `--engine-window T0 T1`.

**Pre-registered 2026-08-29 09:00, before it runs:** CONSISTENT — during-engine mixed throughput
≤ 2.0 GB/s (toward the arms' 1.5) AND after ≥ 2.8 GB/s (the drive recovers once the engine is gone);
FALSIFIER — during ≥ 3.0 GB/s or ≥ 90% of the after level ⇒ the engine's GPU↔CPU data movement does not
touch the drive's service and the next suspect is the tier's own I/O threads inside the worker;
PARTIAL (between) and INCONCLUSIVE (no recovery) reported as such; the verdict needs ≥ 180 steady
windows (30 min) under a live engine, else FAILED with `ARM_FAILED tier_replay_v3`. The arm banks as
`stock_dram_replay` (reverse-direction readout only; T11's clean stock control stays planned).

Hand-over: `weekend_chain_v5.sh` started 08:25 (waits for `ADAPTIVE PAIR (COMPLETE|FAILED)`, then
bandit pair → **tier_replay_v3** → `OL375_GO` → ol375 → ctx_sweep); v4 ended with SIGKILL (no trap)
while its adaptive_pair step ran — the runner, engine and client were verified alive afterwards
(`gated_g11` at 3,000 requests, 5.47 s/lookup, fast state). ETA: adaptive pair ~12:00, bandit pair
~17:30, **T22 v3 ~17:45 → ~20:30**, ol375 after. Tests: `tests/test_tier_replay_v3.py` (6) and three
phase/stop-file tests in `tests/test_tier_replay.py`.

## 2026-08-29 09:15 — Same-state guard ported to `ol375_pair.sh` before it runs; check 9 was judging open-loop gate pairs on the treatment (ol44 false FAIL)

The user asked whether wait_watch + the runner guard + check 9 are enough for risk 1. For the
closed-loop pairs, yes; `ol375_pair.sh` (tonight, ~20:45) and `ctx_sweep.sh` had no milestone guard —
a slow-state arm there would run to the end and fail only at banking. Ported at the user's go.

What open loop changes. In the banked sweep the gate itself shortens the queue and with it the
lookup wait: 0.40 full 5.34 vs gated 2.14 s/lookup (2.5×), 0.44 5.86 vs 2.46, both in one session and
one state. So (a) a full-vs-gated *relative* guard measures the treatment, not the state, and is not
used; (b) **check 9 was judging these pairs**: `ol44_full : ol44_gated` read substrate FAIL at 2.38×
for the same reason — a false FAIL. Fix in `tools/check_pairing.py`: a gate treatment on an open-loop
arm (`summary.concurrency == 0`) is reported as a NOTE with the ratio; open-loop A/A′ and closed-loop
gate pairs stay judged (the +957 pair's 1.24× WARN and the 08-28 1.93× FAIL are unchanged). ol44's
remaining FAIL is its pre-existing `code_version` check (run_baseline.sh changed between its arms).

The ol375 guard: per-arm **absolute** limits from the sweep's 0.40 bracket — a normal-state 0.375 arm
cannot wait longer than the 0.40 arm of the same treatment, and every slow-state arm sat ≥ 1.6× above
its fast twin — full 1.5 × 5.34 = **8.0 s/lookup**, gated 1.5 × 2.14 = **3.2**; milestones 600 / 1,200 /
1,800 of 2,400 requests, judged from 1,200; an aborted arm's partial is deleted, the engine reaped,
10 idle minutes, retry (two guarded, third unguarded); a relaunch skips banked arms; the analysis
prints both waits beside the delta. `ctx_sweep` (a length series, not a pair) keeps wait_watch as its
only cover; its reference waits are not banked, so a guard there would be a guess. Tests: 3 in
`tests/test_ol375_pair.py`, 2 in `tests/test_comparability.py` (SubstrateTest).

## 2026-08-29 11:17 — Learned-controller step 1 (T4): the adaptive rule beats the constant, +241 ± 68 ms (t=3.5) — in band, low end; the stamp missed the gate-mode variable (fixed)

`gated_g11` (fixed 256 MB gate, 06:57–09:11) vs `adaptive_g11` (`RLKV_FETCH_GATE_ADAPTIVE=1`: cap =
measured load rate × 0.5 s, clipped 64 MB..2 GB, 256 MB fallback until loads complete; 09:11–11:17), same
session, same-state guarded, 4,800 each, `performance` pinned.

| arm | TTFT | p50 | p95 | p99 | thr | lookup wait | drive (sar) |
|---|---|---|---|---|---|---|---|
| fixed gate | 6.088 s | 4.62 | 15.33 | 20.66 | 0.609 req/s | 6.9 s/lookup | 1.06 GB/s, queue 1,438, await 182 ms |
| adaptive | **5.847 s** | 4.57 | 13.57 | 18.00 | 0.648 (+6.4%) | 6.0 | 1.36 GB/s, queue 1,400, await 140 ms |

**Adaptive value +241 ± 68 ms per request, t = +3.5, n = 4,796.** By segment: fill 0–600 **−270 ms**;
600–2,400 **+278**; 2,400–4,800 **+340**. Pre-registered +200..+600 ms at t > 3 (plan step 1): consistent,
at the low end; the falsifier (adaptive ≤ fixed at t > 2) is far. Verified by effect: both banners; the
cap moved (min 64 MB, max 1.94 GB, 156,674 updates); 1,116 deferrals vs the fixed arm's 1,462; measured
load rate ~0.9 GB/s at the end. Milestone waits: fixed 4.9 → 6.0 → 5.7 → 5.6 → 5.5 → 5.3 → 5.1; adaptive
6.5 → 6.0 → 5.2 → 4.8 → 4.6 → 4.5 → 4.2 — same state throughout, guard silent. Note the drive: the
adaptive arm pushed 28% more bytes through the Kingston at a *lower* per-request latency (140 vs 182 ms)
— the rule keeps the in-flight bytes near what the drive is currently delivering, so the queue serves
faster; the fixed cap either starves (steady state) or over-admits (fill).

Reading. The online congestion signal is usable as a hand rule; the constant is beaten by a rule with
no learning. It is a modest win — ~38% of the offline ceiling against the constant's 26%, below the
40–50% hoped — and its shape is the argument for step 2: the rule loses the fill phase, where the
state changes fastest (the 256 MB fallback, then a cap that opens toward 2 GB while the fill rate is
high), and wins steady state. A learned policy that handles the transition alone is worth ~270 ms
per request over 600 requests. The bandit pair (step 2, T5) started 11:17; it must clear +300 over
this arm at t > 3, and the T20 rule then decides whether the TTFT-reward bandit is built.

Pairing: 12 PASS; NOTE code_version (non-serving files only); WARN substrate 1.16× (6.9 vs 6.0 — the
treatment lowers the wait as the gate itself does); **WARN one_variable "configs identical — is this
an A/A?"** — a defect: `tools/provenance.py` did not stamp `RLKV_FETCH_GATE_ADAPTIVE` / `RLKV_FETCH_GATE_MODE`,
so the two arms looked identical to the gate. Fixed 11:18 (both variables stamped; both added to
`LOOKUP_NEUTRAL_VARS` so check 9 stays judged for gate-mode pairs, as for the cap), before the bandit
pair's first arm started, so that pair will read "exactly one variable differs". The adaptive pair's
own stamps stay as written (the variable is in the runner's log and the serve banner). Test in
`tests/test_comparability.py`. Recorded in `data/claim_pairs.json` (gate / congestion).

## 2026-08-29 13:30 — ctx_sweep deferred; Sunday runners prepared: T20 TTFT-reward bandit built, step-3 robustness runner; chain v6

The user's decisions at 13:00: defer `ctx_sweep` (T7, a 9 h prefix-length series that serves a
future-work line, not a Monday number) and prepare both Sunday candidates so the bandit verdict at
~16:40 picks one. Built and tested (15 tests), nothing launched:

* **T20 built early.** `bandit_gate.TTFTBandit` — a two-arm learner rewarded with the request's own
  TTFT for BOTH actions (the step-2 bandit only observes fetches, and its delay reward is close to the
  adaptive rule's own quantity); one sticky decision per request; TTFT fed back from the bench client
  through `X-Request-Id` (`rlkv<index>`, fixed width so no id is a substring of another) and a JSON feed
  file the tier polls each step; EMA of fed-back TTFTs as an extra context feature; mode
  `RLKV_FETCH_GATE_MODE=ttft`, banner `TTFT-REWARD BANDIT ACTIVE`. Runner `ttft_bandit_pair.sh`
  (`adaptive_g13 : ttft_g13`), pre-registered ≥ +300 at t > 3.
* **Step 3 runner** `robust_pair.sh MODE`: fixed gate vs the controller under induced power-saver
  (hold + EPP verify + restore), guard limits lifted to 20 / 1.4×, pre-registered "slow-state advantage
  > fast-state advantage" with the reference computed from the banked pairs at analysis time.
* **Chain v6** replaces v5 (SIGKILL at its bandit step; `bandit_pair.sh` verified alive after, engine and
  client untouched): bandit pair → T22 v3 → ol375 → `SUNDAY_GO` + `SUNDAY_PLAN` → the named runner(s).
  No `FRIDAY CHAIN COMPLETE` marker (ctx_sweep keyed on it).

Also fixed on the way: the provenance stamp now records the gate-mode variables (the adaptive pair had
read as an A/A to check 9) — 11:18, before the bandit pair's first arm.

## 2026-08-29 15:58 — Learned-controller step 2 (T5): FALSIFIER TRIPPED — the fetch-delay bandit loses to the adaptive rule (−887 ± 68 ms, t = −13); T20 rule fires; the diagnosis is the paper's own thesis

`adaptive_g12` (adaptive rule, 11:22–13:31) vs `bandit_g12` (`RLKV_FETCH_GATE_MODE=bandit`, 13:31–15:58),
same session, same-state guarded, 4,800 each, `performance` pinned.

| arm | TTFT | p50 | p95 | p99 | thr | lookup wait | drive (sar) |
|---|---|---|---|---|---|---|---|
| adaptive rule | **5.957 s** | 4.56 | 13.85 | 22.29 | 0.635 | 6.4 s/lookup | R 427 + W 718 MB/s, queue 1,431, await 180 ms |
| fetch-delay bandit | 6.844 s | 8.00 | 11.25 | **14.28** | 0.554 (−12.8%) | 5.1 | R **24** + W 613 MB/s, queue 1,293, await 450 ms |

**Bandit value −887 ± 68 ms per request, t = −13.0, n = 4,800**; by segment −930 / −1,092 / −722. The
pre-registered band was +300..+900; the falsifier ("not ≥ +300 at t > 3 ⇒ the contribution is the
adaptive rule") is tripped decisively. Verified by effect: BANDIT banner; 1,991 delay observations;
29,896 fetch / 32,376 defer decisions, 1,745 explorations, 4,643 cold-start fallbacks. Milestone waits
2.9 → 4.3 → 5.2 → 4.7 → 4.5 → 4.2 → 3.8 vs the rule's 5.1 → 5.8 → 5.8 → 5.4 → 5.2 → 5.2 → 4.9 — same
state, guard silent throughout.

**What happened.** The learner deferred 52% of SSD hits (the rule: ~3%, 1,936 deferrals) and cut the
drive's reads by 94%. That removed the tail — p99 22.3 → 14.3, p95 13.9 → 11.3 — and charged the
median: 4.56 → 8.00 s, because a recompute costs more than the 0.5 s the learner was told. Its fitted
delay model is good and is exactly the adaptive rule's quantity — **w_bytes 0.49, w_rate −0.64,
w_jobs 0.02** (predicted fetch delay ~1.2 s at the end) — and it compared that measured prediction
against a NOMINAL constant for the other arm (the one-sided design: a deferred decision yields no
observation, so the recompute arm's reward is c = 0.5 s). The offline data already said SSD-resident
hits pay +850..+1,090 ms to fetch, i.e. the true recompute cost is about twice c. The bandit did what
a nominal estimate does: it lost to a measurement. This is the MTDS Eq.-9 failure reproduced inside our
own controller, and it is the reason T20 was designed: reward BOTH arms with the request's measured
TTFT. **T20 rule (08-28 23:50): both conditions met — the delay model collapsed onto bytes ÷ rate and
the delta is < +300 at t > 3 → run the TTFT-reward bandit.** It was built at 13:30 (`ttft_bandit_pair.sh`,
`adaptive_g13 : ttft_g13`) and is the Sunday pair; `robust_pair.sh ttft` follows if it wins.
`logs/SUNDAY_PLAN` written accordingly; `SUNDAY_GO` is the user's.

A drive datum for risk 1, free of charge: with reads at 24 MB/s the Kingston's await under the engine
was **450 ms at queue 1,293 on a write-only 613 MB/s stream** — the same drive that ran 3.3 GB/s mixed
at 63–80 ms alone (T22 v2). T22 v3 (running now, 15:59) is the test of that contrast.

**Pairing: FAIL by the letter (code_version).** 12 PASS, WARN traversal 18.5 min (the effect — the
bandit arm ran 18 min longer), WARN substrate 1.25× (the treatment lowers the wait; judged, as
gate-mode variables are stamped since 11:18). `code_version` FAIL: the T20 commit `2364054` at 13:30
changed `bounded_fs_tier.py` and `bench_client.py` between the two arms; `bandit_g12`'s engine loaded
the new files. The change is inert for this arm — the `ttft` branch is entered only when
`RLKV_FETCH_GATE_MODE=ttft` (`_ttft` is None otherwise; one `getattr` per `get_finished_jobs`), and the
client adds a header only when `RLKV_TTFT_FEED` is set (it was not) — and a −887 ms, t = −13 effect has
no plausible route through it. The verdict stays FAIL in the record, the number is cited with that
note, and the process defect is mine: **no serving-path commit lands while a pair is in flight**
(memory note written). Recorded in `data/claim_pairs.json` (gate / congestion).

## 2026-08-29 16:25 — Weekend order changed for risks 9 and 1 (user's decision): T20 right after T22 v3, step 3 conditional on it, ol375 moved to the end

Chain v7 (v6 ended at its T22 v3 step; the replay runner, engine and replay verified alive after):
T22 v3 → **T20 `ttft_bandit_pair.sh`** (starts automatically when v3's marker lands, ~18:45; lands
~23:30) → `robust_pair.sh ttft` only if T20 prints its expected outcome (≥ +300 at t > 3), else skipped
with a log line → `OL375_GO` + `ol375_pair.sh` (kept, last) → `SUNDAY_GO` for anything extra
(`SUNDAY_PLAN` now empty). Rationale: ol375 refines an already-banked operating rule (slide 3 stands on
the sweep); three hours earlier for T20 gives the one remaining shot at risk 9 before Monday and, if it
wins, the slow-state robustness pair (risks 9 and 1 together) overnight, with Sunday daytime free to
react. Tests: 2 in `tests/test_sunday_runners.py`.

## 2026-08-29 18:44 — T22 v3 CONSISTENT: an engine that never touches the SSD pulls the drive from 3.9 to 0.85 GB/s — the slow state is host-side contention from the engine's own data movement; risk 1 is a mechanism now, not a mystery

`scripts/tier_replay_v3.sh`: `tools/tier_replay.py` (32 threads, 8 MB O_DIRECT create/read/unlink, 400 GB
footprint) on the Kingston while `stock_dram_replay` ran — vLLM's OWN `TieringOffloadingSpec`, DRAM tier
only, **no fs tier** (verified by effect: STOCK banner 1, RLKV hook banners 0, tier dir 4 KB) — from
"server ready" (16:05:55) until the engine was gone (18:28:44), then 15 min alone.

| phase | steady windows | mixed throughput | fast / slow share | read-op latency | sar (nvme0n1) |
|---|---|---|---|---|---|
| during the engine (2 h 23 min) | 844 | **0.92 GB/s** (p25 0.83, p75 0.87); flat 0.85 from minute 10 to 133 | 2% / **98%** | 296 ms | R 421 + W 421 MB/s, queue 1,781, **await 265 ms** |
| after the engine (15 min) | 91 | **2.94 GB/s** mean; 2.22 in the first 10 min (ramp), **3.94** in the last | 77% / 20% | 129 ms | 2.8 GB/s at **await 81 ms** (18:40) |

Pre-registered 09:00: CONSISTENT if during ≤ 2.0 GB/s and after ≥ 2.8; fail condition ≥ 3.0 or ≥ 90%
of after. **Consistent, by a wide margin — and the recovery happens within minutes of the engine
leaving.** The drive under an engine that sends it nothing sat at exactly the arms' slow level (0.85 GB/s,
~265 ms await, the 187–227 ms band and below) for the entire arm, then returned to its alone level
(T22 v2: 3.3 GB/s at 63–80 ms) as soon as the engine stopped. Same drive, same minute, same file set.

What this settles for risk 1. The slow substrate state is not the drive's regime (T22 v1/v2), not
trim, not thermal, not a boot — it is **host-side contention: the engine's GPU↔CPU / DRAM-tier data
movement starves the NVMe path**, and it is modulated by the CPU's power state (recovery v2: 1.76×
under power-saver). Every earlier observation fits: bimodality only under an engine, onset with the
engine's traffic phases (more copies → slower drive), no drive-internal signature, power-saver as the
on-demand trigger. The arms' "fast state" (1.5 GB/s under the tier) is then the drive under *less*
copy traffic, not a different drive regime. What the exact shared resource is (PCIe root complex,
memory-controller bandwidth, the NVMe interrupt cores under a lower power state) is not separated by
this test; it does not need to be for the paper — the condition a reader can check is "the drive's
service under the engine's copy traffic", and the guard/detect/never-bank layers cover measurement.
Levers: T15 (a box whose NVMe sits on its own root complex / an enterprise drive — the A100 ask),
T21 (write less). Risk 1 moves to 🟡: characterised, reproducible on demand, guarded, hardware axis
pending.

The reverse direction, free of charge: the DRAM-only engine under 0.85 GB/s of foreign disk traffic ran
**6.710 s TTFT — +43 ± 15 ms vs `gpuonly_v4` (6.667, t = 2.8) and −144 vs `bypass_v4c` (6.854, t = −9.8)**
(other sessions; coarse). The contention is asymmetric: the engine starves the drive, the drive does
not slow the engine. This is also T11's first reading — vLLM's own DRAM-only stack costs about what no
tiers costs (+43 ms), i.e. the DRAM-tier cost is small and belongs to multi-tier caching, not to our
implementation (pre-registration's first outcome); the clean `stock_dram` (T11) is queued in chain v8.

Drive temperature 55 → 75 °C over the arm, 53 °C fifteen minutes later; the after-phase recovery
happened while the drive was still hot, so temperature is not the lever either. For Monday (backup /
risk register): the replay time series `slides/08312026/data/tier_replay_v3_phases.csv` — 0.85 GB/s
flat for 2 h under the engine, 3.9 the moment it leaves — is the one-panel proof of the mechanism.

## 2026-08-29 23:26 — T20 FAIL CONDITION MET: the measured-TTFT learner loses to the adaptive rule (−853 ± 69 ms, t = −12.4); the re-run stopped by hand at the user's pause; root cause named

`adaptive_g13` (rule, 18:50–20:58) vs `ttft_g13` (`RLKV_FETCH_GATE_MODE=ttft`, feed `X-Request-Id` → TTFT per
request, 20:59–23:26), same session, same-state guarded, 4,800 each.

| arm | TTFT | p50 | p95 | p99 | thr | lookup wait |
|---|---|---|---|---|---|---|
| adaptive rule | **5.959 s** | 4.73 | 14.09 | 21.05 | 0.632 | 6.4 s/lookup |
| TTFT-reward learner | 6.814 s | 7.40 | 11.49 | 20.00 | 0.553 (−12.5%) | 8.3 |

**−853 ± 69 ms per request, t = −12.4, n = 4,796**; fill −487, 600–2,400 −886, 2,400–4,800 −920. Pre-registered
≥ +300 at t > 3 (13:20): **fail condition met.** Verified by effect: TTFT-REWARD banner, 4,796 feed lines,
2,907 updates, both arms observed (288 fetch / 2,619 recompute, 172 explorations). The learner recomputed 89%
of hits; its fetch-arm weight on the wait feature went +2.0 (600) → +2.9 (800) → −1.3 (2,900) → −2.6 (end).
Pairing: 12 PASS, WARN traversal 17.9 min (the effect), NOTE code_version (non-serving files: the deck), **FAIL
substrate 1.31×** (6.4 vs 8.3): the treatment changes the lookup stream (recomputing 89% of hits leaves the
lookups that do happen behind a different queue), and the equal-state partial at 800 requests was already
−540 ± 190 (t = −2.8) — the state is not the story. The runner's automatic check-9 re-run (`ttft_g13_r`) was
stopped 40 s into its engine start: the user had asked for a pause after T20, and a re-run cannot change a
−853 verdict. (Stopping it took two attempts: the first command self-killed on a `pkill -f` literal — exit
144 — before the reap ran; the second, by pid only, cleaned up. Rule written to memory.)

**Root cause — three things stacked.** (1) A request's TTFT is mostly not caused by the decision: with eight
requests in flight it is shared-queue state + prefill + (if fetched) load wait; the learner fits noise, and
its wait weight wandering from +2.9 to −2.6 is that noise. (2) The fetch arm's payoff is bimodal (offline:
+1.6 s with 4–6 in flight, −7 s with 7–8); a mean-linear TTFT model is dragged up by the tail, so fetching
looks expensive nearly everywhere and minimising predicted mean TTFT says "recompute" — the right answer to
the wrong model; the rule is immune because it *is* the threshold on the one separating quantity. (3) The
feedback trap: recompute-heavy → almost no fetch observations → the fetch model drifts → more recompute;
5% exploration cannot recover it. The delay bandit (T5) leaned the same way for a different reason (a nominal
recompute cost); this one talks itself into it.

**What follows.** "Measured on both arms" was right; TTFT was the wrong quantity. The decision's own cost is
observable per request without the shared-queue term: the load delay for a fetch (already measured) and the
prefill time of exactly the declined blocks for a recompute (scheduler-side; not plumbed yet). That is **T26**
(proposed): one model of the advantage around the rule's threshold, rewarded with the action's measured cost,
run under **T24's floor** so the rule stays in charge unless the learner is confident. The lane's banked result
tonight is the measured rule (+241 over the constant, +957 + 241 over always-fetch); two learners with two
reward designs both lost to it, each for a named reason — which is the honest slide 5.

Chain: paused after T20 at the user's request (v8 ended; v9 = the remainder, prepared, not launched). The
GPU is idle from 23:29 until the user decides the night's order.
23:35:33 chain v9 launched (user: go C) — fallback branch: ol375 → robust_pair adaptive → stock_dram_v2 → SUNDAY_GO. (First launch refused: the T20 marker had not been written after the hand analysis; written, relaunched.)

## 2026-08-30 03:24 — T6 ol375: the gate is neutral at 0.375 req/s (−71 ± 59 ms, t = −1.2); the crossing is in (0.375, 0.40)

`ol375_full` (23:42–01:32) vs `ol375_gated` (01:34–03:24), open loop at 0.375 req/s, 2,400 requests each,
same session, both arms achieved 0.368 (within the 3% tolerance, max lag 0), the new per-arm same-state guard
silent (waits 2.8 → 1.4 and 1.3 → 1.4 s/lookup; limits 8.0 / 3.2). Full 2.244 s (p99 9.45) vs gated 2.315 s
(p99 7.43): **gate value −71 ± 59 ms, t = −1.2** — neutral on the mean, the tail a little better (the gate
deferred 1,240 hits). With 0.35 → −164 (t=−7.3) and 0.40 → +1,753 (t=+7.5), **the zero crossing lies in
(0.375, 0.40) req/s, i.e. between ~80% and ~84% of the tier-on arm's open-loop ceiling**; the operating rule
for the paper is a band: enable the gate above ~80% utilisation. Both 0.35 and 0.375 sit in the unsaturated
regime (waits 1.2–1.6 s/lookup) and the gate has nothing to do there; 0.40 is where the queue forms (5.3).
Pairing WARN (code_version: the tree was dirty — the figure session's untracked files); substrate NOTE 1.05×
(open loop, reported not judged, as fixed yesterday). Recorded in `data/claim_pairs.json`, NUMBERS.md, and
`slides/08312026/data/gate_vs_load.csv`. Chain v9 moved on to `robust_pair adaptive` at 03:25.

## 2026-08-30 06:48 — Step 3 (robust adaptive): the guard aborted `adaptive_ps` — the induced state had DEEPENED between the arms (thermal throttle under power-saver); re-timed behind the stock control with the drive cooled

`gated_ps` (fixed gate, induced slow state, 03:30–06:10) banked: TTFT 7.158 s, p50 4.83, **p99 41.9 s**,
thr 0.506, **wait 14.3 s/lookup** (the fast-state twin: 6.09 s / p99 20.7 / 6.9 s/lookup). `adaptive_ps` started
06:11 under the same profile and read 18.5 s/lookup at 600 and **19.4 at 1,200 vs gated_ps's 4.1 / 10.0 —
1.94×, the relative guard aborted it** (never banked, engine reaped). The guard was right: sar shows the
drive at **54 + 90 MB/s, await 1,381 ms** under `adaptive_ps` vs 205 + 256 MB/s, await 661 ms in gated_ps's
first 35 minutes — the substrate was not the same. Why: under power-saver the drive's thermal state matters
in a way it did not in `performance` (recovery v2): gated_ps started at 51 °C and spent 58% of its 2 h 40 in
T1 throttle (t1 +9,266 s); adaptive_ps started at 70 °C and was in T1 100% of its 36 min (+2,207 s). Await
went 661 → 1,381 ms; the "slow state" had doubled. The runner's protocol (10 idle min, retry) would not have
cooled the drive; the third attempt would have run unguarded into a confounded pair.

Fix within the queue, no new arms: the runner was ended during its idle (SIGTERM — its trap restored
`performance` and released the hold); chain v9 moved on to `stock_dram_v2` (T11, DRAM-only, no SSD
traffic, ~2.5 h — the drive cools meanwhile); `SUNDAY_PLAN` = `robust_pair.sh adaptive` and `SUNDAY_GO`
set, so v9 re-runs the robustness pair after the stock control: resume skips the banked `gated_ps` and runs
`adaptive_ps` alone, guarded against gated_ps's milestones, from a drive at ~50 °C as gated_ps was. If it
aborts again the state is not reproducible arm-to-arm under power-saver and step 3 needs both arms
interleaved in one induced window (shorter arms) — that would be the write-up. Observation for risk 1: in
the induced state the drive's service collapses far below the natural slow state (await 661–1,381 ms vs
187–227) and it is thermal-sensitive there; the natural slow state (performance profile) was not.

## 2026-08-30 09:18 — T11 stock control: vLLM's own DRAM tier costs +30 ± 14 ms vs no tiers — the DRAM-tier cost is small and the shipped stack's, not ours

`stock_dram` (`STOCK_TIER=1`: vLLM's own `TieringOffloadingSpec`, GPU + DRAM, no fs tier — verified: STOCK
banner, zero RLKV hook banners, tier dir 4 KB), clean box, `performance`, 06:54–09:18, 4,800/4,800: TTFT
**6.696 s** (p50 8.05, p99 11.59, thr 0.563). Against `gpuonly_v4` (native vLLM, no connector, 6.667 s):
**+30 ± 14 ms, t = 2.1**; the same config under T22 v3's disk hammering: +43 ± 15 (`stock_dram_replay`). Our
tier with reads bypassed (`bypass_v4c`, still storing to SSD): +187 ± 17. Pre-registration (08-26 08:20):
"similar cost ⇒ the effect belongs to multi-tier KV caching, not to our implementation" — that is the
outcome; the DRAM tier is a ~30 ms matter either way, and the paper's effects (+957 gate value, +1,434 /
+1,496 tier value, −887 / −853 learners) are 30–50× it and live in the SSD tier and the decision. Pairing FAIL
by the letter (age gap 141 h to the 08-24 reference, a reboot between; the reference predates stamps) — a
cross-session control by nature, cited as such. Reviewer's question ("is it your tier?") answered: no.
Chain v9 then took the Sunday plan: `robust_pair adaptive` restarted 09:18 (resume: `adaptive_ps` only).

## 2026-08-30 10:45 — T9: every banked controller scored against the offline ceiling on the same request sequence — the rule takes 49–55% of the ceiling; the offline learned policy's 59% leaves ~5 points of learnable room, not 20

`tools/gate_learnability.py belady_rec_v9 bypass_v9 --gated ARM` scores each arm's realised mean TTFT on the
hiloc4800L sequence against the v9 pair's best constant (ceiling 1,944 ms over it; out-of-fold learned policy
1,147 = 59%). Cross-session by construction (the v9 pair is 08-27; the arms below are 08-28/29), so the
absolute shares carry session drift — the same-session pairs (+957, +241, −887, −853) are the comparisons.

| arm | controller | gain over the v9 constant | share of the ceiling |
|---|---|---|---|
| gated_g9 | fixed 256 MB (08-27 session) | 497 ms | 26% (the deck's number) |
| gated_g10 / gated_g11 | fixed 256 MB (08-28 / 08-29) | 952 / 826 ms | 49% / 42% |
| adaptive_g11 / g12 / g13 | adaptive rule (three sessions) | 1,067 / 956 / 954 ms | **55% / 49% / 49%** |
| bandit_g12 | fetch-delay bandit | 70 ms | 4% |
| ttft_g13 | measured-TTFT learner | 99 ms | 5% |

Two readings. (1) The fixed gate's share ranges 26–49% across sessions — the substrate state moves it as
much as the controller does; only same-session pairs are citable, and slide 4's "constant 26%" becomes
"constant 26–49%, rule 49–55% (three arms each)". (2) The offline learned policy (59%, a batch model that
saw both outcomes for every request) sits only ~5 points above the rule's best arm (55%). **The learnable
headroom above the measured rule, even with hindsight labels, is small** — consistent with two online
learners giving nearly all of it back (4–5%). This is the strongest evidence yet for the "rule near the
online-learnable frontier" reading, and it lowers the expectation for T26: a positive result there is an
override that pays on a minority of requests, not a second +241. Recorded in NUMBERS.md (slide 4) and
`slides/08312026/data/learnability.csv`.

## 2026-08-30 12:08 — Step 3 (T16): in the induced slow state the adaptive rule TIES the constant (−217 ± 171 ms, t = −1.3) — fail condition met; the rule's remaining guess and its noisy rate estimate are named

`gated_ps` (fixed 256 MB gate, 03:30–06:10) vs `adaptive_ps` (re-run from a cooled drive, 09:23–12:08), both under
`power-saver` with the keeper held and EPP verified, same session; check 9 **PASS** (14.3 vs 16.1 s/lookup, 1.13×);
milestone ratios 1.04–1.15× throughout — the re-timing fixed the deepened-state problem of the first attempt.

| arm | TTFT | p50 | p99 | thr | wait | deferrals | cap |
|---|---|---|---|---|---|---|---|
| fixed gate | **7.158 s** | 4.83 | 41.9 | 0.505 | 14.3 s/lookup | 4,012 | 256 MB |
| adaptive rule | 7.368 s | 4.70 | 49.4 | 0.490 (−2.9%) | 16.1 | **7,140** | 64 MB … 1.8 GB (111,656 updates) |

**Value −217 ± 171 ms, t = −1.3 — a tie**, slightly against the rule; by segment −117 / −242 / −224. The
pre-registration (the rule's advantage in the slow state exceeds its fast-state +241, at t > 3): **fail condition
met.** The fast-state twins of these arms: 6.09 → 5.85 s (p99 20.7 → 18.0).

What the arms say. Under host contention the drive's delivered rate is bursty (0.14–0.9 GB/s over minutes), so the
rule's 2-second rate window swings its cap across the whole clip range and it deferred 78% more hits than the
constant — with its fixed 0.5 s wait budget it cannot tell whether recomputing those hits was cheaper than the
wait, so the extra deferrals bought nothing and cost the tail (p99 49 vs 42). The constant happens to be right *on
average* in this state (0.5 GB/s × 0.5 s ≈ 250 MB). So the rule's +241 is a **fast-state** effect — opening the cap
when the drive is fast — and its two weaknesses in the slow state are exactly the two unmeasured things left in it:
the wait budget (a guessed 0.5 s standing in for the hit's recompute cost) and a rate estimate too short for a bursty
drive. Both go to T30's design (measured recompute cost per hit; a smoothed / robust rate estimate). For Monday: the
rule adapts to the state, and where the constant is already right it cannot beat it; the honest sentence.

Runner defect found on landing: `robust_pair.sh`'s derived verify step grepped the literal `'$BANNER'` (single
quotes) and declared the adaptive arm inert, skipping the analysis — done by hand (above), the runner fixed with a
test. The pair itself is clean (both arms banked, PAIRING PASS). Chain v9 completed; T26 (`cost_pair.sh`) launched
by hand 12:10 after merging branch `t26` into main (no pair in flight at the merge; suites green).

## 2026-08-30 13:34 — T26's reference arm confounded by our own trim keeper (a 440 GiB, 24-minute pass under the engine); keeper fixed; arm aborted by hand and re-run

`adaptive_c1` (T26's rule arm) started 12:16 in the fast state (4.16 s/lookup at 600). At 12:42 the trim keeper
— whose rule was "skip only while the engine is < 25 min old" — started an fstrim: after the induced-state runs
and the stock control there were **440 GiB to trim, and under the engine's contention the pass took 1,437 s**
(yesterday's passes took seconds). sar over the pass: 95–110 MB/s read and write, await 1,100 ms; the arm's wait
went 4.2 → 9.1 → 12.5 → 12.2 s/lookup. The guard's absolute line (12.8 from 1,200) was not crossed, so the runner
would have kept the arm — with a 24-minute slow patch in the *reference* arm of a pre-registered pair, which
would bias the delta toward the learner and inflate the milestones the second arm's relative guard is judged
against. Aborted by hand through the runner's own abort path (13:33; nothing banked, engine reaped); the runner
idles 10 minutes and re-runs the arm guarded. Keeper fixed 13:16 (`82f8b4d`): **no pass while any engine is up**;
trims now fall in the quiet windows between runners. Cost: ~1.3 h; T26 lands ~18:00 instead of ~16:45. Lesson
for risk 8: every keeper's "safe" window must be *no engine at all*, not an age — the 08-28 rule protected the
fill and nothing else.

## 2026-08-30 14:30 — T26 stopped by hand; the afternoon is a hot slow state; order swapped to match the substrate (user's decision)

`adaptive_c1`'s re-run (13:45) climbed 4.1 → 8.6 s/lookup by 1,200 with no trim this time: the Kingston's controller
sensor at 89 °C (composite 73), T1-throttled ~85% of the time (t1 +1,879 s in 37 min), and the CPU's clocks
~10% below yesterday's at the same hours (host_state: 2,250–2,350 vs 2,400–2,540 MHz; Tctl 90–95 both days).
Last night 00–02h the clocks were 2,850 MHz — the night is this box's fast-state window; the afternoon is not.
A T26 pair in this state would not be the fast-state test we pre-registered, and the guard was heading for an
abort/retry loop into the same heat. Stopped (runner, client, engine reaped; nothing banked). Chain v11:
**now** `nogate_adaptive llama3` (T25) → `qwen` (T28) — GQA pairs, whose drives never saturate; **tonight**
`cost_pair` (T26) → `nogate_adaptive llama2` (T27). Deck refresh after T25/T28 (~22:00) with T26 "running";
T26's number added when it lands (~02:30). Chain v10 retired (never ran anything).

## 2026-08-30 17:30 — Afternoon host slow state: T25's guarded attempts aborted twice; the unguarded third stopped by hand; the night plan held behind NIGHT_GO

`llama3_nogate_n1` attempt 1 (14:34) was aborted at 2,400 requests (6.11 s/lookup > the 6.0 line set from yesterday's
Llama-3 arm, which ran flat at 1.4–1.8); attempt 2 (15:36, after the runner's 10-min idle) read 1.5 → 2.3 → 3.35 →
5.85 → **6.13 at 4,200** and was aborted 600 requests from the end; the runner then started attempt 3 UNGUARDED (its
protocol) and was stopped by hand at 17:24 (agreed policy: no unguarded arm into this state). What the afternoon
is: the drive alone probes at 3.8–7 GB/s (yesterday's reference); under the engine the Llama-3 arm queued 10× deeper
than yesterday's at the same bytes (312 vs 35, await 128 vs 7 ms); CPU clocks under load within ~3% of yesterday's, no
frequency cap, no memory pressure; composite drive temperature no higher than yesterday, the controller sensor pinned
at its throttle set point (88–89 °C) all weekend — T1 throttle accrued 85–95% of the time in every Llama-2 arm, fast
ones included, and 0 s in yesterday's night-time Llama-3 arms vs 85% in today's. The host variable that differs this
afternoon is not among the ones we log; the night (00–02h clocks 2,850 MHz, drive 10 °C cooler, T1 = 0 on Llama-3)
is this box's fast-state window. Chain v13 holds T25 → T28 → T26 → T27 → T29 behind `logs/NIGHT_GO` (to be touched
~21:00; a one-shot reminder is set). Open question for risk 1/8: whether the Llama-3 limit (6.0) is too tight for an arm
whose wait grows over the run even in a healthy state — attempt 2's trajectory will be compared with tonight's.
18:54:15 NIGHT_GO touched by hand (user: start now, 18:30); canary = T25's guard

## 2026-08-30 23:32 — T25: on Llama-3-8B (GQA) the adaptive rule does NO HARM — −0 ± 38 ms (t = 0.0) vs always-fetch; pre-registration met

`llama3_nogate_n1` (gate off = always fetch, 19:00–20:30, drive 39 → 68 °C) vs `llama3_adaptive_n1` (the rule, re-run
from a cooled drive 21:52–23:31 after the first attempt tripped the relative guard on the evening's thermal drift), same
session, 4,800 each; check 9 **PASS** (3.9 vs 3.9 s/lookup); milestone waits 1.5–2.9 vs 1.8–2.6.

| arm | TTFT | p50 | p99 | thr | wait | deferrals | drive (sar) |
|---|---|---|---|---|---|---|---|
| always fetch | 4.436 s | 4.08 | 12.27 | 0.876 | 3.9 | 0 | R 220 + W 301 MB/s, queue 191, await 57 ms |
| adaptive rule | 4.436 s | 3.80 | 11.61 | 0.809 (−7.7%) | 3.9 | 822 (cap 64–565 MB) | R 141 + W 279 MB/s, queue 290, await 100 ms |

**Value −0 ± 38 ms, t = 0.0, n = 4,792** — the pre-registration ("within ±150 ms: the rule does no harm where fetching
is cheap") is met exactly. The shape under the zero: the rule loses early (fill −167, 600–2,400 −324) and wins late
(2,400–4,800 +285) — its 822 deferrals cost prefill early and pay off once the drive's queue builds in the second
half (queue 191 → 290); p50 and p99 both improve, throughput drops 7.7% (the deferred hits are recomputed on the GPU).
On GQA the rule is neither a remedy nor a harm — the fixed gate had cost −85 on Qwen; the measured cap opens when the
drive delivers and closes only when it does not. Scope sentence for the paper, now with evidence on the Llama family's
GQA member: the controller pays where the tier saturates the device and stays neutral where it does not. T28 (Qwen)
repeats this tonight. Runner defect fixed on landing: the analysis block referenced `{M}` instead of `{M_}` (NameError;
value computed by hand; test added). The first adaptive attempt's guard trip (3.24 vs 1.53 at 1,200) was the evening's
drift — the drive at 69 °C at its start vs 39 for the no-gate arm — which is what the new per-arm cool-down removes.

## 2026-08-31 03:17 — T26 HELD: both guarded attempts at its reference arm aborted in a night slow state deeper than any this weekend; not a learner result; the chain moved to Qwen

`adaptive_c1` attempt 1 (23:45, cooled start at 45 °C): 3.38 → 7.97 → 12.58 → **13.11 at 3,000 — aborted**; attempt 2
(01:37, cooled start): 3.10 → 6.38 → 9.62 → 11.95 → **13.70 at 3,000 — aborted**. Per the policy set with the user
(15:35), the runner was stopped during its idle rather than allowed an unguarded third attempt; the COST PAIR marker
records "held — not a learner result". The learner itself was never reached; nothing about T26's design is tested by
this. sar over tonight's arm: the drive under the engine delivered **145 + 138 MB/s at await 794 ms** (queue 1,589) —
against 424 + 733 MB/s at 182 ms for yesterday evening's twin (`adaptive_g13`) at the same queue depth; CPU clocks
−6%; no stray processes, GPUs empty between arms, memory clean, drive fast alone and cool-started. The host-contention
state has deepened through the weekend and no logged host variable explains it; the working list for Monday: the
drive's sustained-write internal state (a 45-s alone probe cannot see it; a long alone run like T22 v2's 75 min would),
and a host/PCIe state that a reboot would reset (the box is up 6 days; the "boot 8a/8b" era showed boot-to-boot state
differences). Chain v14 moved on to T28 (Qwen, drive-light — T25's twin ran cleanly tonight) at 03:17; T27 and T29
(Llama-2) follow and their guards will decide; the same no-unguarded-third policy applies. T26 remains queued for the
first state that passes the guard — possibly after a reboot or the fan (T31 discussion, Monday).

## 2026-08-31 07:03 — T28: on Qwen the adaptive rule costs a small, significant −113 ± 17 ms (t = −6.4) — inside the pre-registered ±150 band, but not the Llama-3 zero

`qwen_nogate_n1` (always fetch, 03:25–05:10) vs `qwen_adaptive_n1` (the rule, 05:19–07:03), same session, cooled
starts, 4,800 each; check 9 PASS (2.7 vs 2.9 s/lookup); both arms' waits flat all run (1.5–1.6 vs 1.6–1.8) — the
Qwen pairs are untouched by the weekend's slow state. Always-fetch 4.636 s vs the rule 4.749: **−113 ± 17 ms,
t = −6.4**, even across segments (−77 / −119 / −117), throughput −2.2%. Verified by effect: no gate banner in the
keep arm; ADAPTIVE banner with a moving cap (64–335 MB) and 184 deferrals in the rule arm.

Reading beside T25 (Llama-3: −0 ± 38): the pre-registration ("within ±150 = no harm") is met on both GQA models,
so the scope sentence stands — but honestly stated, on Qwen the rule leaves a small significant cost, the same
order as the fixed gate's −85. The mechanism is visible in the arms: Qwen's drive never queues, yet the cap still
deferred 184 hits — each a pure loss (recompute bought nothing). This is precisely the residual T30's measured
recompute cost would remove: a rule that knows recompute is expensive relative to a free fetch declines to defer at
all. For the paper: "no harm within tolerance on GQA; the residual cost is the deferrals a wait-budget rule cannot
price — removed by measuring the recompute cost" — T30's motivation now has a number on the GQA side too. T27
(Llama-2, the headline pair) started 07:15 into the morning window; its guard decides.

## 2026-08-31 09:26 — T27 held after two guarded aborts (16.9 / then again at 1,200); the unguarded third stopped; T29 held; GPU idle awaiting the reboot

`llama2_nogate_n1` attempt 1 (07:15, cooled start): 16.89 s/lookup at 1,200 — aborted; attempt 2 (08:13, cooled
start): aborted at 09:00; the runner's unguarded attempt 3 (09:11) was stopped at 09:26 per the standing policy.
The host slow state now blocks Llama-2 arms in every window (morning 6 → 17 s/lookup across the weekend at the
same hour); GQA arms are unaffected (T25/T28 clean overnight). Chain v14 ended; T27, T29 and T26 are HELD. The
user goes to the lab today: reboot (the box is 6 days up; boot-era state differences are documented — the primary
hypothesis reset) and a fan on the M.2 area (the afternoon aggravator). After boot: guards/keepers/samplers up,
`performance` re-pinned, a short canary Llama-2 arm decides whether the state cleared; then T27 → T29 → T26 by
daylight. The weekend's banked set is unaffected.

## 2026-08-31 12:40 — Pre-reboot diagnostics: the drive is exonerated twice over, and raw GPU↔CPU bandwidth does NOT reproduce the contention — the degraded state is engine-specific host state

Three measurements while everything is held for the 16:00 reboot + fan:
1. **Drive alone, sustained** (the T22 v2 pattern, 32 threads, 100 GB, 30 min): **3.03 GB/s mixed**, 87% fast
   windows (Saturday's 400 GB run: 3.31, 97%) — no sustained-write degradation worth the name.
2. **Host canary** (new `tools/host_canary.sh`, verified copy rate): the drive ran **3.58 GB/s mixed while
   12.4 GB/s of steady pinned GPU↔CPU copies** saturated the same host paths — no measurable contention.
3. Real Llama-2 arms this morning, cool-started: 13–17 s/lookup at 1,200 (Saturday same hour: ~6).

Together: the weekend's degradation is **not** the drive, not heat, and not raw PCIe/memory bandwidth
contention. Whatever T22 v3 measured (a DRAM-only *engine* pulled the drive to 0.9 GB/s) involves something the
engine does that steady large copies do not — allocator/driver behaviour across ~100 engine lifecycles, many
small transfers, interrupt or NUMA effects — i.e. precisely the kind of host state a reboot resets. This
sharpens the 16:00 reboot as the decisive test and honestly weakens the simple "bandwidth contention" wording of
the mechanism (the ledger's T22 v3 entry stands as the observation; the mechanism's name is now "engine-induced
host state", pending the reboot). Canary caveat recorded: as built (steady copies) it did not reproduce the
degraded state, so its value as a reboot detector must be validated after the reboot — if a future slow day
shows a healthy canary beside slow arms, the canary needs an engine-like load, not plain copies. csv:
`logs/host_canary.csv` (one verified line, 12:34).

## 2026-08-31 15:30 — PLANNED REBOOT (user at the lab; fan onto the M.2 area). Post-boot checklist for the resumed session:

1. Verify the four guards (the `@reboot` cron starts guards_up.sh at +60 s); restart by hand: profile_keeper
   (`setsid nohup bash tools/profile_keeper.sh performance 30`), trim_keeper (`... tools/trim_keeper.sh 1800 / logs/trim_keeper.log`),
   host_state_sampler (`... tools/host_state_sampler.sh 10 logs/host_state.csv`), nvme_temp_sampler
   (`... tools/nvme_temp_sampler.sh 5 logs/nvme_temp.csv`), the 1-s GPU-memory trace, and re-pin `performance`.
2. Recreate the hourly cron (session-only, dies with the session) per the standing order.
3. `tools/host_canary.sh 120` → the post-boot BASELINE line in logs/host_canary.csv (compare: pre-reboot 3.58 GB/s
   under 12.4 GB/s copies — which read HEALTHY while arms were slow; the canary needs validating against the arm).
4. The decisive test: one canary Llama-2 arm — `nogate_adaptive_pair.sh llama2` runs its no-gate arm first;
   its 1,200-milestone wait ≈ 6 s/lookup ⇒ the state was resettable: let the runner continue and resume the held
   queue T27 (this pair IS T27) → T29 (`cap_sweep.sh`) → T26 (`cost_pair.sh`). Still ≥ 13 ⇒ abort per guard,
   hold everything, plan shifts to T31/A100 — write it up for Thursday.
5. The weekend's banked set is untouched; the deck was frozen for today's meeting; results since go to the ledger.

## 2026-08-31 16:25 — THE REBOOT DID NOT FIX IT: the post-boot canary Llama-2 arm aborted at 1,200 (12.95 s/lookup) on a fresh boot, cool drive, quiet host

Post-boot state was as clean as this box gets: 40-min-old boot, drive cool-started at 40 °C, `performance`
pinned, GPUs empty, canary baseline 5.96 GB/s under 12.6 GB/s of copies (best reading yet). The arm still
climbed 2.99 (600) → 12.95 (1,200) — the same collapse, marginally shallower than yesterday's 16.9. The
elimination table now reads: not the drive alone (3.0–3.3 GB/s sustained, twice), not raw copy bandwidth
(3.6–6.0 GB/s under 12.5 GB/s of copies), not accumulated *resettable* host state (fresh warm boot), not
heat at onset (cool starts), not memory/CPU caps/stray tenants. Remaining hypotheses, in test order:
1. **Warm vs cold boot:** `sudo reboot` may not fully power-cycle the NVMe controller (sensor 2 has been
   pinned at 88–89 °C through idle and boot — possibly a controller state a cold power-off would reset).
   Test: full shutdown + PSU off 30 s on the user's next visit.
2. **Environment/afternoon:** every post-degradation test has run in daytime; Saturday's fast arms included
   14:58–21:00 though. Test tonight: relaunch the same arm ~22:00 unchanged; fast-at-night ⇒ environmental.
3. **The drive's controller under co-activity** (throttled Kingston in the GPU-sandwich slot; identified
   physically today — the Crucial runs 33 °C cooler): T31's swap/A/B becomes the decisive experiment.
4. Platform-level (PCIe/NUMA topology under the engine): the A100 box (T15) answers by contrast.
Policy: attempt 2 runs guarded (automatic); no unguarded third; then hold until the 22:00 night test.
The runner's attempt 2 is the last daytime attempt; chain v15 (T29, T26) stays waiting behind T27's marker.

## 2026-08-31 20:40 — Post-cold-boot check-up (user: "be 100% sure"): one real defect found and fixed, two evidence corrections, machine clean

**Defect (ops, risk 8).** After the 16:43 cold boot the four guards came back on the `@reboot` cron, but the
keepers and samplers were **silently absent for four hours**: the bring-up used `pgrep -f tools/X || start`,
and `pgrep` matched its own backgrounded subshell (the pattern is in that subshell's argv), so every start was
skipped *while the check reported 1 for each*. Nothing was running, so no data was lost — but an arm would have
run unmonitored. This is the third appearance of the self-matching-pattern family (08-28 guards_up, 08-29 pkill
self-kill, today). Fixes: `scripts/keepers_up.sh` (anchored `^bash tools/x.sh` detection, and a report that is
**verified by effect** — each sampler's file must have been written in the last 120 s, else exit 1);
`tools/gpu_mem_trace.sh` (the GPU trace was an inline `bash -c` loop nothing could find or restart); both in the
`@reboot` cron beside `guards_up.sh`. Tests: `tests/test_keepers_up.py` (5). Also fixed: `tests/test_v4_tier.py`'s
hand-built fixture predated the adaptive gate and lacked `_load_rate`, so `get_finished_jobs` raised
AttributeError in the test and nowhere else (production sets it unconditionally in `__init__`, verified).

**Evidence corrections.**
1. The Kingston's "Temperature Sensor 2 = 89 °C" read **89 °C seconds after a full PSU-off power cycle** — it is a
   stuck sensor, not a temperature. Every earlier reading of it (including "the controller is pinned at its
   throttle point all weekend") is withdrawn; only the composite (43 °C at rest today) is meaningful. The T1
   throttle-time counter remains valid and still shows real throttling in Llama-2 arms.
2. `tools/host_canary.sh` is a **failed detector**: 3.58 GB/s (degraded, 6.6 d uptime) → 5.96 (after the warm
   reboot that fixed nothing) → 3.83 (after the cold boot). It moves opposite to the arms, so bulk pinned copies
   do not reproduce what the engine does. Not to be used as the reboot signal; the first arm's 1,200-milestone
   wait remains the only trustworthy indicator.

**Machine state after the cold boot:** preflight all-pass; both RTX 3090s idle and clear; no Xid / PCIe AER /
NVMe messages since boot; no D-state processes; Kingston 18% life used, Crucial 1%, zero media errors; `/` 1.5 TB
free after clearing 402 GB of stale tier files; fstrim of 439 GB took **15 s** (yesterday: 1,437 s under an
engine, 49 s idle) — the drive at rest is healthy and fast. Everything is idle and ready; no arm started, per the
user's instruction to confirm health first.

## 2026-09-01 00:50 — CODE A/B: our serving-path changes are EXONERATED; the old code is slower than HEAD on the same degraded machine

The suspicion was reasonable — every degraded Llama-2 arm falls after the T26 merge (08-30 12:10) and none before
it — so `scripts/code_ab_arm.sh` ran one no-gate arm with the three files that differ (`bounded_fs_tier.py`,
`rlkv_engine_ext.py`, `bench_client.py`) checked out at **e610477** (08-29 03:16, the HEAD under which six
consecutive fast arms ran). Everything else identical: same tier directory, workload, schedule, geometry,
cool-down, milestones.

| milestone | HEAD serving path (08-31 22:42, cold-booted machine) | e610477 serving path (09-01 00:00) |
|---|---|---|
| 600 | 3.33 | 6.80 |
| 1,200 | 9.35 | **19.93** |
| 1,800 | 14.94 → aborted | (stopped: answer obtained) |

**The old code is twice as slow as HEAD tonight.** Our weekend commits did not cause the degradation, and the
weekend's Llama-2 results need no re-checking on that account. Combined with tonight's HEAD arm (which collapsed
on a cold-booted, six-hours-idle machine at midnight from a 37 °C drive), the elimination table is now: not the
drive alone (3.0–3.8 GB/s sustained, twice), not raw GPU↔CPU copy bandwidth, not heat at onset, not memory/CPU
caps or stray tenants, not kernel-visible faults, not accumulated host state resettable by a warm reboot **or a
cold power cycle**, not the time of day, **and not our code**.

What remains untested: (a) the **root filesystem / the Kingston itself** — every arm's tier lives on
`data/ssd_tier` on `/` (ext4 on the Kingston, in the GPU-sandwich M.2 slot, churned for weeks); the same arm with
`RLKV_SSD_DIR=/mnt/tier/...` puts the tier on a different filesystem *and* a different drive (the Crucial, 33 °C
cooler, 1% life used) and separates them in one hour; (b) the platform itself (the A100 contrast, T15).

Two defects found and fixed while running this: `code_ab_arm.sh`'s restore used `git checkout -- $FILES`, which
restores from the index that `git checkout $REF -- $FILES` had just filled with the OLD versions — it would have
left the old serving path in the tree (the test had enforced the buggy form; both fixed, HEAD verified restored by
`git status --porcelain`). And a fourth self-kill (exit 144): a cleanup command that ran `tools/reap_engine.sh`
alongside process literals killed my own shell mid-way — the standing rule is to run the reap in a command whose
text contains none of the patterns it greps.

## 2026-09-01 02:05 — TIER-DIRECTORY A/B: the degradation is KINGSTON-SPECIFIC. The same arm on the Crucial is flat; both Kingston arms nearly triple

Three arms tonight, identical in everything but the named variable (same workload, schedule, geometry, no-gate
config, cool-down to ≤ 45 °C, same milestones):

| arm | 600 | 1,200 | 1,800 | 2,400 | shape |
|---|---|---|---|---|---|
| HEAD code, tier on the **Kingston** (22:42) | 3.33 | 9.35 | 14.94 | — | **+181% by 1,200; aborted** |
| e610477 code, tier on the **Kingston** (00:00) | 6.80 | 19.93 | — | — | **+193% by 1,200; stopped** |
| HEAD code, tier on the **Crucial** (01:00) | 11.83 | 12.77 | 12.27 | 11.94 | **+8% then declining — flat** |

The Crucial sits at its own historically higher level (the 08-28 drive A/B measured it at 13.5 s/lookup against
the Kingston's ~7 when both were healthy), but it does not degrade: the trajectory peaks at 1,200 and settles,
which is the shape every healthy arm has had (`gated_g11`: 4.90 6.04 5.66 5.60 5.47 5.34 5.11). The signature of
the degraded state — a monotonic climb past 12.8 within 1,200–1,800 requests — is **absent on a different drive
in the same machine, under the same engine, on the same night.**

That eliminates the last non-drive hypotheses. The full elimination table: not our serving-path code (e610477 ran
*slower* than HEAD tonight), not the drive-alone at small footprints (3.0–3.8 GB/s, three tests), not raw GPU↔CPU
copy bandwidth (3.6–6.0 GB/s under 12.5 GB/s of copies), not heat at onset (37 °C cold starts collapse anyway),
not memory or CPU caps, not stray tenants, not kernel-visible faults, not host state resettable by a warm reboot
**or** a cold power cycle, not the time of day, and now **not the host at all** — the same host serves the Crucial
arm perfectly. What is left is the Kingston itself: a 2.5-year-old consumer drive with **604 TB written**, 21,603
power-on hours, 18% of rated endurance consumed and 104 error-log entries, whose degradation is *progressive
within an arm* (which is why every short spot-check passed and every long arm failed).

Consequence for the substrate: the Crucial is **stable but slower** (≈12 vs the Kingston's healthy ≈6 s/lookup),
so moving the tier there is a usable free fix but is a substrate boundary — every banked number is Kingston-based
and key pairs would have to be re-run. The decisive remaining measurement is the 400 GB drive-alone replay
(running next), which repeats 08-29's identical 3.31 GB/s test on the Kingston at the footprint our arms actually
use.

## 2026-09-01 02:48 — ROOT CAUSE FOUND: the Kingston degrades at the tier's working footprint. Same drive, same 400 GB test, three days apart — the floor fell out

`tools/tier_replay.py`, 32 threads, 8 MB O_DIRECT create/read/unlink, **400 GB footprint** (the tier's own size),
40 min, drive alone, no GPU, no engine — byte-identical parameters to the 08-29 03:14 run.

| metric | 08-29 | 09-01 | change |
|---|---|---|---|
| mixed throughput, mean | 3.31 GB/s | **2.48 GB/s** | −25% |
| p25 (the floor) | 3.15 | **1.22** | **−61%** |
| p75 (the peak) | 3.67 | 3.86 | unchanged |
| read-op latency, mean | 74 ms | **242 ms** | **3.3×** |
| fast windows (≥ 1.3 GB/s) | 97% | 72% | |
| slow windows (≤ 1.0 GB/s) | 3% | **21%** | **7×** |

The peak is intact — the drive still bursts to 4.8 GB/s — but it now spends a fifth of its time in deep stalls
(0.22–0.34 GB/s, read latency to 1,061 ms), and the stalls recur every 60–90 s once the footprint is full
(the level-run string alternates F6–F11 with S1–S5 for the whole run). During the fill phase it is fast to
~230 GB and collapses the first time at ~300 GB. This is the textbook signature of a consumer SSD whose SLC
write cache can no longer keep ahead of folding/garbage collection at a full working set: bursts at cache
speed, then stalls while the controller relocates data. (The "FALSIFIER TRIPPED" line the analyser prints is
the old T22 v2 pre-registration about two *sustained* levels; it does not apply to this comparison.)

**Why this explains everything the host-side hypotheses could not.**
- *Progressive within an arm*: the tier's footprint grows through an arm; the stalls begin once it is full, and
  each stall leaves queue behind, so the lookup wait ratchets upward — exactly the monotonic climb (3.3 → 9.4 →
  14.9) that defines the degraded arms.
- *Invisible to every short test*: our 20–100 GB probes never reach the footprint where the stalls start
  (3.0–3.8 GB/s, all three of them, including tonight's).
- *Immune to reboots and cold power cycles*: it is the drive's internal state and fill level, not host state.
- *Independent of temperature*: 37 °C cold starts collapse the same way.
- *Absent on GQA arms*: Llama-3/Qwen write ~10× less and never reach the failing footprint — those pairs ran
  clean all weekend (T25 −0 ± 38, T28 −113 ± 17).
- *Absent on the Crucial*: tonight's identical arm on the other drive is flat (11.83 12.77 12.27 11.94).
- *Not our code*: e610477 ran **slower** than HEAD tonight on the Kingston.

**The drive:** KINGSTON SFYRD2000G (Fury Renegade 2 TB, consumer), **604 TB written**, 21,603 power-on hours
(2.5 years), 18% of rated endurance, 104 error-log entries, 28 unsafe shutdowns, 0 media errors. Our workload
writes ~5 TB per Llama-2 arm.

**Consequences.** (1) Every Llama-2 arm from 08-30 12:16 onward ran on a degrading substrate; all of them were
either aborted by the guard or stopped by hand, so **no banked number is contaminated** — the guard did its job.
(2) The weekend's banked results (T3, T4, T5, T6, T9, T11, T16, T20, T25, T28) predate or are unaffected by the
degradation; the GQA pairs are unaffected by construction. (3) The fix is a substrate change, and the options
are in `docs/notes/ssd_purchase_case.md`.

## 2026-09-01 12:10 — Idle does NOT repair the Kingston; and a nearly-new consumer drive is stable but only 1.2 GB/s. Neither consumer drive gives us a fast AND stable substrate

Two 40-minute drive-alone replays at the tier's real 400 GB footprint (no GPU, no engine, identical script):

| run | mean | p25 (floor) | p75 (peak) | fast ≥1.3 | slow ≤1.0 | read lat |
|---|---|---|---|---|---|---|
| Kingston 08-29 (healthy) | 3.31 | 3.15 | 3.67 | 97% | 3% | 74 ms |
| Kingston 09-01 02:06 (after 3 days of arms) | 2.48 | 1.22 | 3.86 | 72% | 21% | 242 ms |
| **Kingston 09-01 10:15 (after 7.5 h idle)** | **2.51** | **1.64** | 3.45 | 78% | 19% | 230 ms |
| **Crucial 09-01 10:55 (nearly new, 80 h)** | **1.21** | **1.21** | **1.27** | 3% | 7% | 211 ms |

**Test 1 — idle does not repair it.** After 7.5 hours idle the Kingston is 2.51/1.64/78% against last night's
2.48/1.22/72% — a marginal lift, nowhere near the 3.31/3.15/97% of 08-29. The free "schedule idle windows between
arms" fix is dead. (An earlier optimistic read of the live samples was wrong: the fast stretches were the early
windows; the stalls return periodically.)

**Test 2 — the Crucial is the mirror image: slow but immovable.** p25 1.21, p75 1.27 — the whole run sits inside a
0.06 GB/s band, with no bursts and no stalls. That is exactly why last night's Crucial *arm* was flat (11.83 12.77
12.27 11.94) while the Kingston's climbed: a steady 1.2 GB/s produces a steady wait; a drive that bursts to 3.5 and
stalls to 0.3 produces a ratcheting one. For pair-based experiments **stability matters more than mean throughput**,
which makes the Crucial usable today and the Kingston not.

**The conclusion for hardware.** Neither consumer drive now offers what the experiments need — *fast and stable*.
The Kingston averages 2.5 GB/s but with 19% of its time in deep stalls; the Crucial is rock-steady at 1.2 GB/s,
roughly a third of the Kingston's healthy 08-29 speed. A datacenter NVMe is specified for exactly this combination
(sustained write rates at any fill, real over-provisioning, DRAM-backed FTL), and it is the only option that
restores the 08-29 operating point rather than trading one deficiency for another.

Caveat recorded: the two drives are not perfectly matched — the Crucial is a 1 TB drive at 40% fill holding the same
400 GB footprint, the Kingston a 2 TB drive with far more free space. The qualitative contrast (bursty-with-stalls
vs flat) is unaffected by that.

Ops defect (fifth of its family): the monitor's wait loop `while pgrep -f 'tier_replay.py --dir /mnt/tier/...'`
matched **its own command line**, so it waited on itself and never reported; the replay had finished on time at
11:35 and was found idle at 12:07. Same root cause as the pkill self-kills: any pattern that appears in the text of
the command doing the matching will match that command. Rule extended in memory to pgrep wait loops.

## 2026-09-01 12:49 — Footprint test: there is NO usable tier size on the Kingston. The degradation is present at every footprint; size only modulates its severity

`scripts/footprint_cliff.sh` ran the tier's pattern alone (no GPU, no engine) at 200 GB with a pass bar of
mean ≥ 2.8 GB/s **and** < 8% deep stalls — i.e. near the 08-29 operating point, not merely "better than 400 GB".

| footprint (all 09-01, drive alone) | mean | p25 | fast ≥1.3 | **slow ≤1.0** |
|---|---|---|---|---|
| 20 GB (canary) | 3.83 | — | — | — |
| 100 GB | 3.03 | 2.72 | 87% | **9%** |
| 200 GB | 3.16 | 2.08 | 83% | **13%** |
| 400 GB | 2.48 / 2.51 | 1.22 / 1.64 | 72 / 78% | **19–21%** |
| *(400 GB on 08-29, healthy)* | *3.31* | *3.15* | *97%* | ***3%*** |

**200 GB FAILED** (13% stalls), so 300 and 350 were not run. The decisive comparison is the last row: on 08-29 the
drive did the **full 400 GB** with only 3% stall windows; today it cannot do even **100 GB** with less than 9%.
The stall regime is therefore present at every footprint we can use, growing with size (9% → 13% → 20%) — a
gradient, not a cliff. Shrinking the tier would buy a milder version of the same instability while costing a
substrate boundary (re-running every headline pair at a new block count). **The "use a smaller tier" fix is dead.**

Remaining options: (a) the Crucial as the working substrate — stable at a flat 1.21–1.27 GB/s, usable today;
(b) a clean power cycle (Thursday — the 08-31 one was a hard cut mid-run, journal shows no shutdown sequence);
(c) a full secure erase, which requires migrating the OS off the drive; (d) a datacenter NVMe. Only (d) restores
"fast and stable" permanently.

## 2026-09-01 13:40 — WRITE-DOSE AUDIT: it was not a cliff, and it was us. 172 TB in five days at 17.5 DWPD

The user pushed back on "it worked three days ago and then stopped": a wear story should be a ramp, not a
step. It is a ramp — the step was in the *arms*, not the drive. Nine days of `sar -d` telemetry
(`/var/log/sysstat/sa24…sa01`, 10-min samples) and the drive's own counters say so.

**1. The drive's slow regime is not new.** Fraction of busy samples (read+write > 300 MB/s) with await > 200 ms:

| day | 08-24 | 08-25 | 08-26 | 08-27 | 08-28 | 08-29 | 08-30 | 08-31 | 09-01 |
|---|---|---|---|---|---|---|---|---|---|
| slow > 200 ms | 48% | **0%** | 15% | 23% | 34% | 30% | 21% | 43% | 17% |
| mean MB/s | 777 | 844 | 941 | 1016 | 1006 | 1121 | 682 | 1087 | 1606 |

From the clean 08-25 the slow fraction climbs 0 → 15 → 23 → 34%. T19 (08-28 23:09) already reported this
("slow 55–70% of the time in every bin beyond 1 TB written since idle"). **The degradation was visible in
telemetry three days before it broke an arm.** No event separates 08-29 from 08-30.

**2. What changed was which side of the guard the arms fell on.** Llama-2 closed-loop wait trajectories:

| arm | date | 600 | 1200 | 1800 | 2400 | 3000 | 3600 | 4200 | shape |
|---|---|---|---|---|---|---|---|---|---|
| gated_g10 | 08-28 15:14 | 3.60 | 5.24 | 5.07 | 5.09 | 4.97 | 4.96 | 4.75 | settles |
| gated_g11 | 08-29 07:14 | 4.90 | 6.04 | 5.66 | 5.60 | 5.47 | 5.34 | 5.11 | settles |
| adaptive_g11 | 08-29 09:28 | 6.49 | 5.99 | 5.15 | 4.84 | 4.60 | 4.45 | 4.19 | settles |
| adaptive_g12 | 08-29 11:39 | 5.14 | 5.83 | 5.75 | 5.42 | 5.19 | 5.16 | 4.90 | settles |
| bandit_g12 | 08-29 13:50 | 2.90 | 4.26 | 5.24 | 4.72 | 4.45 | 4.16 | 3.80 | settles |
| adaptive_g13 | 08-29 19:06 | 3.79 | 6.54 | 5.87 | 5.39 | 5.08 | 4.81 | 4.60 | settles |
| **ttft_g13** | **08-29 21:17** | 4.01 | 5.17 | 5.93 | 6.41 | 6.65 | 6.41 | 5.95 | **last healthy arm** |
| adaptive_ps | 08-30 09:41 | 4.39 | 9.85 | 13.51 | 13.74 | 13.45 | 14.53 | 14.01 | climbs (*induced* power-saver, T16 — expected) |
| **adaptive_c1** | **08-31 00:01** | 3.38 | 7.97 | 11.49 | 12.58 | 13.11 | — | — | **first un-induced climb** |

The healthy signature is peak-then-settle; the degraded one climbs and never turns over. The last healthy
Llama-2 arm ended **08-29 23:05**; the first un-induced degraded arm began **08-31 00:01**.

**3. The dose. This is the finding.** Drive counters, two reference points:

* 08-27 16:45 (ledger §2026-08-27 16:45): **440 TB** written, 21,498 power-on h
* 09-01 13:35 (`nvme smart-log`): **612.53 TB** written, 21,616 power-on h

→ **172.5 TB written in 118 hours = 35 TB/day = 1.46 TB/h = 17.5 DWPD on a 2 TB drive.**
That is **71× the drive's own lifetime average rate** (0.0205 TB/h over its prior 2.45 years), and it added
**28% of every byte the drive has ever written, in 4.9 days.** Independent check: integrating `sar` wkB/s over
08-27→09-01 gives ~178 TB, consistent with the counter delta.

**We drained it.** Not age: a 2.5-year-old drive at 18% rated life should not collapse. The answer to
"too old, or did our experiments do it?" is now quantitative and it is the second one.

**4. Why idle and trim do not repair it.** A transient GC backlog would clear with rest; 7.5 h of idle moved
p25 from 1.22 to 1.64 GB/s and nothing else, and a trim of 439 GB in 15 s changed nothing. Persistent across
idle, trim, warm reboot and a hard power cut points at wear-lengthened program/erase times rather than a
recoverable queue. `percentage_used` (18%) is a warranty estimate against rated TBW, not a performance
guarantee, and it is not a useful predictor here.

**5. Consequence for the purchase — the memo's recommendation is necessary but NOT sufficient.**
At 35 TB/day the candidate drives last:

| drive | rated TBW | days at our current rate |
|---|---|---|
| Micron 7450 PRO 1.92 TB | 3,650 | **104** |
| Micron 7450 PRO 960 GB | 1,700 | 48 |
| Kingston KC3000 2 TB (the one that died) | 1,600 | 46 |

The 7450 PRO is specified for **1 DWPD**; we are asking for **17.5 DWPD**. A new drive buys ~3.5 months, not
years. **T21 (store admission — write less) is therefore promoted from "next-week queue" to a precondition of
the purchase**, and the purchase memo must say so, or we repeat this in December. The reason the tier writes
so much is that it stores every block and fetches few — the asymmetry T21 was written to fix.

Recorded because it changes the plan, not only the diagnosis.

## 2026-09-01 14:05 — T31 PRE-REGISTERED (before any arm): the gate pair on a second drive

Every closed-loop number in the deck was measured on one storage device, and we have just destroyed that
device. Risk 1 reads "slow substrate state … hardware axis pending"; its two vehicles were T15 (an A100 box,
unavailable) and T31 (a second drive). The Crucial P5 Plus at `/mnt/tier` is the second drive — a physically
different device (Micron controller, flat ~1.2 GB/s vs the Kingston's bursty 3.3, 2% worn vs 18%). The user's
instruction (09-01): use it where it helps claims and risks.

**The run.** `scripts/t31_drive_ab.sh` is `gate_pair_llama_v2.sh` with the tier moved and the guard re-scaled;
model, tier geometry, workload, concurrency, request count, same-state guard and pairing gate are verbatim
(pinned by `tests/test_t31_drive_ab.py`). Arms `belady_rec_cr` (always fetch) then `gated_cr` (fixed 256 MB).

**Reference:** the 08-28 17:08 Kingston pair, **+957 ± 96 ms** (t=10.0, n=4,800).

| | pre-registration |
|---|---|
| PRIMARY | the gate **pays** on the Crucial: gate value > 0 at t > 2 |
| DIRECTIONAL | it pays **more than +957 ms** — the gate removes the fetch tail, and a slower substrate lengthens that tail, so the same decision should be worth more |
| **FAIL A** | gate value ≤ 0 at t < −2 ⇒ **C7 is device-specific**; the closed-loop gate claim is restricted to one drive and the deck's headline changes |
| **FAIL B** | pays, but below +957 with non-overlapping intervals ⇒ the value is not tail-removal; C3/C7's mechanism needs restating |
| VOID | the gate must fire (banner + `gate_deferred` > 0), else the pair is an A/A' |

**Not claimed:** any absolute TTFT comparable to a banked Kingston number. The substrate boundary is recorded
in `data/system_events.json`; only the within-pair delta crosses it.

**Guard, re-registered with the rest.** The Crucial's measured Llama-2 band is 11.8–12.8 s/lookup (09-01 02:05
tierdir A/B: 11.83 12.77 12.27 11.94 — a healthy peak-then-settle shape). The Kingston's `ABS_LIMIT=12.8` would
abort a healthy Crucial arm about half the time, so it moves to **20** = 1.6 × a 12.5 reference, the same ratio
the Kingston guard used. `REL_LIMIT` stays 1.4 — it compares the arms to each other and needs no re-scaling.

**Known substrate difference, stated not hidden.** `/mnt/tier` is mounted `discard` (continuous TRIM); the
Kingston tier was on `/` without it. We are deliberately not changing a mount hours before an arm. T31
therefore tests portability to a second *substrate* (device + mount), which is what risk 1 asks. The 08-27
anomaly — `drift_d` showed 13.5 s/lookup on a fast-looking Crucial, with online discard on unlink the suspect —
is a limitation on the record; it pushes the Crucial slower, i.e. toward the predicted direction, so a positive
result is attributed to "a slower substrate", never to the device alone.

**Cost:** two arms ≈ 10 TB of the Crucial's 595 TB remaining rated life (~1.7%). The new write-budget keeper
(09-01, `tools/write_budget_keeper.sh`) watches both drives at a 10 TB/day budget for the first time.

## 2026-09-01 19:05 — T31 BANKED: the gate pays 3.1× MORE on a second drive — +2,932 ± 100 ms (t=29.4)

Pre-registered 14:05 (ledger above), run 14:15–19:05 on the Crucial P5 Plus at `/mnt/tier`, both arms
guarded, `scripts/t31_drive_ab.sh`. **Directional prediction MET.**

| | always fetch `belady_rec_cr` | gated `gated_cr` | Kingston 08-28 reference |
|---|---|---|---|
| TTFT mean | 8.870 s | **5.938 s** | 6.919 → **5.962** |
| p99 | 26.40 | 18.31 | 34.90 → 18.50 |
| throughput | 0.576 | 0.636 (**+10.4%**) | 0.647 → 0.626 (−3.4%) |
| lookup wait | 12.0 s | 6.5 s | 7.8 → 6.3 |
| **gate value** | | **+2,932 ± 100 ms, t=29.4, n=4,800** | **+957 ± 96, t=10.0** |

Phases +2,617 / +3,099 / +2,886 — consistent, not a fill artefact. Gate fired: banner 1, `gate_deferred=1154`.
Arm trajectories both flat: keep 11.84 12.65 12.47 11.80 11.97 11.72 11.40; gated 5.29 5.31 5.14 5.09 5.12
5.06 4.95. Neither approached the pre-registered guard of 20.

**The mechanism, and it is the interesting part.** The two *always-fetch* arms differ by 1.95 s (8.870 vs
6.919) — the substrate. The two *gated* arms differ by **0.024 s** (5.938 vs 5.962, 0.4%), and their p99s land
at 18.31 and 18.50. The gate caps in-flight fetch bytes at 256 MB, which bounds queue depth; deferred hits
become recomputes, which are GPU-bound and identical on both machines. **The gate converts a
substrate-dependent cost into a substrate-independent one** — it does not merely help more on a slow disk, it
normalises TTFT to the same floor. That is a stronger statement of C7 than we had, and it is now measured on
two physically different devices (Phison E18 vs Micron, 3.3 vs 1.2 GB/s, bursty vs flat).

Risk 1's hardware axis is **retired without the A100**. C3 and C7 now rest on two drives.

**Honest notes, all recorded before or at analysis time:**
1. When the first arm banked (16:36) I flagged that its p99 (26.40) was *lower* than the Kingston's (34.90),
   which undercut the tail-lengthening reasoning behind the directional prediction. The result came in
   anyway, by the other channel: the mean lookup wait was higher (12.0 vs 7.8), so each fetch cost more, and
   that dominated. The prediction was right; part of its stated reasoning was not.
2. The cool-down **timed out** before arm 2: arm 1 started at 45 °C, arm 2 at 50 °C after the full 1,200 s
   wait. Within the runner's design (it starts anyway), but the arms did not begin from identical thermal
   states. 50 °C is far below any throttle point on this drive.
3. `/mnt/tier` carries `discard`; the Kingston tier did not. T31 therefore tests portability to a second
   SUBSTRATE (device + mount), as pre-registered, not to the device alone.
4. Pairing: **WARN** — 11 PASS, traversal WARN 13.1 min (limit 30), code_version WARN "tree was dirty". The
   dirt was the two arms' own untracked result JSONs; no commit landed between the arms (deliberately), so
   both ran identical code at `63f8356`.

## 2026-09-01 19:20 — check 9's wait-neutrality premise was Kingston-specific; fixed with the safety half kept

check 9 FAILed this pair (1.84×) and the runner began re-running `belady_rec_cr` as `belady_rec_cr_r`, guarded
at 1.4× against a gated arm running 5.31 — an arm that **could not pass**, and would have burned ~5 h of GPU
across two aborts and one unguarded third attempt. Stopped by hand at 19:06; both arms intact, nothing
overwritten, GPU idle.

The check's own comment states its premise: the gate is "lookup-path-neutral … the gate defers LOADS after the
lookup (v9 keep 7.9 vs g9 gated 8.1, same state)". **That was measured on one drive.** On a slower substrate
in-flight bytes stay above the cap far longer, the gate defers far more (1,154 hits), and a deferred load never
enters the lookup-wait accounting — so the gate moved the wait 12.0 → 6.5.

Ratio alone cannot separate this from the 08-28 confound (15.6 vs 8.1, **1.93×** — nearly the same number),
because separating them needs each arm's expected band *for its substrate*, which `check_pairing` does not
have. The one discrimination physics allows: **a gate only defers loads, so it can only lower the gated arm's
wait, never raise it.** If the more restrictive arm is the faster one, the ratio is explained by the treatment
→ NOTE. If it is the slower one, deferral cannot explain it → judged as before. Cap sweeps rank by cap size;
A/A' pairs stay judged.

What covers the case this gives up: the runner's **per-arm same-state guard**, built on 08-28 in response to
that very confound and absent when check 9 was written. It judges every milestone against a per-substrate
absolute limit and a 1.4× relative limit, and an aborted arm never banks — strictly stronger than one
end-of-run ratio. 08-28's keep arm would abort at 1,200 today and never reach check 9.

8 tests (`tests/test_check_pairing_gate_substrate.py`) pin both halves, including the inverted case.

## 2026-09-01 19:25 — write-budget keeper: alerted on a projection, now alerts on volume

Fired at 14:34 on its first day: a 30-minute window during a healthy arm projected 62 TB/day and tripped a
10 TB/day budget, while the entire T31 pair spent **15.04 TB**. A monitor that shouts during every arm gets
ignored. The alert now triggers on the **actual volume written in the trailing 24 h**; the projected rate is
reported as context. The 14:34 alert is archived as `logs/WRITE_BUDGET_ALERT.false_09-01`.

Deferred deliberately until the pair's marker: any commit between arms changes the `code_version` stamp and
fails check 9 by the letter (08-29 precedent), and editing a running bash script can corrupt its execution.

Useful datum from the corrected reading: **one Llama-2 pair costs 15.04 TB** — 2.5% of the Crucial's remaining
595 TB, so roughly **39 more pairs** at today's write rate, before T21.

## 2026-09-01 20:05 — T21 PRE-REGISTERED (before any arm): store admission, the write-side decision

**Why now.** The tier stores every evicted block and fetches few of them (v9: 777k stores vs 129k
loads). That write volume is not a detail — it destroyed the Kingston: **172.5 TB in 4.9 days =
17.5 DWPD**, 71× the drive's own lifetime rate, while every reliability counter read healthy
(09-01 13:40). T21 is simultaneously (a) the mitigation that makes any drive survive this workload,
(b) the write-side twin of fetch-or-recompute — a per-block decision the controller can own, and
(c) risk 10's only task.

**The rule (hand rule first, per the plan's cheapest-first ordering).** `RLKV_STORE_ADMIT_SEEN=2`:
a key is stored only after the engine has asked for it at least twice. Sightings are counted in
`lookup()`, hit or miss — a miss is still demand — in a bounded LRU table
(`RLKV_STORE_ADMIT_TRACK=500000`). A block's first store follows the miss that caused it to be
computed, so an unreused block sits at exactly one sighting and is declined; a block asked for a
second time is kept. A declined store reports a failed `JobResult` upstream, the same path
backpressure already uses, so nothing wedges in vLLM's 'deferred' state. **Default is OFF (0).**
Prior art for the mechanism is Flashield/CacheLib (see [[flash-cache-admission-prior-art]]); our
angle is the recompute asymmetry, never the mechanism.

**Deliberately permissive:** ANY key in a store job reaching the threshold admits the whole run,
because dropping a needed block costs a recompute on the critical path while storing an unneeded one
costs a write. **The measured write saving is therefore a LOWER bound** on what a per-key rule
could achieve.

**The pair.** `scripts/t21_admission_pair.sh`, Llama-2-7B, conc 8, 4,800 requests each, on the
Crucial (`/mnt/tier/ssd_tier`), fetch gate fixed at 256 MB in BOTH arms. One variable differs:
`RLKV_STORE_ADMIT_SEEN`. Arms `storeall_t21` (control, 0) then `admit_t21` (treatment, 2). Both run
in the same session with the control beside the treatment — never against `gated_cr`, which banked
five hours earlier ([[control-runs-beside-treatment]]).

| | pre-registration |
|---|---|
| **PRIMARY** | **bytes written to the tier device fall ≥ 30%** across the arm (measured independently two ways: the tier's own `store_declined_admission_bytes`, and `/sys/block/nvme1n1/stat` write sectors over the arm's wall-clock window via the write-budget keeper) |
| **CONSTRAINT** | **TTFT does not rise**: the admission arm is within −150 ms of the control, i.e. not worse by more than 150 ms |
| **SECONDARY** | drive await falls, and the per-lookup wait does not rise (fewer writes ⇒ less contention on the read path) |
| **FAIL A** | TTFT rises by **> 300 ms at t > 2** ⇒ admission is not free; the write saving is paid for in latency and the rule needs the reuse signal, not a count |
| **FAIL B** | write reduction **< 10%** ⇒ the permissive any-key rule admits nearly everything; a per-key or rate-capped rule is required instead |
| **VOID** | the banner `STORE ADMISSION ACTIVE` absent, or `store_declined_admission == 0` ⇒ the arm is an A/A' |

**Guard, unchanged from T31 and pre-registered here:** `ABS_LIMIT=20` s/lookup (the Crucial's
measured Llama-2 band is 11.4–12.8), `REL_LIMIT=1.4`, milestones 600…4200, an aborted arm never
banks, two guarded attempts then one unguarded (which is stopped by hand, per the user's policy).

**Not claimed by this run:** any comparison against a Kingston-era number. Both arms are Crucial and
stamp it (`summary.provenance.tier`, added 09-01 19:30).

**Cost:** ~15 TB on the control arm, less on the treatment — about 2.5% of the Crucial's remaining
580 TB. Expected wall clock ~5 h.

## 2026-09-01 20:15 — T27 and T26 RE-REGISTERED for the Crucial; chain v16 queued behind T21

The user asked for the night to be filled ("no tasks after 2am"). **T30 is deliberately NOT in the
chain**: the zero-constant rule is unbuilt (it needs new serving-path code), and queueing an unbuilt
experiment only idles the GPU differently. The chain is **T21 → T27 → T26**, ~15 h, landing
mid-morning 09-02.

Both runners were Kingston-era and carried `ABS_LIMIT=12.8`, which would abort a healthy Crucial arm
roughly half the time — T31 read **12.77** at the 1,200 milestone and cleared the old limit by
0.03 s. New runners `scripts/t27_nogate_rule_crucial.sh` and `scripts/t26_cost_learner_crucial.sh`
are copies with the substrate **fixed** (not inherited from the Kingston-era drift A/B verdict),
`REF_WAIT=12.5`, `ABS_LIMIT=20`, `REL_LIMIT=1.4` unchanged, cool-down on field 4 (the tier drive),
and their own ports and locks. The originals are left untouched as the record of what produced the
banked Kingston arms.

**T27 — re-registered band, derived from measurement rather than guessed.** T27 measures
*no-gate − adaptive rule*. Its old band (+900..+1,500) came from the Kingston, where the fixed gate
was worth +957 and the adaptive rule added +241 on top. On the Crucial, T31 measured *no-gate −
fixed gate* = **+2,932 ± 100**. So

> T27 = T31 + (fixed gate − adaptive rule) = 2,932 + (−the rule's own advantage)

and the rule's advantage was +241 on the Kingston (T4) and **a tie in a slow state** (T16, −217 ± 171).
Re-registered: **+2,700 .. +3,500 ms at t > 5**. **FAIL CONDITION: < +2,000** ⇒ on this substrate the
adaptive rule actively hurts relative to the fixed gate, which would be a real result about the rule.

**T26 — pre-registration transfers UNCHANGED, and this is worth stating.** T26's registration is
*"not worse than the rule (≥ −100 ms); overrides pay (> 0 at t > 2); FAIL if worse by > 100 ms at
t > 3"*. Every term is a comparison against its own control in the same session, so it carries no
absolute level and is **substrate-independent by construction**. Only the guard needed re-scaling.
That is the general lesson from this week: a pre-registration stated as a within-pair comparison
survives a substrate change; one stated as an absolute band does not.

**Chain v16 (`scripts/chain_v16.sh`, 11 tests).** Two rules encoded, both learned the hard way:
(1) it waits on **marker lines in logs**, never on a runner's process name — the fifth self-match on
09-01 was a wait loop that matched its own command line and sat for 30 minutes after the work had
finished; the only `pgrep` in the file is the bracketed engine check. (2) Each step **clears the tier
and re-verifies the substrate itself** rather than trusting the handover — the 402 GB left by T31 is
exactly what blocked T21's first launch at 19:46 (its free-space guard refused, correctly). A
`logs/CHAIN_HOLD` marker stops it; every wait has a 12 h timeout that leaves the GPU idle rather
than hanging.

**Commits are held until T21's marker**: a commit between two arms changes the `code_version` stamp
and fails the pair by the letter (08-29 precedent, the bandit pair). The chain runs uncommitted and
everything lands in one commit after T21 banks.

## 2026-09-01 21:35 — Crucial health tracking from day one (user: "I'm wondering how long Crucial can survive")

The Kingston gave two warnings before it aborted an arm and we read neither as a trend at the time.
`tools/drive_health.py` (7 tests) computes both, for any device, against the Kingston's measured
decline curve.

**Signal 1 — slow-sample fraction** (`sar -d`, busy = read+write > 300 MB/s, slow = await > 200 ms):

| | 08-24 | 08-25 | 08-26 | 08-27 | 08-28 | 08-29 | 08-30 | 08-31 | 09-01 |
|---|---|---|---|---|---|---|---|---|---|
| Kingston | 48% | **0%** | 15% | 23% | 34% | 30% | 21% | 43% | 17% |
| **Crucial** | — | — | — | 0% (n=4) | — | — | — | — | **2%** (n=56, mean 2,865 MB/s) |

First real data point for the Crucial: **2% of busy samples slow, after 19.78 TB written today** —
one full Llama-2 pair. The Kingston's *best* day was 0% and it was at 15% the next day.

**Signal 2 — arm slope.** Every Crucial arm so far settles: `belady_rec_cr` (11.84→11.40),
`gated_cr` (5.29→4.95), `storeall_t21` (4.67→5.05, running). The tool correctly flags the four arms
that actually degraded (`adaptive_c1`, `llama2_nogate_n1`, `adaptive_ps`) **and `llama3_adaptive_n1`**
— T25's treatment arm, whose 1.76→2.59 climb never approached the 6.0 GQA guard and so banked with
the degraded shape. That is the caveat T25 must carry beside its number (its bias runs *against* the
claim, so the "no harm on GQA" conclusion is conservative; see 09-01 20:xx analysis).

**Too early to answer "how long".** One day of Crucial data against nine of Kingston. What is now in
place is the instrument: two independent signals, a reference curve, and a classifier tested on the
real trajectories. The tool is run as part of each hourly check from here.

**Read the trend, never the level** — the Crucial is *slower* than the Kingston and healthy; a test
pins that a high-but-flat trajectory must never be flagged.

## 2026-09-02 00:23 — T21 BANKED: store admission halves the writes AND is 227 ms FASTER

Pre-registered 09-01 20:05 before any arm. Both arms on the Crucial, fetch gate fixed at 256 MB in
both, one variable: `RLKV_STORE_ADMIT_SEEN`. **Primary met, constraint met and exceeded.**

| | `storeall_t21` (control) | `admit_t21` (reuse-gated) |
|---|---|---|
| TTFT mean | 5.893 s | **5.666 s** |
| p50 | 4.62 | 4.51 |
| p99 | 18.07 | **14.32** |
| throughput | 0.641 | **0.670 (+4.5%)** |
| lookup wait | 6.47 s/lookup | **5.22** |
| stores | 1,156,202 | 698,888 |
| evict_bytes | 7.43 TB | 3.29 TB |
| duration | 125 min | 119 min |

**ADMISSION COST: +227 ± 58 ms, t = +3.9, n = 4,800** — positive means admission is *faster*.
Phases −124 (fill) / +317 / +247: it costs a little while the tier is filling and pays thereafter.

**PRIMARY MET — measured independently of the feature.** The pre-registration deliberately used the
kernel's own counters (`/sys/block/nvme1n1/stat` via `logs/write_budget.csv`) over each arm's wall
window, not the tier's self-report:

> store-all **7.59 TB** → admission **3.69 TB** = **51.4% fewer device bytes written**

against a ≥ 30% target. The tier's own count (7,348 jobs declined, 5.66 TB) is consistent in
direction and larger in magnitude, which is why the device measurement was the pre-registered one.

**CONSTRAINT MET, and better than "not worse".** The registration asked only that TTFT not rise
(within −150 ms). It fell by 227 ms, p99 fell 18.07 → 14.32, throughput rose 4.5%, and the
per-lookup wait fell 6.47 → 5.22. **FAIL A** (TTFT +300 ms at t>2) and **FAIL B** (< 10% saving) both
not met.

**Why faster, not merely cheaper.** Writing half as much removes write contention from the read
path, so the loads that do happen are quicker. This is the same mechanism as C3 read from the other
side: the MHA cost lives in the tier's service latency, and write volume is one of the things that
sets it. **Risk 10's mitigation is not a tax — it is a second win.**

**Arm shapes, and a limitation of `drive_health` this pair exposed.** Control 4.67 5.25 5.02 4.98
5.05 5.04 5.00 (peak-then-settle). Treatment 2.33 3.07 3.20 3.35 3.44 3.46 3.53 — **monotone, which
the classifier flags as the degraded shape.** It is not: admission stores less, so the tier is still
filling at 4,200 requests and hits keep rising with it. **"Substrate degrading" and "tier still
filling because we store less" produce the same monotone trajectory**, and the classifier cannot
separate them from the wait alone — it needs the store rate as context. Recorded, not fixed tonight.
Evidence it was the benign case: the control ran flat on the same drive two hours earlier, and the
Crucial sits at 2% slow samples against the Kingston's 17% on the same date.

**Pairing: WARN** — traversal PASS (5.3 min), age_gap PASS (2.5 h), substrate WARN 1.24×,
`code_version` WARN (dirty tree = the arms' own result files), and **`one_variable: configs
identical — is this an A/A pair?`**, which was a real defect, below.

## 2026-09-02 00:35 — THIRD unstamped-variable incident; the invariant is now a test, not a habit

The pairing gate could not see T21's treatment: `RLKV_STORE_ADMIT_SEEN` was never added to
`provenance.stamp()`'s key list when the feature was built earlier that evening, so both arms
stamped identical configs and check 9's `one_variable` asked whether a pair that declined 7,348
store jobs was an A/A.

This is the **third** occurrence of one defect:

| | variable | consequence |
|---|---|---|
| 08-29 | gate MODE vars | the adaptive pair read as an A/A |
| 09-01 | `RLKV_SSD_DIR` | Kingston and Crucial arms carried identical provenance |
| **09-02** | `RLKV_STORE_ADMIT_*` | T21's treatment invisible to the pairing gate |

Each time the *arm* was fine — verify-by-effect (banner + counters) caught what provenance missed —
and each time the fix was "remember to add it next time". That has now failed three times.

A scan showed **six** unstamped tier variables, not two, including `RLKV_SYNC_LOOKUP`, which
switches the entire lookup protocol. All six are stamped now, and
`tests/test_provenance_covers_tier.py` enforces the invariant mechanically: it parses every
`os.environ[...]("RLKV_*")` out of `bounded_fs_tier.py` and asserts each appears in the stamp list.
An exemption requires adding to an explicit set with a written reason, and a test asserts that set
is empty. A further test guards against the scanner matching nothing and passing vacuously.

**A variable the tier reads but does not stamp is a treatment the pairing gate is blind to.**

## 2026-09-02 00:30 — T27 STOPPED before its first engine: two defects in a generated runner

Chain v16 started T27 at 00:23. Four minutes in it had written **no log**, which is wrong — its first
action is a log line. Stopped it (and the chain) at 00:28, before any engine started, so the cost was
zero. Two defects, and the second is the serious one.

**(1) LOG and LOCK kept the originals' variable-based names.** The generator's regex matched literal
paths only, and the source uses `LOG=logs/nogate_adaptive_${M}_chain.log`. So T27 wrote the
**Kingston-era** log while chain v16 waited on `t27_nogate_rule_crucial_chain.log` — a file that would
never exist. The chain would have hung for its full 12 h timeout and never run T26. It also
**truncated** (`: > $LOG`) the Kingston log holding the 08-31 aborted-attempt record; the substance
survives in this ledger's 08-31 09:26 entry.

**(2) The guard was still the Kingston's.** The runner logged `abs_limit=12.8`. `ABS_LIMIT=20` was set
at line 41, but the per-model `case` at line 48 re-set it to **12.8** for llama2, thirty lines below
and silently. T27 would have judged Crucial arms against the Kingston's limit — **the exact
false-abort trap the re-registration existed to prevent** (T31 read 12.77 at the 1,200 milestone,
clearing the old limit by 0.03 s). Every arm would have aborted around half the time, all night.

**Why the existing tests missed it.** `test_chain_v16.py` checked the chain's step paths; nothing
checked that a runner *writes* the log the chain *waits on*. And the guard assertion was textual —
the text said `ABS_LIMIT=20` and was correct; only the *evaluated* value was wrong.

`tests/test_crucial_runners.py` (8 tests) now pins both, and reads the **effective** value by
executing the runner's assignment block rather than searching its text. Also pinned: the Kingston
originals still evaluate to 12.8, and no chained runner uses a `${VAR}` in its log path.

**Third defect found while fixing: a stale lock.** The hand-stopped runner left
`logs/.nogate_adaptive_llama2.lock`; the relaunch would have hit `mkdir "$LOCK"` failing and exited
**0** as a "duplicate" — indistinguishable from success. `chain_v16.sh` now clears a stale lock before
each step, but **only when no process is running that script** (a lock with a live owner stays), with
a test.

**Fourth, in my own test harness.** `tests/test_engine_start_watchdog.py` wrote to the production
`logs/ARM_ALERT`, and a stale monitor reported `ENGINE_WEDGED ... port=50231 age=1s` — an ephemeral
test port on a one-second-old process. It read like a real incident for a minute. The production
watchdog had never fired (its log has zero WEDGED entries). The flag path is now `ENGINE_WD_FLAG`,
the test uses a temp file, and a test asserts the production path is not hardcoded. **A guard its own
test can forge is a guard you stop trusting.**

Nothing banked, nothing contaminated, GPU idle throughout. Relaunching the chain from T27.


## 2026-09-02 17:45 — T33 LAUNCHED: fixed 256 MB constant vs the adaptive rule, one session, Crucial

The advisor's "something smarter than a 256 MB constant", asked directly. T27 (no-gate minus adaptive,
+2,721 ± 100) and T31 (no-gate minus fixed, +2,932 ± 100) put the rule ~211 ms behind the constant, but
across two pairs on two nights. This pair puts both gates in one session, same-state guarded, with
`RLKV_FETCH_GATE_MODE` the only variable: `fixed_c3` (control, first) vs `adaptive_c3` (treatment,
second). Runner `scripts/t33_fixed_adaptive_crucial.sh` is derived line-for-line from the reviewed
T26 runner (asserted replacements, not a regenerated copy); the effective guard is 20, the tier is
exported, the cool-down resolves the Crucial's own 48 °C floor, the preflight runs before each engine.

**Pre-registered before any arm ran** (header of the runner): prior V = −211 ± 141; TIE if |V| ≤ 100 or
|t| < 2 — and a tie is the proof the advisor asked for, not a failure; CONSTANT WINS if V < −100 at
t < −3; ADAPTIVE WINS if V > +100 at t > 3; VOID if the fixed arm shows the adaptive banner, the adaptive
arm's cap never moves, or either gate never defers. Tests: `tests/test_t33_fixed_adaptive_crucial.py`
(12). `tests/test_crucial_runners.py`'s effective-value extractor now understands `export VAR=` — it had
read every T39-exported runner as having no tier, a red test that nobody had re-run.
