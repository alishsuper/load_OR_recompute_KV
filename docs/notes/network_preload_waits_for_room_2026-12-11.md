# The fetch from the remote cache waits for pinned room: can decision 2 beat always preload by choosing WHEN to fetch? (T286) -- REGISTRATION

**Status: DRAFT (2026-12-11). The log case, the code, its tests and this note are built; nothing has run on the engine. The session names are the main session's to fix before the first start; the bars below are set from the noise already measured and become binding with the status.**

## 1. The question
In stage 4 (`docs/notes/network_cache_on_a_drive_2026-12-09.md`: the remote cache on a drive, 400 GB) decision 2 as built -- a gate
that refuses a preload -- was slower than always preloading (v - u +0.98 +- 0.15 s, d - c +0.28 +- 0.15 s over a run). Refusing
can only remove a fetch, and a partly fetched hit is still used at admission. A decision 2 can beat always preload only by doing
something always preload does not. Two candidates were put to the logs BEFORE anything was built: the ORDER of the fetches, and
their TIMING. **The logs leave one: where the pinned budget is full, always preload gives a fetch up; does a fetch that WAITS for
the room instead lower TTFT -- with the twin and without?**

## 2. The case from the logs (read-only, 12-10 night; stage 4's always-preload runs u and c of sessions lm_ty1 and lm_ty2; the scripts and their full output are kept outside the repository, `~/rlkv_ops/step29/order_and_timing/`)
Times were rebuilt from the engine's log (each line takes the time of the last millisecond-stamped line before it; tied to the
client's clock through the decision lines: median error 0.05 s). Four runs of 2,000 requests; figures are given in the order
lm_ty1 u, lm_ty1 c, lm_ty2 u, lm_ty2 c, or as their range.

**2a. Order: nothing to gain.** Admission order is arrival order (4-7 exceptions in about 1,712 admissions a run) and the remote
promoter's queue is keyed by arrival, so each worker's fetches already ran in admission order: of 1,609-1,622 fetches a worker,
none was for a request admitted earlier than the one before it. What an order rule could still win is the chunk in flight when
its request is admitted (746-897 worker-chunks a run, 2 % of what was fetched): every other chunk a late preload fetched was
used, because the prefix in CPU memory is loaded at admission. Had all of those become usable chunks -- which needs the
admission time known in advance -- the mean TTFT would be lower by at most 0.13-0.16 s (0.20-0.25 s with the generous factors of
2c). That is the paired noise of one run. **Not built.**

**2b. The pinned budget does end fetches, where the path is free.**

| run | worker-chunks asked | pinned at admission | fetches ended for room | requests cut by the budget | chunks never fetched for room |
|---|---|---|---|---|---|
| lm_ty1 u | 57,756 | 39,806 (69 %) | 331 | 213 | 4,951 |
| lm_ty1 c | 58,008 | 40,755 (70 %) | 243 | 163 | 3,647 |
| lm_ty2 u | 57,868 | 42,880 (74 %) | 208 | 136 | 3,072 |
| lm_ty2 c | 58,092 | 41,783 (72 %) | 340 | 245 | 5,157 |

A worker's budget is 2 GiB (half of the 4 GB CPU tier: 128 chunks; a hit is 13 or 26). It is reached in the quiet and on-off
phases almost only -- in the steady-busy phases the link is the limit (about 300 of 337 preloads still loading at admission, 0-11
cut for room). When it is full the promoter does not wait: the fetch in hand ends (`end=no_room`), and so does each queued fetch it
takes up while the budget stays full; those requests are not taken up again. A finished preload sits pinned 4.4-6.6 s before
its request's admission, and because the fetches run in admission order the pins that fill the budget are those of the
requests admitted NEXT: the room comes back before the cut request's own turn.

**2c. What a second of work is worth.** The client is a closed loop, so a request's wait is the time the engine needs for the
requests admitted before it. Measured in each run: a waiting request sees 9.2 admissions during its wait of 12.7-13.1 s, and their
admission-time loads, their computed tokens x p and their arrival lookups add up to 77-79 % of that wait (74-82 % in every phase
type of every run). Least squares over a run's about 1,570 waiting requests: wait = 0.82-0.95 x loads + 1.49-1.67 x (tokens x p)
+ 0.24-0.40 x lookups. The bounds use the factors 1.0 and 1.6 (in brackets 0.9 and 1.0). Checked against a known difference:
stage 4's v admitted 0.73 s more work during a wait than u in the same session; the model gives +0.95 s of wait, the logs +1.19 s.

**2d. Timing, replayed** (each worker's promoter as one server fetching a chunk at a time at its logged rate, the 128-chunk
budget, every admission at its logged time; the replay of the policy as built reproduces the log: requests whole on both workers
at admission 812 / 806 / 858 / 792 against 800 / 782 / 823 / 783 logged, fetches ended for room 328 / 239 / 181 / 332 against
327 / 242 / 209 / 335):

