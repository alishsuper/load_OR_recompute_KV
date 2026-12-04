# T256 result (BC): a busy CPU in place of the busy SSD on Llama-3.1-8B -- DECISION 1 LOSES

Registered 11-15 (docs/notes/busy_cpu_2026-11-15.md; amendment before the start: an eighth arm s, decision 2's rate variant,
run last). Run 11-15 23:47 to 11-16 07:18: one session b1 (forward: n a h e x q j s), 1,000 requests an arm, 8 arms banked, every
ARM VERDICT PASS, no alert, no other user logged in, no other process on the GPUs. The other job (tools/cotenants/cpu_cotenant.py, 44 workers
of 256 MB memory copies on 48 logical CPUs) ran from request 250 to 500 and from 750 to 1,000 in every arm: CPU 100 % while it ran
(8-9 % otherwise), 21-22 GB/s copied, nothing written; the SSD quiet throughout (Crucial, no throttling: T1 406 s, T2 0 before and
after). Read: `tools/analysis/analyze_busy_cpu.py`; the deep dive: `~/rlkv_ops/dive1116/` (hook_time.py).

## 1. TTFT per request, s (mean; busy = requests 250-499 and 750-999 by index)
| policy | whole run | CPU busy | CPU quiet |
|---|---|---|---|
| n always recompute | 25.51 | 31.65 | 19.36 |
| a always load (LMCache) | 19.42 | 26.38 | 12.46 |
| h always load + preload (CachedAttention-style) | **18.61** | **25.36** | 11.86 |
| e offline estimate (Mooncake-style) | 19.99 | 27.24 | 12.73 |
| x decision 1 | 20.24 | 27.72 | 12.76 |
| q decision 1 + preload | 19.10 | 26.21 | 11.99 |
| j decision 1 + decision 2 | 19.66 | 27.18 | 12.16 |
| s decision 1 + decision 2's rate variant | 19.20 | 26.56 | **11.85** |

## 2. Differences per request joined by id, s (+- the 25-request block standard error; one session)
| pair | whole | busy | quiet |
|---|---|---|---|
| x - n | -5.26 +- 0.53 | -3.93 +- 0.36 | -6.60 +- 0.85 |
| x - a | +0.82 +- 0.18 | +1.34 +- 0.19 | +0.30 +- 0.25 |
| x - e | +0.26 +- 0.11 | +0.49 +- 0.20 | +0.03 +- 0.04 |
| e - a | +0.56 +- 0.14 | +0.85 +- 0.13 | +0.27 +- 0.24 |
| q - x | -1.14 +- 0.16 | -1.51 +- 0.22 | -0.77 +- 0.18 |
| j - x | -0.59 +- 0.22 | -0.57 +- 0.41 | -0.61 +- 0.12 |
| j - q | +0.55 +- 0.16 | +0.94 +- 0.28 | +0.17 +- 0.11 |
| s - x | -1.05 +- 0.23 | -1.19 +- 0.34 | -0.91 +- 0.28 |
| s - q | +0.09 +- 0.19 | +0.32 +- 0.33 | -0.14 +- 0.13 |
| s - j | -0.48 +- 0.22 | -0.66 +- 0.37 | -0.30 +- 0.22 |
| q - h | +0.49 +- 0.18 | +0.85 +- 0.30 | +0.13 +- 0.12 |
| s - h | +0.58 +- 0.21 | +1.17 +- 0.36 | -0.01 +- 0.04 |
| h - a | -0.81 +- 0.13 | -1.02 +- 0.23 | -0.60 +- 0.06 |

**Registered outcome: DECISION 1 LOSES** -- x is behind the better fixed policy (always load) by 0.82 +- 0.18 s on the whole run and
1.34 +- 0.19 s on the busy requests, both beyond two standard errors. Its loaded share: 100 % quiet, 93 % busy.

## 3. Why (the deep dive; described, no bar)
**(a) The decision's own code is slow on a busy CPU -- most of the loss.** From each arm's RLKV-DEC lines (lookup = LMCache's own
lookup, which every LMCache policy makes; rule = our code after it, which a and h do not run):

