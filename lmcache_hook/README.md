# lmcache_hook

The rule itself. Python modules loaded into vLLM 0.27.1 and LMCache 0.5.4 at start-up by `sitecustomize.py` when this folder is on
`PYTHONPATH`; every behaviour is off unless its `RLKV_*` variable is set (all switches, and the full `vllm serve` command:
`config/README.md`).

## Decision 1 -- load or recompute, when a request is admitted (`rlkv_sched_rule.py`)

For a hit of n cached tokens, recomputing costs `T_rec = n x p` (p: the GPU's measured time per token) and loading costs
`T_load = W_S + n x b / R` (b: KV bytes per token per GPU; R and W_S: the SSD's read rate and wait). The rule loads exactly the
cheapest part -- nothing, what is in CPU memory, or everything cached -- and ties within 10 % go to loading less. With a short
wait this is one threshold: **load if R > R\* = b / p**. R comes from the drive's own read latency (`/proc/diskstats`, every
second): while the drive reads quiet, the quiet drive's rate measured once per model; while it reads busy, the rate of the rule's
own recent loads, with no test reads sent into the busy drive.

## Decision 2 -- preload while the request waits (`rlkv_prefetch.py`)

Start copying the hit's SSD chunks into CPU memory if the copy **pays** (its drive time is under 0.9 x the recompute time it
saves) and **fits** (the drive's wait, the preloads queued ahead and this copy finish within 80 % of the predicted queue wait),
without pushing an earlier preload past its deadline. At admission the hit then loads from CPU memory (~16 ms for a 3,328-token
hit).

### Decision 2 on the network tier (under construction, T281; off by default)

With the KV cache on another machine (LMCache's remote backend, `lm://`; decision 1's `RLKV_SCHED_NET_TIER=1`), `RLKV_PREFETCH_NET=1`
lets the preload fetch a waiting request's remote chunks into CPU memory. LMCache 0.5.4 gives a worker ONE connection to the cache,
and every lookup, load and store of that worker is served on it in the order submitted; so the preload fetches one chunk at a
time, and before each chunk it waits (at most `RLKV_PREFETCH_NET_YIELD_S`, 2 s) while a lookup or an admission-time load is in
flight, and until `RLKV_PREFETCH_NET_LINGER_MS` (50 ms) after the last one -- nothing else on the connection waits for more than
one preload chunk. A preload stops between chunks once its request is admitted. `RLKV_PREFETCH_NET_TWIN_GATE` (needs
`RLKV_SCHED_NET_TWIN`) gates the START of a preload on the path's state: `skip` -- none while decision 1's busy flag reads busy;
`deadline` -- only when the whole hit's transfer, at the rate one worker can expect (the calibrated quiet rate while the flag
reads quiet; while busy the worker's own fresh rate, else no more than the twin's left bandwidth over the workers), fits 80 % of
the request's predicted queue wait after the preloads queued ahead. Not carried over from the SSD preload: the pay / fit / headroom
rule priced at the drive's rate, the drive gates, the outcome gate, the read batches and the parallel promoters (a remote backend
keeps no table of chunk sizes, allocates each chunk's buffer itself, and has one connection). The registration:
`docs/notes/network_preload_2026-12-08.md`. Its baseline without a twin is `RLKV_SCHED_NET_SELF_FLAG=1` in `rlkv_sched_rule.py`:
decision 1's busy flag for the network tier taken from the rule's own remote reads (busy after `RLKV_SCHED_NET_SELF_K` slow reads
in a row, below `RLKV_SCHED_NET_SELF_FRAC` of the quiet rate; quiet again on one probe or read at or above it).