| policy | requests that become whole / stop being whole | mean TTFT lower by, whole run (s) |
|---|---|---|
| **a fetch waits for room** | 180 / 22, 133 / 25, 113 / 11, 206 / 21 | **0.51, 0.30, 0.32, 0.55** [0.46, 0.28, 0.29, 0.50] |
| started just in time by the clock (4 s margin), the true admission time known | 213 / 106, 185 / 120, 170 / 110, 246 / 116 | 0.37, 0.20, 0.08, 0.29 |
| started just in time by the clock (4 s margin), the wait forecast at arrival | 208 / 234, 183 / 229, 167 / 233, 222 / 216 | **-0.17, -0.18, -0.42, -0.12** |
| the same with an 8 s margin | 212 / 121, 168 / 120, 165 / 120, 235 / 117 | 0.24, 0.10, 0.08, 0.33 |

Waiting for room, by phase type: quiet 0.37-0.72 s, on-off 0.36-0.71 s, steady busy -0.11 to +0.03 s. Its ceiling -- every
request the budget cut whole in CPU memory at admission -- is 0.41-0.83 s [0.36-0.72].
The just-in-time start (T283: -1.20 s on the local tier with a 2 GB CPU tier) does worse here than waiting for room in each of
the four runs, and at T283's own margin it loses. There the budget was full all the time and two promoters read a hit in a
second; here the budget ends 5-9 % of the chunks, one promoter a worker runs about 2 s (quiet) to 17 s (steady busy) behind
arrivals, and the wait forecast at arrival ((requests ahead + 1) / the admission rate of the last 60 s) is off by 3.0-3.1 s on
average, 14-15 % of the preloaded requests being admitted more than 4 s before it: for those a start held for the clock is a
preload that does not happen (612-692 worker-fetches not started at a 4 s margin, 377-423 at 8 s). **Not built; `RLKV_PREFETCH_JIT` stays refused beside the remote
preload.** Waiting for room forecasts nothing.

## 3. What changes
`RLKV_PREFETCH_NET_ROOM_WAIT=1` (`lmcache_hook/rlkv_prefetch.py`; needs the remote preload active; off by default, and with it
unset every arm's behaviour, stats line and banners are what they were): a remote fetch that finds the pinned budget full waits
on the promoter thread -- until an admission (which wakes it) or the sweep took pins off, until the request in hand is itself
admitted (the fetch ends as any fetch stopped at admission), or until `RLKV_PREFETCH_NET_ROOM_WAIT_S` (30) passed (the fetch
ends `no_room`, as built). The promoter fetches nothing while it waits: every other queued request is admitted later and needs
the same room. The time waited is in the fetch's line (`room_waits=`, `room_ms=`) and is kept out of the rate the fetch is
priced at. Counters `pf_net_room_*`. Decision 1, the lookup, the guard for the worker's one connection, the budget's size and
the stop at admission are untouched.

## 4. Arms (the drive runner `experiments/network_tier/run_network_cache_on_a_drive.sh`; 2,000 requests, ten phases of 200: q t q o q t q o q o; everything else stage 4's)
| arm | is | settings added to its control |
|---|---|---|
| p | decision 1 using the twin + always preload, the arrival lookup in one exchange (T284) -- the control of m | none |
| **m** | **decision 1 using the twin + decision 2: the fetch waits for pinned room** | `RLKV_PREFETCH_NET_ROOM_WAIT=1` |
| q | decision 1 + always preload, no twin, the arrival lookup in one exchange -- the control of x | none |
| **x** | **decision 1 + decision 2 without the twin: the same** | `RLKV_PREFETCH_NET_ROOM_WAIT=1` |
| z, j | T285's h and i (decision 2 fetches what fits, with / without the twin) + the same switch: what fits AND when | defined and preflighted; run only if T285's result supports it, and then described (section 6) |

The wait itself reads neither the twin nor a rate: m and x differ, as p and q do, in where decision 1 takes the path's state.
Only (b) of the two candidates is built, so there is nothing to tell apart inside decision 2: a session is the four cells
`RLKV_T282_ARMS="p m q x"`, each treatment beside its control.

## 5. Sessions
Two, back to back, the second in reverse order (`RLKV_T282_SESSIONS="<s1> forward|<s2> reverse"`): p m q x, then x q m p. The
names are fixed by the main session and written here before the status changes. About 1.6 h a cell with its cool-down: about
6.5 h a session.

## 6. Readings (`tools/analysis/analyze_network_preload.py --room-session lm_<s1> lm_<s2>`; TTFT per request joined by index within a session; the 25-request block bootstrap over both sessions' blocks)
The noise these bars sit in: a paired difference of two arms of one session carries +-0.12 to +-0.19 s over a run (stage 4), so
the two sessions pooled carry about +-0.09 to +-0.13 s; the same busy phase differs by about 1 s between sessions.
- **R1, with the twin: m - p over the whole run, pooled.** HELPS below -2 SE, HURTS above +2 SE, LEVEL otherwise. Predicted
  from the replay: -0.3 to -0.5 s (quiet -0.4 to -0.7, on-off -0.4 to -0.7, steady busy 0).
- **R2, without the twin: x - q**, the same words, the same prediction.
- **The claim "decision 1 + decision 2 beats decision 1 + always preload" stands, for a row, when its reading is HELPS pooled
  AND the two sessions' own differences are both negative. It fails if the pooled reading is LEVEL or HURTS, or if the two
  sessions disagree in sign.** The replay's lower figure (0.28 s) is at the edge of 2 pooled SE: LEVEL is a possible outcome
  of a mechanism that works, and the note will say LEVEL.
- **R3, the mechanism (required before a HELPS is attributed to the wait), in every m and x run against its control in the same
  session:** (i) fetches ended for room (`pf_no_room`, the workers summed) at most a quarter of the control's (predicted: the
  capped waits only, near none); (ii) the share of requests with a preload that are whole in CPU memory on every worker at
  admission, the quiet and on-off phases together, at least 5 points above the control's (the replay: +8 to +14 points, 104-181
  more of about 1,280). A HELPS with (i) or (ii) not met is reported as NOT EXPLAINED by the wait.
