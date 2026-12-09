# Both decisions on the network tier: does the preload while a request waits help when the KV is remote, and does the twin's view of the path make it better? (T281) -- REGISTRATION

**Status: BINDING since 2026-12-08 18:35, after the pilot (section 5a) and before any registered session. Settings as drafted: 8 competing flows, on-off halves of 20 s, the quiet path's rate 540 MB/s a worker, the KV server cap 45 GB, arm v's gate in deadline mode, the every-rank count off, arm b with K = 2 and F = 0.5. One reading added from the pilot before any session: R1u.**

## 1. The question
Stages 1 and 2 (`docs/notes/network_tier_2026-12-05.md`, `docs/notes/twin_network_2026-12-07.md`) ran decision 1 only: load or
recompute, decided when a request is admitted. In stage 2's sessions a request waited a median of 19-21 s before admission
(arm t, both sessions, every phase type), a quiet load took ~0.45 s, and while the middle link was steadily busy the rule
recomputed about 95 % of the hits on the remote cache -- ~0.86 s of prefill each, GPU time that lengthens the queue for everyone.
Decision 2 uses the wait: it starts copying a waiting request's KV into CPU memory, so that at admission the hit loads from CPU
memory. Until now it could only copy from the local SSD.
**(a) Does TTFT drop further when decision 2 fetches a waiting request's KV from the REMOTE cache? (b) Does NDTwin's view of the
middle link make that preload better -- fetch when the transfer fits the wait on the path as it is, hold back when it does not?**

## 2. Setup
Stage 2's, unchanged: the three-switch network with the 10 Gbit/s middle link (`setup_twin_topology.sh`), the cache
(`kv_server.py`, LRU cap 45 GB), NDTwin and `twin_poller.py`, the traffic agent (8 competing flows; on-off halves of 20 s), the
engine (vLLM 0.27.1 + LMCache 0.5.4 + our hook, Llama-3.1-8B, TP 2, B = 4, the CPU tier 4 GB a rank, stoch_a_w16 arrivals),
the request set, the remote tier `lm://10.78.0.2:65432` with NO local disk tier, the cache CLEARED before every arm, and the quiet
path's rate **540 MB/s a worker** (fixed by stage 2's pilot; here `RLKV_T281_QUIET_MBPS`, registered value 540).

