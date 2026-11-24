# T152 -- prefetch during the wait, pilot 2: the three levers (registered 2026-10-11 23:15, before any arm ran)

The user, 10-11 22:30: start the three follow-ups now and queue them after T99. This is the second; it runs after T151.

## Why

T150 (results/notes/t150_result_2026-10-11.md) REFUTED the blind prefetch: at the busy load the rule + prefetch was +620 and
+664 ms per request slower than never-load, +7.4 s overloaded, while the rule alone tied never-load four of four. What the
prefetch did: 225-296 GB moved per arm, the device read 444-597 GB against 1.7-21 GB in the rule arm beside it, only 24-26 %
(busy) and 45 % (overloaded) of the prefetched requests reached admission CPU-resident, 117-274 promotions went stale, and the
wait in line grew (5.03 -> 5.65 s busy, 39.8 -> 46.8 s overloaded). The lookup fits inside the wait (11-20 ms against 5 s); the
LOAD inside it was not priced. T150's note named three levers; this pilot builds them.

## The levers (`lmcache_hook/rlkv_prefetch.py`, `RLKV_PREFETCH_LEVERS=1`; unset = T150 exactly)

* **(a) Fit to the predicted wait.** At arrival the scheduler predicts the request's wait by Little's law: the requests ahead of
  it plus one, over its own admission rate in the last 60 s (a wrap of `Scheduler.schedule` counts `scheduled_new_reqs`). No rate
  yet (fewer than 8 admissions in the window): no lookup. The prediction travels in the lookup id (`rlkvpf:<rid>|w=<ms>`). The
  worker promotes only the PREFIX of the hit's disk chunks whose transfer fits 0.8 of that wait, priced as the rule prices a load:
  the drive's finished-load wait W_S plus bytes over the per-read rate R_S (rlkv_sched_rule's own measurements, same process).
* **(b) Budget by the drive's queue.** The promotions already queued or in flight are part of the drive's queue: their bytes
  over R_S are charged to the new request's fit before its own, so the prefetch never plans more drive time than the waits it
  rides on.
* **(c) Admission order, in parallel.** A deadline queue (arrival + predicted wait) served by two promoter threads; at dequeue a
  request whose deadline can no longer be met is trimmed to what still fits or skipped, and a request admitted before its turn is
  dropped (stale) instead of read for nothing. Parallel promoters reserve the pinned budget under one allocation lock.

Measured as it runs: the predictor's error at admission (predicted against actual wait, every prefetched request), the hits
weighed, the ones that did not fit, were trimmed or came too late, the backlog's maximum.

## Design

`scripts/t152_prefetch_levers.sh`: T150's runner verbatim in its machinery (the test diffs it), the treatment arm `lv` in place of
`lp`. Llama-2-7B, TP=2 on two RTX 3090s; per session six arms: never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192), the rule (T118's arm)
and the rule + the levers' prefetch, at the busy load (stoch_a, bursts of up to 8 offered) and the overloaded load (stoch_a_w32, up to
32); B=4, 1,000 requests per arm, hiloc4800L, the CPU tier 24 GB per rank in every arm, the disk tier on, the page-cache evictor on
(every load read from the device). Two sessions: r1 (cells forward) and r2 (cells reverse), names checked unused on this drive.

## Registered verdict (`tools/t152_analysis.py lm_r1 lm_r2`)

d = mean TTFT(rule + levers) - mean TTFT(never-load), ms, at the busy load, per session.

* **CONFIRMS "prefetch during the wait, fitted to the wait, beats the best fixed policy on Llama-2 at the busy load"**: d < -300 ms
  in every valid session (two at least).
* **REFUTES**: d >= -300 ms in every valid session.
* INCONCLUSIVE otherwise.

The bar is T150's, unchanged, so the two pilots read on one scale. Reported beside it, not judged: the overloaded load; the rule +
levers against the rule alone; P50 and P95; the per-request differences joined by request id; the levers' counters and the wait
predictor's error.

VALID per session: T150's validity with the treatment family lv (the rule's validity, the prefetch banner and its three counters,
errors under 5 % of arrivals, no prefetch line in a control, never-load reading K=8192 and loading nothing) AND each lv arm carries
the levers banner, fed its admission rate (pf_admits_seen > 0) and weighed at least one hit (pf_fit_checked > 0).

## What could still make it lose, written before the run

* The rule prices the CPU hop at the copy rate it measures (or the host-to-GPU link rate when it has none), not at T149's measured
  cost of a CPU-resident hit under load (Llama-2: 109-145 us/token busy, 472-582 overloaded, the latter SLOWER than recompute). A
  prefetched hit the rule then loads may cost more than recomputing it, above all under overload. The levers do not touch the rule;
  this is the price term's business (T153). The breakdown that shows it: the TTFT of prefetched requests the rule loaded against
  those it recomputed, reported per arm. On T150's arms (`tools/t152_analysis.py`'s breakdown run on them, 10-11 23:00; NOT a
  controlled comparison -- the rule chose which to load):

  | T150 arm | prefetched requests the rule loaded | prefetched requests it recomputed |
  |---|---|---|
  | h1, busy | 11,318 ms (129) | 9,648 ms (273) |
  | h2, busy | 11,384 ms (132) | 9,684 ms (281) |
  | h1, overloaded | 52,047 ms (302) | 54,364 ms (208) |
  | h2, overloaded | 52,883 ms (287) | 53,618 ms (247) |

  At the busy load the requests the rule loaded were 1.7 s slower in both sessions.
* Little's law assumes a steady admission rate; under bursts the predictor errs, and its measured error is reported.

## Order on the engine

The launcher (`scripts/gated_t152_launch.sh`) waits for "=== T151 FINISHED", merges this branch with its tests on the merged tree,
runs the chain gate, then r1 and r2. T153 (the price term) is chained on "=== T152 FINISHED".