- **Per phase type** (quiet, on-off, steady busy): m - p and x - q with the same words, DESCRIBED. The steady-busy phases are
  where the wait should do nothing (the budget is not reached there); a steady-busy difference is one busy link's share against
  another's and carries no claim either way.
- **The harm watched:** the pinned total stays at the budget for longer, and the CPU tier is also the store path's buffer. Per
  arm: the store path's waits for room (`pf_cpu_stalls`) and the preloads refused for them, beside the control's. **The claim
  also fails for a row if** its arm shows such waits where its control shows none and its quiet or on-off reading is HURTS.
- **z and j, if run:** z - h, z - p, j - i, j - q with the same words, DESCRIBED (their bars are T285's registration's).
- **x - m** (the wait without against with the twin): described.
- NOT READ: an arm that failed a check (section 7). RUNNING: a session or an arm is missing.

## 7. Checks (an arm that fails one is not banked)
- **The library's preflight** (no engine): m, x, z and j announce the banners of the arm each extends, the arrival lookup in one
  exchange and `PREFETCH NET ROOM WAIT ACTIVE max_s=30`; no NOT ACTIVE banner; m differs from p, x from q, z from h and j from i
  in the wait's switch only; no other arm carries it; x and j name no twin and no port.
- **The cache server answers the batched existence query** (asked before each of these cells, as for p and q).
- **The effect gate** (`tools/guards/effect_gate.py`, keyed on the banner, at every 300 requests and at the end): the wait's
  counters are in the stats line; by the arm's end a fetch has waited (`pf_net_room_waits` > 0 -- an arm that never found the
  budget full is always preload under another name; a note while the arm runs); no fetch ended for room without waiting
  (`pf_no_room` not above the waits ended by the cap); an arm without the banner shows no wait.
- Every check stage 4 runs beside an arm (the middle link follows the schedule, the twin answers, the preload moves bytes, the
  store's checks, the guard beside the arm).
- **The launcher** starts these arms only while this note reads BINDING (z and j: T285's registration too) and refuses a
  session name that is taken.

## 8. Disclosures
- **The prediction is a replay's.** It held every admission at its logged time (earlier admissions would shorten the waits the
  preloads have), re-timed fetches at their logged rates, and reproduces the logged counts within 1-4 % (requests whole) and
  0-13 % (fetches ended for room). The TTFT figures rest on the work model of 2c, which accounts for 77-79 % of a wait.
- **A modest effect.** The predicted gain is about 2 to 5 pooled SE; it sits in the quiet and on-off phases. The whole of what any
  preload could still add over always preload in these runs is 3.2-4.5 s, most of it link capacity in the steady-busy phases,
  which no rule about when to fetch reaches.
- **The promoter idles while it waits** (at most 30 s a wait). If the pins ahead are not released by admissions (a request
  that left the queue without one), the wait ends by its cap and by the request's own admission; the counters separate the
  three ends.
- **More is pinned for longer.** The budget's size is unchanged, but it stays full where the fetch as built gave up; the store
  path's waits for room are read beside the control's (section 6).
- **The controls are new themselves:** p and q (the arrival lookup in one exchange) first ran on 12-11; this note's bars do
  not depend on their level, only on the paired differences.
- **The wait uses no twin.** "With the twin and without" is decision 1's flag, as in p and q.
- **New code on its first live run:** the wait in a worker's promoter beside real admissions; the notification from the
  admission path (taken with no lock of the hook held); the effect checks; the reader's `--room-session`; the runner's cells m
  and x and the launcher's refusals.
- One model (Llama-3.1-8B), an emulated three-switch network on one machine with the cache server's store on the same machine,
  one traffic pattern, two sessions.
