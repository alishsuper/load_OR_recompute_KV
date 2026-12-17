# The network tier with the cache server's drive busy: does the host's own rate help where the twin cannot see the drive? -- REGISTRATION

**Status: BINDING (2026-12-17 11:30, after the third pilot passed and before any session arm).** The level, the guard's thresholds and the expected values are in section 10; built 2026-12-15.

## 1. The question
With the network twin (NDTwin) both decisions price the remote tier at the calibrated 540 MB/s a worker while the twin reads the
path quiet. The twin sees the links and nothing else. T289 (`docs/notes/network_twin_and_own_rate_2026-12-12.md`) priced the remote tier
at the slower of that rate and the host's own fresh rate, and it helped with the CPU busy (so - s -1.52 +- 0.41 s, eo - e -1.10 +- 0.52
over the run, one session). Its note names a busy drive behind the cache server as "the same blind spot", not tested there.
**With another job writing to the tier drive under the cache server's store, does pricing the remote tier at min(the twin's rate, the
host's own fastest read of the last 30 s) help (so - s, eo - e)?**

## 2. The case (code and banked logs; nothing run)
- **A remote read waits on the drive.** The cache server's store is on the tier drive (stage 4, `docs/notes/network_cache_on_a_drive_2026-12-09.md`),
  400 GB, and its reads bypass the page cache (O_DIRECT; the runner refuses a store that does not). Every GET of a chunk is a read from
  the drive. Another job's writes on that drive lengthen those reads; nothing on the path the twin watches changes.
- **The twin cannot see it; the own rate can.** The own rate is the fastest of the worker's remote reads that ended in the last 30 s,
  timed end to end on the worker (the request, the server's read, the link, the receive). A slower drive read slows it like a busy
  CPU did. The quiet price (540 MB/s) does not move.
- **The other job is the dynamic run's writer** (`tools/cotenants/cotenant_probe.py writer`, the co-tenant driver's letter s): 8 MiB files
  with O_DIRECT from 4 threads, not paced, each writer keeping at most 100 GB on the drive (the oldest file goes first) and removing
  its files when it stops. Its level -- how many writers -- is the drive's calibration's: the smallest number that takes the median
  read rate from at least twice the break-even (270 MB/s for Llama-3.1) to below it.
- **Where the gain can come from.** In a drive-busy phase the twin reads quiet, so s and e price a remote load at 540 MB/s while the
  read is slower; so and eo see the own rate fall and recompute instead. In a link + drive phase the twin reads busy, and every arm
  already prices at the worker's own rate: the switch does nothing there.

**Amended 2026-12-16, before the pilot: the other job READS.** On the tier drive of these runs (the Crucial T500, since 12-16) no number of
writers holds a load's read rate under the break-even; 128 threads of random 1 MiB direct reads do: 34 MB/s against 5,068 quiet
(`docs/notes/ssd_busy_by_reads_2026-12-16.md`). `RLKV_T282_SSD_JOB=reads` makes the job of the letters s and y
`tools/cotenants/read_cotenant.py`, one job of 128 threads on its own 64 GB data set. Below, "the writer" is this job and "written"
counts the bytes it read; it has no budget and no cap to reach. Arms, schedule, readings, bars and the pilot's conditions stay.

