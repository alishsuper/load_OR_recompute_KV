# The network tier: decision 2 fetches what fits, instead of all or nothing (T285) -- REGISTRATION

**Status: BINDING (2026-12-10 23:58; the user asked on 12-10 for this run in the queue and for both known causes to be tested together). The arms and the sessions are fixed in the section "The sessions as registered" at the end; its lines are the binding ones for these sessions. No arm of it had run when this line was written.**

## 1. The question
On the network tier (the KV cache three switches away, on a 400 GB drive behind the cache server: stage 4,
`docs/notes/network_cache_on_a_drive_2026-12-09.md`, T282) decision 2 decides, when a request ARRIVES, whether to fetch its cached
prefix from the remote cache into CPU memory while it waits. The rule of stages 3 and 4 (the "deadline gate") is all or nothing:
start the preload only if the WHOLE hit's transfer fits 0.8 of the predicted wait after the preloads queued ahead; else refuse.
In stage 4 that rule was slower than always preloading (v 14.32 s against u 13.59 s mean TTFT, session lm_ty1).
**If decision 2 fetches the part of the hit that fits -- the same number of chunks on both GPU workers, decided once at arrival --
does it beat all-or-nothing (f - v), and does deciding how much to fetch beat always fetching (f - u)?**

## 2. The case, from stage 4's logs (lm_ty1; `logs/serve_lmcache_lm_ty1v{u,v}_s16b4.log`, the client's results)
What the reader prints (`analyze_network_preload.py --drive-session lm_ty1`): u 13.59 s, v 14.32 s; v - u +0.73 +- 0.21 s on the
whole run (steady busy +1.79 +- 0.85, on-off +1.01 +- 0.28, quiet +0.14 +- 0.13; within-run SE). v refused 274 preloads and
abandoned 183; u refused none and abandoned 601 unfinished at admission. Yet u recomputed 131 hits in full at admission and v 289.

Read request by request:
- **A prefix is used.** In u, 608 preloads were unfinished at admission; 556 of them had at least one chunk in CPU memory on both
  workers (3,782 of the 11,585 chunks asked). Decision 1 then loaded the CPU prefix and recomputed the rest in 410 of them, loaded
  the rest from the remote tier in 65, found the hit whole in 44, and recomputed all of it in 37. Over the run, 440 of u's 1,714
  hits were "a prefix from CPU memory, the rest recomputed" (v: 131).
- **A refused request has nothing.** Of v's 289 full recomputes, 169 were requests whose preload the gate had refused (of 261
  refused requests with a decision line: 169 recomputed in full, 168 of them with not one chunk in CPU memory).
- **The two workers decided apart.** Each worker weighs the hit with its own backlog and its own rate. Of the 275 requests
  refused or dropped at the start, 214 were refused by ONE worker only: the other fetched its half (without the twin, arm d: 207
  of 314). At admission 7,593 chunks were held by one worker and not by the other (u: 4,022), and no decision can use a chunk
  only one worker holds. 150 of the full recomputes had such a one-sided fetch behind them (16 chunks a request on average);
  and where decision 1 read the worker that HAD its half, it priced the hit as in CPU memory while the other worker's half came
  over the busy link at admission: in the steady-busy phases the 56 hits priced as whole in CPU memory that a worker did not hold
  took 3.53 s from admission to the first token, against 1.07 s for the 91 that both workers held (on-off: 59 at 1.16 s against
  194 at 0.84 s; quiet: 64 at 1.12 s against 468 at 0.88 s). These counts are the reader's lines "one worker and not the other"
  (`--fit-session <any prefix> --controls lm_ty1`).
- **Not explained by the tokens recomputed.** Counted in hit tokens, u recomputed MORE than v (1.87 M against 1.65 M), and the
  rule's own priced cost of the hit part was about the same (388 ms a decision in u, 374 ms in v). The difference in TTFT is in the
  wait before admission (12.04 s against 12.66 s) and, in the busy phases, in the time after admission (1.69 s against 2.05 s):
  what v loses is link time on fetches nobody used and loads the rule did not price, and a queue that grows behind them.

**What the logs bound, and what they do not.** The time v lost directly: about 172 s in the hits priced as in CPU memory that a
worker did not hold (56 x 2.46 s + 59 x 0.32 s + 64 x 0.24 s), and at most about 174 s in the 150 full recomputes that had a
one-sided fetch (1.16 s priced each): together under 0.2 s a request over 2,000 requests. The measured gap v - u is 0.73 s, of which
0.62 s is waiting: the rest is the queue, which the logs do not bound. So the logs show the defect and a direct gain well below
the gap; whether the queue gives the rest back is what the run asks. **A LEVEL f - v is a possible outcome and is named below.**

