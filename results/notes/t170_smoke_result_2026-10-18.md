# T170's smoke: the measured defer on the real engine (2026-10-18) -- s0 read FAILS on log noise; after the fix the re-run (s1) reads WORKS

Registration: `docs/notes/t170_measured_defer_2026-10-17.md` (on t170-defer, before any arm ran). Branch t170-defer merged by its
launcher at T173's marker (d44eecb; the task's tests green on the merged tree, 06:57-07:01); gate green (3,835 tests, 07:29); the
defer's preflight PASSED (its banner, the read-batch banner, INERT without the preload). One arm, `lm_s0ld_s8b4`: Llama-2-7B TP=2,
the busy load, B = 4, hiloc4800L, 400 requests, disk on, the page cache evicted, the CPU tier 24 GB per rank, our copy; the rule +
T150's preload read 2 chunks at a time and stopped at admission + the measured defer. 07:55 - 08:09. **No verdict on the
treatment; its TTFT is compared with nothing.**

## What the registered reader says -- `tools/t170_smoke.py lm_s0`

| check | read | |
|---|---|---|
| every banner (rule, preload, read batches with the stop, the defer in measured mode, the copy fix) | 5 lines each | PASS |
| every request answered | 400 of 400, 0 errors | PASS |
| the defer consulted and deferring | 183 prefetched decisions; **20 requests deferred** | PASS |
| every deferral ended | endings: none 39, ready 8, bar 124, cap 12 | PASS |
| preloads stopped at admission | 119 | PASS |
| no error line | `RLKV-DEFER failed` 0, `promote failed` 0; **`Traceback` x 10** | **FAIL** |

**SMOKE: FAILS** -- on the last check alone. The effect gate PASSED at 300 and at 432 requests; the arm verdict PASSED.

## The ten tracebacks: none in the defer's path

- 5: the stats printers (the rule's, the preload's, and the defer's own) printing to an already-closed stdout -- one set in a
  short-lived helper process at start-up, one set at shutdown (`ValueError: I/O operation on closed file`);
- 3: vLLM's own (its usage-stats thread in a worker; import warnings);
- 1: vLLM's `EngineDeadError` at 08:08:27, the runner's SIGTERM teardown, after the client had exited 0 at 08:08:22.

T165's valid prefetch arm `lm_a5lf_s8b4` carries 7 of the same kinds. The reader's check counts every `Traceback`, not the ones on
the defer's path: it was too broad for this log. Kept as registered and reported; the fix is to the printers (catch a closed
stdout), not to the bar.

## What the defer did (reported, not judged)

- Deferral is rare: 20 of 183 prefetched admissions. 124 ended at the bar (recomputing or loading the rest now was cheaper than
  waiting for the preload) and 39 found the preload finished or never queued.
- **Each deferred request was deferred exactly once** (20 lines read `defers=1`): vLLM asks again only when a slot frees, at B = 4
  seconds later, so one deferral lasts until the next free slot -- mean 2,253 ms, longest 6,562 ms. Then 8 found their preload
  finished (ready) and 12 had passed the cap (the deferral had cost more than recomputing would have at the first deferral).
- Mean TTFT 8,317 ms (reported only).

## For the pilot (after the 10-26 meeting)

The defer works on the engine: it is consulted at every prefetched admission, it defers, every deferral ends, and the stop at
admission fires (119). Two things to settle before the pilot is registered: (1) the printers' closed-stdout noise (a small fix in
three modules, with a test); (2) the deferral's granularity is a slot turnover, not a scheduler step -- with 12 of 20 deferrals
ending at the cap, the cap and the bar should be judged at that granularity, which the pilot's two prior-art arms (SGLang's
timeout and its best_effort stop) share.

## The re-run (session s1, 10-18 11:44 - 11:58), after the printers' fix and the reader's amendment -- SMOKE: WORKS

Launcher `scripts/gated_t170b_launch.sh` (gate green 11:17, 3,835 tests; the defer's preflight PASSED). Arm `lm_s1ld_s8b4`, the same
design as s0. Effect gate PASS at 300 and 432 requests; every check of the amended reader passes.

| check | read | |
|---|---|---|
| every banner | present | PASS |
| every request answered | 400 of 400 | PASS |
| the defer consulted and deferring | 185 prefetched decisions; **32 requests deferred** (41 deferred attempts over the arm) | PASS |
| every deferral ended | endings: none 34, ready 5, bar 121, cap 25 | PASS |
| preloads stopped at admission | 132 | PASS |
| no error line; no traceback through our code | `RLKV-DEFER failed` 0, `promote failed` 0; tracebacks: **ours 0**, vLLM's own 4 (reported) | PASS |

**SMOKE: WORKS.** Deferrals: mean 2,676 ms, longest 11,554 ms; this time some requests were deferred more than once. Mean TTFT
8,537 ms (reported only). The printers' fix removed every traceback of ours; vLLM's own four (its usage-stats thread, two import
warnings, the SIGTERM teardown's EngineDeadError) remain, as in every arm. No verdict on the treatment: the five-arm pilot waits
for the 10-26 meeting.
