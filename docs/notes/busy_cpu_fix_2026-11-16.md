# T260 (BC2), registered 11-16 before any arm: the busy CPU again, with the CPU fix, Llama-3.1-8B

The user, 11-16 ~07:55, after T256: "we must reach the best results for decision 1 + decision 2 for slide 43 (rate variant) please
make some cpu fix and re-run it after kingston task"; asked what the GPUs do until the fix is ready: "Hold step 8, fix run first";
and "buys cpu is sthe most important experiment now". Built in ~/rlkv_wt/t260 (branch t260_cpu_fix); merged at T257's end.

## 1. The case (from T256's logs; no engine time was used)
T256 (one session, Llama-3.1-8B, the SSD quiet, another job copying memory on 44 of 48 CPUs from request 250 to 500 and 750 to
1,000): **DECISION 1 LOSES** -- x 0.82 +- 0.18 s behind always load on the whole run, 1.34 +- 0.19 s on the busy requests
(results/notes/busy_cpu_result_2026-11-16.md). Two causes, each measured:

**(A) The hook's own cost.** Every arm that runs the scheduler hook (h, e, x, q, j, s -- h too: it is the hook in coin mode at
P(load) = 1) logged RLKV-DEC lines with LMCache's lookup time (rtt_us) and the hook's own time after it (rule_us). On the busy
requests the hook's own time was a median 21-25 ms a decision (h 25.1, e 21.9, x 21.1, s 24.2), against 1.4-1.7 ms on the quiet
ones; LMCache's lookup 87-108 ms against 3.5-4.1 ms. On a quiet CPU (measured 11-16 on the real side-channel files): read_split
listed /dev/shm (200+ files) and parsed both ranks' JSON files of 512 lookups each (~38 KB): 0.79-0.85 ms of the 1.4 ms; and every
worker lookup re-wrote its file (json.dump of 512 entries) before its reply: 1.54 ms, inside LMCache's lookup. The offline estimate
(e) recomputed nothing and was 0.85 +- 0.13 s behind always load on the busy requests (always load runs no hook), level on the quiet
ones (+0.27 +- 0.24). The fix (A) does not change any decision; it lowers the cost for every hooked arm alike, h included.

**(B) A busy CPU priced as a busy SSD.** On the busy requests decision 1 measured the SSD at 374-492 MB/s (median, x and s) with a
365-592 ms wait, against 1,539-2,222 MB/s and 30-34 ms on the quiet requests -- while the drive itself was quiet. It recomputed hits
that always load loaded: x 32 of 440 busy hits (x - e +0.49 +- 0.20 s busy); s 44 whole hits plus the disk part of 27 (about 50,000
tokens) where h recomputed none (s - h +1.17 +- 0.36 s busy, -0.01 +- 0.04 s quiet). The drive's own read latency tells the two
apart. logs/tier_await.csv (the Crucial's /proc/diskstats every 30 s, drive_keeper), windows labelled by each arm's other-job log,
11-13 to 11-16 (~/rlkv_ops/dive1116/devcal.py):

| window | n | utilisation p10 / p50 / p90 | read latency, ms a read, p10 / p50 / p90 | write MB/s p50 |
|---|---|---|---|---|
| the other job writing (fixed, 430/215 GB) | 1,074 | 0.00 / 1.00 / 1.02 | 19.4 / 24.8 / 29.1 | 1,127 |
| the other job writing (clock) | 458 | 0.99 / 1.00 / 1.02 | 20.1 / 24.6 / 29.7 | 1,177 |
| the CPU job on (T256) | 314 | 0.11 / 0.25 / 0.36 | 0.21 / 0.31 / 0.94 | 129 |
| quiet inside the arms (fixed / clock / phases) | 1,456 / 479 / 159 | 0.04-0.12 / 0.15-0.21 / 0.27-0.79 | 0.34-0.37 / 0.40-0.94 / 0.61-7.55 | 296-448 |
| 120 s after a write ended | 327 / 125 | 0.00-0.14 / 0.23-0.38 / 0.46-0.61 | 0.44-0.48 / 0.88-0.96 / 1.40-1.59 | 226-337 |

A 5 ms threshold sits 3.9x below the writer's p10 and 5.3x above the CPU job's p90.

## 2. The fix (lmcache_hook/rlkv_sched_rule.py, T260; tests/test_sched_rule_cpu_fix.py) -- two switches, both off by default
- **(A) RLKV_SCHED_FAST_SPLIT=1**: the workers keep their last 32 lookups (insertion order; the scheduler reads only the one it just
  asked for, and nothing else reads the file); the scheduler keeps the list of rank files for 5 s and lists again on a miss.
  Measured on a quiet CPU: read_split 0.79 -> 0.08 ms, publish 1.54 -> 0.19 ms.
- **(B) RLKV_SCHED_DEVQ=1** with RLKV_SCHED_DEVQ_DEV = the tier's device (nvme1n1): a daemon thread in the deciding process reads
  /proc/diskstats every second. One window at >= 5 ms a read (or, with fewer than 8 reads, utilisation >= 0.80) makes the drive busy
  at once; three windows in a row below both make it quiet; it starts busy. While quiet the SSD part is priced no worse than the
  quiet drive -- the read rate at least 2,198 MB/s (T245's measured constant for this drive), the wait at most 50 ms (the quiet
  phases' median: 30-46 ms) -- and every other term as measured (the GPU's us per token, the CPU tier's rate); the rule still
  chooses. While busy, exactly as before. Each decision line carries devq=0/1.

## 3. What runs
T256's runner, setting, workload, other job, checks and other-user look, unchanged (scripts/t260_busy_cpu_fix_llama31.sh is that
file with its own names), with ONE named change in the arm list and the fix's switches:
- six arms, forward order: **n** always recompute, **a** always load (no hook), **h** always load + preload (CachedAttention-style;
  fast split), **e** the offline estimate (fast split; its constants unchanged), **x** decision 1 (fast split + quiet-drive pricing),
  **s** decision 1 + decision 2's rate variant (fast split + quiet-drive pricing). q and j are not run (the rate variant is decision 2
  here; T256 has both).