| arm | busy: lookup total (median) | busy: rule total (median, p90) | quiet: lookup (median) | quiet: rule (median) |
|---|---|---|---|---|
| e | 39.4 s (86.9 ms) | 10.1 s (21.9 ms, 38.4 ms) | 1.5 s (3.5 ms) | 0.6 s (1.4 ms) |
| x | 39.8 s (89.3 ms) | 9.8 s (21.1 ms, 41.0 ms) | 1.5 s (3.6 ms) | 0.5 s (1.4 ms) |
| q | 47.7 s (102.8 ms) | 12.0 s (25.2 ms, 48.4 ms) | 1.7 s (3.8 ms) | 0.7 s (1.6 ms) |
| j | 46.3 s (101.8 ms) | 11.9 s (24.7 ms, 44.5 ms) | 1.6 s (3.9 ms) | 0.7 s (1.6 ms) |
| s | 48.8 s (108.3 ms) | 11.5 s (24.2 ms, 43.6 ms) | 1.7 s (4.1 ms) | 0.6 s (1.6 ms) |

On the Crucial with the heavy writer (lm_s4vx) and on the Kingston (lm_k8vx) the rule's median was 1.4 ms and the lookup's 3.3-3.8
ms. The busy CPU makes our code about 15 times slower: about 10-12 s of engine time an arm, almost all of it on the busy requests.
The offline estimate (e) runs the same code and recomputed nothing (0 of 766), yet it is 0.85 +- 0.13 s behind always load on the
busy requests and level on the quiet ones (+0.27 +- 0.24). The same signature separates the rate variant from CachedAttention-style:
s - h is -0.01 +- 0.04 s on the quiet requests and +1.17 +- 0.36 s on the busy ones. Caveat: LMCache's lookup time is not logged
for a and h (no hook), so whether our hook also lengthens the lookup itself (q, j, s: 102-108 ms against e, x: 87-89 ms) is not
known; the rule's own time alone is consistent with the size of the gap, not proven to be all of it.

**(b) Recomputes that did not pay -- the rest of decision 1's loss.** On the busy requests decision 1 measured the SSD at 492 MB/s
(2,222 MB/s quiet), a wait of 365 ms (30 ms quiet) and 377 us a token (243 quiet); it priced a load at 0.91 s against a recompute
at 1.36 s (medians) and recomputed 32 of 440 hits. The SSD was quiet: the slower reads were the CPU's copies. Against the offline
estimate, which loaded everything with the same code cost, x is 0.26 +- 0.11 s behind (0.49 +- 0.20 busy).

**(c) Today's decision 2 reads the busy CPU as a busy SSD.** Registered expectation: "j is expected level with q" (the SSD is quiet).
Not so: j - q = +0.55 +- 0.16 s. On the busy requests j started 273 preloads (231 done) where q started 424 (309 done); the drive
gate refused 159 preloads in all (pf_skip_drive; 1,309 looks; the outcome gate refused none): the SSD wait it measures rose with
the CPU (decision 1's median: 365 ms busy, 30 ms quiet) and crossed its 500 ms limit. The rate variant, which reads how fast
preloads complete whatever slows them, refused 11 (does not pay) and started 416 on the busy requests (309 done): level with q
(+0.09 +- 0.19) and ahead of j (-0.48 +- 0.22).

**(d) Not the cause:** the test read (2 probes in arm x; T252's fix is not needed here); the CPU tier's room (pf_no_room 205-210 in
h, q, s alike; 134 in j, which started fewer).

## 4. Against what was expected
- Expected on the quiet requests: decision 1 ties always load. Seen: +0.30 +- 0.25 (a tie within two errors).
- Expected a loss, if any, from the CPU part priced as nearly free or from test reads. Seen: neither -- from the decision code's own
  time on a busy CPU, plus a busy CPU's slow copies priced as a slow SSD.
- Expected always load + preload among the fastest on a quiet SSD: it is the fastest of the eight on the whole run and the busy half.

## 5. Limits
One session, one model, forward order (n a h e x q j s): differences between single runs with within-run block errors only; the
later arms could carry an order effect, though the quiet-half ties (s and h 11.85 / 11.86) show none of size there.

## 6. What it implies (a plan to discuss, nothing built)
- The CPU part of decision 1 needs fixing (the user, 11-15: "if decision 1 will be impacted a lot, let me know. we will need to fix
  CPU part for decision 1"): (1) make each decision cheap -- profile the 1.4 ms (quiet) / 22 ms (busy) of the rule (candidates: the
  per-decision log line, the rate bookkeeping, lock contention with the preload threads) -- or compute it off the engine's step, as
  T252 moves the test read off it; (2) tell a slow copy from a slow SSD (the reads' device time from /proc/diskstats against their
  end-to-end time) so a busy CPU is not priced as a busy SSD.
- Decision 2: the rate variant is the combined rule the user asked for ("we must use combined rule"): it kept the preload's gain on
  a busy CPU where the drive gate did not.
