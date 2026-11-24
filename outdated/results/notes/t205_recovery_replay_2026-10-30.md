# The recovery replay: why the rule is slow to load again after another job stops writing (2026-10-30, off-engine)

The user, 10-30: "then the replay". T205's shared-drive cell (Llama-3, the writer on completions 250-499 and 750-999) refuted the quiet-half
bar at +1,006 / +1,008 ms against always-load where T195 had +432 / +473; T205's note named the slope's return and the per-read average as
candidate causes. `tools/t205_recovery_replay.py` (tested in `tests/test_t205_recovery_replay.py`) times every decision line by the nearest
LMCache timestamp and reads the writer's phases from the co-tenant log; no engine ran.

## The six minutes after the first writer phase ends (T195: the plain 15-s probe; T205: the probe priced from its last read, the slope)

| arm | first whole load after the stop (decisions with SSD chunks) | min 0: all / cpu / rec / probe | rate held, MB/s | W_S held, ms | probes sent in min 0-1 | the probe interval held, s |
|---|---|---|---|---|---|---|
| T195 c3 | **+30 s**, 9 decisions in | 5 / 1 / 17 / 1, then 41 / 0 / 0 / 0 | 1,594 -> 4,072 | 860 -> 203 | 2 | -- (a flat 15 s) |
| T195 d3 | **+37 s**, 12 decisions in | 4 / 1 / 17 / 2, then 35 / 0 / 6 / 0 | 1,327 -> 1,386 | 1,099 -> 262 | 3 | -- (a flat 15 s) |
| T205 x6 | **+251 s**, 117 decisions in | 0 / 0 / 21 / 0, then 0 / 0 / 28 / 0 | 1,307 -> 1,307 (frozen) | 2,010 -> 2,010 (frozen) | **0** | **134-206** (last read 8-14 MB/s) |
| T205 y6 | +93 s, 35 decisions in | 0 / 0 / 16 / 3, then 5 / 0 / 23 / 3 | 1,221 -> 1,017 | 1,615 -> 1,069 | 5 | 15 by then (108-140 under the writer) |

In T205 x6 the rule recomputed every hit for four minutes of a six-minute quiet phase. Its decision lines carried a usable rate (1.3 GB/s:
a 13-chunk hit would load in 0.16 s against 0.87 s of recompute) but a finished-load wait of **2.0 s, frozen** -- the writer phase's value.
W_S is measured on loads that finish; the rule, recomputing, finished none; the one read that would have refreshed it, the probe, was
**withheld**: its interval is priced at 100 times one chunk's read at the LAST read's rate (T192, `RLKV_SCHED_PROBE_LAST=1`), and the last
reads were the writer phase's at 8-14 MB/s, so the interval sat at 134-206 s (cap 300). The scheduler's counters show 50-329 probes withheld
per arm. The first probe after the stop landed at +2 to +3 min, read fast (74-96 ms), and W_S fell (2,010 -> 1,335 -> 576 ms); loads
resumed at +4 min. In y6 the first probe came sooner (+0 min, the interval 108 s having run down) and loads at +93 s -- still three times
T195's lag.

T195's probe fired every 15 s whatever the last read (`RLKV_SCHED_PROBE_S=15` alone): its first probe after the stop refreshed W_S and
the rate within a minute, and the rule loaded whole from +30 s. T201's shared-drive run carried the same priced probe as T205 and the same
symptom (its quiet half +377 / +1,185 ms: one run recovered sooner, as y6 did).

## What it says

* **The quiet-half loss is the probe's pricing, not the slope.** The slope (T205's change) engaged on 54-77 reads and dropped once or
  never; it was not what held the rule back. The term that held it back was a stale finished-load wait that nothing refreshed, because the
  one read that would have -- the probe -- was priced from a saturated drive's last read and withheld for minutes. T192's setting was built
  and confirmed on Llama-2 with the writer, where never-load is the better policy and a rule blind after the writer loses nothing; on
  Llama-3, where loading pays once the drive is quiet, every withheld probe is a minute of recompute. T205's note's candidate causes (the
  slope's return after 12 whole loads, the average's slow climb) are withdrawn: the average never got a read to climb on.
* **T195's 0.45 s quiet-half gap and T205's 1.0 s are the same mechanism at two probe spacings** (15 s against up to 300 s): the rule is
  blind between probes, and after the writer stops it recomputes until one lands.

## The fix, and what it costs (not registered)

The probe's job after the writer stops is to notice the drive is quiet; the price of noticing is one probe's read on a saturated drive
(~1.7 s of one request's time) per interval while the writer runs. Two settings of the same knob:

* **`RLKV_SCHED_PROBE_MAX_S=60`** (the cap, from 300): a probe at most a minute after the last read. After the stop the rule is blind for at
  most a minute (T195: 15 s); under the writer four probes a phase instead of one. The Llama-2 shared-drive row (T192: 15-17 probes a run,
  0.16 s from never-load) would carry about 4x the probes while the job writes -- the trade T203 measured at 5 s spacing (worse overall);
  60 s sits between T192's and T195's.
* **A probe keyed on the drive's own counters:** `/proc/diskstats` reports the device's read wait for free; when it falls, probe at once.
  The drive's state read from the device, not from our own reads -- Prof. Du's angle; a half-day of code and a shared-drive run on both
  models. The sturdier design, after the meeting.

Either is a T206 for after Monday: slide 14's Llama-3 quiet half stays T195's 0.45 s, now with its cause named.
