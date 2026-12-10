# The lookup on the remote tier in one round trip: what does the preload's lookup cost the scheduler, and does removing it help? (T284) -- REGISTRATION

**Status: DRAFT (2026-12-10). The code, its tests and this note are built; nothing has run on the engine. The sessions, their names and the pilot are the main session's to fix; the readings below are DESCRIBED until then, and no bar is set here.**

## 1. The question
With the remote preload on (stage 3, `docs/notes/network_preload_2026-12-08.md`; stage 4,
`docs/notes/network_cache_on_a_drive_2026-12-09.md`), every request that will wait is looked up on the remote cache at its
arrival, on the scheduler's path: the scheduler sends one RPC to every GPU worker and waits for all of them, and nothing else is
scheduled meanwhile. Both stages reported the cost (95-121 ms a request, longest 3 s) and stage 3's dive found every class of
request slower -- also those without a hit -- in the phases where the host's share of the full link was low. Always load does not
pay this lookup. **If the lookup is answered in one exchange on a connection of its own, how much of its cost goes, and does the
arm get faster by it -- in which phases?**

## 2. What the finished runs say (read 12-10 from their logs; the case for running this)
- **Where the lookups are made.** The worker's lookup-server thread runs `LMCacheEngine.lookup` ->
  `StorageManager.batched_contains` -> `RemoteBackend.batched_contains`. LMCache 0.5.4's `lm://` connector has no batched
  contains, so the base class asks one key at a time until the first miss; each is `LMCServerConnector.exists`, a coroutine on
  the storage manager's ONE event loop: a blocking send and receive on the worker's ONE data socket. Every GET (a preload chunk,
  an admission-time load: the whole chunk received in one blocking call) and every PUT of that worker runs on the same loop.
- **The time is mostly the wait for the socket, and the round trips a key come on top.** The scheduler's own line per arrival
  (`RLKV-PF ... rtt_us=`), grouped by the request's chunks found on the server (the workers' `RLKV-PF-NET ... keys=` line; the
  keys asked are these plus the first miss):

  | the hit's chunks on the server | lm_tx1 u (45 GB): n, mean, median, 90th | lm_ty1 u (400 GB): n, mean, median, 90th |
  |---|---|---|
  | none, the whole request in CPU memory: nothing asked | 18, 2.9 ms, 3.1 ms, 3.8 ms | 13, 2.7 ms, 2.9 ms, 4.2 ms |
  | none, no hit: ONE key asked, a miss | 1,272, 96 ms, 6.8 ms, 228 ms | 172, 102 ms, 4.8 ms, 257 ms |
  | 13 | 405, 112 ms, 48 ms, 270 ms | 961, 139 ms, 51 ms, 364 ms |
  | 26 | 66, 144 ms, 119 ms, 335 ms | 611, 194 ms, 101 ms, 445 ms |

  One key costs about as much on average as thirteen: a lookup either finds the socket free (a few ms) or waits behind a
  transfer (hundreds of ms; the longest 3.0-3.3 s). Asking all keys in one exchange ON THE SAME SOCKET would remove only the part
  that grows with the keys (about 15-40 ms at 13 keys, 50-90 ms at 26); the connection of its own is what removes the rest.
- **How much of the run it is.** The scheduler was inside the arrival lookup for 191 s of lm_tx1 u's 3,189 s (6.0 %) and 284 s of
  lm_ty1 u's 2,536 s (11.2 %); in the steady-busy phases 51 s of 700 s (7.2 %) and 88 s of 743 s (11.8 %). Per phase type
  (lm_ty1 u): quiet mean 111 ms, steady busy 221 ms, on-off 166 ms.