New code in the hook (`lmcache_hook/rlkv_prefetch.py`, off by default; with the switches unset the stats line and the banners
are those of every earlier arm):
- **The preload from the remote tier (`RLKV_PREFETCH_NET=1`).** At a request's arrival, when it will wait, the hit is looked up
  as before; the chunks that sit on the remote backend (behind the hit's CPU prefix) are fetched into CPU memory through
  `RemoteBackend.get_blocking`, put into the hot cache and pinned until the request's admission -- then they are a CPU hit in
  LMCache's own lookup (the storage manager asks the CPU tier first and counts a prefix), and decision 1 prices the CPU hop.
- **The guard.** LMCache 0.5.4 gives a worker ONE connection to the cache; every lookup (one round trip a chunk), load and
  store of that worker is a coroutine on one event loop, served in the order submitted, and a load submits all its chunks at once.
  A preload that did the same would put a whole hit in front of an admission-time load. So: one remote promoter a worker, ONE
  chunk in flight, the next asked for only when it is back (anything submitted meanwhile is served first); and before each chunk
  the promoter waits, at most 2 s, while a lookup or an admission-time load of that worker is in flight, and until 50 ms after
  the last one (an admission's lookup is followed by its load). A foreground operation therefore waits for at most one preload
  chunk (~17 MB a worker: ~30 ms on the quiet path, ~0.2 s at the busy share stage 1 measured). Stores are not waited for: they
  queue on the same loop, in order, and nothing on the request path waits for them.
- **A preload stops between chunks once its request is admitted**; the admission takes the preload's pins off before LMCache's
  lookup makes its own. The pinned bytes stay under half the CPU tier (2 GB a rank) and no preload starts within 30 s of a
  store-path wait for room in the CPU tier (T212's check: the CPU tier is the store path's buffer too).
- **The twin's gate on the START of a preload (`RLKV_PREFETCH_NET_TWIN_GATE`).** `deadline` (the registered arm v): a preload
  starts only when the whole hit's transfer fits 0.8 of the request's predicted wait (Little's law: the requests ahead plus one
  over the admission rate of the last 60 s -- the existing predictor) after the preloads already queued on that worker, at the
  rate one worker can expect: 540 MB/s while decision 1's busy flag reads quiet; while it reads busy, the worker's own measured
  rate if its last sample is under 60 s old, else no more than the twin's left bandwidth divided by the workers that share the
  path (decision 1's rate mode, the same function), never above 540. The flag is decision 1's own: the twin's fresh record, or
  the host's own port when the record is missing or older than 3 s. A preload queued while the path read quiet is dropped at its
  start if a fresh record then reads busy and it no longer fits. `skip` (kept as a mode, arm k, not registered): no preload
  starts while the flag reads busy.
- **The smarter blind rule (`RLKV_SCHED_NET_SELF_FLAG=1`, `lmcache_hook/rlkv_sched_rule.py`), the hardest fair baseline against the
  twin.** Stage 2's blind arm w measured its slow loads (down to ~45 MB/s) and still priced 93 of 107 remote hits in the
  steady-busy phases at the quiet rate, because a slow sample is trusted only while the busy flag reads busy and its flag came from
  its own port. Arm b takes the flag from the rule's OWN remote reads: busy after K = 2 new samples in a row below F = 0.5 of the
  quiet rate (270 MB/s a worker), quiet again at once on one sample at or above it. K is the count the rule's current-rate window
  already asks for before it trusts itself (`RLKV_SCHED_NOW_MIN`): one slow read can be a store ahead of it on the connection. F is
  the utilisation at which the port's and the twin's flags turn busy (0.5), and 270 MB/s sits just above the ~230 MB/s break-even.
  While its flag reads busy the rule declines remote hits, so the flag can only clear through the existing probe (one remote chunk
  of a hit it would decline, when its last sample is older than `RLKV_SCHED_PROBE_S` = 15 s, the runners' setting since stage 1);
  in this mode the probe is not withheld on a busy flag. No twin, no port counter, no preload. Tunable:
  `RLKV_SCHED_NET_SELF_K`, `RLKV_SCHED_NET_SELF_FRAC`. Refused together with the twin's switch.
- Not carried over from the SSD preload, because a remote source has no such thing: the table of chunk sizes (the size is the
  last fetched chunk's), buffers allocated by the promoter (the connector allocates each chunk's buffer itself), read batches and
  parallel promoters (one connection), the drive gates and the pay / fit / headroom rule priced at the drive's rate, the outcome
  gate. Carried over: the lookup at arrival and its separate id, the pinned budget, the release at admission and after 120 s,
  the CPU-room check, the wait predictor, the fit against the predicted wait with the backlog charged first.

## 3. Arms (one session runs t u v b n a)
| arm | policy | settings |
|---|---|---|
| t | decision 1 + the twin -- the CONTROL | stage 2's arm t, word for word (`RLKV_SCHED_NET_TWIN=<the poller's state file>`, flag mode); no preload variable |
| u | t + the preload from the remote tier, NOT gated by the twin | `RLKV_PREFETCH_AT_ARRIVAL=1`, pin 0.5, TTL 120 s, `RLKV_PREFETCH_CPU_ROOM=1` (hold 30 s), `RLKV_PREFETCH_NET=1` (yield 2 s, linger 50 ms): every waiting request's remote chunks are fetched, in arrival order |
| v | u + the twin's deadline gate -- both decisions with the twin | u and `RLKV_PREFETCH_NET_TWIN_GATE=deadline`, `RLKV_PREFETCH_FIT_FRAC=0.8`, `RLKV_PREFETCH_RATE_WINDOW_S=60`; the queue served by predicted admission time |
| b | the smarter blind rule: decision 1 only, its busy flag from its own remote loads | stage 2's rule env with `RLKV_SCHED_NET_SELF_FLAG=1` (K 2, F 0.5, probe 15 s) and NO `RLKV_SCHED_NET_DEV`, no twin, no preload variable |
| n | always recompute | LMCache's `min_retrieve_tokens` above every hit |
| a | always load | LMCache with the remote tier; nothing of ours decides |
| k | u + the twin's skip gate (NOT REGISTERED) | `RLKV_PREFETCH_NET_TWIN_GATE=skip`; runs only with `RLKV_T281_SKIP_ARM=1`, and enters a registered session only if the pilot gives a reason and this table is changed first |
u and v differ in the gate's switch and its two settings only (the runner's preflight checks it); t carries nothing of the preload;
b carries no preload, twin or port variable.

## 4. Phases and sessions
2,000 requests an arm; ten phases of 200 completions: q t q o q t q o q o (quiet / steady busy / on-off) -- stage 2's schedule.
Two sessions, lm_tx1 (t u v b n a) and lm_tx2 (a n b v u t); a third only on a technical trigger.

## 5. The pilot (before the bars; `RLKV_T281_MODE=pilot`, session lm_txp1: arms t u v b, 600 requests, q t o q of 150)
Reader: `tools/analysis/analyze_network_preload.py --pilot lm_txp1`. This is the first time the remote preload meets the live
engine. It must show, or the code or the setting changes and the pilot runs again:
- **the preload runs:** in u and v preloads start and move bytes from the remote source, a real share of the hits is in CPU
  memory at admission (the control: 3 of 535 hits in stage 2's lm_tw1 arm t), and the control t shows no preload at all;
- **the guard holds:** the promoter waited for foreground operations, never gave up waiting for long, and the lookups' and the
  admission-time loads' own times in u and v are those of t (the lookup time at arrival and at admission, the rule's priced
  rate in the quiet phases) -- nothing queued behind a preload;
- **the CPU tier keeps its room:** no store-path waits for room beyond a handful (the T212 failure), no chunk refused for the
  pinned budget in bulk;
- **the gate acts on the twin:** in v the flag read busy at arrivals in the busy phases, and the pilot says what the deadline
  gate did there -- how many preloads it let through, at which rate it priced them (the worker's own rate or the twin's left
  bandwidth), how many it refused or dropped -- and how far the wait predictor is off;
- **one rank's split:** each GPU worker preloads its own half of a hit, and decision 1 reads ONE rank's count of what is in CPU
  memory. The reader counts the hits the rule saw whole in CPU memory while another worker's half was unfinished (that worker
  then loads its half over the link at admission). If that is a real share in the busy phases, the preload arms get
  `RLKV_SCHED_CPU_EVERY_RANK=1` (T274: a chunk counts as in CPU memory only if every rank holds it; the runner's
  `RLKV_T281_EVERY_RANK=1`) and the arms table is changed before the registration binds; off in this draft;
- **the blind rule's own flag works as built:** in b the flag turns busy after slow loads in the busy phases and clears on a
  probe after the link clears (its flips and probes; a one-chunk probe on the quiet path must read at or above 270 MB/s, or F is
  changed here before the registration binds -- stage 2 never sent a probe on this path, so that rate is not yet measured);
- the noise of v - t, v - u, u - t, t - b and v - b per phase type (the block bootstrap SE the bars below are set against).
If u and v preload the same requests in the busy phases (the gate refuses next to nothing because every transfer fits a ~20 s
wait), R2 below can only read LEVEL; that is then said here before the sessions run, and it is the pilot's finding about the
gate, not a failure of the run.

## 5a. The pilot's outcome (12-08 16:01-18:19; lm_txp1; 600 requests an arm, q t o q of 150; NOT a result)
- All four arms passed their checks. The preload ran in the engine: u had 78 % of its hits in CPU memory at admission (70 % in the
  steady-busy phase), 138 of 145 preloads finished before admission, 5 in part (a worker's half unfinished: rare, so the
  every-rank count stays off); 68 GB preloaded.
- Mean TTFT (quiet / steady busy / on-off / whole, s): t 15.73 / 23.87 / 20.66 / 19.00; u 14.47 / 22.33 / 18.35 / 17.40;
  v 14.50 / 26.09 / 18.65 / 18.43; b 15.74 / 24.77 / 22.66 / 19.73. u - t whole run -1.59 +- 0.20.
- The deadline gate refused 17 of 566 arrivals (with ~17.6 s of predicted wait almost every preload fits, as section 8 foresaw);
  v - u: quiet +0.04 +- 0.03, on-off +0.30 +- 0.41, steady busy +3.74 +- 1.07. The steady-busy difference sits in one stretch
  (requests 200-224: v 30.6 s against u 21.3 s) with nearly the same decisions (recomputed 13 against 12) -- one episode in one
  short phase; the registered sessions decide whether the gate costs anything. v is kept as registered.
- The cost on the scheduler's path: the arrival lookup (one EXIST a remote chunk) took a mean 104 ms (u) / 136 ms (v), longest
  0.8 s / 3.4 s. The guard: the promoter waited 591 / 629 times, longest 0.56 s / 2.0 s (gave up once in v).
- Arm b works as designed: 115 samples of its own reads, 13 flips of its flag, 20 probes, all while the flag read busy (the flag
  clears on a quiet path, so F = 0.5 stands). It followed 5 of 8 switches to busy (median 17 s) against t's 6 of 7 (15 s).
- The wait predictor: 17.63 s predicted, 17.35 s actual, mean absolute error 1.99 s.

## 6. Readings (BINDING since 12-08 18:35; `tools/analysis/analyze_network_preload.py --session lm_tx1 lm_tx2`)
Per request by index, pooled over the two sessions, the 25-request block bootstrap SE (stage 2's method); per phase type (quiet,
steady busy, on-off) and the whole run.
- **R1 -- do both decisions beat decision 1 alone? v - t:** **HELPS** if v - t < -2 SE; **LEVEL** if |v - t| <= 2 SE; **HURTS** if
  v - t > +2 SE. The claim "the preload from the remote cache lowers TTFT on the network tier" **fails if** R1 reads HELPS in no
  phase type, or reads HURTS in any phase type or over the whole run.
- **R1u (added 12-08 after the pilot, before any registered session, because the pilot put u ahead of v) -- does the preload help
  without the twin's gate? u - t,** the same three words. Read beside R1: "the preload lowers TTFT" is supported by R1 or R1u; if
  only R1u reads HELPS, the preload helps and the gate adds nothing.
- **R2 -- does the twin's gate matter? v - u,** the same three words. The claim "the twin's view makes the preload better"
  **fails if** R2 reads HELPS in neither the steady-busy nor the on-off phases, or reads HURTS anywhere. u - t is read beside it
  (described): if u - t is HURTS in a busy phase type and v - t is not, the gate is what protects the run.
- **R3 -- v against the best fixed policy (the better of n and a in the same cell):** **LEADS** if v - best < -2 SE; **FOLLOWS** if
  |v - best| <= 2 SE; **BEHIND** if v - best > +2 SE. The claim "both decisions with the twin follow or lead the best fixed
  policy" **fails if** v is BEHIND in any phase type or over the whole run.
- **R4 -- does the twin still help against a rule that learns the path's state from its own slow loads? t - b and v - b,** the
  same three words. The claim "the twin's view is worth more than what the rule can learn from its own loads" **fails if** t - b
  reads HELPS in neither the steady-busy nor the on-off phases, or reads HURTS in any phase type. v - b is the whole system
  against that baseline, read beside it. b's reaction delay after every switch of the middle link is read beside t's and v's
  (stage 2's measure): b can react only after K slow loads, and clear only on a probe.
- Also read, each with its mechanism: per arm and phase type the share of hits in CPU memory at admission, the preloads queued /
  started / finished before admission / still in flight or not started at admission / abandoned, the gate's refusals and the
  rate it priced, the bytes and seconds preloaded, the guard's waits; the loads and recomputes of decision 1 per phase type (a
  preloaded hit should turn a busy-phase recompute into a load from CPU memory); the attainment view and the tail.
- Expected, from stage 2's logs (to be checked, not assumed): the gain in the steady-busy and on-off phases, where decision 1
  alone recomputes; little in the quiet phases, where a load already costs ~0.45 s of a ~20 s TTFT.

## 7. Checks per arm (the runner; an arm that fails is not banked)
The effect gate at every 300 requests and at the end (`tools/guards/effect_gate.py`, keyed on the banners): stage 2's NET TIER and
NET TWIN blocks; for u, v (and s) the PREFETCH NET block -- preloads started and bytes fetched from the remote source (behind
the gate a zero is a note while the arm runs and a failure at its end), prefetched requests admitted with a CPU-resident hit;
for v the gate consulted at arrival and, once the twin has read busy for half a minute, arrivals weighed on a busy path (the
deadline gate is NOT required to have refused: a preload that fits its wait on the busy path is the treatment acting; the skip
gate is); for t, b, n and a no preload counter at all; for b the SELF FLAG block -- its flag was fed by its own remote reads, and
the twin is not read beside it. The middle link followed the schedule and the twin's poller answered in at
least 90 % of its records for every arm that reads the twin (`analyze_network_preload.py --effect`, keyed on the engine's
banner); the poller's record fresh and ok before the engine starts; the fused-copy fix active; the cache empty before the arm.

## 8. Disclosures
- **Decision 2 on the network tier is new code**, built for this stage and first run on the live engine by the pilot: the fetch
  path, the guard and the gate are covered by unit tests, by LMCache 0.5.4's real storage manager against a real `lm://` server
  on localhost, and by contract tests on the installed LMCache source -- not yet by a GPU run.
- **Arm b pays for each detection with slow loads:** its flag turns busy only after two loads in a row have read slow on the busy
  path, and clears only when a probe (one chunk, at most every 15 s, and only when a hit with a remote part arrives) reads fast.
  That cost is the baseline's own and is part of R4; the twin's flag costs no load. The self flag is new code too, first run by
  the pilot.
- An emulated network on one host (Open vSwitch bridges, veth pairs, `tc`): the switches, the traffic, the twin, the cache and
  the engine share one machine's cores.
- **The preload's own traffic rides the same link** and the same connection as the loads, the lookups and the stores it is meant
  to help: it adds one lookup at arrival for every waiting request (one round trip a remote chunk, on the scheduler's path), its
  bytes count in the twin's usage figure, and its reads are heard by decision 1's rate (as an SSD preload's are) -- in u and v
  the rule's rate is fresher than in t, so v - t carries that too.
- The twin's left bandwidth is not the rate a new transfer would get: beside saturating TCP flows it reads near zero while a
  new flow still gets a share (stage 1 measured 67-106 MB/s a worker beside 8-16 flows). The gate uses it only when the worker
  has no sample of its own under 60 s old; with one, the gate prices at the worker's own rate, as decision 1's rate mode does.
- The wait predictor is Little's law over the admission rate; the requests carry priorities, so the order of admission is not
  the order of arrival and the prediction of a single request's wait is coarse. Its error is reported.
- LMCache's own pin monitor releases any pin after 300 s; our release after 120 s comes first.
- NDTwin's figure is a sampled estimate (sFlow, 1 packet in 256, once a second); its kernel is prototype code run as root,
  outside this repository. Our KV server speaks LMCache's `lm://` protocol, deprecated in LMCache 0.5.4.
- A single setting: one model (Llama-3.1-8B), one request set, one cache cap (45 GB): about a quarter of the requests carry a hit
  on the remote cache, so per-request effects are diluted in the means.
- The CPU-room check (`RLKV_PREFETCH_CPU_ROOM`) is on in u and v alike; it is not the twin's gate, and its refusals are reported.

## ADDENDUM (2026-12-09): arms c and d, the two rows without the twin -- added after the registered sessions had started
Sections 1-8 and the status line stand as registered; nothing in them is changed. On 12-09, on the user's word, two arms were added
so that every row with the twin has its row without it. They were added **after the registered sessions had started** (lm_tx1 had
run all six of its cells and lm_tx2 was running), so they are not part of the registration that became binding on 12-08: their
readings are **described, not registered as primary**, and no claim of sections 6's "fails if" sentences depends on them.

| arm | policy | settings |
|---|---|---|
| c | decision 1 + always preload, no twin | arm b's environment (`RLKV_SCHED_NET_SELF_FLAG=1`, K 2, F 0.5, probe 15 s; no `RLKV_SCHED_NET_DEV`, no twin) plus the preload arm u carries, word for word (`RLKV_PREFETCH_NET=1`, pin 0.5, TTL 120 s, the CPU-room check); not gated |
| d | decision 1 + decision 2, no twin anywhere | c and `RLKV_PREFETCH_NET_SELF_GATE=deadline`, `RLKV_PREFETCH_FIT_FRAC=0.8`, `RLKV_PREFETCH_RATE_WINDOW_S=60` (arm v's two settings) |

The rows now pair as: t / b (decision 1: with / without the twin), u / c (decision 1 + always preload), v / d (decision 1 +
decision 2).

**The gate without the twin (arm d; `lmcache_hook/rlkv_prefetch.py`, off by default, new code on 12-09).** The same test as arm v's:
the whole hit must fit 0.8 of the request's predicted wait (the same predictor) after the preloads queued on that worker, and the
queue is served by predicted admission time. What differs is where the path's state and the rate come from -- the host's own
measurements only:
- the path's state is arm b's self flag, as decision 1 last stepped it (busy after 2 slow remote reads in a row, quiet on one at
  or above 270 MB/s), read at the request's arrival and carried to the worker in the lookup id as the twin's flag is;
- the rate is the worker's own (decision 1's current rate of that worker's remote reads) while its last remote read is under 60 s
  old -- the freshness arm v's gate asks for -- never above 540 MB/s; with no fresh read, 540 MB/s while the flag reads quiet;
  while the flag reads busy, the last read's own rate held when it was a slow one, else 270 MB/s (F x the quiet rate: the fastest
  a path the flag calls busy can be);
- a preload queued while the flag read quiet is dropped at its start only if the worker's own fresh read is slow (below 270 MB/s)
  and the hit no longer fits the time left at that rate -- arm v's rule with the worker's own read in the twin's record's place.
No twin file and no port counter is read by the gate or by decision 1 in c or d. Two differences from arm v follow from the
source, and are stated here rather than discovered later: (1) arm v prices a quiet path at 540 MB/s whatever the worker measured;
arm d prices at the worker's own fresh rate first, quiet or busy; (2) arm v's flag is stepped by the twin's record every second;
arm d's flag moves only at a decision (an admission), so an arrival reads the flag as of the last admission.

**A preload's read is a sample for the self flag (arms c and d; `lmcache_hook/rlkv_sched_rule.py`, changed on 12-09).** In arm b the
flag is fed by admission-time loads and probes. A preload's read already stamped the sample's time (as on the SSD tier: no probe
is owed while preloads read) but not its rate, so beside a preload the flag would have been stepped by each preload chunk with the
rate of the last LOAD -- one slow load and one preload chunk would have read as two slow samples, and a busy flag could not have
cleared while preloads kept reading. Under the self flag a preload's read now carries its own rate: it is a one-chunk read of the
path on the worker's connection, as a probe is. In the pilot's ungated arm (lm_txp1 u; a preload's bytes over its wall
time, the guard's waits included) the 131 preloads of the two quiet phases read at least 309 MB/s (medians 466 and 527 MB/s, none
below 270 MB/s) and 95 % of the 73 steady-busy preloads read below 270 MB/s, so the read separates the two states. Arm b
has no preload and is not touched by this (its banked cells stand); the arms that read the twin do not carry the self flag.
So in c and d the flag has more samples than in b, and a busy flag can clear on a preload's read without a probe -- d - b and
c - b carry that too, as v - t carries the fresher rate (section 8).

**When the cells run.** The session names are kept: lm_tx1 (forward: ... c d ...) and lm_tx2 (reverse: ... d c ...). The runner
skips a banked cell, so with `logs/T281_RESUME` the launcher runs only the cells that are missing: c then d in lm_tx1, d then c in
lm_tx2, each after the other six cells of its session. **They are therefore later in time than the cells they are compared with**
(lm_tx1's six cells ran from 12-08 19:09 to 12-09 03:28 and lm_tx2's from 12-09 03:28 on; c and d run after both sessions' six), on
the same topology, cache server and request set; the pairing by request index is the same, but a drift of the host between a
session's first six cells and its last two would sit in every reading below. That is the price of adding them afterwards; a third session with all eight cells interleaved would remove
it, and is not registered here.

**Readings (described; `tools/analysis/analyze_network_preload.py --session lm_tx1 lm_tx2`, the same pooling, pairing and 25-request
block bootstrap; HELPS if the difference is below -2 SE, LEVEL within 2 SE, HURTS above +2 SE; per phase type and the whole run):**
- **d - v** -- both decisions: without the twin against with it. HELPS means the host's own measurements did better than the twin.
- **c - u** -- always preload: without the twin against with it (the preload is the same; decision 1's flag differs).
- **d - c** -- does deciding help without the twin? (the gate without the twin against no gate: R2's question for the rows
  without the twin).
- **d - b** -- both decisions against decision 1 alone, without the twin (R1's question for the rows without the twin).
The reader draws the added readings' bootstrap from a generator of its own, so R1-R4 print the numbers they printed before the
addendum. Beside them, per arm: the preload's table and counters as for u and v; for d the gate's consultations, fits and refusals
and how often it priced at the worker's own rate, the quiet rate, the held slow read and the 270 MB/s threshold; for c and d the
self flag's samples, flips and probes and the reaction delay after each switch of the middle link.

**Checks (the runner's preflight and the effect gate, keyed on banners):** c and d must announce the self flag and the remote
preload and no twin; d also the gate without the twin; c and d must have started preloads and moved bytes (behind d's gate a zero
is a note while the arm runs and a failure at its end); d's gate must have been consulted at arrival and its workers must have
weighed a hit; in both the self flag must have been fed and no twin read beside it. t, b, n and a still show no preload counter.

**Disclosures.** The gate without the twin and the preload's sample for the self flag are new code, covered by unit tests, by the
runner's own preflight run on the real hook, and by the install on the real classes -- and **first run on the live engine by these
cells** (no pilot precedes them: an arm that fails its checks is not banked, and its finding is then about the code). The self
flag beside a preload was never run before either. The readings are four more comparisons on the same two sessions; with the
registered five that is nine, and a single HELPS or HURTS among them at 2 SE is weak on its own.

## RESULT of the registered sessions (12-09 11:43; lm_tx1 forward, lm_tx2 reverse; 12 of 12 runs banked, every check passed)
Mean TTFT, s, both sessions pooled (`tools/analysis/analyze_network_preload.py --session lm_tx1 lm_tx2`):

| phase | t decision 1 + twin | u + always preload | v + decision 2 (twin) | b decision 1, own loads | n recompute | a load |
|---|---|---|---|---|---|---|
| quiet | 17.34 | 15.82 | 15.93 | 17.44 | 18.13 | 17.89 |
| steady busy | 21.86 | 20.40 | 21.59 | 22.79 | 21.77 | 38.62 |
| on-off (20 s halves) | 19.81 | 17.05 | 16.91 | 20.40 | 18.93 | 20.41 |
| whole run | 18.98 | 17.11 | 17.36 | 19.40 | 19.10 | 22.73 |

- **R1 (v - t):** HELPS quiet (-1.41 +- 0.12), on-off (-2.88 +- 0.30) and whole run (-1.62 +- 0.15); LEVEL steady busy (-0.26 +- 0.36).
- **R1u (u - t):** HELPS in every phase type and over the run (-1.87 +- 0.12; steady busy -1.45 +- 0.24).
- **R2 (v - u, does the twin's gate matter):** LEVEL quiet (+0.11 +- 0.09) and on-off (-0.14 +- 0.13); HURTS steady busy (+1.19 +- 0.27)
  and whole run (+0.25 +- 0.09). The claim "the twin's view makes the preload better" FAILS as registered.
- **R3 (v against the best fixed policy):** LEADS quiet (-1.97 +- 0.28 vs a), on-off (-2.02 +- 0.14 vs n) and whole run
  (-1.74 +- 0.13 vs n); FOLLOWS steady busy (-0.18 +- 0.31 vs n).
- **R4 (t - b, the twin against the rule's own loads):** HELPS quiet (-0.10 +- 0.04), steady busy (-0.93 +- 0.20) and whole run
  (-0.42 +- 0.12); LEVEL on-off (-0.60 +- 0.34). v - b: HELPS everywhere (-2.04 +- 0.19 whole run).
- Mechanism of R2's steady-busy reading (read from the logs, 12-09): the gate refused 15-17 preloads a session and turned 4-7 more
  hits into recomputes; the refused requests were not slower; every class of request was slower in the phases concerned, including
  requests with no hit. The difference sits in two phases (lm_tx2's first busy phase, the pilot's) and follows the host's share of
  the full link there: the median rate of a preload ranged 26-77 MB/s a worker between runs under the same eight flows, and the
  phase's mean TTFT follows it (first busy phase: 57 -> 22.10, 55 -> 22.33, 49 -> 22.37, 43 -> 22.71, 38 -> 26.09, 26 -> 25.61 s).
  The reading's SE is within-run and does not carry that between-run variation; with five busy phases an arm, v drew the lower
  share in four. Reported as: the gate adds nothing here; not as: deciding hurts.
- The cost on the scheduler's path: the arrival lookup, one round trip a remote chunk, 95-121 ms a request (longest 3 s).
- Limits: one model, an emulated three-switch network on one machine, the remote cache capped at 45 GB (about 27 % of requests
  hit; slide 56's local tier: about 86 %), one traffic pattern, two sessions.

## RESULT of the added rows (12-09 18:44; arms c and d in lm_tx1 and lm_tx2, run after the registered twelve; every check passed)
Mean TTFT, s, both sessions pooled; c = decision 1 + always preload without the twin, d = decision 1 + decision 2 from the host's own
measurements (described readings: these cells are later in time than the cells they are compared with).

| phase | u (twin, always preload) | c (no twin, always preload) | v (twin, decision 2) | d (no twin, decision 2) |
|---|---|---|---|---|
| quiet | 15.82 | 15.84 | 15.93 | 15.85 |
| steady busy | 20.40 | 20.39 | 21.59 | 20.77 |
| on-off | 17.05 | 17.03 | 16.91 | 17.35 |
| whole run | 17.11 | 17.11 | 17.36 | 17.28 |

- **c - u (always preload: without against with the twin): LEVEL everywhere** (whole run +0.00 +- 0.04; steady busy -0.01 +- 0.07; on-off
  -0.02 +- 0.11). With the preload on, the twin adds nothing measurable.
- **d - v (both decisions: without against with the twin):** LEVEL quiet and whole run (-0.08 +- 0.09); steady busy -0.83 +- 0.25; on-off
  +0.43 +- 0.13. Mixed signs of the size of the between-run variation of the link share (see the registered RESULT): no claim.
- **d - c (does deciding help without the twin):** LEVEL quiet and steady busy; on-off +0.31 +- 0.14 and whole run +0.17 +- 0.06:
  deciding does not beat always preloading. **d - b:** HELPS everywhere (-2.12 +- 0.17 whole run): the preload is the gain.
- Mechanism (lm_tx1's logs): decision 1's network choice applies only to a hit that still has a remote part at admission -- 99-100 % of
  hits without the preload (t 532 of 537, b 539 of 539), 22-23 % with it (u 133 of 604, c 135 of 605, v 136 of 598, d 141 of 603). And
  without the twin every preload transfer is a sample of the path: c drew 442 samples and needed 3 probes (b: 438 samples, 62 probes);
  decisions against the link's state b 105 of 539, c 17 of 135.
- A forecast check on 667 preload transfers over a steadily full link (arms u, v): the worker's own previous transfer predicts the rate
  within 11 % (median), the twin's leftover bandwidth is ~4.5x too low, plain fair share ~2.3x too high.
- What this result does not cover: lighter load (shorter waits), a larger remote cache (more hits than the preload's pinned budget
  holds), a real network.
