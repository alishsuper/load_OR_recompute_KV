# T170: the measured defer -- when to admit a request whose preload has not finished (registered 2026-10-17, before any arm ran)

## Why

Prof. Du's suggestion at the 10-09 meeting, in the user's note: "waiting queue -> do preload". T150 built it (a request's SSD hit
is moved into the CPU tier at arrival while it waits), and T165 / T169 measured it. T171 / T172 (off-GPU, on T165's and T169's
arms) found where it loses on Llama-2:
- a preload that finishes before admission hides 91 % of the load (59-62 against 653-677 us per hit token);
- a request admitted while its preload is unfinished pays 844-848 us per token, 1.4x a load with no preload, because its own load
  and the unfinished preload read the same hit at once;
- T171's upper bound on what admitting a ready request in its place could save: 484 / 518 ms on Llama-2 (gate OPEN), 4 / 3 ms on
  Qwen2.5 (CLOSED).

Not admitting such a request is OUR extension, not Prof. Du's suggestion. Prior art does it with constants: SGLang HiCache skips a
request whose prefetch is in flight (`docs/analysis/reference_notes/sglang-hicache.md`). Its stop policies are best_effort
(terminate the prefetch when the request is due), wait_complete, and the default timeout:
min(30, 2.0 + 0.1 x tokens / 1024) seconds since the prefetch started -- a stopwatch against a constant. Ours: decide from the
same in-run measurements the rule already reads.

The user, 10-17: "1. yes" -- build it and smoke-test it before the 10-26 meeting; the two-session pilot waits for the professors.

## The mechanism (lmcache_hook/rlkv_defer.py; RLKV_PREFETCH_DEFER=measured | timeout, needs the rule and T150's preload)

- **Where.** vLLM 0.27.1's scheduler asks the connector `get_num_new_matched_tokens(request, ...)` when it reaches a waiting
  request with a free slot. If the answer is `None`, the request is skipped this step and the next waiting request is tried
  (`scheduler.py`: "the KVConnector couldn't determine the number of matched tokens" -> `step_skipped_waiting`). LMCache's own
  adapter returns `None` the same way while an async lookup is pending. The defer is the outermost wrap of LMCache's
  `get_num_new_matched_tokens`: it returns `None` before the rule's lookup runs, so nothing of LMCache's or the rule's state is
  touched by a deferred attempt.
- **What the scheduler knows.** Each worker publishes, beside the rule's rates (the same /dev/shm side channel), each pending
  preload's estimated time to finish: the bytes still to read for it and for every preload ahead of it in the single promote
  thread's FIFO, over the preloads' own realized read rate (T154's EMA; no estimate before RLKV_PREFETCH_REAL_MIN of them).
- **measured.** At an admission attempt of a request whose preload is unfinished on any rank, with
  - eta: the slowest rank's time to finish,
  - t_cpu: the whole hit over the host-to-GPU link (the rule's H2D rate) once it is resident,
  - t_now: what the rule can do now -- min(recompute the hit at the measured prefill price p, load what is not yet promoted
    at W_S + bytes / R_S),

  the request is deferred if eta + t_cpu < t_now, and never longer in all than t_now was at its first deferral (the cap: no
  request waits longer for its preload than recomputing would have cost). No estimate = no defer.
- **timeout (SGLang's default, reproduced).** Deferred while its preload is unfinished and less than
  min(30, 2.0 + 0.1 x hit tokens / 1024) seconds have passed since its arrival (the preload starts at arrival).
- **Stop at admission (SGLang's best_effort; RLKV_PREFETCH_STOP_AT_ADMISSION=1 with RLKV_PREFETCH_READ_BATCH=k).** The promote
  thread reads a preload k chunks at a time and stops when the request is admitted, so the admission's own load no longer races a
  whole unfinished preload. T150 read all of a preload's chunks in one batch (RLKV_PREFETCH_READ_BATCH unset = T150 exactly).
- **Logged.** The rule's decision line carries ` defer_ms=<total> defers=<attempts deferred> defer_end=<ready|bar|cap|timeout|none>`
  for a prefetched request; RLKV-DEFER-STATS counts attempts, deferred requests, deferred attempts, and how each deferral ended.
  The effect gate fails a defer arm that never consulted the defer or never deferred, and a stop arm whose promotions never stopped.

## The smoke (one arm, no verdict) -- runs after T173

`lm_s0ld_s8b4`: Llama-2-7B, TP=2, the busy load (stoch_a), B = 4, hiloc4800L, 400 requests, disk on, the page cache evicted
(the evictor), the CPU tier 24 GB per rank, RLKV_FUSED_COPY_FIX=1, the rule + T150's preload + read batches of 2 chunks + stop at
admission + the measured defer. It checks that the code works on the real engine: every banner, the effect gate at 300 requests,
deferrals that happen and end, no wedge, no error lines, 400 answers. **No verdict; its TTFT is not compared with anything.**
About an hour of engine time and a few hundred GB of writes.

## The pilot (proposed, for after the 10-26 meeting; registered with its bars before it runs)

Llama-2, the busy load, two sessions (forward, reverse), 1,000 requests per arm, five arms: never-load; preload alone (T150, read
in batches, no stop); preload + stop at admission (best_effort); preload + stop + the fixed timeout; preload + stop + the measured
defer. Proposed bars: (1) the measured defer against never-load, CONFIRMS if below -300 ms in both sessions; (2) the measured
defer against the fixed timeout, CONFIRMS if below -300 ms in both sessions -- the one that tests "measured state beats a
constant". Reported: P95 and the worst deferral, the defer / load / recompute mix, the share of hits resident at admission.
Expectation, stated before: (1) is unlikely -- T171's room was measured on always-load arms 2.1 s behind never-load, and the
earlier preload pilots under the rule were 0.3 to 0.9 s behind it on LMCache's copy; (2) is the comparison that matters.

## Amendment 2026-10-18, before the smoke's re-run (session s1; no arm of it had run)

The user, 10-18: "yes, fix the log noise and re-run the smoke". The first smoke (`lm_s0ld_s8b4`) read FAILS on its last check alone:
10 `Traceback` lines, none in the defer's path (results/notes/t170_smoke_result_2026-10-18.md). Six came from our stats printers
(the rule's, the preload's, the defer's) writing into an already-closed stdout; four were vLLM's own (its usage-stats thread, two
import warnings, the EngineDeadError of the SIGTERM teardown). Before the re-run:

- **The fix.** The printers of rlkv_sched_rule, rlkv_prefetch, rlkv_defer and rlkv_lmcache_gate drop a line when stdout is closed
  (tests/test_rlkv_defer.py `ThePrintersSurviveAClosedStdout`: each printer, and a real-install process that closes stdout before
  exit; both fail on the unfixed code).
- **The reader** (`tools/t170_smoke.py`, AMENDED): a traceback fails the smoke when it passes through our hook code (lmcache_hook/
  in its frames, or raised in one of our rlkv-* threads); vLLM's own are counted and reported, not judged. Read on the first smoke it
  gives 6 ours and 4 vLLM's, and still FAILS -- that verdict stands.
- **The re-run:** the same arm design under a new session name, `lm_s1ld_s8b4` (launcher `scripts/gated_t170b_launch.sh`), read by
  `tools/t170_smoke.py lm_s1`. Still no verdict on the treatment.
