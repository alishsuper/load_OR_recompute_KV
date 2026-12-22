# T290 -- the sweep over the number of clients (registered 2026-12-23, before any arm)

Status: BUILT and registered; nothing run. The launcher is held by `logs/T290_GO` (the user's word).

Names used here: **load or recompute** is the choice made for a cached hit when its request is admitted; **the preload** moves a
waiting request's prefix KV cache from the SSD to CPU memory before admission. (The repository's code and older notes number them
"decision 1" and "decision 2" in that order; the numbers are not used below.)

## 1. The question

Every changing-load run so far offered up to 16 clients to 4 running slots: a request waited 17 s in the queue on average and
its TTFT was mostly that wait. Both rule-based decisions were measured there. What do they do when the wait is short -- when
there are about as many clients as slots? The preload acts only while a request waits; load or recompute acts at admission, wait
or no wait. The sweep repeats the latest changing-load run at up to **4, 8 and 32** clients (16 exists for one arm, section 8).

## 2. The case, from the logs of the two latest sessions (lm_cn1vs_s16b4, lm_cn2vs_s16b4; 12-17)

The 16-client schedule already holds stretches of 16, 8 and 2 clients (burst / mid / drain segments). Arm s (both decisions) in
those two sessions, per stretch (first session / second session):

| clients in the stretch | wait up to the decision | arrivals sent a lookup (the preload is asked) | preloads started | finished whole | TTFT after the wait |
|---|---|---|---|---|---|
| 16 | 22.5 / 22.3 s | 99 % | 610 / 650 | 360 / 393 | about 2.4 s |
| 8 | 6.9 / 6.9 s | 98 % | 270 / 281 | 270 / 279 | about 1.9 s |
| 2 | 0.62 / 0.41 s (median 0.33 / 0.03) | 3 and 4 of 90 (3-4 %) | 2 / 3 | -- | about 1.5 s |

Why: the preload is asked for an arrival only when it will wait -- every running slot is taken, or a request is ahead of it
(`lmcache_hook/rlkv_prefetch.py`, `will_wait`). With no more clients than slots an arrival finds a free slot. So the code and the
logs agree on three things: (a) at up to 4 clients for 4 slots the preload is nearly never asked; (b) at 8 clients a preload has
about 7 s and finishes whole nearly every time (at 16 it has 22 s and still finishes whole only 6 in 10: more preloads share the
drive and the pinned room); (c) the time after the wait falls with the number of clients (2.4 -> 1.5 s), so the queue is not the
only thing that shrinks.

Indicative only (T266, lm_dw1 / lm_dw2: the earlier drive and the writing job; quiet stretches by clients, mean TTFT in s):

| clients | never load | always load | offline estimate | load or recompute | both decisions |
|---|---|---|---|---|---|
| 2 | 2.71 / 2.53 | 1.61 / 1.62 | 1.60 / 1.63 | 1.88 / 2.00 | 1.71 / 1.73 |
| 8 | 9.16 | 4.80 | -- | 5.95 | 4.21 |
| 16 | 22.07 | 16.27 | -- | 15.65 | 13.87 |

With few clients and a quiet machine, always load was the fastest there by 0.1-0.3 s: the rule's own costs (its lookup, a probe)
are no longer hidden by a wait. That is the risk this sweep measures for our two decisions.

## 3. The setup, and why each choice

- **Everything but the number of clients is the latest run's** (lm_cn1 / lm_cn2, `run_cpu_tier_rate_live.sh` on 12-17):
  Llama-3.1-8B on two GPUs, 4 running slots, the RAG workload `hiloc4800T3L`, 2,000 requests an arm, ten phases of 200 requests
  (q s c b q c s q b q: quiet, SSD busy, CPU busy, both), CPU tier 4 GB a worker, the T500 as the SSD tier, the SSD-busy job the
  reading one at 128 threads (`docs/notes/ssd_busy_by_reads_2026-12-16.md`), the CPU-busy job 44 workers. A difference between
  levels is then the number of clients and nothing else.
