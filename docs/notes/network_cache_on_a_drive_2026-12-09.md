# The network tier with the remote cache on a drive: at the size of the local tier, do the decisions and the twin matter more? (T282) -- REGISTRATION

**Status: BINDING since 2026-12-09 20:30, after the pilot (section 5a) and before the session. Settings as drafted: the store on the drive at 400 GB with reads past the page cache, 8 competing flows, on-off halves of 20 s, the quiet path's rate 540 MB/s a worker; the drive guard's thresholds unchanged (the pilot's slowest chunk read: median 24 ms, worst 51 ms, against the 500 ms rule). The first start runs u, c, a (see the last section); v and d follow by a second start -- the pilot met their condition.**

## 1. The question
Stage 3 (`docs/notes/network_preload_2026-12-08.md`, T281) ran both decisions with the KV cache three switches away, held in the
cache server's memory under a 45 GB cap. At that size about 27 % of the requests had a hit (the rule's decision lines, arm t),
against about 86 % on the local tier of the published table: most of what an arm stored (about 1.4 TB over 2,000 requests, the
server's own counters) had been evicted before it was asked for again. The decisions can only act on a hit.
**With the remote cache at the local tier's size -- 400 GB, on an NVMe drive behind the cache server -- do the decisions
(load or recompute; preload while a request waits) and the twin's view of the path matter more than they did at 45 GB?**

## 2. Setup
Stage 3's, unchanged, except where the cache lives: the three-switch network with the 10 Gbit/s middle link, NDTwin and
`twin_poller.py`, the traffic agent (8 competing flows; on-off halves of 20 s), the engine (vLLM 0.27.1 + LMCache 0.5.4 + our
hook, Llama-3.1-8B, TP 2, B = 4, the CPU tier 4 GB a rank, stoch_a_w16 arrivals), the request set (hiloc4800T3L), the remote tier
`lm://10.78.0.2:65432` with no local disk tier in the engine, the quiet path's rate 540 MB/s a worker, every sampler and effect
check. The runner (`experiments/network_tier/run_network_cache_on_a_drive.sh`) sources stage 3's runner, which is not changed, up
to its arm list: the per-arm environments, the treatment preflight, the engine's command line and the checks are the same lines.

**The store.** `kv_server.py --disk-dir /mnt/tier/kv_cache_store --disk-cap-gb 400` (`experiments/network_tier/kv_disk_store.py`):
one file per chunk, the index in the server's memory, an LRU cap of 400 GB on the directory, every GET read from the device with
O_DIRECT (the host has more than 100 GB of free memory: left to the page cache, most GETs would be memory copies). Stores are
buffered and written out by the server's background threads. The server is switched to this store without touching the network:
`sudo bash experiments/network_tier/setup_twin_topology.sh cache-server disk /mnt/tier/kv_cache_store 400` (and
`cache-server memory 45` puts stage 3's store back).
The runner refuses to start unless the server's STATS say: the disk store, that directory, 400 GB, reads that bypass the page
cache (`o_direct`; the fallback `fadvise` only with the server's reason printed in the log). Before every arm the store is
CLEARed (a full store takes minutes; the runner waits up to 900 s) and must then be empty in the server's index and on the drive,
with at least 420 GB free on the file system.

## 3. Arms (ONE session, lm_ty1, in this order: v d u c a)
| arm | policy | settings |
|---|---|---|
| v | decision 1 + decision 2, both using the twin | stage 3's arm v: the twin's flag for the rule, the remote preload, `RLKV_PREFETCH_NET_TWIN_GATE=deadline` |
| d | decision 1 + decision 2, own measurements | stage 3's arm d: `RLKV_SCHED_NET_SELF_FLAG=1`, the remote preload, `RLKV_PREFETCH_NET_SELF_GATE=deadline` |
| u | decision 1 using the twin + always preload | stage 3's arm u: v without the gate |
| c | decision 1 + always preload | stage 3's arm c: d without the gate |
| a | always load | LMCache with the remote tier; nothing of ours decides |
Always recompute is NOT run: it never loads, so the store's size cannot reach it. The reader shows its mean from stage 3's
sessions (lm_tx1, lm_tx2), labelled reused, and tests no difference against it. Arms t and b (decision 1 alone) are not run.

## 4. Phases
2,000 requests an arm; ten phases of 200 completions: q t q o q t q o q o (quiet / steady busy / on-off) -- stage 3's schedule.
About 1.6 h an arm with its cool-down: about 8 h for the session.

## 5. The pilot (before the session; `RLKV_T282_MODE=pilot`, session lm_typ1: arm u only, 300 requests, q t q of 100)
Reader: `tools/analysis/analyze_network_preload.py --drive-pilot lm_typ1`. This is the first time the engine meets a cache
server that reads from a drive. It must show, or the code or a setting changes and the pilot runs again:
- **the store is the drive:** the server's line reads `disk`, `o_direct`, and the bytes its GETs served are bytes the drive read;
- **the drive guard watched the whole arm** (every sample answered) **and stopped nothing**; the median of the slowest read of a
  chunk per sample and the largest write backlog are read here, and the guard's thresholds (section 7) are kept or reset from
  them before this note is made binding;
- **the engine's checks pass as in stage 3:** the preload runs (started, bytes, finished before admission), the middle link
  follows the schedule, the twin answers;
- **hits are served from the drive.** With 300 requests the store stays far below its cap, so the pilot's hit share is not the
  session's; it only shows that a stored chunk comes back.

## 5a. The pilot's outcome (12-09 19:47-20:18; lm_typ1, arm u, 300 requests, q t q of 100; NOT a result)
- The drive: 363 of 363 guard samples answered, nothing stopped; the slowest read of a chunk per sample median 24.2 ms, worst 50.7 ms;
  the slowest write 117 ms; the largest write backlog 0.03 GB; the device up to 784 MB/s read, 524 MB/s written; no error, no
  "no room". The server stored 187.9 GB, served 67.4 GB in 4,015 GETs, evicted nothing (179.7 GB held at the end).
- The hit share: 166 of 300 requests (55 %, LMCache's line) / 150 of 300 (50 %, the rule's decision lines), on a cache still filling,
  against about 27 % at 45 GB in memory.
- The preload reaches its limits where the path is full: in the steady-busy phase 23 of 55 hits (42 %) were in CPU memory at
  admission (stage 3: 69-75 %); 32 of 53 preloads were still in flight at admission; the pinned budget refused 22 starts over the
  run. Quiet phases: 72 of 95 hits (76 %) in CPU memory. So the condition for the decision-2 rows (v, d) is met: they are added by a
  second start after the first three rows.
- TTFT (not a result): quiet 16.17 s, steady busy 18.25 s. The arrival lookup: mean 121 ms, longest 0.76 s.

## 6. Readings (DESCRIBED: one session; `tools/analysis/analyze_network_preload.py --drive-session lm_ty1 --reuse-recompute lm_tx1 lm_tx2`)
Per request by index, per phase type (quiet, steady busy, on-off) and the whole run; each arm's mean with its within-run SE
(the 25-request block bootstrap) and each difference with the same SE. The words HELPS (below -2 SE), LEVEL (within 2 SE),
HURTS (above +2 SE) are printed for orientation. **With one session none of them is a registered verdict:** stage 3 showed that
the host's share of the busy link varies between runs by more than the within-run SE carries (its section RESULT), so a
difference here is a description of this session.
- **d - v** -- both decisions: without against with the twin (does the twin matter once the cache is large?);
- **c - u** -- always preload: without against with the twin;
- **v - u** -- does deciding when to preload help, with the twin;
- **d - c** -- does deciding when to preload help, without the twin;
- **each of v, d, u, c against a** (always load): what the decisions are worth against the fixed policy that uses the cache;
- **the hit share:** per arm, the share of requests with a hit -- by LMCache's own line per request (every arm) and by the
  rule's decision lines (the measure of the 27 % at 45 GB) -- beside 27 % and 86 %. If the share does not rise well above
  stage 3's, the store's size was not what limited it, and that is this run's finding whatever the differences read.
- Also read, each with its mechanism: per arm the GET bytes the server served and the bytes the drive read, the preload's table
  (hits in CPU memory at admission, preloads queued / finished before admission, the gate's refusals), and the drive guard's
  summary (the median and the worst read of a chunk, the largest write backlog). A remote hit now costs the path AND a device
  read: if a load is slower than at 45 GB on the quiet path, the guard's read times say how much of it is the drive.
The comparison "more than at 45 GB" sets this session's differences beside stage 3's (R1, R2, R4 and its addendum's four) and
is a description: the two differ in the store, in the day, and in the number of sessions.

## 7. The stop rule for the drive
The runner writes to the tier drive through the cache server (an arm stored about 1.4 TB at 45 GB; expect the same order here),
so it obeys `logs/DRIVE_HOLD` like every SSD-writer run and passes the launch gate's room and drive checks. Beside every arm
`tools/guards/kv_drive_guard.py` samples the server's STATS and the device's counters every 5 s into
`logs/kv_drive_guard_<arm>.csv` and stops the arm (the user's instruction: any issue, stop) on:
1. any read, write or write-out error the store counts;
2. the slowest read of a chunk above 500 ms in 3 of 5 consecutive samples (a chunk of about 17 MB took 14-17 ms on the quiet
   drive when the store was built; one slow sample is not a stop);
3. the write backlog (`drop_pending_bytes`) above 4 GB and growing in 6 samples in a row (30 s): the stores outrun the drive;
4. a store that found no room under the cap (`put_no_room`);
5. the server's store no longer being the drive, or no STATS for 900 s.
On a stop: `logs/DRIVE_HOLD` and `logs/ARM_ALERT` with the reason and the last samples, the arm's client ended (the runner's
own stop path takes the engine down), the arm VOID by substrate and not retried, the session over; nothing is restarted and the
user decides. The existing drive keeper keeps watching the device as in every run. Thresholds are environment settings
(`RLKV_KV_GUARD_*`); a change after the pilot is written here before the status changes.

## 8. Disclosures
- **One session.** No registered verdict; within-run SE only; the order v d u c a is one order in time.
- **The cache server's drive is on the same machine as the engine.** The device read that a remote load now includes shares
  the host's CPUs and memory with the engine (the server is pinned to its four cores); on a real remote cache it would not.
  The path (three switches, the limited middle link) is still what a load crosses.
- **Reads bypass the page cache** (O_DIRECT): every GET is a device read. A deployment would keep a hot set in memory; this run
  measures the drive behind the cache, by design.
- **Always recompute is reused from stage 3** (45 GB in memory, another day): shown, not tested against.
- **Stage 3's limits stand:** one model, an emulated network on one machine, one traffic pattern; decision 1's quiet rate
  (540 MB/s a worker) was measured against the memory store -- if the drive makes a quiet load slower, the rule prices it from
  its own samples after the first loads, and the pilot's rates say how far off the registered constant is.
- **New code on its first live run:** the disk store under the engine's load, the guard, the server's restart sub-command, the
  runner's sourcing of stage 3's runner.
- The engine's provenance stamp does not record where the cache server keeps its chunks (the engine's environment is stage 3's);
  the store is in `logs/kv_server_<arm>.jsonl` (the server's STATS before and after each arm) and in the chain log.

## Rows of the first session (12-09 evening, the user after stage 3's dive: "three rows first")
The first start of the session runs u, c and a only (`RLKV_T282_ARMS="u c a"`): decision 1 using the twin + always preload, decision 1 +
always preload without the twin, always load. Reason: in every stage 3 run the two decision-2 rows (v, d) were level with always
preloading (the gate refused 15-18 of ~486 waiting hits), and each row writes ~1.4 TB to the drive. v and d are added by a second start
of the same session (banked cells are skipped) only if the pilot or the first rows show the preload reaching its pinned budget, read as
the share of hits that still have a remote part at admission well above stage 3's 22 %. If they are added they run after the first
three; the note will say so.

## RESULT of the first three rows (12-10 01:07; session lm_ty1, rows u, c, a; every check passed; the drive guard stopped nothing)
ONE session: the SEs are within the run; the words are described, not verdicts. Mean TTFT, s:

| phase | u decision 1 (twin) + always preload | c decision 1 + always preload | a always load | n recompute (reused, stage 3) |
|---|---|---|---|---|
| quiet | 11.10 | 10.91 | 15.33 | 18.13 |
| steady busy | 21.42 | 23.45 | 49.61 | 21.77 |
| on-off | 12.51 | 12.41 | 18.85 | 18.93 |
| whole run | 13.59 | 13.87 | 23.20 | 19.10 |

- The hit share reached the local tier's: 86 % of requests by the rule's decision lines (90 % by LMCache's line), against about 27 %
  at 45 GB in memory. The store held its 400 GB cap and evicted ~14,900 chunks a row.
- Against stage 3's 45 GB figures for the same rows (another cache; context): u 17.11 -> 13.59 over the run, quiet 15.82 -> 11.10,
  on-off 17.05 -> 12.51; steady busy 20.40 -> 21.42.
- c - u (the twin's worth with always preload): steady busy +2.03 +- 0.71, quiet -0.19 +- 0.10, on-off -0.09 +- 0.33, whole run
  +0.28 +- 0.20. At 45 GB this difference was 0.00 everywhere. One session: stage 3 showed a single busy phase can move by more
  than a second between runs.
- Why the twin can matter again: the preload no longer covers the hits. u had 49 % of its hits in CPU memory at admission over the
  run (stage 3: 78 %): quiet 63 %, on-off 52 %, steady busy 12 % -- there 296 of 336 preloads were still in flight at admission
  and were abandoned. Decision 1 again chooses for most hits on a full path, and the always-preload rows spend the full link on
  transfers that do not finish: the case for the decision-2 rows (v, d).
- Against the fixed policies: u leads always load by 9.63 +- 1.31 s over the run (28 s on a steadily full path) and always recompute
  (reused) by about 5.5 s; on a steadily full path u is level with always recompute (21.42 against 21.77).
- The drive: per row 660-810 GB stored and 850-1,020 GB read; the slowest read of a chunk per sample median 19-52 ms, worst 175-265 ms
  (the stop rule: 500 ms in 3 of 5 samples); the write backlog at most 0.15 GB; no error; never out of room.

## RESULT of both sessions (12-10 20:26; lm_ty1 forward, lm_ty2 reverse; rows u, c, v, d, a; 10 of 10 runs banked, every check passed)
lm_ty1's rows ran in two blocks (u, c, a on 12-09 night; v, d 14 h later); lm_ty2 ran all five back to back. Mean TTFT, s, session 1 /
session 2 / both (differences: per request by index, the 25-request block bootstrap over both sessions' blocks):

| row | quiet | steady busy | on-off | whole run |
|---|---|---|---|---|
| u decision 1 (twin) + always preload | 11.10 / 10.99 / 11.05 | 21.42 / 21.06 / 21.24 | 12.51 / 12.34 / 12.43 | 13.59 / 13.41 / 13.50 |
| c decision 1 + always preload | 10.91 / 11.10 / 11.00 | 23.45 / 20.70 / 22.08 | 12.41 / 12.34 / 12.38 | 13.87 / 13.39 / 13.63 |
| v decision 1 + decision 2, both twin | 11.24 / 11.66 / 11.45 | 23.21 / 24.09 / 23.65 | 13.52 / 13.30 / 13.41 | 14.32 / 14.64 / 14.48 |
| d decision 1 + decision 2 | 11.17 / 11.16 / 11.17 | 24.01 / 20.43 / 22.22 | 12.87 / 13.05 / 12.96 | 14.25 / 13.58 / 13.91 |
| a always load | 15.33 / 18.01 / 16.67 | 49.61 / 60.63 / 55.12 | 18.85 / 17.68 / 18.27 | 23.20 / 26.00 / 24.60 |
| n always recompute (reused, stage 3) | 18.13 | 21.77 | 18.93 | 19.10 |

- **The twin with always preload (c - u): no measurable worth.** Whole run +0.13 +- 0.12 s (by session +0.28 / -0.02); steady busy
  +0.83 +- 0.46 (session 1's +2.03 did not repeat: -0.36 in session 2); quiet -0.04 +- 0.07; on-off -0.05 +- 0.25.
- **The twin with decision 2 (d - v): the row WITH the twin is the slower one.** Whole run -0.56 +- 0.19 (by session -0.07 / -1.06).
- **Decision 2 against always preload: slower.** With the twin v - u = +0.98 +- 0.15 s over the run (+0.73 / +1.23 by session; steady
  busy +2.41 +- 0.58); without it d - c = +0.28 +- 0.15 (+0.38 / +0.19). Back to back in session 2 the order is the same.
- **Against the fixed policies:** u leads always load by 11.16 +- 1.25 s over the run (33.8 s on a steadily full path) and always
  recompute (reused) by about 5.6 s; every row of ours leads both over the run. On a steadily full path u is level with always
  recompute (21.24 against 21.77) and always load varies by 11 s between sessions.
- Read beside it (session 2, back to back): the arrival lookup's mean u 145 ms, c 160, d 197, v 220 -- the same order as the rows'
  TTFT; hits recomputed at admission u 134, c 81, d 190, v 285; preloads refused v 285, d 250; abandoned unfinished u 654, c 610,
  v 180, d 191. Decision 2's two workers decided apart in these runs (session 1: 214 of 275 refusals by one worker only).
- The drive: ten runs, no error, never out of room; the slowest read of a chunk at most 294 ms (the stop rule: 500 ms in 3 of 5
  samples); the guard stopped nothing.
- Limits: one model; an emulated network on one machine with the cache server's drive on the same machine; two sessions, one of
  them in two blocks; decision 2 as built decides per worker and all-or-nothing.
