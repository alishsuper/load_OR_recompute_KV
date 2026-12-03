# T220 (P): decision 1 + decision 2 against every baseline on a shared host -- Llama-3 at up to 16, the CPU tier 4 GB per rank, another job writing to the SSD for half the run (registered 2026-11-03, before any arm ran)

## Why

The user, 11-03: "our goal is to show that decision 1 + decision 2 outperforms all the baselines including decision 1 and decision 1 +
preload ... we can simulate the load on cpu, ssd whatever ... as long as on the same load and the same condition". Decision 1 + decision 2
can beat decision 1 + the plain preload only where the preload helps in one phase and hurts in another. On Llama-3 it helped everywhere we
ran it: a quiet drive (slides 17 / 21), a 4 GB tier on a quiet drive (T214), and another job on the SSD at up to 8 with a 24 GB tier (slide
20's row, T197 / T202: +0.03 / -0.13 s while the job wrote, -1.88 / -1.40 s when quiet, so it was ahead of the gated choice over the run).
The candidate where it hurts: both pressures at once, a host with little DRAM for the KV cache and another job on the SSD. Preloads that
cannot finish under the writer stay pinned in a 2 GB budget of the 4 GB tier, LMCache's stores back up and the engine stalls -- the
mechanism that made the preload hurt on Llama-2 (T211). No run has had both before (checked against the 11-02 deck and the queue).

## The design (`scripts/t220_shared_tight.sh` = `scripts/t216_shared_up16.sh` verbatim except the named lines; `tests/test_t220_shared_tight.py` diffs it)

- Llama-3-8B TP=2, B = 4, 1,000 requests of hiloc4800T3L, our copy, up to 16 offered (stoch_a_w16), the page cache evicted, the CPU tier
  4 GB per rank in every arm; the other job writes to the SSD unpaced (tools/cotenant_phases.sh) on completions 250-499 and 750-999.
- Six arms in one session, the three baselines included (the user, 11-03: "always keep three baselines"): `n` never-load (LMCache
  always-recompute), `a` LMCache as shipped (always-load), `e` the offline estimate after Mooncake (`RLKV_SCHED_OFFLINE=1`, p 250 us/token
  and R_S 2,355 MB/s from the quiet halves of slide 16's Llama-3 runs, no queue term, no probe), `z` the rule alone, `p` the rule + the
  plain preload (T185's env, pin 0.5), `g` the rule + the gated timing choice (window 8, T202's); every rule arm with the 15 s probe.
- Session s8 (forward) tonight is the pilot and the main run's first session; t8 (reverse) follows on the user's word. No serving-path change.

## The reading -- `tools/analyze_both_decisions_shared_host.py lm_s8 lm_t8`

Per request joined by id, ms; phases by request index.
(1) "On a shared host the plain preload hurts while the other job writes": CONFIRMS if (p - z) over the writing phases > +300 ms in both
    sessions; REFUTES if <= +300 in both; else INCONCLUSIVE.
(2) "Decision 1 + decision 2 is the best of all six over the run": CONFIRMS if (g - x) < -300 ms for every x in n, a, e, z, p over the
    whole run in both sessions; REFUTES if in both sessions some x has (g - x) >= -300; else INCONCLUSIVE.
With one session the bars read PENDING and the session's own answer is printed. Reported beside: every pair per phase; LMCache's
store-path waits per arm (the mechanism); the gate's counters; the writer's bytes. Expectation: (1) CONFIRMS, (2) CONFIRMS narrowly. Fails
if (1) REFUTES: no store waits, the plain preload costs nothing under the writer even with a small tier -- then the next candidate is
another tenant on the host's memory bus (D').

## Cost and schedule

Six arms (~30 / 60 / 60 / 26 / 26 / 26 min) plus ~20 min each between: about 5.8 h and ~11 TB of the drive's writes (most of it the other
job's). Session s8 from about 22:45 on 11-03 to about 04:30 on 11-04; T219 follows.

## On the slides

If the pilot holds: a slide of the six arms by phase (job writing / SSD quiet / whole run) with the store-path waits as the why, and the
same on Qwen2.5 after the second session.