- one session lm_b2 (names unused); launcher scripts/gated_t260_launch.sh, held on logs/T260_GO, after T257's marker; it starts
  nothing after itself. The runner's preflight proves each arm's switches by their banners before any arm.

## 4. The bars (tools/t260_analysis.py's docstring is the registration the reader prints)
TTFT per request joined by id, +- the 25-request block standard error; busy = requests 250-499 and 750-999.
- **R1, decision 1 (T256's bar, unchanged)**: DECISION 1 HOLDS if x is not behind the better of n and a by more than two standard
  errors on the whole run and on the busy requests; ADAPTS as T256; DECISION 1 LOSES otherwise.
- **R2, the rate variant against CachedAttention-style**: BEHIND if s - h is more than two standard errors above zero on the whole
  run or on the busy requests; AHEAD if more than two below zero on the whole run (and not BEHIND); LEVEL otherwise.
- **NOT READ**: T256's checks; the switches not as registered (fast split on h e x s only, quiet-drive pricing on x s only); in x or
  s fewer than 80 % of the busy requests' decisions made with the drive read as quiet (the fix did not act).
- Described beside, no bar: x - a and s - h against T256's; the hook's own time and LMCache's lookup per phase against T256's; the
  decisions repriced; s - x, s - a, e - a, h - a.

## 5. Expected, written before the run
- (A): the hook's own time on the busy requests falls well below T256's 21-25 ms (the part left is the decision's arithmetic and
  its log line); LMCache's lookup falls in the hooked arms (the worker's 1.5 ms write leaves it). h, e, x and s all gain from (A).
- (B): on a quiet SSD decision 1 should load nearly every hit on the busy requests too, as e did (434 of 440).
- R1: x within about 0.3 s of always load -- HOLDS, chance about 65 %. R2: LEVEL about 60 %, AHEAD about 10 %, BEHIND about 30 %
  (h's preloads are never gated; the rate variant's are, by a rate the busy CPU also slows).

## 6. Cost and limits
About 6 h with the gate (six arms of about 54 minutes with the 20-minute cool-down), both GPUs, 44 of 48 CPUs loaded during two
stretches of every arm on the shared box during the working day -- the runner looks for 60 s before every arm and stops on another
user's process above 50 % of a CPU (the user's rule: stop and tell). LMCache's own stores write about 0.4 TB an arm to the Crucial
(177 % wear, no media errors). One session, one model, single runs with within-run errors. The quiet-drive pricing is NOT tested
beside a busy SSD here: by the calibration it stays off while the other job writes (19-30 ms a read); after a write ends it turns
on once three quiet seconds pass, earlier than the measured rate recovers -- the final run (T259) is where that is measured.