- **The most the fix can gain.** While the scheduler is inside a lookup no engine step is scheduled. A request that waits W in the
  queue waits through that share of W; with the whole-run means of 17.10 s (lm_tx1 u) and 13.59 s (lm_ty1 u) and the shares
  above, that is at most about 1.0 s (45 GB) and 1.5 s (400 GB) of the mean TTFT -- an UPPER bound: it assumes every second
  inside a lookup was a second an engine step would otherwise have run, and that the batched lookup costs nothing. The
  session-to-session variation of a busy phase's mean (stage 3: 22.1-26.1 s under the same traffic, following the host's share
  of the link) is of the same size, so one session cannot carry a claim.
- **The admission-time lookup** (LMCache's own, before decision 1) takes the same path whenever the hit is not whole in CPU
  memory -- in every arm, always load included. Its time is not in the figures above.

## 3. What changes
- **The cache server** (`experiments/network_tier/kv_server.py`, both stores) answers a batched existence query on its CONTROL
  port: `EXISTS <a JSON list of key strings>` -> `{"ok": true, "n": N, "found": "1101..."}`. One exchange; the connection takes
  more of them; no EXIST counter and no LRU position moves; the store's lock is held for the index only, so the query waits
  behind no GET or PUT. Not a new command of the data protocol: LMCache's message is a fixed header with ONE key and a command
  enum its own deserializer rejects new values of. CLEAR / STATS / PING are answered as before; STATS carries the query's three
  counters only once one was served. **The running server must be restarted on the new code** (the user's
  `cache-server` step); `kv_server_ctl.py exists` tells the two apart, and the runners ask before each arm that needs it.
- **`RLKV_PREFETCH_NET_BATCH_LOOKUP=1`** (the worker; needs the remote preload active): the ARRIVAL lookup's
  `RemoteBackend.batched_contains` sends the keys the CPU tier did not hold in one `EXISTS`, on a kept-open connection of the
  worker's own to the control port (the remote URL's host, its port + 1), and returns what LMCache's own loop returns: the keys
  present before the first miss. Any error -- no connection, no reply within 300 ms, a server without the query, a reply that
  does not fit the question -- closes the connection, is counted, and LMCache's own per-key path answers; the batched path then
  rests 5 s. The lookup id, the pins, the preload and decision 1 are untouched.