## 3. What changes (`lmcache_hook/rlkv_net_fit.py`, and its lines in `rlkv_prefetch.py`)
A third mode of the gate, `fit` (`RLKV_PREFETCH_NET_TWIN_GATE=fit` with the twin, `RLKV_PREFETCH_NET_SELF_GATE=fit` without);
`deadline` and `skip` are untouched.
- **One number, taken once, at arrival, by the scheduler:**
  `K = min over the workers r of max { n : (B_r + n x c_r) / R_r <= 0.8 x W }`.
  W: the request's predicted wait (the deadline gate's estimate: the requests ahead plus itself over the admission rate of the
  last 60 s). c_r: one chunk's bytes on worker r. B_r: worker r's backlog -- the bytes of its preloads queued or in flight, each
  charged at the chunks it KEPT (a cut preload charges its prefix, a refused one nothing, a preload stopped at admission is
  released). R_r: the rate worker r can expect now -- the deadline gate's own function on r's numbers (with the twin: 540 MB/s
  while decision 1's flag reads quiet; while busy r's own rate if its last remote read is under 60 s old, else no more than the
  twin's left bandwidth over the workers; without the twin: r's own fresh rate, else 540 MB/s while the self flag reads quiet,
  else its last slow read held or 270 MB/s). Each worker publishes c_r, B_r and its rate samples in a small file whenever its
  backlog changes; the scheduler reads the files at the arrival.
- **The number rides in the lookup id** (`|k=<K>`, behind the gate's flag), so both workers read the same K. Each fetches the
  first min(K, its remote chunks) chunks of the hit, in order from the first remote chunk -- LMCache's lookup at admission counts
  the keys present before the first miss, CPU memory first, so K chunks in CPU memory are a K-chunk CPU hit and decision 1
  prices only the rest. K covering the hit: fetched whole, exactly as the deadline gate would. K = 0: nothing is fetched. No K
  (no worker has measured a chunk yet): whole.
- **What still holds:** the guard (the promoter waits for the lookups and admission-time loads on the worker's connection before
  every chunk), the pinned budget (charged chunk by chunk: a cut preload takes what it fetches), the stop at admission, the CPU
  tier's room. At its start a queued preload is CUT AGAIN, not dropped, when the path turned busy while it was queued (the chunks
  that still fit the time left at the busy rate; dropped only when not one fits). That second cut is each worker's own and can
  only shorten.
- **Two changes at once.** Against v, f changes (a) all-or-nothing into a prefix and (b) a decision per worker into one decision
  for both. f - v cannot separate them; the per-arm counts below say how much each could have moved.