- **The schedules follow the rule the 16- and 32-client ones were made by**: the base schedule's three segment kinds scaled
  together, burst = the level, mid = half of it, drain = an eighth of it and at least 1; the same generator, seed, pauses and
  request order (`outdated_code/tools/mk_stoch_sched.py 20260814 4800`). So `stoch_a_w4` is 4 / 2 / 1 clients and `stoch_a_w8` is
  8 / 4 / 1 -- the latter is byte-identical to the base `stoch_a.json`. In the first 2,000 requests: 1,506 in burst segments, 404
  mid, 90 drain, and 12 pauses (219 s in all).
- **Five arms a level**: `s` both decisions (ours), `x` load or recompute only (ours), `e` the offline estimate (after Mooncake's
  Algorithm 1), `a` always load (LMCache as shipped), `n` never load. Every level keeps the three baselines beside ours, in the
  same session. s - x is what the preload adds; x - n is what load or recompute adds.
- **The constants are the T500's**: the quiet read rate 2,733 MB/s and busy at 5 ms a read for s and x (as lm_cn1 / lm_cn2); the
  offline estimate is given the same 2,733 MB/s and its 243 us a token (the house rule: the estimate gets the same quiet-machine
  constants the rule starts from). The runner refuses any other value.
- **One session a level, order s x e a n**, levels in the order 8, 4, 32: 8 first because it is the nearest to what exists (the
  whole pipeline is known to act there), 4 next because it is the question, 32 last (the longest queue).
- **One session, not two**: the bars below are set from the difference of one arm between two sessions, so a single session can
  be read against them; a level whose reading lands inside twice its bar gets a second session before it is called.

## 4. Run-to-run noise, and the bars

The same arm in two sessions, TTFT difference in s (25-request block standard error); `analyze_client_count_sweep.py --noise`:

| arm, sessions | whole run | quiet | SSD busy | CPU busy | both busy |
|---|---|---|---|---|---|
| s, lm_cn1 - lm_cn2 (the T500, the reading job) | +0.16 +- 0.12 | +0.04 | -0.36 | +0.27 | +0.84 |
| w, lm_cn1 - lm_cn2 (the same) | -0.23 +- 0.17 | -0.02 | -0.05 | +0.22 | -1.25 |
| n, lm_dw1 - lm_dw2 (T266) | +0.06 +- 0.04 | +0.09 | +0.12 | -0.15 | +0.16 |
| x, lm_dw1 - lm_dw2 | +0.10 +- 0.06 | -0.00 | +0.43 | +0.11 | -0.04 |
| a, lm_dw1 - lm_dw2 | -0.11 +- 0.30 | +0.06 | -0.78 | -0.06 | +0.15 |
| e, lm_dw1 - lm_dw2 | -0.78 +- 0.41 | +0.17 | -2.14 | +0.08 | -2.17 |