Added 12-09, the two rows without a twin: the self flag beside `RLKV_PREFETCH_NET=1` (decision 1 + always preload; under the self
flag a preload's read of a remote chunk is a sample of the path, with its own rate, exactly like a probe), and
`RLKV_PREFETCH_NET_SELF_GATE=deadline` (decision 1 + decision 2): the twin gate's deadline test on the host's own measurements
alone. The path's state is the self flag as decision 1 last stepped it; the rate is the worker's own while its last remote read is
under 60 s old, else the calibrated quiet rate while the flag reads quiet, and while it reads busy the last slow read held (else
`RLKV_SCHED_NET_SELF_FRAC` of the quiet rate). Refused beside `RLKV_SCHED_NET_TWIN` and `RLKV_PREFETCH_NET_TWIN_GATE`.

Added 12-10 (T285, under construction), a third mode of either gate -- decision 2 FETCHES WHAT FITS (`rlkv_net_fit.py`):
`RLKV_PREFETCH_NET_TWIN_GATE=fit` (with the twin) and `RLKV_PREFETCH_NET_SELF_GATE=fit` (without). Instead of refusing a hit that
does not fit its wait, the scheduler computes at arrival, once for every GPU worker, the number of chunks K whose transfer fits
80 % of the predicted wait: `K = min over the workers of max { n : (backlog + n x chunk) / rate <= 0.8 x wait }`, each worker's
backlog (its preloads queued or in flight, each charged at the chunks it kept), chunk size and rate samples read from a small file
the worker rewrites when its backlog changes, the rate being the deadline gate's own function on that worker's numbers. K rides
last in the lookup id (`|k=`), so both workers fetch the SAME prefix -- the first K remote chunks of the hit, in order: LMCache's
lookup at admission counts the chunks present before the first miss, CPU memory first, so a prefix in CPU memory is a shorter
CPU hit and decision 1 prices only the rest. A hit that fits is fetched whole exactly as in `deadline` mode; K = 0 fetches
nothing; a queued preload is cut again (not dropped) at its start when the path turned busy meanwhile. The guard, the pinned
budget (a cut preload takes what it fetches) and the stop at admission are unchanged. Why: in stage 4 each worker took the
all-or-nothing decision alone, and 214 of 275 refused requests were refused by one worker only -- the other fetched a half no
decision could use. The registration (a draft): `docs/notes/network_decision2_fetches_what_fits_2026-12-10.md`.

### The preload started just in time (under test, T283; off by default)

The preload above starts when the request ARRIVES, and its bytes stay pinned in CPU memory until the request is admitted -- 18-20 s
in the published runs, for a read of about a second. With `RLKV_PREFETCH_JIT=1` a preload that passed the tests at arrival is
started at max(arrival, arrival + predicted wait - estimated read time - `RLKV_PREFETCH_JIT_MARGIN_S`): its read is planned to end
the margin (4 s) before the predicted admission. The predicted wait is the one the fit uses; the estimated read time is the drive's
wait plus the hit's bytes over the rate the preload was just priced at. Until its start a held preload is in no book of the drive's
queue and holds no CPU memory (only its files on the SSD stay pinned against eviction); then it joins the same deadline queue. A
request admitted before its preload's start gets no preload (`pf_jit_never`). `RLKV_PREFETCH_PIN_ACCT=1` (accounting only) puts the
integral of the pinned bytes over time in the stats line, for either kind of preload. The experiment:
`experiments/just_in_time_preload/`; its registration: `docs/notes/just_in_time_preload_2026-12-09.md`.

Added 12-10 (under construction, T284; off by default), the lookup on the remote tier in one round trip (`rlkv_net_lookup.py`).
The preload's lookup at arrival is on the scheduler's path, and on LMCache's `lm://` backend it is one EXIST a chunk, each a round
trip on the worker's one data socket behind whatever transfer is on it (measured: about 100 ms a request on average, stalls of
seconds). `RLKV_PREFETCH_NET_BATCH_LOOKUP=1` makes the worker answer the arrival lookup's remote part from ONE exchange with our
cache server -- the `EXISTS` query on its control port (the remote URL's host, its port + 1; `RLKV_PREFETCH_NET_BATCH_ADDR`
names another), on a connection of the worker's own -- and return what LMCache's own loop returns, the keys present before the
first miss. Any error (no connection, no reply within `RLKV_PREFETCH_NET_BATCH_TIMEOUT_MS`, 300; a server without the query)
falls back to LMCache's own path and is counted. `RLKV_SCHED_NET_BATCH_LOOKUP=1` does the same for the admission-time lookup.
`RLKV_PREFETCH_NET_LOOKUP_SKIP=1` (needs the twin's switch or the self flag active) sends no arrival lookup at all while the
path reads busy and not even one chunk fits 80 % of the request's predicted wait at the rate one worker can expect on the busy
path; a skipped request has no preload, and decision 1 at its admission is unchanged. All three need `RLKV_PREFETCH_NET=1`
active. The registration: `docs/notes/network_lookup_one_round_trip_2026-12-10.md`.

Added 12-11 (under construction, T286; off by default), the remote fetch WAITS for pinned room. The preloaded chunks are pinned
in CPU memory until their request is admitted, at most half of the CPU tier a worker (2 GiB of 4 GB). As built, a fetch that
finds that budget full ends (`end=no_room`), and so does every queued fetch the promoter takes up while it stays full; those
requests are not taken up again (stage 4's always-preload runs: 208-340 fetches a run, 3,072-5,157 chunks, in the quiet and
on-off phases). The fetches run in admission order -- admission order is arrival order, and so is the promoter's queue -- so the
pins that fill the budget belong to requests admitted sooner. With `RLKV_PREFETCH_NET_ROOM_WAIT=1` (needs `RLKV_PREFETCH_NET=1`
active) the promoter waits instead: until an admission (or the sweep) took pins off, the request in hand is itself admitted, or
`RLKV_PREFETCH_NET_ROOM_WAIT_S` (30) passed, which ends the fetch as before. It fetches nothing meanwhile and forecasts nothing
(no wait, no rate): the logs of stage 4 say a start held for the clock -- the just-in-time start of the local tier, which stays
refused beside the remote preload -- does worse here than this wait in every run replayed (the wait forecast at arrival is
off by 3 s on average, and a start held past its request's admission is a preload that does not happen). The
registration (a draft): `docs/notes/network_preload_waits_for_room_2026-12-11.md`.

Added 12-11 (under construction, T288; off by default), the fit's TAIL. The fit (T285) decides at arrival how many chunks K fit the
wait, and what it cuts off is never fetched, also when the path turns out free. With `RLKV_PREFETCH_NET_FIT_TAIL=1` (the remote
preload's gate in fit mode) the chunks past K are queued behind every first-pass preload of the worker and fetched one at a time
while none is queued, the request still waits and the pinned budget has room; a tail stops when a first-pass preload arrives
and goes on later where it stopped, and it is not in the backlog the scheduler reads. So decision 2 orders the fetches and no
longer forbids the rest. The registration: `docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md`.

Added 12-12 (under construction, T289; off by default), the slower of the twin's view and the host's OWN RATE. The twin sees the link
and nothing else: with another job on the CPU a remote read took nine times as long as the constant it was priced at, the link free
and the twin reading quiet. With `RLKV_SCHED_NET_TWIN_OWN=1` (needs the twin active and `RLKV_SCHED_RATE_NOW=1`), while the busy flag
reads quiet, decision 1 and decision 2's gate price the remote tier at the slower of the quiet path's rate and the worker's own fresh
rate -- the fastest of its remote reads that ended in the last `RLKV_SCHED_NET_TWIN_OWN_WINDOW_S` (30 s), at least two: one slow read
may have waited behind a store on the worker's one connection, a busy CPU slows them all, and one fast read says it is over. The
worker publishes it with its rates and in its book; no fresh rate, or a busy flag: as before. The registration (a draft):
`docs/notes/network_twin_and_own_rate_2026-12-12.md`.

## The current implementation

Decision 1 with the cheaper side channel and quiet-drive pricing (T260) and no test reads on a busy drive (T267), plus decision
2's rate variant (T239/T240) with the quiet-drive pay test (T261). The runners in `experiments/` set exactly the switches their
registration names.

## The other modules

| module | what |
|---|---|
| `sitecustomize.py` | attaches the modules below at start-up (Python imports it when this folder is on `PYTHONPATH`) |
| `rlkv_fused_copy.py` | the fix for LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout (without it loaded hits return wrong KV; on in every arm), and the timer of the copy from CPU memory to the GPU (`RLKV_SCHED_CPU_LIVE`, under test) |
| `rlkv_lmcache_gate.py` | a congestion gate for LMCache's disk tier; in the current runs only its measure mode (`RLKV_LMCACHE_GATE_MODE=measure`), which times the finished-load wait decision 1 prices |
| `rlkv_defer.py`, `rlkv_abandon.py` | earlier designs kept off by default: deferring an admission whose preload has not finished (T170), stopping an SSD load half-way (T273; not used) |

The tests are in `tests/` (`test_sched_rule*.py`, `test_prefetch_*.py`, `test_network_preload_hook.py`, `test_rlkv_net_fit.py`, `test_lmcache_gate.py`, ...); a commit that changes this
folder runs the full suite.