## 4. Arms
| arm | policy | settings |
|---|---|---|
| f | decision 1 + decision 2, both using the twin, decision 2 fetching what fits | stage 4's arm v with `RLKV_PREFETCH_NET_TWIN_GATE=fit` in the place of `deadline`; nothing else differs (the runner's preflight compares the two environments) |
| g | the same on the host's own measurements (no twin) | stage 4's arm d with `RLKV_PREFETCH_NET_SELF_GATE=fit` in the place of `deadline` |
| h | f + the arrival lookup in one exchange with the cache server | f and `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` (T284's switch, as its arm y is to v); only on a tree that has that switch |
| i | g + the same (no twin) | g and `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` (as T284's arm q is to c) |
| p, q, y | T284's arms (u, c, v, each with the arrival lookup in one exchange) | when the session runs h and i beside them |
| v, u, d, c | stage 4's arms, unchanged | run again beside f and g in the same session (PROPOSED), or taken from lm_ty1 and labelled "not run side by side" |
Setup: stage 4's, unchanged -- the three-switch network, the 400 GB disk store behind the cache server with reads past the page
cache, Llama-3.1-8B at TP 2, B = 4, hiloc4800T3L, 2,000 requests an arm, the schedule q t q o q t q o q o of 200, 8 competing
flows, the quiet path's rate 540 MB/s a worker, the drive guard and its stop rule. The runner is stage 4's
(`experiments/network_tier/run_network_cache_on_a_drive.sh`, `RLKV_T282_ARMS` naming the cells in the order they run).
**PROPOSED session (to be fixed before BINDING):** one new session, `RLKV_T282_ARMS="v f u d g c"` -- each fit arm between the two
arms it is read against. About 1.6 h an arm.

## 5. Readings (DESCRIBED: one session; `tools/analysis/analyze_network_preload.py --fit-session <prefix> [--controls lm_ty1] --reuse-recompute lm_tx1 lm_tx2`)
Per request by index, per phase type and the whole run; each arm's mean with its within-run SE (the 25-request block bootstrap)
and each difference with the same SE; the words HELPS (below -2 SE), LEVEL (within 2 SE), HURTS (above +2 SE).
- **f - v: does it beat all-or-nothing?** -- and g - d, the same without the twin.
- **f - u: does deciding how much to fetch beat always fetching?** -- and g - c, the same without the twin.
- g - f (the fit without against with the twin), h - f and i - g (the arrival lookup in one exchange on top), described.
- **In a session of the lookup's arms (p h q i, and y): h - p and i - q** -- with the arrival lookup in one exchange, does
  deciding how much to fetch beat always fetching, with the twin and without; h - y (against all-or-nothing) and i - h.
- Per arm, with its mechanism: the hits recomputed at admission, in CPU memory at admission whole / in part / not at all; the
  requests kept whole, cut to a prefix (chunks kept of asked), with nothing fetched, cut again at the start; the requests whose
  two workers were given, or kept, different numbers of chunks; the chunks fetched; the preload's table of stage 4.

**With one session no word is a registered verdict** (stage 3: the host's share of the busy link varies between runs by more than
the within-run SE carries). The claim lines below say what the session would have to show for each claim to stand as described.
- "fetching what fits beats all-or-nothing" **fails if** f - v on the whole run is not below -2 SE (LEVEL or HURTS), or if f - v
  reads HURTS in the steady-busy phases.
- "deciding how much to fetch beats always fetching" **fails if** f - u on the whole run is not below -2 SE; "it costs nothing
  against always fetching" **fails if** f - u reads HURTS on the whole run.
- the mechanism (whatever the TTFT reads) **fails if** any request's two workers were GIVEN different numbers; or more than 5 %
  of the cut requests had workers keeping different numbers of chunks at the lookup; or half or more of the requests cut to a
  prefix were still recomputed in full at admission (v: 169 of 261 refused, 65 %); or the chunks held by one worker and not the
  other at admission (the reader's line "one worker and not the other", whole run) are not under half of v's in the same
  session (lm_ty1: 7,593).
- the same lines for g against d and c, for h against y and p, and for i against q (a session of the lookup's arms has no
  all-or-nothing arm without the twin: i has the f - u line only).
A comparison against an arm taken from lm_ty1 (another day) is printed "not side by side" and carries none of the lines above.

## 6. Effect checks (the arm is ended, not retried, on a FAIL; `tools/guards/effect_gate.py`, keyed on the gate's banner in fit mode)
At 300 requests and at the end: preloads started and bytes moved from the remote tier (stage 3's check); the scheduler computed
the number at arrival; the workers RECEIVED one (kept whole + cut + nothing fits > 0 -- with every preload "without a number" the
workers' files did not reach the scheduler and the arm is always-preload under another name); and once the path has read busy at
50 waiting arrivals (20 at the end), at least one preload cut to a prefix.

## 7. Disclosures
- **One session, one model, an emulated network on one machine**; stage 4's limits stand (the cache server's drive is on the
  engine's machine; reads bypass the page cache; always recompute is reused from stage 3 and never tested against).
- **The case was read from one session** (lm_ty1), after the fact. The log-based bound on the direct gain (under 0.2 s a request)
  is well below the gap it is asked to close (0.73 s); the rest is a queueing effect the logs do not bound.
- **Two changes at once** (section 3): a prefix instead of nothing, and one decision instead of one a worker.
- **The scheduler's view of a worker is a file**, rewritten when the worker's backlog changes (a preload queued, a preload over)
  and at every arrival's lookup; between those moments its rate samples can be older than the worker's own. The deadline gate
  read them on the worker itself.
- **The second cut at a preload's start is each worker's own**: it can leave the two workers with different numbers of chunks
  (counted; the usable prefix is the shorter one).
- **Decision 1 still reads one worker's split** (the every-rank count stays off, as in stage 4): with both workers fetching the
  same prefix the two splits should agree; where the pinned budget or the stop at admission ends one worker's preload early
  they will not (u: 4,022 one-sided chunks without any gate).
- **New code on its first live run:** the scheduler's computation at arrival, the workers' files, the number in the lookup id,
  the cut and the second cut, the effect checks, the reader's `--fit-session`.
- The engine's provenance stamp records the gate's mode (`RLKV_PREFETCH_NET_TWIN_GATE` / `RLKV_PREFETCH_NET_SELF_GATE`).

## The sessions as registered (12-10 23:58, before any arm)
Two sessions on the 400 GB drive store, back to back: lm_tz1 forward (p, h, q, i) and lm_tz2 reverse (i, q, h, p). All four arms
carry the lookup at arrival in one exchange on a connection of its own (T284), so the pairs differ only in decision 2:
p = decision 1 (twin) + always preload; h = decision 1 + decision 2 fetching what fits, both on the twin; q and i = the same pair
on the host's own measurements, no twin. Arms f, g, y, u, c do not run: the readings against all-or-nothing (f - v, h - y) and
the lookup's own worth beside its control (p - u, q - c) are NOT registered for these sessions; p and q beside stage 4's u and c
are described only ("not run side by side").

Readings, each per request by index over BOTH sessions' blocks (the 25-request block bootstrap of stage 4's result), whole run
first, then by phase type, and by session beside it:
- **h - p** (with the twin) and **i - q** (without): "decision 2 fetching what fits beats always preload" **fails if** the
  difference on the whole run over both sessions is not below -2 SE, or if the two sessions disagree in sign. "It costs nothing
  against always preload" **fails if** the difference reads above +2 SE over both sessions. Noise to read it against: stage 4's
  paired SE over two sessions was 0.12-0.19 s; identical arms differed by up to 0.5 s over a run between sessions (c: 13.87 /
  13.39) and by more than 1 s in the steady-busy phases.
- the mechanism lines of the list above, for h and for i (the two workers given the same number; cut requests not recomputed in
  full; the chunks held by one worker and not the other).
- Expected from the logs before the run (section on the case): the direct gain is bounded under about 0.2 s a request; LEVEL
  against always preload is a likely outcome and would be reported as such.
A cell that fails its effect checks is not banked and is reported; a drive alert stops the session and nothing restarts.

## RESULT of the registered sessions (12-11 10:04; lm_tz1 forward, lm_tz2 reverse; arms p, h, q, i; 8 of 8 runs banked, every effect check passed)
Mean TTFT over the run, s, session 1 / session 2 / both: p 13.45 / 13.61 / 13.53; h 13.76 / 13.39 / 13.57; q 13.99 / 14.08 /
14.03; i 13.85 / 13.55 / 13.70. Differences per request by index, the 25-request block bootstrap over both sessions' blocks:

| reading | whole run, both | session 1 | session 2 | quiet | steady busy | on-off |
|---|---|---|---|---|---|---|
| h - p (with the twin) | +0.04 +- 0.13 | +0.30 +- 0.17 | -0.22 +- 0.22 | +0.04 +- 0.09 | -0.36 +- 0.45 | +0.32 +- 0.28 |
| i - q (without) | -0.34 +- 0.21 | -0.14 +- 0.33 | -0.53 +- 0.27 | +0.24 +- 0.08 | -2.62 +- 0.88 | +0.22 +- 0.19 |
| p - q (the twin, always preload) | -0.51 +- 0.19 | -0.54 +- 0.28 | -0.48 +- 0.25 | +0.11 +- 0.09 | -2.98 +- 0.64 | +0.12 +- 0.27 |
| h - i (the twin, decision 2) | -0.13 +- 0.12 | -0.09 +- 0.18 | -0.16 +- 0.16 | -0.09 +- 0.10 | -0.72 +- 0.39 | +0.22 +- 0.23 |

- **"Decision 2 fetching what fits beats always preload": FAILS as registered, with the twin and without.** With the twin the
  difference is level and the sessions disagree in sign; without it both sessions are below zero but the difference over both is
  1.6 SE, short of the 2 SE registered. **"It costs nothing against always preload": STANDS** (neither reads above +2 SE).
- Against stage 4 (no fix; not side by side): decision 2's gap to always preload went from +0.98 +- 0.15 s with the twin and
  +0.28 +- 0.15 s without to level in both.
- By phase type without the twin: 2.6 +- 0.9 s ahead where the path is steadily full, 0.24 +- 0.08 s behind where it is quiet.
- Not registered, described only: with the lookup in one exchange, always preload with the twin leads always preload without it
  by 0.51 +- 0.19 s over the run in both sessions (steadily full: 2.98 +- 0.64 s); in stage 4, without the lookup's fix, the same
  pair read 0.13 +- 0.12 s.
- The mechanism (lm_tz1 h): the workers given one number -- requests refused or dropped by one worker only 1 (stage 4's v: 214);
  1,180 requests kept whole, 168 cut to a prefix, 121 with nothing fetched. The lookup at arrival: 2.4 ms a request on average,
  no fallback (stage 4: about 145 ms). The lookup's fix alone did not move always preload's TTFT (p 13.45 / 13.61 against u
  13.59 / 13.41, not side by side).
- The drive: eight runs, no error, the guard stopped nothing.
- Limits: as stage 4 (one model, an emulated network on one machine); no all-or-nothing arm in these sessions.