## 3. What changes (no hook switch; T289's arms as they are)
- `tools/cotenants/cotenant_schedule.sh`: the letter **y** = the middle link steadily busy (the agent's "on N", as t) AND the writer
  (as s); the writer's folder, its budget a start, its rate and the number of writers through the environment
  (`RLKV_COTENANT_WRITER_DIR`, `_WRITER_MAX_GB`, `_WRITER_MBPS`, `_WRITERS`). A schedule without y and these unset runs as before.
- `experiments/network_tier/run_network_cache_on_a_drive.sh`: `RLKV_T282_SCHEDULE=ssd` (section 5) and its pilot.
- `tools/guards/kv_drive_guard.py --watch-only`: for the busy drive's own signs (slow reads, a growing write backlog) the guard records
  every sample, marks STOP where it would have stopped the arm, says so, and stops nothing (the pilot's guard); anything else -- an error,
  no room under the cap, a store not on the drive, a silent server -- still stops the arm.
- `tools/analysis/analyze_network_preload.py`: the drive-busy phase types in every reading, the effect checks of section 8,
  `--drive-busy-session` and `--drive-busy-pilot`.

## 4. Arms (T289's, unchanged)
| arm | policy |
|---|---|
| s | decision 1 (the twin) + always preload, on the better path |
| **so** | s + the host's own rate (`RLKV_SCHED_NET_TWIN_OWN=1`) |
| e | decision 1 + decision 2, both using the twin, on the same path |
| **eo** | e + the host's own rate |
Each pair differs in the one switch; the runner's preflight compares the environments. Always recompute is not run on the drive (it
never loads), as in stage 4; whether it is run here is the user's call, and the runner keeps it as it is (`RLKV_T282_ARMS`).

## 5. The schedule (`RLKV_T282_SCHEDULE=ssd`; the default and the CPU-busy schedules and every earlier session are untouched)
Ten phases of 200 requests: **q t q s q y q s q y** -- quiet, link busy, quiet, drive busy, quiet, link + drive, quiet, drive busy,
quiet, link + drive. Quiet between the loaded phases, so each starts from a drained queue; one link-busy phase ties the session to the
earlier ones.
- **s, drive busy:** `RLKV_T282_WRITERS` writers, started and stopped by the driver as one start (one that stops by itself stops them
  all and is a failure). Not paced (`RLKV_T282_WRITER_MBPS`, default max). At most `RLKV_T282_WRITER_GB` (default 100) on the drive a
  writer, at most `RLKV_T282_WRITER_BUDGET_GB` (default 430) written a writer a start. Each in its own folder under
  `/mnt/tier/busy_drive_writer` (`RLKV_T282_WRITER_DIR`): on the tier drive, outside the store and every folder the runner clears; the
  runner refuses a folder that holds anything but the writer's files.
- **y, link + drive:** t's traffic (8 flows on the middle link, steady) and the writer together.
- **The writer's cores: off the cache server's** (`taskset -c 0-43`, `RLKV_T282_WRITER_CORES`; the runner reads the cache server's
  affinity, 44-47, and refuses a list that meets it). The cache server stands for another machine; what a drive-busy phase makes busy
  is its drive, not its CPU, so the writer is kept off the cores the server runs on. The writer's own CPU use (4 threads of O_DIRECT
  writes a writer) is small; it shares cores 40-43 with the traffic generator's clients, and the check before the first arm measures
  the link beside it.
- **The room before every arm:** the store's cap 400 G + each writer's 100 G + 20 G, free after the store is cleared.
- **The tier drive by name:** `RLKV_T282_TIER_DRIVE` (a registered name or serial) must be the drive `tools/drive/tier_ident.sh` finds
  under the store, or nothing is touched. The arms' start stamps and the cool-down read that drive (the runner sets `RLKV_SSD_DIR` to
  the store's directory).
- **The guard's numbers are the session's own:** the full session refuses unless `RLKV_KV_GUARD_SLOW_READ_MS`, `_SLOW_K`, `_SLOW_N`,
  `_BACKLOG_BYTES` and `_BACKLOG_M` are given (section 10). With the defaults (a read above 500 ms in 3 of 5 samples; a backlog that grows
  for 6 samples past 4 GB) a busy drive could void exactly the phases under test.
- **Before the first arm**, with no engine: 15 s of the writer and the link's traffic together -- every writer running and ending
  without its cap and without an error, the drive writing at `RLKV_T282_WRITER_MIN_MBPS` or more, the middle link at 600 MB/s or more,
  the twin and the cache server answering -- or no arm starts.

## 6. The session
TWO sessions, **lm_wf1 forward** (s, so, e, eo) and **lm_wf2 reverse** (eo, e, so, s), 2,000 requests an arm, each arm beside its control;
both run whatever the first one shows (the user's word, 12-16, before the third pilot; the draft had proposed the second only for a
reading beyond its bar). Setup: T289's (three switches, the 400 GB store behind the cache server, Llama-3.1-8B at TP 2, 8 competing
flows), with the reading job instead of the CPU job. The primary readings are the two sessions pooled; each session is shown too.
**The drive's temperature limit** (the user's decision, 12-17, before any session arm): an arm counts if the drive's own counter shows at
most 60 s at reduced speed from temperature during it (under 1 % of an arm); the seconds are reported an arm. Above that, the arm is
not read.