- **`RLKV_SCHED_NET_BATCH_LOOKUP=1`**: the same for the admission-time lookup. Built and tested; in NO arm below unless the
  main session adds it (the runners' `RLKV_T281_SCHED_BATCH=1` / `RLKV_T282_BATCH_AT_ADMISSION=1` put it into p, q and r).
- **`RLKV_PREFETCH_NET_LOOKUP_SKIP=1`** (the scheduler; needs the twin's switch or the self flag active): NO arrival lookup is
  sent when (1) the path reads busy -- decision 1's flag after the twin's newest record is stepped into it, or the rule's self
  flag -- AND (2) one chunk does not fit: `chunk bytes / rate > 0.8 x predicted wait`, with the predicted wait = (requests ahead
  + 1) / the admission rate of the last 60 s (Little's law, the deadline gate's estimate); one chunk's bytes = the largest
  `bytes_per_chunk` the worker ranks publish on the rule's side channel; and the rate = what one worker can expect on the busy
  path: under the twin the fresh record's left bandwidth / 8 / the workers, never above the quiet rate (540 MB/s); under the
  self flag its last slow sample held, else 0.5 x the quiet rate. An unknown wait, chunk size or rate (no fresh record: the
  flag is the interface's) skips nothing. A skipped request has no preload; decision 1 at its admission is unchanged.
  What to expect: in the finished u arms the twin's records read busy with NO bandwidth left in 34 % (lm_ty1) and 44 % (lm_tx1)
  of the busy records -- there the skip acts whatever the wait; with 22 Mbit/s or more left one chunk fits a 15 s wait. Under
  the self flag the rate is its last slow sample (tens of MB/s in stage 3's busy phases) or 270 MB/s, and one chunk (about
  17 MB a worker) fits any wait over about a second: the skip then almost never acts, which is why arm r extends p (the twin)
  and no arm extends q with it.

## 4. Arms (stage 3's and stage 4's runners, through options; no arm of theirs is changed)
| arm | is | settings added |
|---|---|---|
| u | decision 1 using the twin + always preload (the control of p) | none: stage 3's arm u |
| p | u + the arrival lookup in one exchange | `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` |
| c | decision 1 on its own loads + always preload (the control of q) | none: stage 3's arm c |
| q | c + the arrival lookup in one exchange | `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` |
| r | p + no lookup when it cannot help | `RLKV_PREFETCH_NET_LOOKUP_SKIP=1 RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_RATE_WINDOW_S=60` |
| v | decision 1 + decision 2, both using the twin (the control of y) | none: stage 3's arm v |
| y | v + the arrival lookup in one exchange | `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` |

**Why y (added 12-10 on the main session's word, before anything ran).** Stage 4's first session read decision 2 slower than
always preloading (v 14.32 s against u 13.59 s over the run), with the arrival lookup at 203 ms a request in v against 150 ms
in u. y is to v what p is to u: if the gap v - u is the lookup's wait for the worker's socket, y - p closes it.

The 45 GB memory store: `RLKV_T281_LOOKUP_ARMS="p q r y" RLKV_T281_ONLY_ARMS="u p v y c q r"` (the cells run in that order:
each pair side by side). The 400 GB disk store: `RLKV_T282_ARMS` takes the four letters beside its own five and runs the cells
in the order it names them (`RLKV_T282_ARMS="u p v y c q"`; `RLKV_T282_LOOKUP_ARMS` / `RLKV_T282_ARM_ORDER` do the same in two
steps). 2,000 requests an arm, the ten phases q t q o q t q o q o, everything else stage 3's / stage 4's.
The design this note asks for runs a control beside its treatment in the same session. A session of the lookup's arms ALONE
(`RLKV_T282_ARMS="p y q"`, its controls u v c being those of lm_ty1 / lm_ty2) is cheaper and is the main session's choice for a
first night; the reader then shows p - u, y - v and q - c against the named earlier sessions (`--controls lm_ty1 lm_ty2`) and
labels them as NOT run side by side: stage 3 found the same arm's busy-phase mean moving by 4 s between runs with the host's share
of the link, so such a difference describes and cannot carry a claim -- y - p, inside the session, can.

## 5. Readings (DESCRIBED until the main session fixes the sessions and sets the bars)
Reader: `tools/analysis/analyze_network_preload.py --session lm_<suffix> ...` (45 GB) / `--drive-session lm_<suffix>` (400 GB).
- **p - u, q - c and y - v**, mean TTFT by request index, per phase type and the whole run, with the 25-request block bootstrap
  SE and the usual words at 2 SE (HELPS / LEVEL / HURTS); **r - p** the same; and **y - p** (does deciding when to preload help
  once the lookup is cheap: stage 4's v - u with the lookup's wait taken out of both).
- Per arm the hits at admission: how many, loaded, recomputed, whole in CPU memory -- per phase type (v recomputed more hits than
  u where its gate refused preloads: y against p shows whether that is still so).
- **The lookup's cost before and after**, per arm and phase type: the scheduler's own measure of every arrival lookup (count,
  mean, median, longest, seconds in all) -- the same line in every arm, so u against p and c against q are like for like; and
  in p, q, r the workers' batched exchanges (lookups, keys asked and found, the exchange's mean and longest time, fallbacks).
  In r the lookups not sent, and the skip's counters (consulted, quiet, busy and fits, busy and unknown).
- **Do the busy-phase means stop following the link share?** Per arm, each busy phase's mean TTFT beside the host's share of
  the middle link while the other traffic was on (the true counters), and the correlation over the arm's five busy phases; per
  pair, the same busy phase in both arms: the TTFT's difference beside the share's difference. Read as: in u and c a phase with
  a lower share is slower for every request; if the lookup is the path by which the full link reaches requests without a hit,
  p and q should show a weaker dependence, and p - u should be largest in the phases with the lowest share. Five phases a run:
  described, never a verdict; a later phase is faster in every arm (the cache fills), which the pair's differences cancel and
  the per-arm correlation does not.
- Fails if: p - u and q - c are LEVEL or HURTS in every phase type while the lookup's cost in p and q is a few ms -- then the
  lookup was not what slowed the busy phases, and the note says so.

## 6. Checks (an arm that fails one is not banked)
- **The runner's preflight** (no engine): p, q and r announce the banners of the arm each extends plus
  `PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300 ctl=10.78.0.2:65433` (r also `PREFETCH NET LOOKUP SKIP ACTIVE src=twin
  fit_frac=0.80`); no NOT ACTIVE banner; p differs from u, and q from c, in the lookup's switch only; r from p in the skip and the
  gate's two settings; no other arm carries a variable of the lookup.
- **The cache server answers the query** (`kv_server_ctl.py exists`), asked before each p / q / r cell; if not, the cell is not
  run (45 GB) or the session stops with an alert (400 GB).
- **The effect gate** (`tools/guards/effect_gate.py`, keyed on the banners, at every 300 requests and at the end): batched
  lookups > 0 with the fallbacks reported -- zero batched lookups FAILS (the arm would be its control under another name), and
  more fallbacks than batched lookups FAILS at the arm's end; in r the skip's counter present and consulted.
- Every check stage 3 / stage 4 runs beside an arm (the middle link follows the schedule, the twin answers, the preload moves
  bytes, the fused-copy fix; on the drive the store's checks and the drive guard).

## 7. The pilot (suggested; the main session decides)
u and p only, stage 3's pilot schedule, on the memory store. It is the first time: the engine's workers open the second
connection, through the three-switch network, to the control port; the batched query runs beside real PUTs and GETs on a full
link; the lookup's time is measured with the link full. It must show: batched lookups > 0 and (nearly) no fallbacks; p's arrival
lookup at a few ms in the quiet phases; what it costs in the busy phases (the open question: a small packet on its own TCP
flow still crosses the 10 Gbit/s token bucket, whose queue is at most 20 ms long and drops beyond that -- a dropped query
waits for a retransmission, and the 300 ms timeout then falls back); the same hit shares and preload counts in p as in u.

## 8. Disclosures
- **New code on the scheduler's path and in the worker's lookup**, covered by unit tests, by tests on LMCache 0.5.4's real
  `LMCacheEngine.lookup`, `StorageManager` and `RemoteBackend` against real cache servers on localhost (both stores: the same hit
  and the same pinned keys as the per-key path for a prefix fully present, partly present, absent, and behind a CPU part), and by
  the runner's preflight on the real hook -- and **never run on a live engine**. On localhost a batched lookup of 13 keys takes
  0.6 ms through `LMCacheEngine.lookup` (the exchange itself 0.1 ms; the per-key path on an idle socket 2.4-2.6 ms).
- The promoter still yields to every lookup in flight (and 50 ms after it) although a batched lookup no longer uses the data
  socket: left as it is, so that p and u differ in the lookup's path alone.
- A lookup that falls back pays the timeout (at most 300 ms) AND the per-key path; after a failure the batched path rests 5 s.
- The batched query asks for ALL the keys the CPU tier did not hold; LMCache's own path stops at the first miss. The answer
  returned is the same; the server's EXIST counters are not comparable between u and p (p's lookups count under `batch_*`).
- The skip trusts the twin's left bandwidth, which stage 3 found about 4.5x too low on a busy path: r may skip lookups whose
  preload would have arrived. r - p reads that.
- p, q and r are three more comparisons on sessions that also carry their controls; a single HELPS or HURTS among them at 2
  within-run SE is weak on its own, and the within-run SE does not carry the run-to-run variation of the link share.
- One model, an emulated three-switch network on one machine, one traffic pattern.
