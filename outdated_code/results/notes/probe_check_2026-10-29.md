# The probe check: why every fix at once slipped on the Llama-2 trace (2026-10-29, off-engine)

The user, 10-29: "yes, start the probe check". T201 (every fix on, the probe too) put the rule +375 / +388 ms behind never-load on the
Llama-2 trace row; T194 (the CPU-part fix alone, no probe) +127 / +227 and T204 (every fix but the probe) +222 / +65. T204 showed the
probe settings are the cause; this check reads the six rule arms' own logs for HOW. `tools/probe_check_1029.py` (tested in
`tests/test_probe_check_1029.py`) prints both tables below. No engine ran.

## 1. What the rule decided, and what its reads did

| run | whole loads / recomputed / CPU part / probes | a probe's read | whole loads, priced / realized | the fixed cost on decision lines | the workers at the end: fits / rejects, fixed cost held, held drive rate | median held rate at whole loads |
|---|---|---|---|---|---|---|
| T194 t3 | 60 / 187 / 4 / 0 | -- | 1,310 / 931 ms | -- (no read fix) | --, --, 1,421-1,427 MB/s | 1,629 MB/s |
| T194 u3 | 56 / 191 / 4 / 0 | -- | 1,304 / 984 ms | -- | --, --, 1,842-1,882 MB/s | 1,609 MB/s |
| T201 v5 | 98 / 103 / 3 / 36 | 216 ms, 0.58 GB/s | 1,026 / 1,057 ms | 189 ms on 73 lines | 5-6 / 117-118, 189 ms, **9,226-9,304 MB/s** | 1,950 MB/s |
| T201 w5 | 103 / 106 / 2 / 36 | 207 ms, 0.60 GB/s | 1,113 / 1,262 ms | 192 ms on 133 lines | 7-8 / 120-121, 192-199 ms, **7,484-7,635 MB/s** | 3,493 MB/s |
| T204 t6 | 54 / 194 / 3 / 0 | -- | 1,608 / 1,128 ms | 0 on every line | 0 / 43, 0 ms, 1,505-1,526 MB/s | 1,478 MB/s |
| T204 u6 | 52 / 195 / 4 / 0 | -- | 1,017 / 1,062 ms | 71 ms on 239 lines | 15 / 26, 163-166 ms, 1,788-1,911 MB/s | 1,820 MB/s |

(A probe's read: LMCache's Retrieved line for that request, the two ranks' bytes over the slower rank's time. The drive's sequential
read is about 3 GB/s a rank.)

**The mechanism.** A probe reads ONE disk chunk (128 MB, 64 MB a rank) in about 210 ms -- mostly fixed cost. With the probe on, the read
fix's window holds these small reads beside the whole loads' large ones, the sizes span enough for the fit to run, and the fit settles on
a fixed cost of 189-199 ms, just under its 0.2 s cap. Every later read's rate is then taken net of that fixed cost (capped at 90 % of the
read): a 210 ms probe counts as a ~20 ms read, ten times its measured rate. The held drive rate climbs to 7.5-9.3 GB/s a rank by the end
of the arm, two to three times what the drive can deliver, and the rule loads twice as many hits whole (98-103 against 52-60). Without the
probe there are no small reads: T204 t6 never fits (0 ms), u6 fits 71 ms and the held rate stays at 1.8-1.9 GB/s.

**Correction to T201's note:** it said "T195's fixed cost added nothing there (0 ms on every decision line)". Wrong -- 73 and 133 of
T201's decision lines carried 178-199 ms; the fixed cost is how the probe raised the rate.

## 2. Where the cost lands (per request: the rule arm minus the same session's never-load arm, same requests, same arrivals)

| run | loaded whole | recomputed / CPU part | probe | no hit beyond the GPU | every request |
|---|---|---|---|---|---|
| T194 t3 | +762 ms (n 60) | +170 (n 191) | -- | +90 (n 1,247) | +127 |
| T194 u3 | +787 (n 56) | +303 (n 195) | -- | +191 (n 1,247) | +227 |
| T201 v5 | +907 (n 98) | +668 (n 106) | +276 (n 36) | +311 (n 1,258) | +375 |
| T201 w5 | +992 (n 103) | +484 (n 108) | +620 (n 36) | +324 (n 1,251) | +388 |
| T204 t6 | +819 (n 54) | +238 (n 197) | -- | +193 (n 1,247) | +222 |
| T204 u6 | +782 (n 52) | +41 (n 199) | -- | +39 (n 1,246) | +65 |

* **The others pay.** The 1,250 requests with no hit beyond the GPU -- the rule decided nothing for them -- are +311 / +324 ms behind
  never-load in T201, against +39 to +193 without the probe: the extra whole loads hold the engine (LMCache 0.5.4's load at admission
  blocks it) and every request queued behind them waits. Most of T201's slip is here (1,250 requests x ~0.2 s).
* **The loaded requests do not gain either.** In all six runs the requests the rule loaded whole are 0.76-0.99 s slower than the same
  requests under never-load, against 0.04-0.67 s for the ones it recomputed -- although their own read beat the priced recompute (the
  realized load plus the leftover recompute is below p_us x the hit's tokens for 70-86 % of them). Caveat: the loaded hits are larger
  (3,800-4,500 tokens beyond the GPU, against 1,800-2,700 recomputed), so part of the gap is size. The likely reading: on this row a
  whole load does not pay end to end, because what it costs the engine (the blocked steps) is not in its price. The rule still ties
  never-load because it loads few (52-60 of 1,500 requests); twice as many, as in T201, pushes it past the bar.

## What it means

* T201's slip is a read-fix artifact the probe triggers on this row: a fixed cost fitted largely from the probe's one-chunk reads and then
  taken off every read inflates the held rate. It is not the probe's own cost (36 probes x ~0.2 s).
* Candidate fix (not registered): fit the fixed cost on whole loads only (T195 derived it that way: "a fit over the quiet drive's whole
  loads reads 59-63 ms + bytes / 3 GB/s a rank and predicts the probes at 65-69 ms") and take the probe's read net of THAT. On this row the
  probe's reads would then count as slow and the rule would load less; on Llama-3 with another job writing, T195's case, the quiet
  drive's whole loads still set the fixed cost. A run would test both cells.
* The second table names a larger question for after the meeting: the load's price leaves out the engine time a blocking load takes from
  the requests behind it (the appendix's "price for the others", P3).