```bash
# the pilot first (section 9), on a DRAFT; then the slots of section 10 filled and this registration made BINDING
RLKV_T282_MODE=pilot RLKV_T282_SCHEDULE=ssd RLKV_T282_WRITERS=<level> RLKV_T282_TIER_DRIVE=<name or serial> setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
RLKV_T282_MODE=full RLKV_T282_SCHEDULE=ssd RLKV_T282_WRITERS=<level> RLKV_T282_WRITER_MIN_MBPS=<rate> RLKV_T282_TIER_DRIVE=<name or serial> \
  RLKV_KV_GUARD_SLOW_READ_MS=<ms> RLKV_KV_GUARD_SLOW_K=<k> RLKV_KV_GUARD_SLOW_N=<n> RLKV_KV_GUARD_BACKLOG_BYTES=<bytes> RLKV_KV_GUARD_BACKLOG_M=<m> \
  RLKV_T282_SESSIONS="wf1 forward" RLKV_T282_ARMS="s so e eo" setsid nohup bash experiments/network_tier/launch_network_cache_on_a_drive.sh > /dev/null 2>&1 &
.venv/bin/python3 tools/analysis/analyze_network_preload.py --port-session lm_wf1
.venv/bin/python3 tools/analysis/analyze_network_preload.py --drive-busy-session lm_wf1
```

## 7. Readings (`--port-session`; the mechanism `--drive-busy-session`)
Per request by index, the paired 25-request block bootstrap; HELPS / LEVEL / HURTS at 2 SE; by phase type (quiet / link busy / drive
busy / link + drive), over the drive-busy and the link + drive phases together (800 requests), and the whole run.
- **Primary: so - s and eo - e, each on (a) the whole run and (b) the drive-busy and the link + drive phases together.** "The host's own
  rate helps when the drive is busy" **fails if** the difference is not below -2 SE -- said separately for each of the two pairs and
  for (a) and (b).
- "It costs nothing where the drive is idle" **fails if** so - s or eo - e reads HURTS in the quiet or the link-busy phases.
- eo - so and e - s: described, with the same words.
- The mechanism, described, per arm and phase type: the writer's starts (GB, seconds, MB/s), the cache server's slowest chunk read per
  guard sample and the drive's write rate, the share of hits with a remote part on which the twin read quiet, the host's own rate,
  the preload's fetch rate; and (`--port-session`) the hits with a remote part loaded / recomputed, those priced at the own rate, the
  loaded ones' predicted time against the measured one.
- The noise: T289's session had an SE of 0.34-0.52 s over the run and 0.7-1.1 s in one loaded phase type.
With one session no word is a registered verdict across sessions.

**Expected, written before the run:** the sizes are in section 10 (LEVEL is the expected word). What the case says: a gain in the drive-busy
phases only, LEVEL in the link + drive phases (the switch acts only while the twin reads quiet), so (b) is the drive-busy gain halved;
LEVEL in the quiet and the link-busy phases.

## 8. Checks (the reader's `--effect`, at every 300 requests and at the arm's end; a failed arm is ended and not banked, not retried)
Stage 3's checks of the middle link (traffic in the t and y phases and in no other) and T289's of the own rate (the effect gate), and:
- the writer started in the phases that begin a drive-busy run of the schedule (3, 5, 7, 9) and in no other, at the session's level
  (the driver's start line and every start), stopped only in a phase without it or at the arm's end, never reached its cap, wrote
  without an error, and every writer wrote its last line; with `RLKV_T282_WRITER_MIN_MBPS`, every start wrote at least that rate;
- no CPU job and no other link job ran; the driver ended with the arm;
- the own rate's banner is in so and eo and in no other arm; so and eo priced at least one remote part at it by the end;
- every arm's start stamp (`summary.provenance.tier`) names the tier drive: its serial is the one the runner resolved (or, a stamp
  taken on a partition without a serial, its drive name is the one that serial resolves to).

## 9. The pilot (`RLKV_T282_MODE=pilot RLKV_T282_SCHEDULE=ssd`; on this DRAFT; `--drive-busy-pilot`)
Arm so alone, 800 requests, **q s q y** of 200: one drive-busy and one link + drive phase of the session's own length, each after a
quiet one, so the writer's budget and the guard are judged over a phase as long as the session's. so is the arm whose decision lines
carry the own rate (`own_mbps`) and it always preloads, so the server reads all through. The guard runs with `--watch-only`. The pilot
PASSES only if all three hold:
1. **the twin reads the path quiet in the drive-busy phase:** on at least 90 % of its hits with a remote part (the decision's `twin=0`);
2. **the cache server's chunk reads slow down and the own rate falls there:** the median slowest chunk read per guard sample in the
   drive-busy phase at least 2 x the quiet phases' (the calibration's level halves the read rate at least), and the median own rate
   (`own_mbps`, decisions priced while the flag read quiet) there at most 0.9 x the quiet phases';