**The bar of a difference** is the larger of two standard errors and a floor set just above the largest same-arm difference:
whole run 0.25 s, quiet 0.10, SSD busy 0.40, CPU busy 0.30, both busy 1.30 for pairs among s, x, n; and whole run 0.80 s, quiet
0.20, SSD busy 2.20, CPU busy 0.30, both busy 2.20 for pairs with a or e (their only repeats are T266's). AHEAD below minus the
bar, BEHIND above it, LEVEL inside. The floors were measured at 16 clients; at fewer clients TTFT is smaller and so, most likely,
is its noise, which makes the floors conservative there. Assumed, not measured.

## 5. The registered readings and predictions

Per level, from `tools/analysis/analyze_client_count_sweep.py` (TTFT joined by request; s - n, s - a, s - e, x - n, s - x):

| | up to 4 clients | up to 8 | up to 32 |
|---|---|---|---|
| R4, arrivals of arm s sent a lookup | at most 10 % | 60-85 % (the 1,506 burst requests, few of the rest) | at least 90 % |
| R3, the preload: s - x in the quiet phases | LEVEL | AHEAD | AHEAD |
| R2, load or recompute: x - n over the whole run | AHEAD | AHEAD | AHEAD |
| R1, s against the fastest of n, a, e over the whole run | FOLLOWS (not behind by more than the bar) | FOLLOWS | FOLLOWS |

- **Up to 4 clients.** The preload is not asked (R4), so s and x are the same policy and s - x is LEVEL in every phase kind. Load
  or recompute still saves the prefill of the cached part against never load. Not predicted, reported: s - a in the quiet phases
  (the T266 stretches say always load may be ahead by 0.1-0.3 s with a quiet machine), and the mean wait.
- **Up to 8.** The burst requests wait about 7 s and a preload finishes whole; s - x AHEAD in the quiet phases.
- **Up to 32.** Every request waits long; the preload is asked for nearly all, but the pinned room (2 GB a worker) and the drive
  are shared by more of them: s - x AHEAD in the quiet phases, by less per request than at 8. Reported: preloads started and
  finished whole.

**Fails if**: R4 fails if the share is outside its band (at 4 clients that also means the arm is judged as every preload arm,
section 6). R3 fails if s - x is not LEVEL at 4, or not AHEAD at 8 or 32. R2 fails if x - n is LEVEL or BEHIND. R1 fails if s
is BEHIND the fastest baseline. A reading of a level that fails is reported as it is; no level is re-run to change a reading.
NOT READ: an arm missing its banners or switches, another quiet-drive rate, the other jobs off the schedule, or a declared load
that is not the level's.

## 6. The checks made aware of the level

The effect gate and the arm verdict ask an arm with the preload to show that it acts: lookups sent at arrival, chunks promoted,
a promotion reaching an admission, hits weighed against their predicted wait, full-hit samples -- each above zero. All five
assume that requests wait. At up to 4 clients they do not, by construction, and a correct arm s would be stopped at 300 requests.
So:

- the runner declares the offered load before the engine starts: `logs/.offered_load_<arm>` (`peak=<level> slots=<slots>`);
- the gate (`effect_gate.few_wait_by_design`) and the verdict read a zero in those five as a NOTE only when **both** hold: the
  declared peak does not exceed the slots, **and** the arm's own counters agree -- arrivals were counted (the hook is installed
  and alive) and at most 10 % of them were sent a lookup;
- at 8, 16 and 32 the declaration says more clients than slots and nothing changes; an arm that declares nothing is judged as
  before; a declaration the counters contradict is judged as before (and noted).

Every other check is unchanged at every level: the banners, the switches per arm, the rule's decision counters on x and s, the
estimate's on e, no rule on a and n, the hit tokens, the other jobs' schedule, the box guards.

## 7. Launch, order, time

`experiments/client_count_sweep/launch_client_count_sweep.sh`, held until `logs/T290_GO`; sessions lm_k08 (up to 8), lm_k04
(up to 4), lm_k32 (up to 32), each `s x e a n`. An arm of 2,000 requests took 61-63 min (s), 64-68 (x), about 75 (n) and 105-135
(a, e) at 16 clients, plus about 23 min of start, checks and cool-down an arm; the engine, not the clients, sets the pace (0.54-0.63
requests a second in the 2-, 8- and 16-client stretches alike), so a level is about 9-10 h at any level and the three about 28-30 h.

## 8. What the sweep does not hold

At 16 clients, in this setting (the T500, the reading job, ten phases), only arm s exists (lm_cn1, lm_cn2). n, a, e and x were
last run at 16 clients on the earlier drive with the writing job (T266) and are not comparable. A full 16-client row needs one
more session: `RLKV_T290_SESSIONS="llama31 k16 forward 16"` (five arms, about 9-10 h; its s is a third repeat). It is not in the
default list; the user decides.