3. **the writer never reaches its cap and the guard stops nothing:** no start ends at its cap, and no guard sample is marked STOP
   with the thresholds it ran with.
It also prints what section 10 needs: the writers' rate a start, the drive's write rate, the smallest slowest-read and backlog
thresholds at which these samples stop nothing. A pilot that fails is reported; the user decides (another level, other thresholds,
or no session).

## 10. The level, the pilots and the expected values
The draft marked these slots "TO BE FILLED after the calibration / pilot". All are filled below, from the calibration, three pilots and
the level test.
- **The first pilot, 128 reading threads (12-16, lm_tspp1): FAILS condition 1** (the twin quiet on 14 of 16 drive-busy hits, 88 %; no
  other job was on the link, so the likely cause is the host's own preloads). 2a (11 -> 66 ms), 2b (1,072 -> 565 MB/s) and 3 pass. Its
  level also leaves nothing to decide: the loaded hits took 0.87 s (median) against 0.80 s of recompute, the own rate (508-606 MB/s)
  stays at the quiet price (540), and the switch changed 0 of 31 choices. The cause: the cache server reads a chunk in ONE O_DIRECT
  request, whose parts the drive serves in parallel; the local tier's loads (section 2 of `docs/notes/ssd_busy_by_reads_2026-12-16.md`)
  read small parts one after another. The server's own read beside N threads, no engine (2 readers, 20 s a level, median a chunk):
  none 7.5 ms, 128 87 ms, 256 127 ms, **512 343 ms**, 896 951 ms, none 5.0 ms.
- **The job and its level for the second pilot (lm_tspp2) and the sessions:** `RLKV_T282_SSD_JOB=reads`, `RLKV_T282_WRITERS=1`,
  `RLKV_T282_READ_THREADS=512`: about 4.7 s a 13-chunk hit, the size of the CPU-busy sessions' slow loads (3.8 s). The pilot's
  conditions are unchanged. Every level tried is reported.
- **The second pilot, 512 reading threads (12-16, lm_tspp2): FAILS condition 3 and is not usable.** 1 passes (the twin quiet on 96 % of
  81 drive-busy hits); 2a (slowest chunk read, median 8 -> 120 ms) and 2b (own rate 864 -> 296 MB/s) pass. 3 fails: the server's write
  backlog reached 32.5 GB (limit 4 GB). 14 of 800 requests failed: a chunk read longer than LMCache's 10 s limit is dropped, and the
  engine then fails the request. The server got about 450 MB/s of new chunks and wrote out 181 MB/s; a read of a chunk still waiting to be
  written out waits for it. The switch acts at this level: 58 of 104 choices changed; a loaded hit took 4.02 s, recompute 0.88 s.
- **The level test (12-17, no engine):** a cache server of the same code, with PUTs at 450 MB/s and two readers of 13-chunk hits beside N
  reading threads, 60 s a level. Columns: a chunk read (median, worst), a hit with the link, the backlog at the end and its growth.

  | threads | chunk, ms | worst, ms | hit, s | backlog, GB | growth, MB/s |
  |---|---|---|---|---|---|
  | 0 | 8.8 / 8.4 | 775 / 1,075 | 0.30 | 1.8 / 1.1 | +39 / +24 |
  | 128 | 70 | 5,234 | 1.13 | 0.3 | -128 |
  | **192** | 106 | 4,642 | 1.88 | 2.2 | -100 |
  | 256 | 115 | 5,470 | 2.00 | 9.2 | +53 |
  | 320 | 182 | 3,503 | 2.90 | 15.3 | +189 |
  | 384 | 193 | 934 | 2.94 | 12.8 | +201 |
  | 512 | 182 | 6,474 | 3.18 | 19.5 | +278 |

  Against the pilots: 128 threads 70 ms a chunk (pilot 66) and 1.13 s a hit (pilot 0.87); 512 threads the backlog grows in both, 3.18 s a
  hit (pilot 4.02). The test agrees with the runs within about 30 %, so it picks the level; the pilot decides. From 320 threads on some
  chunks had left the test server's 150 GB cap; those reads are not in the times.
- **The job and its level for the third and last pilot (lm_tspp3):** `RLKV_T282_READ_THREADS=192`, the only level where the writes keep up,
  every chunk read stays under 5 s and a hit is clearly slower than recomputing it. Its conditions: the four above, unchanged, and no
  failed request. If it fails, no session runs and the levels tried are reported.
- **The third pilot, 192 reading threads (12-17, lm_tspp3): PASSES all four conditions.** 800 of 800 requests served. (1) the twin quiet on
  95 % of 44 drive-busy hits; (2a) the slowest chunk read, median 9 -> 158 ms; (2b) the own rate 938 -> 341 MB/s while the path read
  quiet; (3) no sample marked STOP, the largest backlog 6.0 GB and shrinking. The job read 4,388 and 4,373 MB/s a start.
- **The level of the sessions:** `RLKV_T282_SSD_JOB=reads`, `RLKV_T282_WRITERS=1`, `RLKV_T282_READ_THREADS=192`.
- **The job's least rate** (`RLKV_T282_WRITER_MIN_MBPS`): 3,000 MB/s read (the pilot's starts: 4,388 and 4,373).
- **The drive guard's thresholds:** `RLKV_KV_GUARD_SLOW_READ_MS` **2000**, `_SLOW_K` 3, `_SLOW_N` 5, `_BACKLOG_BYTES` **12000000000**,
  `_BACKLOG_M` 6. Both amended on 2026-12-17 (the user's decisions), each set from the guard's samples alone; no TTFT was compared.
  - 12:19, the read threshold 500 -> 2,000 ms: the first launch kept the default 500 ms (the pilot's largest sample: 443 ms), and the
    guard stopped lm_wf1's first arm (s, 600 of 2,000 requests) about 10 s into its first drive-busy phase, at 554, 568 and 615 ms: the
    writes queued when the job began, and reads waited for them. 2,000 ms is five times under LMCache's 10 s limit, where requests
    fail. Correction (14:20): in the second pilot the read rule fires at 20:46:11 at 500 and at 2,000 ms alike, AFTER the first
    cancelled read (20:46:05). The read rule does not warn early; the backlog rule does. Both sessions started again from their first arm.
  - 14:20, the backlog threshold 4 -> 12 GB: the guard stopped lm_wf1's second arm (so) a minute into its first drive-busy phase, the
    backlog having grown in 6 samples in a row to 5.4 GB; the slowest read stayed at most 305 ms. The good runs peak near 6 GB and
    drain (the third pilot 6.0, lm_wf1vs 5.9, lm_wf1vso 5.4); the second pilot's backlog grew to 30 GB before its requests failed. The
    rule (6 rising samples) at 12 GB stops none of the good runs and stops the second pilot at 20:45:11, 55 s before its first
    cancelled read (at 4 GB: 85 s). The banked arm lm_wf1vs is kept: the backlog rule never came near firing in it (5.9 GB at most,
    never 6 rising samples above 4 GB), so it would have run the same under 12 GB. Session lm_wf1 continues from so (logs/T282_RESUME).
- **The expected values, written before any session arm: LEVEL for TTFT.** In the CPU-busy sessions the own rate changed 240 choices a run
  and gave so - s -3.53 +- 1.08 s in the CPU-busy phases: 131 quiet-path hits a phase, each changed load 2.85 s against 1.2 s of
  recompute. Here the pilot's drive-busy phase had 42 such hits and 16 changed choices, and a load costs 1.9 s against 0.9 s. Scaled by
  both: so - s and eo - e about -0.3 to -1.1 s in the drive-busy phases, -0.2 to -0.5 s over (b), -0.1 to -0.2 s over (a), against
  standard errors of about 0.7-1.1 s and 0.3-0.5 s. A gain beyond 2 SE would be a surprise. What the sessions can show is the
  mechanism: the twin quiet, the own rate down, and the loaded hits' predicted time against the measured one, with and without it.

## 11. Limits
- **One session, one model, one kind of other job on the drive, an emulated network on one machine;** stage 4's and T289's limits stand.
- **The neighbour reads** (amended 12-16). One that writes, steadily or in bursts, is not tested.
- **The own rate's window and estimator were chosen on the CPU-busy logs** (T289); a busy drive is their first test.
- **A phase is counted in completed requests**, so a drive-busy phase lasts longer in time than a quiet one; the writer's budget
  a start must outlast it (the pilot's condition 3).
- **The guard watches the drive the experiment makes busy.** Its thresholds are raised for this session only, from the pilot's numbers;
  every other session keeps the defaults.
- **New on its first live run:** the driver's letter y and its writer level, the writer under taskset beside the network run, the
  guard's watch-only mode, the reader's drive-busy checks and readings.

**12-17:** the second session (lm_wf2) was cancelled by the user after the first one had been read; the result above stands on one session.
