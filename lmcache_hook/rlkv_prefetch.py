"""T150 -- PREFETCH DURING THE WAIT (2026-10-09; Prof. Du's point at the 10-09 meeting, the user's "build the prefetch pilot").

Under load a request sits in vLLM's WAITING queue before it is admitted (the busy load on Llama-2: 5 s on average, two thirds of
its TTFT; results/notes/waiting_time_reading_2026-10-09.md). Today nothing uses that time: the cache is looked up at ADMISSION
and the hit's SSD load (4.36 s busy) then sits on the critical path, which is why the rule recomputes most hits there. This
module uses the wait: at ARRIVAL, when the request will not be admitted at the next step, it looks the hit up and moves the
hit's SSD chunks into the CPU tier while the request waits in line. At admission the rule (rlkv_sched_rule) sees a CPU-resident
hit and prices the CPU hop (7 us per token, T148) instead of the SSD hop. The GPU holds nothing early.

WHERE (verified at source on vLLM 0.27.1 / LMCache 0.5.4; tests/test_rlkv_prefetch.py pins the contracts):
  * SCHEDULER process: a wrap of vllm.v1.core.sched.scheduler.Scheduler.add_request. The request is already in the waiting
    queue when the wrap runs (add_request enqueues, then calls connector.on_new_request, a no-op in LMCache's connector). The
    wrap reads the scheduler's own state -- len(running) against max_num_running_reqs and the requests ahead in the waiting
    queue -- and, when the request will wait, sends ONE lookup through the adapter's lookup client
    (scheduler.connector._lmcache_engine.lookup_client, the same blocking ZMQ round trip admission uses, on the same
    EngineCore thread) under the id "rlkvpf:<request id>", then clears that id's status. A DIFFERENT id than the request's,
    on purpose: the client caches reqs_status[lookup_id] and admission's lookup_cache(req_id) would be served from it, so the
    rule would never see the post-promotion split. The searching time this adds is counted (pf_lookup_us).
  * WORKER process: an outer wrap of LMCacheEngine.lookup (outside rlkv_sched_rule's wrap, which publishes the split). For a
    "rlkvpf:" id, after the real lookup has pinned the hit's chunks (lookup_pins[lookup_id] = {backend: keys}), the DISK keys go
    to one promotion thread: per key, allocate a CPU buffer (local_cpu_backend.allocate with busy_loop=False -- never spin on
    the promotion thread; None = no room, stop), read the chunk from the tier file (the disk backend's own
    _load_chunk_into_memory on its read pool, the device read the evictor guarantees), insert it into the hot cache
    (submit_put_task: ref_count_up + hot_cache[key]; the storage manager's own disk-to-CPU promotion on a retrieve does the
    same), PIN it so the store traffic cannot evict it before admission, and drop the allocation's reference. Then the prefetch
    lookup's pins are released (lookup_unpin). At the request's ADMISSION lookup (the plain request id) the wrap unpins the
    promoted chunks BEFORE LMCache's own lookup pins them again (a memory object's pin is a boolean, so the order matters);
    a request that never arrives (aborted) is unpinned by a sweep after RLKV_PREFETCH_TTL_S. The pinned bytes are capped at
    RLKV_PREFETCH_PIN_FRAC of the CPU tier (pf_no_room counts the chunks that did not fit), so stores always find room.
  * The rule's decision line carries pf=1 for a prefetched request (rlkv_sched_rule._pf_note), and the scheduler counts, at
    admission, whether the prefetched hit was CPU-only (pf_admit_cpu_only), mixed, or still on disk.

T152 (2026-10-11, the user: "start it right away"): THE THREE LEVERS, on RLKV_PREFETCH_LEVERS=1 (unset: T150 exactly). T150
REFUTED the blind prefetch (+620 / +664 ms busy, +7.4 s overloaded against never-load): its reads loaded the drive's queue and
only 24-45 % of the prefetched requests reached admission CPU-resident; 117-274 promotions went stale.
  (a) FIT TO THE WAIT. The scheduler predicts the request's wait in line by Little's law -- the requests ahead of it plus one,
      over the scheduler's own admission rate in the last RLKV_PREFETCH_RATE_WINDOW_S seconds (a wrap of Scheduler.schedule
      counts scheduled_new_reqs) -- and sends it to the worker inside the lookup id ("rlkvpf:<rid>|w=<ms>"). The worker promotes
      only the PREFIX of the hit's disk chunks whose transfer fits in RLKV_PREFETCH_FIT_FRAC of that wait, priced the way the
      rule prices a load: the drive's finished-load wait W_S plus bytes over the per-read rate R_S (rlkv_sched_rule's own
      measurements in this process). Nothing fits: no promotion (pf_skip_no_fit). No rate yet: no lookup (pf_no_rate).
  (b) BUDGET BY THE DRIVE'S QUEUE. The promotions already queued or in flight are part of the drive's queue: their bytes over
      R_S are charged to the new request's fit before its own (pf_backlog_bytes), so the prefetch never plans more drive time
      than the waits it rides on.
  (c) ADMISSION ORDER, IN PARALLEL. A deadline queue (arrival + predicted wait: the predicted admission time) served by
      RLKV_PREFETCH_PARALLEL promoter threads; at dequeue a request whose deadline can no longer be met is trimmed to what
      still fits or skipped (pf_skip_late) instead of read for nothing. The pinned budget is reserved under one allocation lock,
      so parallel promoters never overrun it.
  The predictor is itself measured: at admission the rule's pf_note records the predicted and the actual wait.

T154 (2026-10-12, the user: "let's queue pilot 3 after T152"): THE REALIZED DRIVE RATE, on RLKV_PREFETCH_RATE=realized with the levers
(unset or "read": T152 exactly). T152 priced each fit at R_S, the rate ONE read sees -- and promoted as much as T150 (238 GB per busy arm,
191 stale): with many reads sharing the drive, a promotion runs far slower than one read. Here the fit, the backlog and the deadline
re-check use the rate the promotions themselves REALIZE (their bytes over the wall time of their reads, an EMA over completed
promotions; before RLKV_PREFETCH_REAL_MIN of them, R_S x RLKV_PREFETCH_REAL_BOOT). And the decision note carries the request's wait in
line at admission (wait_ms=), so the requests the rule loaded can be compared with those it recomputed AFTER their waits.

T281 (2026-12-08, step 29 stage 3): THE PRELOAD FROM THE REMOTE TIER, on RLKV_PREFETCH_NET=1 with RLKV_SCHED_NET_TIER=1 (unset: every
arm before unchanged, stats and banners included). A waiting request's chunks that sit on LMCache's remote backend (lm://) are
fetched into the CPU tier, one chunk at a time on the worker's own connection (RemoteBackend.get_blocking -> the lm connector's get on
the storage manager's event loop: one socket a worker, every lookup, get and put a coroutine on that one loop, served in the order
submitted), put into the hot cache and pinned until admission exactly as a promoted disk chunk is. THE GUARD: one preload chunk in
flight a worker, and before each chunk the promoter waits (bounded) while a lookup or an admission-time load of this worker is in
flight -- so anything else on the socket waits for at most one preload chunk. A preload stops between chunks once its request is
admitted. RLKV_PREFETCH_NET_TWIN_GATE = skip | deadline (needs RLKV_SCHED_NET_TWIN active) gates the START of a preload on the path's
state: skip -- none while decision 1's busy flag (the twin's fresh record, or the interface's counters when it is absent) reads busy;
deadline -- only when the hit's transfer at the rate one worker can expect (the calibrated quiet rate while the flag reads quiet; while
busy the worker's own fresh rate, else no more than the twin's left bandwidth over the workers, as decision 1's rate mode prices it)
fits FIT_FRAC of the request's predicted wait (Little's law, lever (a)) after the preloads queued ahead.
RLKV_PREFETCH_NET_SELF_GATE = deadline (12-09, arm d: both decisions WITHOUT the twin; needs RLKV_SCHED_NET_SELF_FLAG active, refused
beside RLKV_SCHED_NET_TWIN and RLKV_PREFETCH_NET_TWIN_GATE) is the same deadline test on the host's own measurements alone: the path's
state is the rule's self flag (busy after K slow remote reads in a row, as decision 1 last stepped it), and the rate is the worker's
own while its last remote read is fresh; else the calibrated quiet rate while the flag reads quiet; while it reads busy the last
slow read held, else the self flag's slow threshold (F x the quiet rate). No twin file and no port counter is read.

T283 (2026-12-09, step 26b): THE PRELOAD STARTED JUST IN TIME, on RLKV_PREFETCH_JIT=1 with the levers (unset: every arm before unchanged,
stats and banners included). The preload above starts at the request's ARRIVAL and its bytes stay pinned for the whole wait (18-20 s
in the published runs, against a read of about a second). With the switch, a preload the tests above accept is STARTED at
    max(arrival, arrival + predicted wait - estimated read time - RLKV_PREFETCH_JIT_MARGIN_S)
-- its read is planned to end the margin (4 s, the log replay's) before the predicted admission. The predicted wait is lever (a)'s
(Little's law at arrival, sent in the lookup id); the estimated read time is the drive's wait W_S plus the hit's bytes over the rate
the preload was just priced at (the throughput rule: k x D, a preload's full rate; the levers alone: the fit's rate). A preload whose
predicted wait is shorter than read time + margin starts at once, as before. Until its start a held preload is in no book of the
drive's queue (pf_backlog_bytes and the headroom test's queue take it at its release, so the tests at arrival see the queue the drive
has), holds no CPU memory (the lookup's pins on the hit's CPU chunks are released at once; the disk chunks stay pinned against
eviction, which holds no memory) and is released to the same deadline queue, served earliest deadline first by the same promoters; the
re-check at dequeue and the re-pricing between read batches are unchanged. A request admitted before its preload starts gets no
preload (pf_jit_never). Refused beside the outcome gate (a preload never started is not an outcome), the defer and the remote preload.
RLKV_PREFETCH_PIN_ACCT=1 (accounting only, either kind of arm): the integral of the pinned bytes over time (pf_pin_mbs, MB x s), the
same with the promoters' buffers in flight (pf_hold_mbs), their peaks and the budget (pf_budget_bytes) in the stats line.
T284 (2026-12-10, step 29 stage 3b): THE LOOKUP ON THE REMOTE TIER, three switches, each needing the remote preload active (all
unset: every arm before unchanged, stats and banners included; the code and the measured case are in rlkv_net_lookup.py).
RLKV_PREFETCH_NET_BATCH_LOOKUP=1: the worker answers the ARRIVAL lookup's remote part from ONE exchange with our cache server (its
control port's EXISTS query, a connection of its own) instead of LMCache's one EXIST a chunk on the worker's data socket; any
error falls back to LMCache's own path, counted. RLKV_SCHED_NET_BATCH_LOOKUP=1: the same for the ADMISSION-time lookup.
RLKV_PREFETCH_NET_LOOKUP_SKIP=1 (needs the twin's switch or the self flag active): the scheduler sends no arrival lookup when the
path reads busy and not even ONE chunk fits FIT_FRAC of the predicted wait at the rate one worker can expect on the busy path
(the twin: the fresh record's left bandwidth over the workers, never above the quiet rate; the self flag: its last slow sample
held, else F x the quiet rate); an unknown wait, chunk size or rate skips nothing. A skipped request has no preload.
T286 (2026-12-11, step 29): THE REMOTE FETCH WAITS FOR PINNED ROOM, on RLKV_PREFETCH_NET_ROOM_WAIT=1 with the remote preload active
(unset: every arm before unchanged, stats and banners included). A remote fetch that finds the pinned budget full ENDS as built
(end=no_room), and so does every queued fetch the promoter takes up while the budget stays full; those requests are never taken up
again. Stage 4's always-preload runs lost 208-340 fetches a run to it (3,072-5,157 chunks, quiet and on-off phases). The fetches run
in admission order (admission order is arrival order, and so is the promoter's queue), so the pins that fill the budget belong to
requests admitted SOONER than the one in hand: with the switch the promoter WAITS -- until room returns (an admission took pins
off, or the sweep did), the request in hand is itself admitted, or RLKV_PREFETCH_NET_ROOM_WAIT_S (30) passed, which ends the fetch
as before. Nothing is forecast: no wait, no rate. The case from the logs: docs/notes/network_preload_waits_for_room_2026-12-11.md.
T288 (2026-12-11, step 29): THE FIT'S TAIL, on RLKV_PREFETCH_NET_FIT_TAIL=1 with the gate in fit mode (unset: every arm before
unchanged, stats and banners included). The fit decides at arrival how many chunks K fit the wait and the rest of the hit is
never fetched -- also when the path turns out free (the quiet half of an on-off phase, a rate left from a busy phase, a wait
longer than predicted): 5 % of the chunks asked in quiet phases, 15 % in on-off phases (lm_tz1 / lm_tz2). With the switch the
chunks past K are a TAIL: queued behind EVERY first-pass preload of the worker (a key above every deadline), fetched a chunk at
a time only while no first-pass preload is queued, the request still waits and the pinned budget has room; it never waits for
room, is not in the backlog the scheduler reads (K for the next arrival is unchanged), and continues exactly where the worker's
prefix ended (a prefix cut short for room or by a chunk that did not come is continued from there; one with a hole gets no tail,
nor does a request whose preload was dropped at its start). So decision 2 orders the fetches -- every request's
fitting prefix first, the same on both workers -- and no longer forbids the rest. The case: docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md.

NOTHING HERE REORDERS, DELAYS OR DROPS A REQUEST. It reads the queue, moves bytes between two tiers of OUR cache while the
request waits, and leaves the decision to the rule. Default off: RLKV_PREFETCH_AT_ARRIVAL unset installs nothing, and the
install refuses without the rule (RLKV_SCHED_RULE=1): a prefetch nobody prices is LMCache's own always-load.
"""
from __future__ import annotations

import atexit
import collections
import hashlib
import heapq
import json
import os
import queue
import threading
import time

import rlkv_net_lookup as NL             # T284: the lookup on the remote tier in one round trip (its three switches; unset: unused)

ON = os.environ.get("RLKV_PREFETCH_AT_ARRIVAL", "0") == "1"
PIN_FRAC = float(os.environ.get("RLKV_PREFETCH_PIN_FRAC", "0.5"))        # of the CPU tier, pinned at most
TTL_S = float(os.environ.get("RLKV_PREFETCH_TTL_S", "120"))              # a promoted hit nobody admitted is released after this
MIN_AHEAD = int(os.environ.get("RLKV_PREFETCH_MIN_AHEAD", "1"))          # prefetch when >= this many wait ahead, or running is full
STATS_PERIOD_S = float(os.environ.get("RLKV_SCHED_STATS_PERIOD_S", "30"))
TIER_GB = float(os.environ.get("LMCACHE_MAX_LOCAL_CPU_SIZE", "5") or 5)
LEVERS = os.environ.get("RLKV_PREFETCH_LEVERS", "0") == "1"             # T152: the three levers (unset = T150)
FIT_FRAC = float(os.environ.get("RLKV_PREFETCH_FIT_FRAC", "0.8"))        # (a) the share of the predicted wait a promotion may use
PARALLEL = max(1, int(os.environ.get("RLKV_PREFETCH_PARALLEL", "2")))    # (c) promoter threads
RATE_WINDOW_S = float(os.environ.get("RLKV_PREFETCH_RATE_WINDOW_S", "60"))
MIN_RATE_ADMITS = 8                                                      # admissions in the window before the rate is trusted
SEP = "|w="
RATE_MODE = os.environ.get("RLKV_PREFETCH_RATE", "read")                 # T154: "realized" = the promotions' own rate
REAL_MIN = int(os.environ.get("RLKV_PREFETCH_REAL_MIN", "4"))            # completed promotions before the realized rate is trusted
REAL_BOOT = float(os.environ.get("RLKV_PREFETCH_REAL_BOOT", "0.5"))      # before that: R_S times this
# T187 (10-23): the FULL promotion rate, and the whole hit or nothing. T186's Llama-2 half: the fit priced a promotion at the
# rate its READS realize (1.3-3.2 GB/s) while a promotion completed at 165-180 MB/s (1.4-1.8 s of allocation, insert and pin
# outside the reads, then 390-490 MB/s), so nine hits in ten were started and one in three finished before admission; on
# Llama-3 the two rates were within 2x and the fit was right. RLKV_PREFETCH_RATE=full prices the fit, the backlog and the
# deadline re-check at an EMA of a promotion's bytes over its FULL wall time (dequeue to pinned); RLKV_PREFETCH_WHOLE=1 starts
# a promotion only when the whole hit fits (a trimmed prefix pays the overhead for little). Both off: every arm before unchanged.
WHOLE = os.environ.get("RLKV_PREFETCH_WHOLE", "0") == "1"
# T193 (10-24): the OUTCOME gate -- measure whether started preloads finish, instead of predicting it. T187's Llama-2 half priced a
# promotion at the rate a lone promotion completes (2.9-7.7 GB/s with the page cache), so the fit never said no and fewer than half
# of the started preloads were done at admission. With OUTCOME = a target share in (0, 1], the worker records at each admission
# whether the request's started preload was done (state "done") or not (still queued or loading); while fewer than the target of
# the last OUTCOME_N started preloads were done (at least OUTCOME_N / 2 recorded), a preload the fit would start is refused
# (pf_skip_outcome) unless the request is an exploration slot (one request id in OUTCOME_EXPLORE, by a hash of the id, so every
# tensor-parallel rank agrees), which keeps the measurement alive. 0 = off: every arm before T193 unchanged.
OUTCOME = float(os.environ.get("RLKV_PREFETCH_OUTCOME", "0") or 0)
OUTCOME_N = max(2, int(os.environ.get("RLKV_PREFETCH_OUTCOME_N", "20") or 20))
OUTCOME_EXPLORE = max(1, int(os.environ.get("RLKV_PREFETCH_OUTCOME_EXPLORE", "8") or 8))
# T170 (10-17): a preload read k chunks at a time (0 = all of it in one batch: T150 exactly), and, with STOP_AT_ADMISSION, stopped
# between batches once its request is admitted -- SGLang's best_effort, so the admission's own load does not race a whole
# unfinished preload (T172: 844-848 us per token against 593-598 with no preload).
READ_BATCH = max(0, int(os.environ.get("RLKV_PREFETCH_READ_BATCH", "0") or 0))
STOP_AT_ADMISSION = os.environ.get("RLKV_PREFETCH_STOP_AT_ADMISSION", "0") == "1"
# T212 (11-01): the CPU tier's room. The CPU tier is also LMCache's store buffer: every request's KV passes through it to the drive,
# and a pinned preload leaves the stores no room -- LMCache's store path then waits ("No eviction candidates found in local cpu
# backend ... Waiting") and the engine waits with it. T211's gated arm on Llama-2 at up to 16 offered: 500 such waits, every request
# 2-3 s longer in the queue, the loaded hits' own service unchanged (+0.07 s); the rule-alone arm 0 waits; every Llama-3 gated arm 0.
# The worker counts the waits where LMCache counts them (its stats monitor's failed-eviction count, from any thread but our own
# promoters, whose no-room is pf_no_room), and a preload is refused -- before the fit -- while a wait happened within CPU_ROOM_HOLD_S.
# 0 = off: every arm before T212 unchanged.
CPU_ROOM = os.environ.get("RLKV_PREFETCH_CPU_ROOM", "0") == "1"
CPU_ROOM_HOLD_S = float(os.environ.get("RLKV_PREFETCH_CPU_ROOM_HOLD_S", "30") or 30)
# T224 (11-04): E, the DRIVE gate. On a shared host (T220, P) the outcome gate let preloads through for the first part of every writer
# phase -- it learns only from its own preloads coming back late -- and decision 2 lost 1.52 s a request there against decision 1. The
# drive's state is already measured: decision 1's W_S (the wait of the last loads in the drive's queue, refreshed by its probe) jumped
# from 20-200 ms to over 1,000 ms within 3-5 requests of the writer starting in both of P's rule arms. With DRIVE_MS > 0 a preload is
# refused, before the fit, while W_S exceeds DRIVE_MS (pf_skip_drive), and a queued preload not yet started is dropped at dequeue
# for the same reason (pf_drop_drive). 0 = off: every arm before T224 unchanged.
DRIVE_MS = float(os.environ.get("RLKV_PREFETCH_DRIVE_MS", "0") or 0)
# E2 (T233, 11-07). P2 (Llama-3, the shared host at 16): one decision-2 arm a session took an 8-9 s writer-phase hit (the host slowed:
# promotions and stores under the writer) while E took none -- but E gave back the quiet half (-0.3 s vs decision 1 against the gate's
# -1.3 / -2.2 s), because its W_S is an EMA that decays over minutes after the writer stops. DRIVE_RECENT_N > 0 judges the max of the last
# N finished-load waits instead (the rule's probe refreshes them every 15 s: the gate re-opens within a probe or two of the drive going
# quiet); ABANDON stops a promotion in flight at its next batch once the gate closes and releases its unread buffers (pf_abandon_drive);
# INFLIGHT_MB refuses a new preload while promoters hold more than that in flight (pf_skip_inflight). All off: arm d (E) unchanged.
DRIVE_RECENT_N = int(os.environ.get("RLKV_PREFETCH_DRIVE_RECENT_N", "0") or 0)
ABANDON = os.environ.get("RLKV_PREFETCH_ABANDON", "0") == "1"
INFLIGHT_MB = float(os.environ.get("RLKV_PREFETCH_INFLIGHT_MB", "0") or 0)
# T239 (11-10): R, the THROUGHPUT RULE -- one test priced at the drive's CURRENT delivered rate, instead of the wait-based gates. The
# session deep dive (11-09): the fit's rate is an EMA of COMPLETED promotions, so while a gate refuses it stays at the quiet drive's value
# and a gate re-opening into a recovering drive (x0.36 for minutes after another job's writes) starts everything (E2, Qwen3-8B j5: 0
# refusals, 39.5 GB, +4.3 s); the drive gates read W_S, a wait, which a merely slower drive does not raise; and E2's abandon never ran
# (it is checked between read batches, and no arm ran with batches). With RATE_RULE:
#   D   = bytes / seconds over every drive read of this worker (the rule's loads, its probe, the preloads) finished in the last
#         RR_WINDOW_S (at least RR_MIN reads; else the last read while younger than RR_STALE_S; else unknown: no preload);
#   k   = a preload's full rate over D at its completion (an EMA of the ratio; REAL_BOOT before REAL_MIN preloads) -- a preload is priced at k x D;
#   start a preload only if (1) it pays: its own drive time bytes / (k D) is under the prefill time it saves, p x tokens less the rule's
#   tie margin (p = the scheduler's measured cost, sent in the lookup id); (2) it fits: W_S + (backlog + bytes) / (k D) within FIT_FRAC of
#   the predicted wait (the existing fit, at this rate); (3) headroom: no preload already queued is pushed past its own deadline;
#   in flight (RLKV_PREFETCH_READ_BATCH chunks at a time) the rest is re-priced before each batch and abandoned when it no longer fits.
# Off (default): every arm before T239 unchanged. The wait-based gates are separate variables, left unset in the rule's arm.
RATE_RULE = os.environ.get("RLKV_PREFETCH_RATE_RULE", "0") == "1"
RR_WINDOW_S = float(os.environ.get("RLKV_PREFETCH_RR_WINDOW_S", "20") or 20)
# T261 (11-16): the rate rule's "it pays" with a quiet drive priced as a quiet drive. T260 (a busy CPU, the SSD quiet): the rule refused
# 190 preloads as not paying -- D (a preload's end-to-end rate) fell to ~390 MB/s with the CPU busy while the drive itself was quiet, and
# the cheaper scheduler code (T260 A) lowered p, so bytes / D > p x tokens -- although every one of the 454 candidates would have finished
# inside its predicted wait (median 26 s against a 1.1 s read). On the busy SSD the same test made every refusal (336-356 an arm, T240-T242,
# fit none) and is kept as it is there. With RR_DEVQ the engine core sends the scheduler's drive flag (T260 B: the drive's own read latency)
# in the preload's lookup id ("|q=1" quiet, "|q=0" busy, after "|p="); on q=1 the PAY test prices the bytes at max(D, the quiet drive's
# rate RLKV_SCHED_DEVQ_RS_MBPS); the fit and headroom tests keep D. Off (default), or no flag sent: every arm before T261 unchanged.
RR_DEVQ = os.environ.get("RLKV_PREFETCH_RR_DEVQ", "0") == "1"
RR_STALE_S = float(os.environ.get("RLKV_PREFETCH_RR_STALE_S", "60") or 60)
RR_MIN = max(1, int(os.environ.get("RLKV_PREFETCH_RR_MIN", "2") or 2))
RR_K_MIN, RR_K_MAX = 0.05, 1.0
PSEP = "|p="
QSEP = "|q="                                          # T261: the drive flag, after the prefill cost
PREFIX = "rlkvpf:"
CPU_NAME, DISK_NAME = "LocalCPUBackend", "LocalDiskBackend"
# T281 (12-08): the preload from the REMOTE tier (step 29, stage 3). NET: a waiting request's remote chunks are fetched into the CPU
# tier (needs RLKV_SCHED_NET_TIER=1: the rule must price the remote slot, or nobody prices what the preload moved). NET_GATE: "skip" or
# "deadline" (or 1 = skip) -- the start of a preload is gated on the path's state as the twin gives it (needs RLKV_SCHED_NET_TWIN and what
# it needs). NET_YIELD_S: the longest the promoter waits, before one chunk, for the lookups and admission-time loads in flight on the
# worker's connection. All unset (default): nothing below runs, and the stats line and banners are those of every arm before.
NET = os.environ.get("RLKV_PREFETCH_NET", "0") == "1"
NET_ON = ON and NET and os.environ.get("RLKV_SCHED_NET_TIER", "0") == "1"
_g = (os.environ.get("RLKV_PREFETCH_NET_TWIN_GATE", "") or "").strip().lower()
NET_GATE = "skip" if _g == "1" else _g                                   # "" (off) | "skip" | "deadline"; anything else is refused at install
NET_YIELD_S = float(os.environ.get("RLKV_PREFETCH_NET_YIELD_S", "2") or 2)
NET_LINGER_S = float(os.environ.get("RLKV_PREFETCH_NET_LINGER_MS", "50") or 0) / 1000.0   # the connection counts as free this long after its last foreground operation
REMOTE_NAME = "RemoteBackend"                                            # str(RemoteBackend) in LMCache 0.5.4: its key in lookup_pins
NSEP = "|n="                                                             # the scheduler's busy flag for the gate, last in the lookup id
NET_GATE_MODES = ("skip", "deadline")
# T281 (12-09): the deadline gate WITHOUT the twin (arm d). The path's state is the rule's self flag (RLKV_SCHED_NET_SELF_FLAG: its own
# remote reads), the rate is the worker's own measurements (net_self_gate_rate). Needs NET_ON and the self flag active; refused beside
# the twin's switch (the self flag already is) and beside NET_GATE (one source for the path's state). Unset (default): nothing below
# runs, and the stats line and banners are those of every arm before.
NET_SELF_GATE = (os.environ.get("RLKV_PREFETCH_NET_SELF_GATE", "") or "").strip().lower()   # "" (off) | "deadline"; anything else is refused at install
NET_SELF_GATE_MODES = ("deadline",)
# T283 (12-09): the preload started JUST IN TIME (step 26b). JIT: a preload accepted at arrival is started at max(arrival, arrival +
# predicted wait - estimated read time - JIT_MARGIN_S) instead of at arrival. Needs the levers (the predicted wait, the deadline queue);
# refused beside the outcome gate, the defer and the remote preload. PIN_ACCT: accounting only -- the pinned bytes integrated over time.
# Both unset (default): nothing below runs, and the stats line and banners are those of every arm before.
JIT = os.environ.get("RLKV_PREFETCH_JIT", "0") == "1"
JIT_MARGIN_S = float(os.environ.get("RLKV_PREFETCH_JIT_MARGIN_S", "4") or 4)
JIT_ON = (ON and JIT and LEVERS and OUTCOME <= 0 and not NET and not (os.environ.get("RLKV_PREFETCH_DEFER", "") or "").strip())
PIN_ACCT = os.environ.get("RLKV_PREFETCH_PIN_ACCT", "0") == "1"
# T284 (12-10): the lookup on the remote tier (rlkv_net_lookup.py). BATCH: the arrival lookup's remote part from one exchange with our
# cache server; SCHED_BATCH: the admission-time lookup's too; both act in the worker and need NET_ON. LSKIP: the scheduler sends no
# arrival lookup on a busy path when not one chunk fits the predicted wait (needs NET_ON and a source of the path's state: decided at
# the first arrival, net_lskip_src). All unset (default): nothing below runs, and the stats line and banners are those of every arm before.
NET_BATCH_ON = NET_ON and NL.BATCH
NET_SCHED_BATCH_ON = NET_ON and NL.SCHED_BATCH
NET_BL = NET_BATCH_ON or NET_SCHED_BATCH_ON
NET_LSKIP = NET_ON and NL.SKIP
LSKIP_CHUNK_S = 10.0                                                     # the scheduler re-reads a chunk's size from the side channel this often
SENT_KEEP = 4096

_lock = threading.Lock()
stats = {"pf_on": int(ON),
         # scheduler
         "pf_arrivals": 0, "pf_sent": 0, "pf_skipped_idle": 0, "pf_hits": 0, "pf_lookup_us": 0, "pf_lookup_us_max": 0,
         "pf_admit_cpu_only": 0, "pf_admit_mixed": 0, "pf_admit_disk_only": 0, "pf_admit_no_hit": 0,
         # worker
         "pf_lookups": 0, "pf_disk_keys": 0, "pf_promoted_keys": 0, "pf_promote_bytes": 0, "pf_promote_ms": 0, "pf_no_room": 0,
         "pf_stale": 0, "pf_read_fail": 0, "pf_unpinned_at_admission": 0, "pf_expired": 0, "pf_pinned_bytes": 0,
         "pf_errors": 0,
         # T152, the levers
         "pf_levers": int(LEVERS), "pf_parallel": PARALLEL if LEVERS else 1, "pf_admits_seen": 0, "pf_no_rate": 0,
         "pf_pred_n": 0, "pf_pred_ms_sum": 0, "pf_actual_ms_sum": 0, "pf_abs_err_ms_sum": 0,
         "pf_fit_checked": 0, "pf_skip_no_fit": 0, "pf_skip_no_rate": 0, "pf_trimmed": 0, "pf_skip_late": 0,
         "pf_backlog_bytes": 0, "pf_backlog_max_bytes": 0,
         # T154, the realized drive rate
         "pf_rate_realized": int(LEVERS and RATE_MODE == "realized"), "pf_real_samples": 0, "pf_real_mbps": 0,
         # T187, the full promotion rate and the whole-hit fit
         "pf_rate_full": int(LEVERS and RATE_MODE == "full"), "pf_full_samples": 0, "pf_full_mbps": 0, "pf_whole": int(WHOLE), "pf_skip_partial": 0,
         # T170, the read batches and the stop at admission
         "pf_read_batch": READ_BATCH, "pf_stopped": 0, "pf_stopped_keys": 0,
         # T193, the outcome gate: started preloads done / not done at admission; refused while the share is below the target
         "pf_outcome_on": int(LEVERS and OUTCOME > 0), "pf_outcome_done": 0, "pf_outcome_late": 0, "pf_outcome_pct": -1,
         "pf_skip_outcome": 0, "pf_outcome_explore": 0,
         # T212, the CPU tier's room: the store path's waits for room (LMCache's failed evictions, never our promoters'), the last one's
         # wall time, and the preloads refused while one was recent
         "pf_cpu_room_on": int(CPU_ROOM), "pf_cpu_stalls": 0, "pf_cpu_stall_ts": 0, "pf_skip_cpu_room": 0,
         "pf_drive_on": int(DRIVE_MS > 0), "pf_drive_checks": 0, "pf_skip_drive": 0, "pf_drop_drive": 0, "pf_drive_ws_ms": -1,
         "pf_drive_v2": int(DRIVE_RECENT_N > 0 or ABANDON or INFLIGHT_MB > 0), "pf_drive_recent_n": DRIVE_RECENT_N, "pf_abandon_drive": 0,
         "pf_abandon_keys": 0, "pf_skip_inflight": 0,
         # T239, the throughput rule
         "pf_rr_on": int(RATE_RULE), "pf_rr_reads": 0, "pf_rr_checks": 0, "pf_rr_no_rate": 0, "pf_rr_skip_pay": 0, "pf_rr_skip_fit": 0,
         "pf_rr_skip_headroom": 0, "pf_rr_started": 0, "pf_rr_abandon": 0, "pf_rr_abandon_keys": 0, "pf_rr_d_mbps": -1, "pf_rr_k_pct": -1,
         "pf_rr_k_samples": 0, "pf_rr_q_quiet": 0, "pf_rr_q_busy": 0, "pf_rr_pay_repriced": 0}
if NET:                                     # T281: only with the switch set, so the stats line is unchanged without it
    stats.update({"pf_net_on": int(NET_ON), "pf_net_lookups": 0, "pf_net_remote_keys": 0, "pf_net_queued": 0, "pf_net_started": 0,
                  "pf_net_done": 0, "pf_net_partial": 0, "pf_net_keys": 0, "pf_net_bytes": 0, "pf_net_ms": 0, "pf_net_fail": 0,
                  "pf_net_stale": 0, "pf_net_admit_done": 0, "pf_net_admit_loading": 0, "pf_net_admit_queued": 0,
                  "pf_net_stop_keys": 0, "pf_net_skip_mixed": 0, "pf_net_yields": 0, "pf_net_yield_ms": 0, "pf_net_yield_max_ms": 0,
                  "pf_net_yield_timeouts": 0, "pf_net_fg_ops": 0, "pf_net_chunk_bytes": 0, "pf_net_backlog_max_bytes": 0})
if NET_GATE:                                # T281: the twin gate's counters, only with its switch set
    stats.update({"pf_net_gate": {"skip": 1, "deadline": 2}.get(NET_GATE, -1), "pf_net_gate_checks": 0, "pf_net_gate_quiet": 0,
                  "pf_net_gate_busy": 0, "pf_net_gate_fallback": 0, "pf_net_gate_skip": 0, "pf_net_gate_drop": 0,
                  "pf_net_gate_no_wait": 0, "pf_net_gate_no_rate": 0, "pf_net_gate_blind": 0, "pf_net_gate_fit": 0,
                  "pf_net_gate_fit_busy": 0, "pf_net_gate_left_priced": 0, "pf_net_gate_rate_mbps": -1})
if NET_SELF_GATE:                           # T281 (12-09): the self gate counts in the gate's own counters (3 = deadline without the twin)
    for _k, _v in (("pf_net_gate", 3 if NET_SELF_GATE in NET_SELF_GATE_MODES else -1), ("pf_net_gate_checks", 0), ("pf_net_gate_quiet", 0),
                   ("pf_net_gate_busy", 0), ("pf_net_gate_fallback", 0), ("pf_net_gate_skip", 0), ("pf_net_gate_drop", 0),
                   ("pf_net_gate_no_wait", 0), ("pf_net_gate_no_rate", 0), ("pf_net_gate_blind", 0), ("pf_net_gate_fit", 0),
                   ("pf_net_gate_fit_busy", 0), ("pf_net_gate_left_priced", 0), ("pf_net_gate_rate_mbps", -1)):
        stats.setdefault(_k, _v)                # beside the twin gate's switch (refused): the twin gate's own values stand
    stats.update({"pf_net_gate_self": 0, "pf_net_gate_own_priced": 0, "pf_net_gate_quiet_priced": 0, "pf_net_gate_held_priced": 0,
                  "pf_net_gate_floor_priced": 0})
if PIN_ACCT:                                # T283: the pinned memory over time, only with the switch set
    stats.update({"pf_acct": 1, "pf_budget_bytes": int(TIER_GB * 1024 ** 3 * PIN_FRAC), "pf_pin_mbs": 0, "pf_hold_mbs": 0,
                  "pf_pin_peak_bytes": 0, "pf_hold_peak_bytes": 0, "pf_acct_ms": 0})
if JIT:                                     # T283: the just-in-time start's counters, only with the switch set
    stats.update({"pf_jit_on": int(JIT_ON), "pf_jit_margin_ms": int(JIT_MARGIN_S * 1000), "pf_jit_delayed": 0, "pf_jit_at_once": 0,
                  "pf_jit_never": 0, "pf_jit_released": 0, "pf_jit_gone": 0, "pf_jit_delay_ms_sum": 0, "pf_jit_delay_ms_max": 0,
                  "pf_jit_held_bytes": 0, "pf_jit_held_max_bytes": 0, "pf_jit_done_at_adm": 0, "pf_jit_late_at_adm": 0})
for _on, _sw, _which in ((NET_BATCH_ON, NL.BATCH, "arrival"), (NET_SCHED_BATCH_ON, NL.SCHED_BATCH, "admission")):
    if _sw:                                 # T284: the batched lookup's counters, each only with its switch set
        stats.update({NL.PFX[_which] + _k: 0 for _k in NL.BATCH_KEYS})
        stats[NL.PFX[_which] + "on"] = int(_on)
if NL.SKIP:                                 # T284: the lookup skip's counters (on: 1 the twin's flag, 2 the self flag, -1 not active; set at install)
    stats.update({_k: 0 for _k in NL.SKIP_KEYS})
    stats["pf_net_lskip_rate_mbps"] = -1
_lskip = {"src": None, "chunk": None, "chunk_t": None}   # scheduler, T284: the flag's source (decided once), one chunk's bytes and when it was read
_bl = {"wrapped": False}                  # worker, T284: RemoteBackend.batched_contains is wrapped
_rr_reads = collections.deque(maxlen=4096)  # worker, T239: (wall time at the read's end, bytes, seconds) of every drive read
_rr_k = {"k": None}                         # worker, T239: EMA of (a preload's full rate / D at its completion)
_rr_queue = {}                              # worker, T239: request id -> (deadline, bytes) of the preloads queued, not yet started
_cpu_stall = {"last": None}                # worker, T212: wall time of the last store-path wait for room (None = never)
_outcomes = collections.deque(maxlen=OUTCOME_N)   # worker, T193: 1 = a started preload done at admission, 0 = not yet
_sent = collections.OrderedDict()          # scheduler: request id -> arrival time, bounded
_pending = {}                              # worker: request id -> {"state", "keys", "bytes", "t"}
_q = queue.Queue()
_pq = queue.PriorityQueue()                # T152 (c): (deadline, seq, engine, lid, rid, keys, nbytes)
_seq = [0]
_adm = collections.deque()                 # T152 (a): (monotonic time, admissions) per scheduler step
_inflight_alloc = [0]                      # T152 (c): bytes allocated by promoters but not yet pinned
_alloc_lock = threading.Lock()
_promoter_started = False
_reporter_started = False
_installed = False
# T281, worker: the remote preloads' own queue (one promoter: one chunk in flight on the worker's one connection), the bytes queued or
# in flight, the last chunk's size, the foreground operations in flight on the connection, and the twin file's read cache.
_npq = queue.PriorityQueue()               # (deadline or arrival time, seq, engine, lid, rid, keys, estimated bytes, q)
_net = {"backlog": 0, "chunk": None, "fg": 0, "fg_end": None, "started": False, "mode": None, "src": ""}
_net_cv = threading.Condition()            # guards _net["fg"] / _net["fg_end"]: the lookups and admission-time loads in flight on the connection
_net_pin_lock = threading.Lock()           # a chunk is pinned for a request, or the request's admission takes its pins: never both at once
_net_twin_cache = {"key": None, "rec": None, "t": None}
# T285 (12-10): DECISION 2 FETCHES WHAT FITS -- a third mode of either gate, "fit" (rlkv_net_fit.py has the rule and the case). The
# scheduler computes at arrival, once for every worker, how many chunks of the hit fit the predicted wait (net_fit_at_arrival) and
# sends the number last in the lookup id ("|k="); each worker fetches that prefix (_net_fit_cut), re-cuts it at its start if the
# path turned busy meanwhile (_net_fit_recut), and publishes its backlog, chunk size and rate samples for the scheduler
# (_net_fit_book). NET_FIT: the switch that would act names the mode (whether it acts is net_gate_mode()). Unset, or "deadline" /
# "skip": nothing below runs, and the stats line and banners are those of every arm before.
import rlkv_net_fit as NF  # noqa: E402
NET_GATE_MODES = NET_GATE_MODES + (NF.FIT,)
NET_SELF_GATE_MODES = NET_SELF_GATE_MODES + (NF.FIT,)
NET_FIT = NET_GATE == NF.FIT or (not NET_GATE and NET_SELF_GATE == NF.FIT)
FIT_KEYS = ("pf_net_fit_checks", "pf_net_fit_sent_none", "pf_net_fit_sent_zero", "pf_net_fit_cut", "pf_net_fit_asked", "pf_net_fit_kept",
            "pf_net_fit_whole", "pf_net_fit_none", "pf_net_fit_blind", "pf_net_fit_recut", "pf_net_fit_recut_keys", "pf_net_fit_books")
if NET_FIT:                                 # only with the mode named: 4 = fit with the twin, 5 = fit without it
    stats["pf_net_gate"] = 4 if NET_GATE == NF.FIT else 5
    stats.update({_k: 0 for _k in FIT_KEYS})
# T283, worker: the preloads held until their just-in-time start, by start time; the accounting's clock and integrals.
_jit_heap = []                             # (start time, seq, the deadline queue's item, under the throughput rule?)
_jit_cv = threading.Condition()            # guards _jit_heap; never held together with _lock
_jit_started = [False]
_acct = {"t": None, "t0": None, "pin": 0.0, "hold": 0.0}   # last tick, first tick (wall time); byte-seconds pinned, pinned + in flight
# T286 (12-11): the remote fetch WAITS for pinned room instead of ending (decision 2's "when" on the network tier). NET_ROOM: the
# switch; it acts only with the remote preload active (NET_ROOM_ON). NET_ROOM_MAX_S: the longest one wait (then the fetch ends
# no_room, as built); NET_ROOM_POLL_S: the longest the waiting promoter goes without looking at the pinned total (an admission
# that took pins off wakes it at once through _room_cv; the sweep does not, hence the bound). Unset (default): nothing below runs,
# and the stats line and banners are those of every arm before.
NET_ROOM = os.environ.get("RLKV_PREFETCH_NET_ROOM_WAIT", "0") == "1"
NET_ROOM_MAX_S = float(os.environ.get("RLKV_PREFETCH_NET_ROOM_WAIT_S", "30") or 30)
NET_ROOM_POLL_S = 0.05
NET_ROOM_ON = NET_ON and NET_ROOM
_room_cv = threading.Condition()           # the promoter waits on it for pinned room; taken alone or BEFORE _lock, never inside it
ROOM_KEYS = ("pf_net_room_waits", "pf_net_room_got", "pf_net_room_admitted", "pf_net_room_timeouts", "pf_net_room_wait_ms",
             "pf_net_room_wait_max_ms", "pf_net_room_fetches", "pf_net_room_done")
if NET_ROOM:                                # only with the switch set, so the stats line is unchanged without it
    stats["pf_net_room_on"] = int(NET_ROOM_ON)
    stats.update({_k: 0 for _k in ROOM_KEYS})
# T288 (12-11): the fit's tail -- the chunks past the scheduler's K, fetched behind every first-pass preload. NET_TAIL: the switch;
# it acts only with the remote preload active and the gate in fit mode (NET_TAIL_ON). NET_TAIL_BASE: added to a tail's key in the
# promoter's queue, so every first-pass preload (keyed by its deadline, a wall time) is served before any tail. Unset (default):
# nothing below runs, and the stats line and banners are those of every arm before.
NET_TAIL = os.environ.get("RLKV_PREFETCH_NET_FIT_TAIL", "0") == "1"
NET_TAIL_ON = NET_ON and NET_TAIL and NET_FIT
NET_TAIL_BASE = 1e12
TAIL_ENDS = ("done", "admitted", "no_room", "preempted", "fail")
TAIL_KEYS = ("pf_net_tail_queued", "pf_net_tail_started", "pf_net_tail_keys", "pf_net_tail_bytes", "pf_net_tail_ms", "pf_net_tail_stale",
             "pf_net_tail_gap", "pf_net_tail_nothing", "pf_net_tail_only_admitted") + tuple("pf_net_tail_end_" + _e for _e in TAIL_ENDS)
if NET_TAIL:                                # only with the switch set, so the stats line is unchanged without it
    stats["pf_net_tail_on"] = int(NET_TAIL_ON)
    stats.update({_k: 0 for _k in TAIL_KEYS})


# T289 (12-12): decision 2's gate prices a path the flag reads quiet at the slower of the calibrated quiet rate and the worker's own fresh
# rate (RLKV_SCHED_NET_TWIN_OWN, rlkv_sched_rule's switch: its comment has the case). The count is in the stats line only with the switch
# set; the source's name is "ownq", so the gate's own counting line (pf_net_gate_<source>_priced) finds it.
NET_TWIN_OWN = os.environ.get("RLKV_SCHED_NET_TWIN_OWN", "0") == "1"
if NET_TWIN_OWN:
    stats["pf_net_gate_ownq_priced"] = 0


def _emit(msg):
    try:
        print(msg, flush=True)
    except (ValueError, OSError):  # T170 (10-18): stdout already closed -- a helper process at start-up, or interpreter exit
        pass


def budget_bytes(tier_gb=None, frac=None):
    return int((TIER_GB if tier_gb is None else tier_gb) * 1024 ** 3 * (PIN_FRAC if frac is None else frac))


# ------------------------------------------------------------------------------------------------- T152: the levers
def note_admissions(n, now=None, window=None):
    """Scheduler: `n` requests were admitted this step (scheduled_new_reqs)."""
    if n <= 0:
        return
    now = time.monotonic() if now is None else now
    window = RATE_WINDOW_S if window is None else window
    with _lock:
        _adm.append((now, int(n)))
        while _adm and now - _adm[0][0] > window:
            _adm.popleft()
        stats["pf_admits_seen"] += int(n)


def admission_rate(now=None, window=None, min_admits=MIN_RATE_ADMITS):
    """Admissions per second over the window (its covered span, at least one second); None before min_admits are seen."""
    now = time.monotonic() if now is None else now
    window = RATE_WINDOW_S if window is None else window
    with _lock:
        while _adm and now - _adm[0][0] > window:
            _adm.popleft()
        if not _adm:
            return None
        total = sum(n for _t, n in _adm)
        span = max(1.0, now - _adm[0][0])
    return None if total < min_admits else total / span


def predicted_wait_s(ahead, rate):
    """Little's law at arrival: the requests ahead of this one, plus itself, over the admission rate."""
    if not rate or rate <= 0:
        return None
    return (max(int(ahead), 0) + 1) / rate


def fit_prefix(sizes, pred_s, r_s_bps, wait_s=0.0, backlog_bytes=0, frac=None):
    """(a)+(b): how many of the hit's disk chunks, in order, can be read inside `frac` of the predicted wait, after the drive's
    own wait and the promotions already queued ahead (their bytes at the same rate). 0 = nothing fits."""
    frac = FIT_FRAC if frac is None else frac
    if not pred_s or not r_s_bps or r_s_bps <= 0:
        return 0
    budget_s = pred_s * frac - (wait_s or 0.0) - backlog_bytes / r_s_bps
    n, cum = 0, 0
    for size in sizes:
        if (cum + size) / r_s_bps > budget_s:
            break
        cum += size; n += 1
    return n


def make_lid(rid, pred_s=None, p_us=None, q=None):
    """'rlkvpf:<rid>[|w=<predicted wait, ms>][|p=<prefill cost, us per token>][|q=<0|1>]' (T239: p, for the throughput rule's "it pays";
    T261: q, the scheduler's drive flag, 1 = quiet -- only with a p before it)."""
    return (PREFIX + str(rid) + ("" if pred_s is None else "%s%d" % (SEP, int(round(pred_s * 1000))))
            + ("" if p_us is None else "%s%d" % (PSEP, int(round(p_us))))
            + ("" if (q is None or p_us is None) else "%s%d" % (QSEP, 1 if q else 0)))


def net_lid(lid, quiet):
    """T281: the preload's lookup id with the scheduler's busy flag for the twin gate behind everything else ('|n=1' quiet, '|n=0' busy)."""
    return lid if quiet is None else "%s%s%d" % (lid, NSEP, 1 if quiet else 0)


def _strip_n(body):
    """T281: a lookup id without the gate's flag (the ids of every arm before carry none and pass unchanged)."""
    body = NF.strip_k(body)                               # T285: the number of chunks to fetch rides behind the flag
    return body.rsplit(NSEP, 1)[0] if NSEP in body else body


def parse_lid_n(lid):
    """T281: the busy flag a prefetch lookup id carries for the twin gate (1 quiet, 0 busy), or None when it carries none."""
    body = NF.strip_k(lid)                                # T285
    if NSEP not in body:
        return None
    try:
        return 1 if int(body.rsplit(NSEP, 1)[1]) else 0
    except ValueError:
        return None


def parse_lid_p(lid):
    """The prefill cost (us per token) a prefetch lookup id carries, or None."""
    body = _strip_n(str(lid))
    if PSEP not in body:
        return None
    try:
        return float(body.rsplit(PSEP, 1)[1].split(QSEP, 1)[0])  # T261: the drive flag may follow the cost
    except ValueError:
        return None


def parse_lid_q(lid):
    """T261: the drive flag a prefetch lookup id carries (1 quiet, 0 busy), or None when it carries none."""
    body = _strip_n(str(lid))
    if QSEP not in body:
        return None
    try:
        return 1 if int(body.rsplit(QSEP, 1)[1]) else 0
    except ValueError:
        return None


def parse_lid(lid):
    """'rlkvpf:<rid>|w=<ms>' -> (rid, predicted wait in s or None)."""
    body = str(lid)[len(PREFIX):] if str(lid).startswith(PREFIX) else str(lid)
    body = _strip_n(body)                                 # T281: the gate's flag rides last (parse_lid_n reads it)
    if PSEP in body:                                      # T239: the prefill cost rides behind the wait (parse_lid_p reads it)
        body = body.rsplit(PSEP, 1)[0]
    if SEP in body:
        rid, w = body.split(SEP, 1)
        try:
            return rid, int(w) / 1000.0
        except ValueError:
            return rid, None
    return body, None


_real = {"bps": None}
_full = {"bps": None}                      # T187: the promotions' full rate (dequeue to pinned)


def note_realized(nbytes, seconds):
    """T154: one completed promotion's realized rate (its bytes over the wall time of its reads), folded into an EMA."""
    if nbytes <= 0 or seconds <= 0:
        return
    r = nbytes / seconds
    with _lock:
        _real["bps"] = r if _real["bps"] is None else 0.8 * _real["bps"] + 0.2 * r
        stats["pf_real_samples"] += 1; stats["pf_real_mbps"] = int(_real["bps"] / 1e6)


def outcome_share(outcomes):
    """T193: the share of the recorded started preloads that were done at admission; None when nothing is recorded."""
    return (sum(outcomes) / len(outcomes)) if outcomes else None


def outcome_closed(outcomes, target, window):
    """T193: True when the gate refuses -- at least window / 2 outcomes recorded and their done share below the target."""
    if target <= 0 or len(outcomes) < max(1, window // 2):
        return False
    return outcome_share(outcomes) < target


def explore_slot(rid, every):
    """T193: one request id in `every`, by a stable hash of the id (not Python's salted hash), so every rank agrees."""
    if every <= 1:
        return True
    return int(hashlib.md5(str(rid).encode()).hexdigest(), 16) % every == 0


def note_outcome(done):
    """T193: one started preload's outcome at its request's admission."""
    with _lock:
        _outcomes.append(1 if done else 0)
        stats["pf_outcome_done" if done else "pf_outcome_late"] += 1
        s = outcome_share(_outcomes)
        stats["pf_outcome_pct"] = -1 if s is None else int(round(100 * s))


def cpu_room_closed(last_stall, now, hold_s):
    """T212: True while the CPU tier's store path waited for room within the last hold_s seconds (None = it never has)."""
    return last_stall is not None and hold_s > 0 and (now - last_stall) < hold_s


def drive_closed(w_s, limit_ms):
    """T224: True while the drive's measured wait W_S (s) exceeds limit_ms; a zero limit never closes."""
    return limit_ms > 0 and w_s is not None and w_s * 1e3 > limit_ms


def _drive_wait_s():
    """The wait the drive gate judges: E2's max of the last N finished-load waits (DRIVE_RECENT_N > 0), else decision 1's W_S EMA."""
    if DRIVE_RECENT_N > 0:
        try:
            import rlkv_lmcache_gate as G
            return float(G.fin_wait_recent(DRIVE_RECENT_N))
        except Exception:  # noqa: BLE001
            return 0.0
    return _drive_state()[1]


def inflight_closed(inflight_bytes, cap_mb):
    """E2: True while promoters hold more than cap_mb in flight; a zero cap never closes."""
    return cap_mb > 0 and inflight_bytes > cap_mb * 2 ** 20


def _drive_check():
    """T224: one look at the drive's state for the drive gate; counts the look and the W_S it saw. True = closed (refuse)."""
    w_s = _drive_wait_s()
    with _lock:
        stats["pf_drive_checks"] += 1; stats["pf_drive_ws_ms"] = int((w_s or 0.0) * 1e3)
    return drive_closed(w_s, DRIVE_MS)


def note_cpu_stall(now=None):
    """T212: LMCache's CPU backend found nothing to evict for a store and is waiting for room; recorded by the worker."""
    now = time.time() if now is None else now
    with _lock:
        _cpu_stall["last"] = now
        stats["pf_cpu_stalls"] += 1; stats["pf_cpu_stall_ts"] = int(now)


def note_full(nbytes, seconds):
    """T187: one completed promotion's FULL rate (its bytes over the wall time from dequeue to pinned: allocation, reads, insert,
    pin), folded into an EMA. On Llama-2 this is a twentieth of the reads' own rate; the fit priced at the reads' rate started
    promotions that could not finish."""
    if nbytes <= 0 or seconds <= 0:
        return
    r = nbytes / seconds
    with _lock:
        _full["bps"] = r if _full["bps"] is None else 0.8 * _full["bps"] + 0.2 * r
        stats["pf_full_samples"] += 1; stats["pf_full_mbps"] = int(_full["bps"] / 1e6)


def fit_rate(r_s_bps, mode=None):
    """The rate a fit is priced at: R_S (T152), the promotions' realized read rate (T154), or their FULL rate (T187) -- the last two
    R_S x REAL_BOOT until REAL_MIN promotions have completed."""
    mode = RATE_MODE if mode is None else mode
    if mode == "full":
        with _lock:
            n, bps = stats["pf_full_samples"], _full["bps"]
        if n >= REAL_MIN and bps:
            return bps
        return (r_s_bps * REAL_BOOT) if r_s_bps else None
    if mode != "realized":
        return r_s_bps
    with _lock:
        n, bps = stats["pf_real_samples"], _real["bps"]
    if n >= REAL_MIN and bps:
        return bps
    return (r_s_bps * REAL_BOOT) if r_s_bps else None


# ------------------------------------------------------------------------------------------------- T239: the throughput rule
def rr_note_read(nbytes, seconds, now=None):
    """One drive read of this worker (a load, a probe, a preload batch): its bytes and wall seconds, stamped at its end."""
    if nbytes <= 0 or seconds <= 0:
        return
    now = time.time() if now is None else now
    with _lock:
        _rr_reads.append((now, int(nbytes), float(seconds)))
        stats["pf_rr_reads"] += 1
    _note_rule(nbytes, seconds, now)


def _note_rule(nbytes, seconds, now=None):
    """T239: a preload's read is a drive read decision 1 never heard -- hand it to the rule's current rate (RLKV_SCHED_RATE_NOW)."""
    try:
        import rlkv_sched_rule as S
        if S.RATE_NOW and not _from_rule[0]:
            S.note_drive_read(nbytes, seconds, now)
    except Exception:  # noqa: BLE001 -- a count must never break a read
        pass


_from_rule = [False]                        # True while rr_note_read is called BY the rule's listener (its read is already counted there)


def _rule_read(nbytes, seconds):
    """The rule's listener: one of the rule's own disk reads, for decision 2's rate; not handed back to the rule."""
    _from_rule[0] = True
    try:
        rr_note_read(nbytes, seconds)
    finally:
        _from_rule[0] = False


def rr_rate(now=None, reads=None, window=None, stale=None, min_reads=None):
    """D, the drive's delivered rate NOW (bytes / s): the bytes over the seconds of the reads that ended within `window`; with fewer than
    `min_reads` of them, the last read alone while it is younger than `stale`; else None (unknown -- the probe makes it known)."""
    now = time.time() if now is None else now
    window = RR_WINDOW_S if window is None else window
    stale = RR_STALE_S if stale is None else stale
    min_reads = RR_MIN if min_reads is None else min_reads
    if reads is None:
        with _lock:
            reads = list(_rr_reads)
    recent = [(b, s) for t, b, s in reads if now - t <= window]
    if len(recent) >= min_reads:
        return sum(b for b, _s in recent) / sum(s for _b, s in recent)
    if reads and now - reads[-1][0] <= stale:
        return reads[-1][1] / reads[-1][2]
    return None


def rr_k(k=None, samples=None):
    """The preload-to-read ratio the rule prices at: the EMA once REAL_MIN preloads have completed, REAL_BOOT before; kept in bounds."""
    if k is None:
        with _lock:
            k, samples = _rr_k["k"], stats["pf_rr_k_samples"]
    if k is None or (samples or 0) < REAL_MIN:
        return REAL_BOOT
    return min(RR_K_MAX, max(RR_K_MIN, k))


def rr_note_preload(nbytes, seconds, d_bps):
    """One completed preload: its full rate (dequeue to pinned) over D at that moment, folded into k."""
    if nbytes <= 0 or seconds <= 0 or not d_bps:
        return
    ratio = (nbytes / seconds) / d_bps
    with _lock:
        _rr_k["k"] = ratio if _rr_k["k"] is None else 0.8 * _rr_k["k"] + 0.2 * ratio
        stats["pf_rr_k_samples"] += 1
        stats["pf_rr_k_pct"] = int(round(100 * min(RR_K_MAX, max(RR_K_MIN, _rr_k["k"]))))


def rr_pays(nbytes, tokens, pre_bps, p_us, tie_frac=0.10):
    """(1) the preload's own drive time is under the prefill time it saves, less the rule's tie margin (ties go to loading less)."""
    if not pre_bps or pre_bps <= 0 or not p_us or tokens <= 0:
        return False
    return nbytes / pre_bps < (1.0 - tie_frac) * (p_us / 1e6) * tokens


def rr_pay_rate(pre_bps, q, quiet_bps):
    """T261: the rate the PAY test prices a preload at -- D, or max(D, the quiet drive's rate) when RR_DEVQ is on and the scheduler sent
    q = 1 (its drive flag: quiet). Returns (rate, whether it differs from D). The fit and headroom tests always use D."""
    if not RR_DEVQ or q != 1 or not quiet_bps or pre_bps is None:
        return pre_bps, False
    r = max(float(pre_bps), float(quiet_bps))
    return r, r != pre_bps


def rr_headroom(queued, deadline, nbytes, pre_bps, now, wait_s=0.0):
    """(3) with `nbytes` due at `deadline` added, every preload already queued with a LATER deadline still completes by its own:
    the bytes served before it (earlier deadlines, the new one among them) plus its own, at pre_bps, after the drive's wait.
    queued: [(deadline, bytes)]."""
    if not pre_bps or pre_bps <= 0:
        return False
    for d_j, b_j in queued:
        if d_j < deadline:
            continue
        ahead = sum(b for d, b in queued if d <= d_j) + nbytes
        if (wait_s or 0.0) + ahead / pre_bps > d_j - now:
            return False
    return True


def rr_keep_going(remaining_bytes, pre_bps, deadline, now):
    """In flight: True while the rest of the preload still fits before its request's predicted admission (unknown rate or deadline: go on)."""
    if not pre_bps or deadline is None:
        return True
    return remaining_bytes / pre_bps <= deadline - now


def _rr_pre_rate(now=None):
    """k x D, the rate a preload is priced at now; None while D is unknown. Publishes D in the stats."""
    d = rr_rate(now)
    with _lock:
        stats["pf_rr_d_mbps"] = -1 if d is None else int(d / 1e6)
    return None if d is None else rr_k() * d


def _rate_rule_start(engine, lid, rid, pred_s, p_us, disk_keys, q=None):
    """The throughput rule's decision for one waiting request's hit: queue the whole hit's preload, or refuse. Returns the keys queued."""
    now = time.time()
    sizes = _sizes(engine, disk_keys); nbytes = sum(sizes)
    pre = _rr_pre_rate(now)
    _r_s, w_s = _drive_state()
    try:
        import rlkv_sched_rule as S
        chunk, tie = S.CHUNK, S.TIE_FRAC
        quiet_bps = float(S.DEVQ_RS_MBPS) * 1e6
    except Exception:  # noqa: BLE001
        chunk, tie, quiet_bps = 256, 0.10, 0.0
    pay_pre, repriced = rr_pay_rate(pre, q, quiet_bps)          # T261: the pay test's rate (D unless the drive is quiet)
    with _lock:
        stats["pf_rr_checks"] += 1; stats["pf_fit_checked"] += 1
        if q is not None:
            stats["pf_rr_q_quiet" if q else "pf_rr_q_busy"] += 1
        if repriced and pre is not None and not rr_pays(nbytes, len(disk_keys) * chunk, pre, p_us, tie) \
                and rr_pays(nbytes, len(disk_keys) * chunk, pay_pre, p_us, tie):
            stats["pf_rr_pay_repriced"] += 1                    # T261: refused at D, paid at the quiet drive's rate
        backlog = stats["pf_backlog_bytes"]
        queued = list(_rr_queue.values())
    why = None
    if pre is None or pred_s is None or nbytes <= 0:
        why = "pf_rr_no_rate"
    elif not rr_pays(nbytes, len(disk_keys) * chunk, pay_pre, p_us, tie):
        why = "pf_rr_skip_pay"
    elif fit_prefix(sizes, pred_s, pre, w_s, backlog) < len(disk_keys):
        why = "pf_rr_skip_fit"
    elif not rr_headroom(queued, now + pred_s, nbytes, pre, now, w_s):
        why = "pf_rr_skip_headroom"
    if why is not None:
        with _lock:
            stats[why] += 1
        _unpin_lookup(engine, lid)
        return 0
    deadline = now + pred_s
    if JIT_ON:                                            # T283: started just in time (the estimated read: W_S + bytes / (k D))
        return _jit_queue(engine, lid, rid, disk_keys, nbytes, deadline, now, jit_est_read_s(nbytes, pre, w_s), True)
    with _lock:
        stats["pf_rr_started"] += 1
        stats["pf_backlog_bytes"] += nbytes
        stats["pf_backlog_max_bytes"] = max(stats["pf_backlog_max_bytes"], stats["pf_backlog_bytes"])
        _pending[rid] = {"state": "queued", "keys": [], "bytes": 0, "t": now, "deadline": deadline}
        _rr_queue[rid] = (deadline, nbytes)
        _seq[0] += 1
        seq = _seq[0]
    _start_promoter()
    _pq.put((deadline, seq, engine, lid, rid, list(disk_keys), nbytes))
    return len(disk_keys)


def _drive_state():
    """The worker's measured R_S (bytes/s per read) and W_S (s), as the rule prices a load; (None, 0.0) before the first read."""
    try:
        import rlkv_sched_rule as S
        r_s = S._rates.get("S")
        w_s = S._gate_wait_s()
        return (r_s if r_s and r_s > 0 else None), float(w_s or 0.0)
    except Exception:  # noqa: BLE001
        return None, 0.0


# ------------------------------------------------------------------------------- T283: the start just in time, the pinned memory
def _acct_tick(now=None):
    """PIN_ACCT, under _lock, BEFORE every change of the pinned bytes or of the promoters' bytes in flight (and at each stats line):
    the level held since the last tick is integrated up to now, and its peak kept."""
    now = time.time() if now is None else now
    pin = stats["pf_pinned_bytes"]; hold = pin + _inflight_alloc[0]
    if _acct["t"] is None:
        _acct["t0"] = now
    else:
        dt = max(0.0, now - _acct["t"])
        _acct["pin"] += pin * dt; _acct["hold"] += hold * dt
    _acct["t"] = now
    stats["pf_pin_mbs"] = int(_acct["pin"] / 1e6); stats["pf_hold_mbs"] = int(_acct["hold"] / 1e6)
    stats["pf_pin_peak_bytes"] = max(stats["pf_pin_peak_bytes"], pin); stats["pf_hold_peak_bytes"] = max(stats["pf_hold_peak_bytes"], hold)
    stats["pf_acct_ms"] = int((now - _acct["t0"]) * 1000)


def jit_est_read_s(nbytes, rate_bps, wait_s=0.0):
    """The time a preload's read is expected to take once started: the drive's wait plus its bytes over the rate it was priced at.
    None when the rate is unknown (the caller then starts it at once)."""
    if not rate_bps or rate_bps <= 0 or nbytes is None:
        return None
    return (wait_s or 0.0) + nbytes / rate_bps


def jit_start_at(now, deadline, est_read_s, margin_s=None):
    """THE RULE: (start time, delay in s). The read is planned to end `margin_s` before the predicted admission (`deadline` = arrival +
    predicted wait): start = deadline - est_read_s - margin_s, never before now. A predicted wait shorter than read time + margin, or
    an unknown wait or read time, starts at once (delay 0)."""
    margin_s = JIT_MARGIN_S if margin_s is None else margin_s
    if deadline is None or est_read_s is None:
        return now, 0.0
    t = deadline - est_read_s - max(0.0, margin_s)
    return (t, t - now) if t > now else (now, 0.0)


def _jit_drop_cpu_pins(engine, lid):
    """A held preload keeps only the DISK part of its lookup's pins (the files cannot be evicted before the read; that holds no
    memory): the pins on the hit's chunks already in the CPU tier are released now, as the preload at arrival releases them when its
    read ends -- about a second after arrival."""
    try:
        mapping = (getattr(engine, "lookup_pins", {}) or {}).get(lid)
        keys = mapping.pop(CPU_NAME, None) if mapping else None
        if keys:
            engine.storage_manager.batched_unpin(keys, [CPU_NAME])
    except Exception:  # noqa: BLE001 -- a pin left is released with the rest at the preload's end
        pass


def _book_queued(rid, deadline, nbytes, rr):
    """Under _lock: a preload enters the drive's queue books (the fit's backlog; the headroom test's queue under the throughput rule)."""
    stats["pf_backlog_bytes"] += nbytes
    stats["pf_backlog_max_bytes"] = max(stats["pf_backlog_max_bytes"], stats["pf_backlog_bytes"])
    if rr:
        _rr_queue[rid] = (deadline, nbytes)


def _jit_queue(engine, lid, rid, keys, nbytes, deadline, now, est_read_s, rr):
    """JIT_ON: a preload the tests at arrival accepted. Started at once (straight into the deadline queue, as without the switch) when
    its predicted wait is shorter than read time + margin; else HELD until jit_start_at and released by jit_release_due."""
    start_at, delay = jit_start_at(now, deadline, est_read_s)
    with _lock:
        _seq[0] += 1
        seq = _seq[0]
        if rr:
            stats["pf_rr_started"] += 1                    # accepted by the throughput rule (a held one may still never start: pf_jit_never)
        ent = {"state": "queued", "keys": [], "bytes": 0, "t": now, "deadline": deadline}
        if delay > 0:
            ent.update(jit_held=True, jit_seq=seq, jit_lid=lid, jit_bytes=nbytes)
            ms = int(delay * 1000)
            stats["pf_jit_delayed"] += 1; stats["pf_jit_delay_ms_sum"] += ms
            stats["pf_jit_delay_ms_max"] = max(stats["pf_jit_delay_ms_max"], ms)
            stats["pf_jit_held_bytes"] += nbytes
            stats["pf_jit_held_max_bytes"] = max(stats["pf_jit_held_max_bytes"], stats["pf_jit_held_bytes"])
        else:
            stats["pf_jit_at_once"] += 1
            _book_queued(rid, deadline, nbytes, rr)
        _pending[rid] = ent
    item = (deadline, seq, engine, lid, rid, list(keys), nbytes)
    _emit("RLKV-PF-JIT req=%s delay_ms=%d est_read_ms=%d pred_wait_ms=%d bytes=%d"
          % (rid, int(delay * 1000), -1 if est_read_s is None else int(est_read_s * 1000), int((deadline - now) * 1000), nbytes))
    _start_promoter()
    if delay <= 0:
        _pq.put(item)
        return len(keys)
    _jit_drop_cpu_pins(engine, lid)
    with _jit_cv:
        heapq.heappush(_jit_heap, (start_at, seq, item, bool(rr)))
        _jit_cv.notify_all()
    _start_jit_releaser()
    return len(keys)


def jit_release_due(now=None):
    """Every held preload whose start time has come goes to the deadline queue (earliest deadline first, the same promoters), and
    only now enters the drive's queue books. One whose request was admitted meanwhile (counted there: pf_jit_never) or whose entry
    expired is dropped and its lookup's pins released (pf_jit_gone). Returns how many were released."""
    now = time.time() if now is None else now
    due = []
    with _jit_cv:
        while _jit_heap and _jit_heap[0][0] <= now:
            due.append(heapq.heappop(_jit_heap))
    n = 0
    for _start_at, seq, item, rr in due:
        deadline, _s, engine, lid, rid, _keys, nbytes = item
        with _lock:
            ent = _pending.get(rid)
            go = bool(ent is not None and ent.get("jit_held") and ent.get("jit_seq") == seq)
            if go:
                ent.pop("jit_held", None)
                stats["pf_jit_held_bytes"] -= nbytes; stats["pf_jit_released"] += 1
                _book_queued(rid, deadline, nbytes, rr)
            else:
                stats["pf_jit_held_bytes"] -= nbytes; stats["pf_jit_gone"] += 1
        if go:
            _pq.put(item); n += 1
        else:
            _unpin_lookup(engine, lid)
    return n


def _jit_loop():
    while True:
        with _jit_cv:
            if not _jit_heap:
                _jit_cv.wait(1.0)
                continue
            wait = _jit_heap[0][0] - time.time()
            if wait > 0:
                _jit_cv.wait(min(wait, 1.0))
                continue
        try:
            jit_release_due()
        except Exception as exc:  # noqa: BLE001 -- a failed release must never break the worker
            with _lock:
                stats["pf_errors"] += 1
            _emit("RLKV-PF-JIT release failed: %r" % (exc,))


def _start_jit_releaser():
    if _jit_started[0]:
        return
    _jit_started[0] = True
    threading.Thread(target=_jit_loop, name="rlkv-prefetch-jit", daemon=True).start()


# ------------------------------------------------------------------------------------------------------ the scheduler
def will_wait(n_running, max_running, n_waiting_ahead, min_ahead=MIN_AHEAD):
    """True when the request is not admitted at the next step: the running set is full, or others wait ahead of it."""
    return n_running >= max_running or n_waiting_ahead >= min_ahead


def _request_configs(impl, request):
    try:
        from lmcache.integration.vllm.vllm_v1_adapter import extract_request_configs
        return extract_request_configs(request.sampling_params)
    except Exception:  # noqa: BLE001
        return None


def at_arrival(sched, request):
    """After the request is enqueued. Never raises into the scheduler (the caller wraps it)."""
    with _lock:
        stats["pf_arrivals"] += 1
    rid = str(getattr(request, "request_id", ""))
    if rid.startswith("mock_req"):
        return None
    connector = getattr(sched, "connector", None)
    impl = getattr(connector, "_lmcache_engine", None)
    client = getattr(impl, "lookup_client", None) if impl is not None else None
    if client is None:
        return None
    n_running = len(getattr(sched, "running", ()) or ())
    max_running = int(getattr(sched, "max_num_running_reqs", 0) or 0)
    ahead = len(getattr(sched, "waiting", ()) or ()) + len(getattr(sched, "skipped_waiting", ()) or ()) - 1
    if not will_wait(n_running, max_running, max(ahead, 0)):
        with _lock:
            stats["pf_skipped_idle"] += 1
        return None
    pred = None
    if LEVERS:
        pred = predicted_wait_s(max(ahead, 0), admission_rate())
        if pred is None:
            with _lock:
                stats["pf_no_rate"] += 1
            return None
    token_ids = request.all_token_ids
    n_skip = int(getattr(impl, "skip_last_n_tokens", 0) or 0)
    if n_skip > 0:
        token_ids = token_ids[:-n_skip]
    p_us = None
    if RATE_RULE:                                         # T239: the scheduler's measured prefill cost, for the worker's "it pays"
        try:
            import rlkv_sched_rule as S
            p_us = S._p.get("ema_us") or S.P_FALLBACK_US
        except Exception:  # noqa: BLE001
            p_us = None
    q = None
    if RATE_RULE and RR_DEVQ:                             # T261: the scheduler's drive flag rides in the id, for the worker's "it pays"
        try:
            import rlkv_sched_rule as S
            if S.DEVQ and S.DEVQ_DEV:
                S._devq_start()
                q = 1 if S._devq["quiet"] else 0
        except Exception:  # noqa: BLE001
            q = None
    lid = make_lid(rid, pred, p_us, q)
    if NET_ON:                                            # T281: the twin gate, on decision 1's own busy flag
        mode = net_gate_mode()
        if mode:
            gate_q, pred, go = net_gate_at_arrival(mode, pred, max(ahead, 0), net_self_flag if net_gate_self() else None)
            if not go:
                _emit("RLKV-PF-NET req=%s act=skip why=%s" % (rid, "busy_at_arrival" if (mode == "skip" and gate_q is False) else "no_wait"))
                return None
            lid = net_lid(make_lid(rid, pred, p_us, q), gate_q)
            if mode == NF.FIT:                            # T285: how many chunks fit the wait, once for every worker
                lid = NF.with_k(lid, net_fit_at_arrival(rid, gate_q, pred))
    if NET_LSKIP and net_lookup_skip(rid, max(ahead, 0), pred):   # T284: a busy path and not one chunk fits the wait -- no lookup
        return None
    t0 = time.monotonic()
    hits = client.lookup(token_ids, lookup_id=lid, request_configs=_request_configs(impl, request))
    us = int((time.monotonic() - t0) * 1e6)
    try:
        client.clear_lookup_status(lid)
    except Exception:  # noqa: BLE001
        pass
    with _lock:
        stats["pf_sent"] += 1; stats["pf_lookup_us"] += us; stats["pf_lookup_us_max"] = max(stats["pf_lookup_us_max"], us)
        if hits:
            stats["pf_hits"] += 1
        _sent[rid] = (time.time(), None if pred is None else int(pred * 1000))
        while len(_sent) > SENT_KEEP:
            _sent.popitem(last=False)
    _emit("RLKV-PF req=%s L=%d hits=%d ahead=%d running=%d/%d rtt_us=%d%s"
          % (rid, len(token_ids) if hasattr(token_ids, "__len__") else 0, int(hits or 0), max(ahead, 0), n_running, max_running, us,
             "" if pred is None else " pred_wait_ms=%d" % int(pred * 1000)))
    return hits


def net_lskip_src():
    """T284, scheduler: '' | 'twin' | 'self' -- the source of the path's state for the lookup skip, decided once: the twin's switch
    when it is active (RLKV_SCHED_NET_TWIN with what it needs), else the rule's self flag when that is (RLKV_SCHED_NET_SELF_FLAG);
    neither, or the remote preload not active: '' and the skip never acts."""
    if _lskip["src"] is None:
        src = ""
        if NET_LSKIP:
            try:
                import rlkv_sched_rule as S
                src = "twin" if S.NET_TWIN_ON else ("self" if S.NET_SELF_ON else "")
            except Exception:  # noqa: BLE001
                src = ""
        _lskip["src"] = src
        if "pf_net_lskip_on" in stats:
            stats["pf_net_lskip_on"] = {"twin": 1, "self": 2}.get(src, -1)   # one int, set once: no lock (a caller may hold it)
    return _lskip["src"]


def net_lskip_state(src, now):
    """T284, scheduler: (quiet?, the rate one worker can expect on the busy path in bytes / s or None, the rate's source).
    twin: decision 1's flag after the twin's newest record is stepped into it (net_gate_flag); busy -> net_gate_rate with no sample
    of the scheduler's own: the fresh record's left bandwidth over the workers that share the path, never above the calibrated
    quiet rate; no fresh record (the flag is the interface's) -> no rate. self: the rule's self flag as decision 1 last stepped it;
    busy -> net_self_gate_rate with no fresh read: the last sample the flag judged, held, when it was slow (below F x the quiet
    rate), else F x the quiet rate -- the fastest a path the flag calls busy can be."""
    import rlkv_sched_rule as S
    quiet_bps = float(S.DEVQ_RS_MBPS) * 1e6
    if src == "twin":
        quiet, rec = net_gate_flag(now)
        if quiet:
            return True, None, "quiet"
        rate, rsrc = net_gate_rate(0, rec, None, None, now, quiet_bps, S.twin_workers(now), S.NOW_STALE_S, S.twin_rate, S.twin_busy)
        return False, rate, rsrc
    quiet, _ = net_self_flag(now)
    if quiet:
        return True, None, "quiet"
    util = S._devq.get("util")                            # the self flag's last sample over the quiet rate (self_step)
    rate, rsrc = net_self_gate_rate(0, None, None, (float(util) * quiet_bps) if util else None, now, quiet_bps, S.NET_SELF_FRAC, S.NOW_STALE_S)
    return False, rate, rsrc


def net_lskip_chunk(now):
    """T284, scheduler: ONE chunk's bytes on a worker -- the largest bytes_per_chunk the worker ranks publish on the rule's side
    channel (each rank's own measure of its reads), re-read every LSKIP_CHUNK_S; the last known value is kept; None before any."""
    if _lskip["chunk_t"] is not None and 0 <= now - _lskip["chunk_t"] < LSKIP_CHUNK_S:
        return _lskip["chunk"]
    best = None
    try:
        import rlkv_sched_rule as S
        for name in S._rank_names(now, fresh=False) or ():
            try:
                with open(os.path.join(S.DIR, name)) as fh:
                    b = json.load(fh).get("bytes_per_chunk")
            except (OSError, ValueError, AttributeError):
                continue
            if b and b > 0:
                best = max(best or 0, int(b))
    except Exception:  # noqa: BLE001
        best = None
    _lskip["chunk_t"] = now
    if best:
        _lskip["chunk"] = best
    return _lskip["chunk"]


def net_lookup_skip(rid, ahead, pred=None, now=None):
    """T284, scheduler, one waiting arrival: True = send NO lookup (the request has no preload; decision 1 at its admission is
    unchanged). Skipped only when the path reads busy AND the predicted wait (Little's law, the gate's own estimate when it made
    one), one chunk's bytes and the busy path's rate are all known AND that one chunk does not fit: bytes / rate > FIT_FRAC x the
    wait (net_fits for one chunk, nothing queued ahead charged). Never raises into an arrival."""
    src = net_lskip_src()
    if not src:
        return False
    now = time.time() if now is None else now
    try:
        quiet, rate, rsrc = net_lskip_state(src, now)
        chunk = None
        if quiet is False:
            if pred is None:
                pred = predicted_wait_s(ahead, admission_rate())
            chunk = net_lskip_chunk(now)
        skip, why = NL.skip_lookup(quiet, pred, chunk, rate, lambda: net_fits(1, chunk, rate, pred, 0))
    except Exception:  # noqa: BLE001 -- the skip must never break an arrival
        with _lock:
            stats["pf_errors"] += 1
        return False
    with _lock:
        stats["pf_net_lskip_checks"] += 1
        stats["pf_net_lskips" if why == "skip" else "pf_net_lskip_" + why] += 1
        if rate:
            stats["pf_net_lskip_rate_mbps"] = int(rate / 1e6)
    if skip:
        _emit("RLKV-PF-LSKIP req=%s pred_ms=%d chunk_mb=%.1f rate_mbps=%.1f src=%s ahead=%d"
              % (rid, int(pred * 1e3), chunk / 2 ** 20, rate / 1e6, rsrc, ahead))
    return skip


def pf_note(lookup_id, h_c, h_s):
    """Called by the rule at the admission decision: ' pf=1' for a prefetched request, '' otherwise; counts where its hit sits."""
    with _lock:
        ent = _sent.pop(str(lookup_id), None)
        if ent is None:
            return ""
        t_arr, pred_ms = ent if isinstance(ent, tuple) else (ent, None)
        actual_ms = int((time.time() - t_arr) * 1000)
        if pred_ms is not None:
            stats["pf_pred_n"] += 1; stats["pf_pred_ms_sum"] += pred_ms; stats["pf_actual_ms_sum"] += actual_ms
            stats["pf_abs_err_ms_sum"] += abs(actual_ms - pred_ms)
        if h_c and not h_s:
            stats["pf_admit_cpu_only"] += 1
        elif h_c and h_s:
            stats["pf_admit_mixed"] += 1
        elif h_s:
            stats["pf_admit_disk_only"] += 1
        else:
            stats["pf_admit_no_hit"] += 1
    if LEVERS and RATE_MODE == "realized":
        return " pf=1 wait_ms=%d" % actual_ms                # T154: the wait in line, so loaded and recomputed compare after it
    return " pf=1"


# --------------------------------------------------------------------------------------------------------- the worker
def _backends(engine):
    sm = getattr(engine, "storage_manager", None)
    b = getattr(sm, "storage_backends", None) or {}
    return b.get(CPU_NAME), b.get(DISK_NAME)


def before_admission(engine, rid):
    """The request's own lookup is about to run: release our pins first (LMCache pins the same objects right after)."""
    if NET_ON:                                            # T281: a preload from the remote tier keeps its own book (pins grow chunk by chunk)
        n = _net_before_admission(engine, rid)
        if n is not None:
            return n
    cpu, _disk = _backends(engine)
    held = None
    with _lock:
        ent = _pending.get(rid)
        if ent is None:
            return 0
        if JIT_ON and ent.get("jit_held"):            # T283: admitted before its preload's start -- no preload, nothing pinned
            held = _pending.pop(rid)
            stats["pf_jit_never"] += 1                # its bytes leave pf_jit_held_bytes when the releaser drops it
            late = True
        elif ent["state"] in ("queued", "loading"):
            ent["state"] = "admitted"                 # the promotion thread sees it and stops; it deletes the entry
            late = True
        else:
            late = False
        if JIT_ON and held is None:
            stats["pf_jit_late_at_adm" if late else "pf_jit_done_at_adm"] += 1
    if held is not None:
        _unpin_lookup(engine, held.get("jit_lid"))    # the disk chunks' pins; the releaser finds the entry gone
        return 0
    if OUTCOME > 0:
        note_outcome(not late)                       # T193: every _pending entry is a started preload (a refusal makes none)
    if late:
        return 0
    with _lock:
        if _pending.get(rid) is not ent:
            return 0
        _pending.pop(rid, None)
        keys, nbytes = ent["keys"], ent["bytes"]
        if PIN_ACCT:
            _acct_tick()
        stats["pf_pinned_bytes"] -= nbytes
        stats["pf_unpinned_at_admission"] += 1
    for key in keys:
        try:
            cpu.unpin(key)
        except Exception:  # noqa: BLE001
            pass
    return len(keys)


def _unpin_lookup(engine, lid):
    try:
        engine.lookup_unpin(lid)
    except Exception:  # noqa: BLE001
        pass


def _sizes(engine, keys):
    _cpu, disk = _backends(engine)
    out = []
    if disk is None:
        return out
    with disk.disk_lock:
        for key in keys:
            meta = disk.dict.get(key)
            out.append(int(getattr(meta, "size", 0) or 0) if meta is not None else 0)
    return out


def after_prefetch_lookup(engine, lid, hits):
    """The prefetch lookup has pinned the hit's chunks: hand the disk keys to the promotion thread (T152: the part that fits)."""
    rid, pred_s = parse_lid(lid)
    mapping = (getattr(engine, "lookup_pins", {}) or {}).get(lid) or {}
    disk_keys = list(mapping.get(DISK_NAME, []) or [])
    with _lock:
        stats["pf_lookups"] += 1; stats["pf_disk_keys"] += len(disk_keys)
    if NET_FIT:                                           # T285: this worker's numbers for the scheduler's next arrival
        _net_fit_book()
    if NET_ON:                                            # T281: the hit's remote chunks (behind its CPU prefix) go to the remote promoter
        remote_keys = list(mapping.get(REMOTE_NAME, []) or [])
        if remote_keys and disk_keys:                     # a disk part in front: the remote part cannot extend the CPU prefix
            with _lock:
                stats["pf_net_skip_mixed"] += 1
        elif remote_keys:
            return _net_start(engine, lid, rid, pred_s, remote_keys, parse_lid_n(lid))
    if not disk_keys:
        _unpin_lookup(engine, lid)
        return 0
    if RATE_RULE and LEVERS:                              # T239: one test at the drive's current rate, instead of the gates below
        return _rate_rule_start(engine, lid, rid, pred_s, parse_lid_p(lid), disk_keys, parse_lid_q(lid))
    if CPU_ROOM:                                          # T212: no room in the CPU tier while its store path waits for some
        with _lock:
            closed = cpu_room_closed(_cpu_stall["last"], time.time(), CPU_ROOM_HOLD_S)
            if closed:
                stats["pf_skip_cpu_room"] += 1
        if closed:
            _unpin_lookup(engine, lid)
            return 0
    if DRIVE_MS > 0 and _drive_check():                  # T224: the drive is busy (another job, or our own stores): no preload now
        with _lock:
            stats["pf_skip_drive"] += 1
        _unpin_lookup(engine, lid)
        return 0
    if INFLIGHT_MB > 0:                                   # E2: bound what promoters hold in flight when the writer starts
        with _lock:
            over = inflight_closed(_inflight_alloc[0], INFLIGHT_MB)
            if over:
                stats["pf_skip_inflight"] += 1
        if over:
            _unpin_lookup(engine, lid)
            return 0
    if not LEVERS:
        with _lock:
            _pending[rid] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        _start_promoter()
        _q.put((engine, lid, rid, disk_keys))
        return len(disk_keys)
    r_s, w_s = _drive_state()
    r_s = fit_rate(r_s)                                   # T154: the realized rate when RLKV_PREFETCH_RATE=realized
    sizes = _sizes(engine, disk_keys)
    with _lock:
        stats["pf_fit_checked"] += 1
        backlog = stats["pf_backlog_bytes"]
    if r_s is None or pred_s is None:
        with _lock:
            stats["pf_skip_no_rate"] += 1
        _unpin_lookup(engine, lid)
        return 0
    n = fit_prefix(sizes, pred_s, r_s, w_s, backlog)
    if n == 0:
        with _lock:
            stats["pf_skip_no_fit"] += 1
        _unpin_lookup(engine, lid)
        return 0
    if WHOLE and n < len(disk_keys):                      # T187: the whole hit or nothing -- a prefix pays the overhead for little
        with _lock:
            stats["pf_skip_partial"] += 1
        _unpin_lookup(engine, lid)
        return 0
    if OUTCOME > 0:                                       # T193: started preloads have not been finishing -- measure, then refuse
        with _lock:
            closed = outcome_closed(_outcomes, OUTCOME, OUTCOME_N)
            if closed and not explore_slot(rid, OUTCOME_EXPLORE):
                stats["pf_skip_outcome"] += 1
            elif closed:
                stats["pf_outcome_explore"] += 1
                closed = False
        if closed:
            _unpin_lookup(engine, lid)
            return 0
    keys, nbytes = disk_keys[:n], sum(sizes[:n])
    deadline = time.time() + pred_s
    if JIT_ON:                                            # T283: started just in time (the estimated read: W_S + bytes / the fit's rate)
        with _lock:
            if n < len(disk_keys):
                stats["pf_trimmed"] += 1
        return _jit_queue(engine, lid, rid, keys, nbytes, deadline, deadline - pred_s, jit_est_read_s(nbytes, r_s, w_s), False)
    with _lock:
        if n < len(disk_keys):
            stats["pf_trimmed"] += 1
        stats["pf_backlog_bytes"] += nbytes
        stats["pf_backlog_max_bytes"] = max(stats["pf_backlog_max_bytes"], stats["pf_backlog_bytes"])
        _pending[rid] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        _seq[0] += 1
        seq = _seq[0]
    _start_promoter()
    _pq.put((deadline, seq, engine, lid, rid, keys, nbytes))
    return n


def read_batches(disk, rid, keys, paths, objs, sizes, batch=None, stop=None):
    """T170: read the preload `batch` chunks at a time on the disk backend's own read pool, adding each batch's bytes to the entry's
    read_bytes; with `stop`, stop before the next batch once the request is admitted and release the buffers never read. Returns
    the results of the chunks read (a prefix of `keys`)."""
    batch = READ_BATCH if batch is None else batch
    stop = STOP_AT_ADMISSION if stop is None else stop
    results = []
    for i in range(0, len(keys), batch):
        if stop and i > 0:
            with _lock:
                admitted = _pending.get(rid, {}).get("state") == "admitted"
                if admitted:
                    stats["pf_stopped"] += 1; stats["pf_stopped_keys"] += len(keys) - i
            if admitted:
                for obj in objs[i:]:
                    try:
                        obj.ref_count_down()              # the allocation's own reference: the buffer goes back to the tier
                    except Exception:  # noqa: BLE001
                        pass
                break
        if ABANDON and i > 0 and DRIVE_MS > 0 and _drive_check():   # E2: the writer started under this promotion -- stop at the batch boundary
            with _lock:
                stats["pf_abandon_drive"] += 1; stats["pf_abandon_keys"] += len(keys) - i
            for obj in objs[i:]:
                try:
                    obj.ref_count_down()
                except Exception:  # noqa: BLE001
                    pass
            break
        if RATE_RULE and i > 0:                           # T239: the rest no longer fits before the predicted admission -- stop here
            with _lock:
                dl = _pending.get(rid, {}).get("deadline")
            if not rr_keep_going(sum(sizes[i:]), _rr_pre_rate(), dl, time.time()):
                with _lock:
                    stats["pf_rr_abandon"] += 1; stats["pf_rr_abandon_keys"] += len(keys) - i
                for obj in objs[i:]:
                    try:
                        obj.ref_count_down()
                    except Exception:  # noqa: BLE001
                        pass
                break
        t_b = time.monotonic()
        results += list(disk._read_thread_pool.map(disk._load_chunk_into_memory, keys[i:i + batch], paths[i:i + batch], objs[i:i + batch]))
        if RATE_RULE:
            rr_note_read(sum(sizes[i:i + batch]), time.monotonic() - t_b)
        else:
            _note_rule(sum(sizes[i:i + batch]), time.monotonic() - t_b)
        with _lock:
            ent = _pending.get(rid)
            if ent is not None:
                ent["read_bytes"] = ent.get("read_bytes", 0) + sum(sizes[i:i + batch])
    return results


def promote(engine, lid, rid, keys, budget=None):
    """Move `keys` from the disk tier into the CPU tier and pin them until the request's admission. Returns the keys promoted."""
    budget = budget_bytes() if budget is None else budget
    cpu, disk = _backends(engine)
    stored, stored_bytes = [], 0
    t0 = time.monotonic()
    try:
        if cpu is None or disk is None:
            return stored
        with _lock:
            ent = _pending.get(rid)
            if ent is None or ent["state"] == "admitted":
                stats["pf_stale"] += 1
                _pending.pop(rid, None)
                return stored
            ent["state"] = "loading"
        ok_keys, paths, objs, sizes = [], [], [], []
        with _alloc_lock:                                 # T152 (c): parallel promoters reserve the pinned budget one at a time
            for key in keys:
                with _lock:
                    admitted = _pending.get(rid, {}).get("state") == "admitted"
                    room = stats["pf_pinned_bytes"] + _inflight_alloc[0] + sum(sizes)
                if admitted:
                    break
                with disk.disk_lock:
                    meta = disk.dict.get(key)
                if meta is None:
                    continue
                size = int(getattr(meta, "size", 0) or 0)
                if room + size > budget:
                    with _lock:
                        stats["pf_no_room"] += 1
                    break
                obj = cpu.allocate(meta.shape, meta.dtype, meta.fmt, eviction=True, busy_loop=False)
                if obj is None:
                    with _lock:
                        stats["pf_no_room"] += 1
                    break
                ok_keys.append(key); paths.append(meta.path); objs.append(obj); sizes.append(size)
            with _lock:
                if PIN_ACCT:
                    _acct_tick()
                _inflight_alloc[0] += sum(sizes)
        try:
            t_read = time.monotonic()
            if READ_BATCH > 0 and ok_keys:
                results = read_batches(disk, rid, ok_keys, paths, objs, sizes)
            else:
                results = list(disk._read_thread_pool.map(disk._load_chunk_into_memory, ok_keys, paths, objs)) if ok_keys else []
                if RATE_RULE and results:
                    rr_note_read(sum(sizes), time.monotonic() - t_read)
                elif results:
                    _note_rule(sum(sizes), time.monotonic() - t_read)
            if results:
                note_realized(sum(sz for sz, r in zip(sizes, results) if r is not None), time.monotonic() - t_read)
        except Exception:
            with _lock:
                if PIN_ACCT:
                    _acct_tick()
                _inflight_alloc[0] -= sum(sizes)
            raise
        for key, obj, size in zip(ok_keys, results, sizes):
            if obj is None:
                with _lock:
                    stats["pf_read_fail"] += 1
                continue
            cpu.submit_put_task(key, obj)                 # hot_cache[key] = obj, ref_count_up (None when already there)
            with _lock:
                admitted = _pending.get(rid, {}).get("state") == "admitted"
            if not admitted and cpu.pin(key):
                stored.append(key); stored_bytes += size
            obj.ref_count_down()                          # the allocation's own reference; the hot cache keeps its own
        to_unpin = []
        with _lock:
            if PIN_ACCT:
                _acct_tick()
            _inflight_alloc[0] -= sum(sizes)
            ent = _pending.get(rid)
            if ent is not None and ent["state"] != "admitted":
                ent.update(state="done", keys=stored, bytes=stored_bytes, t=time.time())
                stats["pf_pinned_bytes"] += stored_bytes
            else:                                         # admitted while we loaded: nothing stays pinned
                _pending.pop(rid, None)
                stats["pf_stale"] += 1
                to_unpin, stored, stored_bytes = stored, [], 0
            stats["pf_promoted_keys"] += len(results) - sum(1 for r in results if r is None)
            stats["pf_promote_bytes"] += sum(s for s, r in zip(sizes, results) if r is not None)
            stats["pf_promote_ms"] += int((time.monotonic() - t0) * 1e3)
        if results:                                       # T187: the promotion's FULL rate, allocation and pin included
            note_full(sum(s for s, r in zip(sizes, results) if r is not None), time.monotonic() - t0)
            if RATE_RULE and len(results) == len(ok_keys):    # T239: k from whole preloads only (an abandoned one is not a rate)
                rr_note_preload(sum(s for s, r in zip(sizes, results) if r is not None), time.monotonic() - t0, rr_rate())
        for key in to_unpin:
            try:
                cpu.unpin(key)
            except Exception:  # noqa: BLE001
                pass
        _emit("RLKV-PF-W req=%s disk_keys=%d promoted=%d pinned=%d bytes=%d ms=%d pinned_total_gb=%.2f"
              % (rid, len(keys), len(ok_keys), len(stored), stored_bytes, int((time.monotonic() - t0) * 1e3),
                 stats["pf_pinned_bytes"] / 1024 ** 3))
        return stored
    finally:
        try:
            engine.lookup_unpin(lid)                      # the prefetch lookup's own pins (disk keys counted, CPU objects flagged)
        except Exception:  # noqa: BLE001
            pass


def sweep(engine_cpu, now=None, ttl=TTL_S):
    """Release promoted hits nobody admitted within ttl seconds. engine_cpu: the CPU backend (unpin(key))."""
    now = time.time() if now is None else now
    gone = []
    if NET_ON:                                            # T281: never while the remote promoter is pinning a chunk for an entry
        _net_pin_lock.acquire()
    try:
        with _lock:
            for rid, ent in list(_pending.items()):
                if now - ent["t"] > ttl:
                    _pending.pop(rid, None)
                    if ent["state"] == "done" or (ent.get("net") and ent["keys"]):   # T281: a remote preload pins as it goes
                        gone.append(ent)
                        if PIN_ACCT:
                            _acct_tick()
                        stats["pf_pinned_bytes"] -= ent["bytes"]
                        stats["pf_expired"] += 1
    finally:
        if NET_ON:
            _net_pin_lock.release()
    for ent in gone:
        for key in ent["keys"]:
            try:
                engine_cpu.unpin(key)
            except Exception:  # noqa: BLE001
                pass
    return len(gone)


_engine_ref = {"engine": None}


def _promote_loop():
    while True:
        engine, lid, rid, keys = _q.get()
        _engine_ref["engine"] = engine
        try:
            promote(engine, lid, rid, keys)
        except Exception as exc:  # noqa: BLE001 -- a failed promotion must never break the worker
            with _lock:
                stats["pf_errors"] += 1
            _emit("RLKV-PF-W promote failed for %s: %r" % (rid, exc))
            try:
                engine.lookup_unpin(lid)
            except Exception:  # noqa: BLE001
                pass


def serve_one(item, now=None):
    """T152 (c): one deadline-queue item. A request whose deadline can no longer be met is trimmed to what still fits, or skipped."""
    deadline, _seq_, engine, lid, rid, keys, nbytes = item
    now = time.time() if now is None else now
    try:
        with _lock:
            ent = _pending.get(rid)
            if ent is None or ent["state"] == "admitted":
                stats["pf_stale"] += 1
                _pending.pop(rid, None); _rr_queue.pop(rid, None)
                _unpin_lookup(engine, lid)
                return []
        if DRIVE_MS > 0 and _drive_check():              # T224: queued before the drive got busy, not started yet -- drop it
            with _lock:
                stats["pf_drop_drive"] += 1
                _pending.pop(rid, None); _rr_queue.pop(rid, None)
            _unpin_lookup(engine, lid)
            return []
        r_s, w_s = _drive_state()
        if RATE_RULE:                                     # T239: the same test at the rate the drive delivers NOW
            with _lock:
                _rr_queue.pop(rid, None)
            r_s = _rr_pre_rate(now)
        else:
            r_s = fit_rate(r_s)
        n = fit_prefix(_sizes(engine, keys), max(0.0, deadline - now), r_s, w_s, 0, frac=1.0) if r_s else len(keys)
        if WHOLE and n < len(keys):                       # T187: a hit that no longer fits whole by its deadline is skipped, not trimmed
            n = 0
        if n == 0:
            with _lock:
                stats["pf_skip_late"] += 1
                _pending.pop(rid, None)
            _unpin_lookup(engine, lid)
            return []
        return promote(engine, lid, rid, keys[:n])
    finally:
        with _lock:
            stats["pf_backlog_bytes"] -= nbytes


def _deadline_loop():
    while True:
        item = _pq.get()
        _engine_ref["engine"] = item[2]
        try:
            serve_one(item)
        except Exception as exc:  # noqa: BLE001 -- a failed promotion must never break the worker
            with _lock:
                stats["pf_errors"] += 1
            _emit("RLKV-PF-W promote failed for %s: %r" % (item[4], exc))
            _unpin_lookup(item[2], item[3])


def _start_promoter():
    global _promoter_started
    if _promoter_started:
        return
    _promoter_started = True
    if LEVERS:
        for i in range(PARALLEL):
            threading.Thread(target=_deadline_loop, name="rlkv-prefetch-promote-%d" % i, daemon=True).start()
    else:
        threading.Thread(target=_promote_loop, name="rlkv-prefetch-promote", daemon=True).start()


# ------------------------------------------------------------------------------------- T281: the preload from the remote tier
def net_gate_mode():
    """'' | 'skip' | 'deadline': the gate's mode when it can act -- the remote preload on, a known mode, and its source of the path's
    state active: the twin's switch (RLKV_SCHED_NET_TWIN with what it needs) for RLKV_PREFETCH_NET_TWIN_GATE; the rule's self flag
    (RLKV_SCHED_NET_SELF_FLAG with what it needs, which excludes the twin's switch) for RLKV_PREFETCH_NET_SELF_GATE, and only with the
    twin gate's switch unset. Decided once; net_gate_self() says which source."""
    if _net["mode"] is None:
        mode, src = "", ""
        if NET_ON and NET_GATE in NET_GATE_MODES:
            try:
                import rlkv_sched_rule as S
                mode = NET_GATE if S.NET_TWIN_ON else ""
            except Exception:  # noqa: BLE001
                mode = ""
            src = "twin" if mode else ""
        elif NET_ON and not NET_GATE and NET_SELF_GATE in NET_SELF_GATE_MODES:   # T281 (12-09): the deadline gate without the twin
            try:
                import rlkv_sched_rule as S
                mode = NET_SELF_GATE if S.NET_SELF_ON else ""
            except Exception:  # noqa: BLE001
                mode = ""
            src = "self" if mode else ""
        _net["src"] = src
        _net["mode"] = mode
        if src == "self":
            stats["pf_net_gate_self"] = 1                 # one int, set once: no lock (a caller may hold it)
    return _net["mode"]


def net_gate_self():
    """T281 (12-09): True when the gate that acts is the one without the twin (RLKV_PREFETCH_NET_SELF_GATE)."""
    return bool(net_gate_mode()) and _net.get("src") == "self"


def net_self_flag(now=None):
    """Scheduler, the gate without the twin: the rule's self flag as decision 1 last stepped it from its own remote reads (a decision
    steps it; an arrival only reads it) -> (quiet?, 'self'). The marker stands where the twin's record would: nothing fell back to a port."""
    import rlkv_sched_rule as S
    return bool(S._devq["quiet"]), "self"


def net_gate_flag(now=None):
    """Scheduler: decision 1's busy flag, after the twin's newest record is stepped into it exactly as a decision does (a missing, not-ok
    or stale record leaves the flag to the interface's counters) -> (quiet?, the fresh record or None)."""
    import rlkv_sched_rule as S
    S._devq_start()
    rec = S._twin_apply(now)
    if S.NET_EITHER_ON:                                   # 12-17: busy when either the twin's flag or the rule's own says so
        return bool(S._devq["quiet"] and S._own_flag["quiet"]), rec
    return bool(S._devq["quiet"]), rec


def net_gate_at_arrival(mode, pred, ahead, flag=None):
    """Scheduler, one waiting request: (the flag to send or None, the predicted wait, go?). skip: no lookup while the flag reads busy.
    deadline: the lookup needs a predicted wait (Little's law over the admission rate; none yet = no preload). A flag that cannot be read
    gates nothing here (the worker then reads the twin's file itself)."""
    try:
        quiet, rec = (flag or net_gate_flag)()
    except Exception:  # noqa: BLE001 -- the gate must never break an arrival
        with _lock:
            stats["pf_errors"] += 1
        quiet, rec = None, None
    with _lock:
        stats["pf_net_gate_checks"] += 1
        if quiet is not None:
            stats["pf_net_gate_quiet" if quiet else "pf_net_gate_busy"] += 1
            if rec is None:
                stats["pf_net_gate_fallback"] += 1
    if mode == "skip" and quiet is False:
        with _lock:
            stats["pf_net_gate_skip"] += 1
        return quiet, pred, False
    if mode in ("deadline", NF.FIT) and pred is None:
        pred = predicted_wait_s(ahead, admission_rate())
        if pred is None:
            with _lock:
                stats["pf_net_gate_no_wait"] += 1
            return quiet, pred, False
    return quiet, pred, True


def net_gate_rate(q, rec, own_bps, own_ts, now, quiet_bps, workers, stale_s, twin_rate, twin_busy, own_fast=None):
    """Deadline mode: the rate ONE worker can expect for a preload now -> (bytes / s or None, 'quiet' | 'own' | 'left' | 'none').
    own_fast (T289, None without its switch): the worker's own fresh rate, the fastest of its recent remote reads -- on a path that
    reads quiet it is the price, source 'ownq', when it is below the quiet rate.
    Busy or quiet is the scheduler's flag q (decision 1's: 1 quiet, 0 busy); without one, the fresh record's own reading; with neither,
    busy. Quiet: the calibrated quiet path's rate (the worker's own when none is set). Busy: decision 1's rate mode (twin_rate) -- the
    worker's own rate while its last sample is fresh (stale_s), else no more than the record's left bandwidth over the workers that
    share the path; without a record the worker's own rate whatever its age; never above the quiet rate."""
    if q is None and rec is not None:
        q = 0 if twin_busy(rec) else 1
    quiet_bps = float(quiet_bps) if quiet_bps and quiet_bps > 0 else None
    own_bps = float(own_bps) if own_bps and own_bps > 0 else None
    if q == 1:
        if quiet_bps:
            return (float(own_fast), "ownq") if own_fast and own_fast < quiet_bps else (quiet_bps, "quiet")
        return (own_bps, "own") if own_bps else (None, "none")
    rate, src = own_bps, "own"
    left = None if rec is None else rec.get("path_left_bps")
    if left is not None:
        r, moved = twin_rate({"r_s_bps": own_bps, "s_ts": own_ts}, left, workers, now, stale_s)
        rate = r.get("r_s_bps"); src = "left" if moved else "own"
    if not rate:
        return None, "none"
    return (min(float(rate), quiet_bps) if quiet_bps else float(rate)), src


def net_self_gate_rate(q, own_bps, own_ts, last_bps, now, quiet_bps, frac, stale_s):
    """T281 (12-09), the deadline gate WITHOUT the twin: the rate ONE worker can expect for a preload now, from the host's own
    measurements -> (bytes / s or None, 'own' | 'quiet' | 'held' | 'floor' | 'none').
    1. The worker's own rate (own_bps, decision 1's current rate of this worker's remote reads) while its last remote read is fresh
       (own_ts within stale_s -- the freshness the twin's gate asks for), never above the quiet rate.
    2. No fresh read, the self flag reads quiet (q == 1): the calibrated quiet path's rate.
    3. No fresh read, the flag reads busy (q == 0; no flag at all is read as busy): the last read's own rate held (last_bps, the
       sample the self flag judges) when it was a slow one (below frac of the quiet rate) -- the rule's hold-last-rate; when the
       last read was not slow or there is none, frac of the quiet rate: the fastest a path the flag calls busy can be.
    Without a calibrated quiet rate nothing can be called slow: the worker's own rate whatever its age, or nothing."""
    quiet_bps = float(quiet_bps) if quiet_bps and quiet_bps > 0 else None
    own_bps = float(own_bps) if own_bps and own_bps > 0 else None
    if own_bps and own_ts is not None and now - float(own_ts) <= stale_s:
        return (min(own_bps, quiet_bps) if quiet_bps else own_bps), "own"
    if not quiet_bps:
        return (own_bps, "own") if own_bps else (None, "none")
    if q == 1:
        return quiet_bps, "quiet"
    slow_at = float(frac) * quiet_bps
    last_bps = float(last_bps) if last_bps and last_bps > 0 else None
    if last_bps and last_bps < slow_at:
        return last_bps, "held"
    return slow_at, "floor"


def net_self_gate_drop(q, src, rate_bps, slow_at_bps, fits_now):
    """T281 (12-09), the gate without the twin, at dequeue, a preload not yet started. Only a FRESH read of this worker that reads slow
    (src 'own', below the self flag's threshold) can stop it, and only a preload that was weighed on a quiet path (q != 0) and no
    longer fits the time left at that rate -- the twin gate's rule with the worker's own read in the record's place."""
    if src != "own" or not rate_bps or not slow_at_bps or float(rate_bps) >= float(slow_at_bps):
        return False
    return q != 0 and not fits_now


def net_fits(n_chunks, chunk_bytes, rate_bps, pred_s, backlog_bytes=0, frac=None):
    """Deadline mode: the WHOLE hit's transfer fits `frac` of the predicted wait after the preloads queued ahead (levers (a) and (b),
    at the gate's rate). An unknown size, rate or wait fits nothing."""
    if not n_chunks or not chunk_bytes or not rate_bps or not pred_s:
        return False
    return fit_prefix([chunk_bytes] * int(n_chunks), pred_s, rate_bps, 0.0, backlog_bytes, frac) >= int(n_chunks)


def net_either_gate_rate(q, rec, own_bps, own_ts, last_bps, now, quiet_bps, workers, frac, stale_s, twin_rate, twin_busy):
    """12-17, the gate with both flags (RLKV_SCHED_NET_TWIN_OR_SELF): the worker's own rate while its last remote read is fresh, as the gate
    without the twin; with no fresh read and a fresh record that reads busy, the twin's gate (no more than the link's left bandwidth); with
    neither, the gate without the twin again, on the flag q (quiet only when both flags are)."""
    rate, src = net_self_gate_rate(q, own_bps, own_ts, last_bps, now, quiet_bps, frac, stale_s)
    if src != "own" and rec is not None and twin_busy(rec):
        return net_gate_rate(0, rec, own_bps, own_ts, now, quiet_bps, workers, stale_s, twin_rate, twin_busy)
    return rate, src


def net_gate_drop(mode, q, rec, twin_busy, fits_now):
    """At dequeue, a preload not yet started. Only a FRESH record that reads busy can stop it (none: the decision at arrival stands):
    skip -- always; deadline -- when it was weighed on a quiet path (q != 0) and no longer fits at the busy rate in the time left."""
    if rec is None or not twin_busy(rec):
        return False
    if mode == "skip":
        return True
    return mode == "deadline" and q != 0 and not fits_now


def _remote(engine):
    sm = getattr(engine, "storage_manager", None)
    return (getattr(sm, "storage_backends", None) or {}).get(REMOTE_NAME)


def _obj_bytes(obj):
    try:
        sz = obj.get_size() if hasattr(obj, "get_size") else getattr(obj, "size", 0)
        return int(sz or 0)
    except Exception:  # noqa: BLE001
        return 0


def net_chunk_bytes():
    """One remote chunk's bytes on this worker: the last one a preload fetched, else the rule's own measure of a chunk, else None
    (a remote backend keeps no table of sizes)."""
    if _net["chunk"]:
        return _net["chunk"]
    try:
        import rlkv_sched_rule as S
        b = S._rates.get("bytes_per_chunk")
        return int(b) if b and b > 0 else None
    except Exception:  # noqa: BLE001
        return None


def _net_gate_now(q, now):
    """Worker: (rate, its source, the twin's fresh record or None) for the deadline test at `now`. Without the twin (12-09): the rate
    from the worker's own reads and the flag q; no file is read, the record is None."""
    import rlkv_sched_rule as S
    if net_gate_self():
        rate, src = net_self_gate_rate(q, S.held_rate("S"), S._rates_ts.get("S"), S._rates_last.get("S"), now, float(S.DEVQ_RS_MBPS) * 1e6,
                                       S.NET_SELF_FRAC, S.NOW_STALE_S)
        return rate, src, None
    rec = S.twin_read(S.NET_TWIN, _net_twin_cache, now)
    if S.NET_EITHER_ON:                                   # 12-17
        rate, src = net_either_gate_rate(q, rec, S.held_rate("S"), S._rates_ts.get("S"), S._rates_last.get("S"), now, float(S.DEVQ_RS_MBPS) * 1e6,
                                         S.twin_workers(now), S.NET_SELF_FRAC, S.NOW_STALE_S, S.twin_rate, S.twin_busy)
        return rate, src, rec
    rate, src = net_gate_rate(q, rec, S.held_rate("S"), S._rates_ts.get("S"), now, float(S.DEVQ_RS_MBPS) * 1e6, S.twin_workers(now),
                              S.NOW_STALE_S, S.twin_rate, S.twin_busy, S.own_fresh(S.own_fastest(now), now) if S.NET_TWIN_OWN_ON else None)
    return rate, src, rec


def net_fg(delta):
    """Worker: a lookup or an admission-time load of this worker starts (+1) or ends (-1) on the remote connection."""
    with _net_cv:
        _net["fg"] = max(0, _net["fg"] + delta)
        if delta < 0:
            _net["fg_end"] = time.monotonic()
            _net_cv.notify_all()
    if delta > 0:
        with _lock:
            stats["pf_net_fg_ops"] += 1


def net_wait_idle(max_s=None, linger_s=None):
    """THE GUARD's second half, on the promoter thread before each chunk: wait while a lookup or an admission-time load is in flight on
    this worker's connection, and until `linger_s` after the last one ended (an admission's lookup is followed by its load), for at
    most `max_s`. Returns the seconds waited. The first half is the promoter itself: one chunk in flight, the next submitted only when
    it is back, so whatever is submitted meanwhile is served before the next preload chunk."""
    max_s = NET_YIELD_S if max_s is None else max_s
    linger_s = NET_LINGER_S if linger_s is None else linger_s
    t0 = time.monotonic(); timed_out = False
    with _net_cv:
        while True:
            now = time.monotonic()
            hold = _net["fg"] > 0
            rest = 0.0 if (hold or _net["fg_end"] is None) else linger_s - (now - _net["fg_end"])
            if not hold and rest <= 0:
                break
            left = max_s - (now - t0)
            if left <= 0:
                timed_out = True
                break
            _net_cv.wait(left if hold else min(left, rest))
    dt = time.monotonic() - t0
    if dt > 0.0005 or timed_out:
        with _lock:
            stats["pf_net_yields"] += 1; stats["pf_net_yield_ms"] += int(dt * 1e3)
            stats["pf_net_yield_max_ms"] = max(stats["pf_net_yield_max_ms"], int(dt * 1e3))
            if timed_out:
                stats["pf_net_yield_timeouts"] += 1
    return dt


def _net_before_admission(engine, rid):
    """The request's own lookup is about to run. A remote preload's pins are taken off here, BEFORE LMCache pins the same objects, in
    whatever state the preload is; one still queued or loading is told to stop (the promoter deletes its entry). None = not ours."""
    cpu, _disk = _backends(engine)
    with _net_pin_lock:
        with _lock:
            ent = _pending.get(rid)
            if ent is None or not ent.get("net"):
                return None
            state = ent["state"]
            if state == "admitted":
                return 0
            keys, nbytes = list(ent["keys"]), ent["bytes"]
            stats["pf_pinned_bytes"] -= nbytes
            if state in ("queued", "loading"):
                ent["state"] = "admitted"; ent["keys"] = []; ent["bytes"] = 0
                stats["pf_net_admit_" + state] += 1
            elif ent.get("tail_only"):                    # T288: nothing was fetched on the first pass (K = 0); the tail's pins go as any
                _pending.pop(rid, None)
                stats["pf_net_tail_only_admitted"] += 1
            else:
                _pending.pop(rid, None)
                stats["pf_unpinned_at_admission"] += 1; stats["pf_net_admit_done"] += 1
            total, whole = ent.get("n", 0), bool(ent.get("whole"))
    if OUTCOME > 0:
        note_outcome(state == "done")
    for key in keys:
        try:
            cpu.unpin(key)
        except Exception:  # noqa: BLE001
            pass
    if NET_ROOM_ON:                                       # T286: a promoter waiting for pinned room looks again now
        with _room_cv:
            _room_cv.notify_all()
    _emit("RLKV-PF-NET-ADM req=%s state=%s pinned=%d of=%d bytes=%d"
          % (rid, ("done" if whole else "partial") if state == "done" else state, len(keys), total, nbytes))
    return len(keys)


def _net_start(engine, lid, rid, pred_s, keys, q):
    """The prefetch lookup found the hit's tail on the remote tier: queue its preload, or refuse it (the CPU tier's room, the twin gate)."""
    now = time.time(); mode = net_gate_mode()
    with _lock:
        stats["pf_net_lookups"] += 1; stats["pf_net_remote_keys"] += len(keys)
    if CPU_ROOM:                                          # T212 holds for any source: the CPU tier is the store path's buffer too
        with _lock:
            closed = cpu_room_closed(_cpu_stall["last"], now, CPU_ROOM_HOLD_S)
            if closed:
                stats["pf_skip_cpu_room"] += 1
        if closed:
            _unpin_lookup(engine, lid)
            _emit("RLKV-PF-NET req=%s act=skip why=cpu_room keys=%d" % (rid, len(keys)))
            return 0
    chunk = net_chunk_bytes(); est = len(keys) * (chunk or 0)
    deadline = None if pred_s is None else now + pred_s
    note = ""
    asked = len(keys)
    if mode == NF.FIT:                                    # T285: the first K chunks, K the scheduler's number for every worker
        all_keys = list(keys) if NET_TAIL_ON else None
        keys, note = _net_fit_cut(engine, lid, rid, keys, q, pred_s, chunk)
        if not keys:
            if NET_TAIL_ON:                               # T288: nothing fits now -- the whole hit is a tail
                _net_tail_queue(engine, lid, rid, all_keys, deadline, now, q, True)
            return 0
        est = len(keys) * (chunk or 0)
    if mode == "deadline":
        try:
            rate, src, _rec = _net_gate_now(q, now)
        except Exception:  # noqa: BLE001 -- an unreadable path prices nothing
            rate, src = None, "none"
        with _lock:
            backlog = _net["backlog"]
        why = None
        if pred_s is None:
            why = "pf_net_gate_no_wait"
        elif chunk is None:
            pass                                          # no chunk measured yet on this worker: this preload measures one
        elif rate is None:
            why = "pf_net_gate_no_rate"
        elif not net_fits(len(keys), chunk, rate, pred_s, backlog):
            why = "pf_net_gate_skip"
        with _lock:
            stats["pf_fit_checked"] += 1
            stats["pf_net_gate_rate_mbps"] = -1 if rate is None else int(rate / 1e6)
            if src == "left":
                stats["pf_net_gate_left_priced"] += 1
            elif ("pf_net_gate_%s_priced" % src) in stats:     # 12-09, the gate without the twin: own / quiet / held / floor
                stats["pf_net_gate_%s_priced" % src] += 1
            if why is not None:
                stats[why] += 1
            elif chunk is None:
                stats["pf_net_gate_blind"] += 1
            else:
                stats["pf_net_gate_fit"] += 1
                if q == 0 or (q is None and src not in ("quiet", "ownq")):
                    stats["pf_net_gate_fit_busy"] += 1
        note = " q=%s rate_mbps=%s src=%s pred_ms=%s backlog_mb=%d" % ("-" if q is None else q, "-" if rate is None else int(rate / 1e6), src,
                                                                    "-" if pred_s is None else int(pred_s * 1e3), backlog // 2 ** 20)
        if why is not None:
            _unpin_lookup(engine, lid)
            _emit("RLKV-PF-NET req=%s act=skip why=%s keys=%d est_mb=%d%s" % (rid, why[len("pf_net_gate_"):], len(keys), est // 2 ** 20, note))
            return 0
    with _lock:
        _pending[rid] = {"state": "queued", "keys": [], "bytes": 0, "t": now, "net": True, "n": asked, "deadline": deadline, "whole": False,
                         "cut": len(keys) < asked}
        _net["backlog"] += est
        stats["pf_net_backlog_max_bytes"] = max(stats["pf_net_backlog_max_bytes"], _net["backlog"])
        stats["pf_net_queued"] += 1
        _seq[0] += 1
        seq = _seq[0]
    _start_net_promoter()
    _npq.put((deadline if (mode in ("deadline", NF.FIT) and deadline is not None) else now, seq, engine, lid, rid, list(keys), est, q))
    _emit("RLKV-PF-NET req=%s act=queue keys=%d est_mb=%d%s" % (rid, len(keys), est // 2 ** 20, note))
    if NET_TAIL_ON and mode == NF.FIT and len(keys) < asked:      # T288: the chunks past K, behind every first-pass preload
        _net_tail_queue(engine, lid, rid, all_keys, deadline, now, q, False)
    if mode == NF.FIT:
        _net_fit_book()
    return len(keys)


def _net_tail_queue(engine, lid, rid, all_keys, deadline, now, q, alone):
    """T288, worker, fit mode: queue the TAIL of a hit the fit cut -- its item carries ALL the hit's remote chunks and a key above
    every first-pass preload's (NET_TAIL_BASE + its deadline), no backlog charge. `alone`: the fit kept nothing (K = 0), so the
    request has no entry yet; it gets one that holds no chunk, marked so that its admission is not counted as a first-pass preload."""
    with _lock:
        if alone:
            _pending.setdefault(rid, {"state": "done", "keys": [], "bytes": 0, "t": now, "net": True, "n": len(all_keys), "deadline": deadline,
                                      "whole": False, "cut": True, "tail_only": True})   # an entry the request already has is kept: its pins are in it
        stats["pf_net_tail_queued"] += 1
        _seq[0] += 1
        seq = _seq[0]
    _start_net_promoter()
    _npq.put((NET_TAIL_BASE + (deadline if deadline is not None else now), seq, engine, lid, rid, list(all_keys), 0, q))
    _emit("RLKV-PF-NET req=%s act=tail keys=%d alone=%d" % (rid, len(all_keys), int(alone)))


def _net_tail_preempted():
    """T288: a first-pass preload is queued on this worker -- the tail in hand stops before its next chunk."""
    with _npq.mutex:
        return bool(_npq.queue) and _npq.queue[0][0] < NET_TAIL_BASE


def net_serve_tail(item, budget=None):
    """T288, the promoter thread, one queued TAIL: fetch the hit's chunks past what this worker already pinned for the request, one
    at a time, pinned until its admission like the prefix's. Before every chunk: the request still waits (else end=admitted), the
    pinned budget has room (else end=no_room; a tail never waits for room), no first-pass preload is queued (else end=preempted and
    the tail goes back in the queue), and the guard (net_wait_idle). It starts only on an entry whose first pass is over and whose
    pinned chunks are exactly the hit's first ones (a hole: no tail). Returns the chunks pinned."""
    when, _seq_, engine, lid, rid, all_keys, _est, q = item
    budget = budget_bytes() if budget is None else budget
    cpu, _disk = _backends(engine); remote = _remote(engine)
    with _lock:
        ent = _pending.get(rid)
        why = None
        if cpu is None or remote is None or ent is None or not ent.get("net") or ent["state"] != "done":
            why = "pf_net_tail_stale"                     # admitted meanwhile, dropped at its start, expired
        else:
            have = list(ent["keys"])
            if have != list(all_keys[:len(have)]):
                why = "pf_net_tail_gap"
            elif len(have) >= len(all_keys):
                why = "pf_net_tail_nothing"
        if why is not None:
            stats[why] += 1
            return 0
        rest = list(all_keys[len(have):])
        stats["pf_net_tail_started"] += 1
    t0 = time.monotonic(); got, got_bytes, npin, end = 0, 0, 0, "done"

    def gone():
        with _lock:
            cur = _pending.get(rid)
            return cur is not ent or cur["state"] != "done"
    for key in rest:
        est = _net["chunk"] or 0
        with _lock:
            room = stats["pf_pinned_bytes"] + est
        if gone():
            end = "admitted"; break
        if room > budget:
            end = "no_room"; break
        if _net_tail_preempted():
            end = "preempted"; break
        net_wait_idle()
        if gone():
            end = "admitted"; break
        t_get = time.monotonic()
        obj = remote.get_blocking(key)
        dt = time.monotonic() - t_get
        if obj is None:
            end = "fail"; break
        size = _obj_bytes(obj)
        if size > 0:
            _net["chunk"] = size
        _note_rule(size, dt)                              # a fresh sample of the path, as any preload's chunk
        cpu.submit_put_task(key, obj)
        with _net_pin_lock:                               # pinned for the request, or its admission has taken the pins: never both
            live = not gone()
            if live and cpu.pin(key):
                npin += 1
                with _lock:
                    ent["keys"].append(key); ent["bytes"] += size; ent["t"] = time.time()
                    ent["read_bytes"] = ent.get("read_bytes", 0) + size
                    stats["pf_pinned_bytes"] += size
        obj.ref_count_down()
        got += 1; got_bytes += size
        if not live:
            end = "admitted"; break
    ms = int((time.monotonic() - t0) * 1e3)
    with _lock:
        if end == "done" and _pending.get(rid) is ent and len(ent["keys"]) >= len(all_keys):
            ent["whole"] = True; ent["cut"] = False       # the hit is whole in CPU memory on this worker
        stats["pf_net_tail_keys"] += got; stats["pf_net_tail_bytes"] += got_bytes; stats["pf_net_tail_ms"] += ms
        stats["pf_net_tail_end_" + end] += 1
        if end == "preempted":
            _seq[0] += 1
            seq = _seq[0]
    if end == "preempted":                                # back behind the first pass; the next turn starts where this one stopped
        _npq.put((when, seq, engine, lid, rid, all_keys, 0, q))
    _emit("RLKV-PF-NET-TAIL req=%s keys=%d got=%d pinned=%d bytes=%d ms=%d end=%s pinned_total_gb=%.2f"
          % (rid, len(rest), got, npin, got_bytes, ms, end, stats["pf_pinned_bytes"] / 1024 ** 3))
    return npin


def net_room_wait(rid, est, budget, max_s=None, poll_s=None):
    """T286, the promoter thread, a chunk that finds the pinned budget full: wait until the chunk has room ("room": an admission or
    the sweep took pins off), the request in hand is admitted or its entry is gone ("admitted"), or `max_s` passed ("timeout": the
    caller ends the fetch no_room, as built). It waits on _room_cv -- an admission that took pins off notifies it -- and looks at
    the pinned total at least every `poll_s`; the module's lock is held for the look only, and the promoter fetches nothing
    meanwhile (any other queued request is admitted later and needs the same room). Returns (why, the seconds waited); every
    wait is counted."""
    max_s = NET_ROOM_MAX_S if max_s is None else max_s
    poll_s = NET_ROOM_POLL_S if poll_s is None else poll_s
    t0 = time.monotonic(); why = "timeout"
    with _room_cv:
        while True:
            with _lock:
                ent = _pending.get(rid)
                gone = ent is None or ent["state"] == "admitted"
                fits = stats["pf_pinned_bytes"] + est <= budget
            if gone:
                why = "admitted"; break
            if fits:
                why = "room"; break
            left = max_s - (time.monotonic() - t0)
            if left <= 0:
                break
            _room_cv.wait(min(left, poll_s))
    dt = time.monotonic() - t0
    with _lock:
        stats["pf_net_room_waits"] += 1; stats["pf_net_room_wait_ms"] += int(dt * 1e3)
        stats["pf_net_room_wait_max_ms"] = max(stats["pf_net_room_wait_max_ms"], int(dt * 1e3))
        stats["pf_net_room_" + {"room": "got", "admitted": "admitted", "timeout": "timeouts"}[why]] += 1
    return why, dt


def net_promote(engine, lid, rid, keys, budget=None):
    """Fetch `keys` (the hit's remote chunks, in order) into the CPU tier one at a time and pin each until the request's admission.
    Stops between chunks when the request is admitted (or its entry is gone), the pinned budget is reached, or a chunk does not come.
    Returns the keys pinned."""
    budget = budget_bytes() if budget is None else budget
    cpu, _disk = _backends(engine); remote = _remote(engine)
    t0 = time.monotonic(); got, got_bytes, end, pinned = 0, 0, "done", []
    room_s, room_n = 0.0, 0                               # T286: this fetch's waits for pinned room
    try:
        if cpu is None or remote is None:
            with _lock:
                _pending.pop(rid, None)
            return pinned
        with _lock:
            ent = _pending.get(rid)
            if ent is None or ent["state"] == "admitted":
                stats["pf_stale"] += 1; stats["pf_net_stale"] += 1
                _pending.pop(rid, None)
                return pinned
            ent["state"] = "loading"
            stats["pf_net_started"] += 1
        for key in keys:
            est = _net["chunk"] or 0
            with _lock:
                ent = _pending.get(rid)
                gone = ent is None or ent["state"] == "admitted"
                room = stats["pf_pinned_bytes"] + est
            if gone:
                end = "admitted"; break
            if room > budget and NET_ROOM_ON and len(pinned) * est + est <= budget:   # T286: wait for the room instead of ending
                why, waited = net_room_wait(rid, est, budget)             # (never for a hit that alone exceeds the budget: its own pins leave only at its admission)
                room_s += waited; room_n += 1
                if why == "admitted":
                    end = "admitted"; break
                room = budget if why == "room" else room
            if room > budget:
                with _lock:
                    stats["pf_no_room"] += 1
                end = "no_room"; break
            net_wait_idle()
            with _lock:
                ent = _pending.get(rid)
                gone = ent is None or ent["state"] == "admitted"
            if gone:
                end = "admitted"; break
            t_get = time.monotonic()
            obj = remote.get_blocking(key)                # the connector allocates the chunk's buffer in the CPU tier and reads into it
            dt = time.monotonic() - t_get
            if obj is None:
                with _lock:
                    stats["pf_read_fail"] += 1; stats["pf_net_fail"] += 1
                end = "fail"; break
            size = _obj_bytes(obj)
            if size > 0:
                _net["chunk"] = size
            _note_rule(size, dt)                          # a preload's read is a read of the slot decision 1 prices (as on the disk tier)
            cpu.submit_put_task(key, obj)                 # hot_cache[key] = obj, ref_count_up (None when already there)
            with _net_pin_lock:                           # pinned for the request, or its admission has taken the pins: never both
                with _lock:
                    ent = _pending.get(rid)
                    live = ent is not None and ent["state"] != "admitted"
                if live and cpu.pin(key):
                    pinned.append(key)
                    with _lock:
                        ent["keys"].append(key); ent["bytes"] += size; ent["t"] = time.time()
                        ent["read_bytes"] = ent.get("read_bytes", 0) + size
                        stats["pf_pinned_bytes"] += size
            obj.ref_count_down()                          # the fetch's own reference; the hot cache keeps its own
            got += 1; got_bytes += size
            if not live:
                end = "admitted"; break
        ms = int((time.monotonic() - t0) * 1e3)
        with _lock:
            ent = _pending.get(rid)
            if ent is not None and ent["state"] != "admitted":
                ent.update(state="done", t=time.time(), whole=(end == "done" and not ent.get("cut")))
                stats["pf_net_done" if end == "done" else "pf_net_partial"] += 1
            else:                                         # admitted while it loaded: the admission took the pins; the entry goes
                _pending.pop(rid, None)
                stats["pf_stale"] += 1
                stats["pf_net_stop_keys"] += len(keys) - got
                end = "admitted"
            stats["pf_promoted_keys"] += got; stats["pf_promote_bytes"] += got_bytes; stats["pf_promote_ms"] += ms
            stats["pf_net_keys"] += got; stats["pf_net_bytes"] += got_bytes; stats["pf_net_ms"] += ms
            stats["pf_net_chunk_bytes"] = _net["chunk"] or 0
            if room_n:                                    # T286: fetches that waited for room, and those of them that then finished
                stats["pf_net_room_fetches"] += 1
                if end == "done":
                    stats["pf_net_room_done"] += 1
        if got and end == "done":
            note_full(got_bytes, time.monotonic() - t0 - room_s)
        _emit("RLKV-PF-NET-W req=%s keys=%d got=%d pinned=%d bytes=%d ms=%d end=%s pinned_total_gb=%.2f%s"
              % (rid, len(keys), got, len(pinned), got_bytes, ms, end, stats["pf_pinned_bytes"] / 1024 ** 3,
                 " room_waits=%d room_ms=%d" % (room_n, int(room_s * 1e3)) if NET_ROOM_ON else ""))
        return pinned
    finally:
        _unpin_lookup(engine, lid)                        # the prefetch lookup's own pins (its CPU prefix; a remote key has none)


def net_serve_one(item, now=None):
    """One queued remote preload: gone if its request was admitted meanwhile, dropped if the gate closed on it, else fetched."""
    _when, _seq_, engine, lid, rid, keys, est, q = item
    if NET_TAIL_ON and _when >= NET_TAIL_BASE:            # T288: a tail, not a first-pass preload
        try:
            net_serve_tail(item)
        except Exception as exc:  # noqa: BLE001 -- a failed tail must never break the worker; the entry and its pins stay for the admission
            with _lock:
                stats["pf_errors"] += 1
            _emit("RLKV-PF-NET-TAIL failed for %s: %r" % (rid, exc))
        return []
    now = time.time() if now is None else now
    try:
        with _lock:
            ent = _pending.get(rid)
            stale = ent is None or ent["state"] == "admitted"
            if stale:
                stats["pf_stale"] += 1; stats["pf_net_stale"] += 1
                _pending.pop(rid, None)
            deadline = None if stale else ent.get("deadline")
        if stale:
            _unpin_lookup(engine, lid)
            return []
        mode = net_gate_mode()
        if mode:
            drop = False
            try:
                import rlkv_sched_rule as S
                rate, _src, rec = _net_gate_now(0, now)   # priced as busy: only a busy record can drop it
                fits = mode == "deadline" and deadline is not None and net_fits(len(keys), net_chunk_bytes(), rate, max(0.0, deadline - now), 0, 1.0)
                if net_gate_self():                       # 12-09: without the twin only the worker's own fresh slow read can drop it
                    drop = net_self_gate_drop(q, _src, rate, S.NET_SELF_FRAC * float(S.DEVQ_RS_MBPS) * 1e6, fits)
                else:
                    drop = net_gate_drop(mode, q, rec, S.twin_busy, fits)
                own_slow = S.NET_EITHER_ON and net_self_gate_drop(q, _src, rate, S.NET_SELF_FRAC * float(S.DEVQ_RS_MBPS) * 1e6, fits)
                drop = drop or own_slow                   # 12-17: either source can say that the path turned busy
                if mode == NF.FIT:                        # T285: the path turned busy while it was queued -- cut again, not dropped
                    turned = drop if net_gate_self() else (net_gate_drop("deadline", q, rec, S.twin_busy, False) or own_slow)
                    keys, est, drop = _net_fit_recut(rid, keys, est, turned, rate, deadline, now)
            except Exception:  # noqa: BLE001 -- an unreadable path drops nothing
                drop = False
            if drop:
                with _lock:
                    stats["pf_net_gate_drop"] += 1
                    _pending.pop(rid, None)
                _unpin_lookup(engine, lid)
                _emit("RLKV-PF-NET req=%s act=drop why=busy_at_start keys=%d" % (rid, len(keys)))
                return []
        return net_promote(engine, lid, rid, keys)
    finally:
        with _lock:
            _net["backlog"] = max(0, _net["backlog"] - est)
        if NET_FIT:
            _net_fit_book()


# ------------------------------------------------------------------------------------- T285: decision 2 fetches what fits
def _net_fit_rate(q, book, now):
    """Scheduler: (rate, its source) one worker can expect now, from that worker's own numbers in its book -- the deadline gate's
    own function: net_self_gate_rate without the twin, net_gate_rate (the twin's fresh record, the workers that share the path) with it."""
    import rlkv_sched_rule as S
    quiet_bps = float(S.DEVQ_RS_MBPS) * 1e6
    if net_gate_self():
        return net_self_gate_rate(q, book.get("r_s_bps"), book.get("s_ts"), book.get("r_s_last_bps"), now, quiet_bps, S.NET_SELF_FRAC, S.NOW_STALE_S)
    rec = S.twin_read(S.NET_TWIN, _net_twin_cache, now)
    if S.NET_EITHER_ON:                                   # 12-17
        return net_either_gate_rate(q, rec, book.get("r_s_bps"), book.get("s_ts"), book.get("r_s_last_bps"), now, quiet_bps, S.twin_workers(now),
                                    S.NET_SELF_FRAC, S.NOW_STALE_S, S.twin_rate, S.twin_busy)
    return net_gate_rate(q, rec, book.get("r_s_bps"), book.get("s_ts"), now, quiet_bps, S.twin_workers(now), S.NOW_STALE_S, S.twin_rate, S.twin_busy,
                         S.own_fresh(book.get("own_fast"), now) if S.NET_TWIN_OWN_ON else None)      # T289: the worker's own fresh rate, from its book


def net_fit_at_arrival(rid, quiet, pred, now=None):
    """Scheduler, fit mode, one waiting request: K, the number of chunks every worker fetches, or None (no worker has measured a
    chunk yet: the hit is fetched whole). K = min over the workers' books of the largest n with (backlog + n x chunk) / rate within
    FIT_FRAC of the predicted wait (NF.decide; the rate is _net_fit_rate on that worker's numbers and the flag just read). Never
    raises into an arrival: on any error no number is sent."""
    now = time.time() if now is None else now
    q = None if quiet is None else (1 if quiet else 0)
    try:
        import rlkv_sched_rule as S
        books = NF.read_books(S.DIR, S.KEY, now)
        k, det = NF.decide(books, pred, FIT_FRAC, lambda b: _net_fit_rate(q, b, now))
    except Exception:  # noqa: BLE001
        with _lock:
            stats["pf_errors"] += 1
        return None
    with _lock:
        stats["pf_net_fit_checks"] += 1; stats["pf_net_fit_books"] = len(books)
        if k is None:
            stats["pf_net_fit_sent_none"] += 1
        else:
            stats["pf_net_gate_rate_mbps"] = -1 if not det["rate"] else int(det["rate"] / 1e6)
            if k == 0:
                stats["pf_net_fit_sent_zero"] += 1
            if not det["rate"]:
                stats["pf_net_gate_no_rate"] += 1
            elif det["src"] == "left":
                stats["pf_net_gate_left_priced"] += 1
            elif ("pf_net_gate_%s_priced" % det["src"]) in stats:
                stats["pf_net_gate_%s_priced" % det["src"]] += 1
    if k is None:
        _emit("RLKV-PF-NET-FIT req=%s k=- why=no_chunk_measured books=%d pred_ms=%d q=%s" % (rid, len(books), int(pred * 1e3), "-" if q is None else q))
    else:
        _emit("RLKV-PF-NET-FIT req=%s k=%d pred_ms=%d q=%s rate_mbps=%s src=%s backlog_mb=%d chunk_mb=%.1f rank=%s books=%d"
              % (rid, k, int(pred * 1e3), "-" if q is None else q, "-" if not det["rate"] else int(det["rate"] / 1e6), det["src"],
                 det["backlog"] // 2 ** 20, det["chunk"] / 2 ** 20, det["rank"], len(books)))
    return k


def _net_fit_cut(engine, lid, rid, keys, q, pred_s, chunk):
    """Worker, fit mode, at the prefetch lookup: (the chunks to fetch -- the first K of the hit's remote chunks, in order -- or [] when
    nothing is fetched, the note for the log line). K is the scheduler's number from the lookup id, the same on every worker; no
    number = whole (no worker had measured a chunk). Every outcome is counted; a refusal releases the lookup's pins."""
    asked = len(keys); k = NF.parse_k(lid)
    n, what = NF.cut(asked, k)
    with _lock:
        stats["pf_fit_checked"] += 1
        if what == "none":
            stats["pf_net_gate_skip"] += 1; stats["pf_net_fit_none"] += 1
        else:
            if what == "blind":
                stats["pf_net_gate_blind"] += 1; stats["pf_net_fit_blind"] += 1
            else:
                stats["pf_net_gate_fit"] += 1
                if q == 0:
                    stats["pf_net_gate_fit_busy"] += 1
                if what == "cut":
                    stats["pf_net_fit_cut"] += 1; stats["pf_net_fit_asked"] += asked; stats["pf_net_fit_kept"] += n
                else:
                    stats["pf_net_fit_whole"] += 1
    note = " q=%s fit=%s k=%s kept=%d of=%d pred_ms=%s" % ("-" if q is None else q, what, "-" if k is None else k, n, asked,
                                                         "-" if pred_s is None else int(pred_s * 1e3))
    if n <= 0:
        _unpin_lookup(engine, lid)
        _emit("RLKV-PF-NET req=%s act=skip why=nothing_fits keys=%d est_mb=%d%s" % (rid, asked, asked * (chunk or 0) // 2 ** 20, note))
        return [], note
    return list(keys[:n]), note


def _net_fit_recut(rid, keys, est, turned, rate, deadline, now):
    """Worker, fit mode, a queued preload at its start: (keys, est, drop?). Only when the path TURNED busy while it was queued
    (`turned`: the deadline gate's own drop condition -- weighed on a quiet path, and a fresh busy record of the twin / a fresh slow
    read of this worker) is it weighed again: the chunks that still fit the time left before its predicted admission at the busy
    rate, nothing queued ahead charged (it is the next to start). Fewer than it holds: cut to that prefix, its backlog charge
    lowered at once. None: dropped. This cut is the worker's own -- it can only shorten what the scheduler gave both workers."""
    if not turned or deadline is None:
        return keys, est, False
    chunk = net_chunk_bytes()
    if not chunk or not rate:
        return keys, est, False
    n = NF.fit_chunks(chunk, rate, max(0.0, deadline - now), 0, 1.0)
    if n >= len(keys):
        return keys, est, False
    new_est = n * chunk if est else 0
    with _lock:
        stats["pf_net_fit_recut"] += 1; stats["pf_net_fit_recut_keys"] += len(keys) - n
        _net["backlog"] = max(0, _net["backlog"] - (est - new_est))
        ent = _pending.get(rid)
        if ent is not None and n > 0:
            ent["cut"] = True
    if n > 0:
        _emit("RLKV-PF-NET req=%s act=recut why=busy_at_start keys=%d of=%d rate_mbps=%d left_ms=%d"
              % (rid, n, len(keys), int(rate / 1e6), int(max(0.0, deadline - now) * 1e3)))
    return (list(keys[:n]) if n > 0 else keys), new_est, n <= 0


def _net_fit_book():
    """Worker, fit mode: this rank's backlog, one chunk's bytes and its rate samples, for the scheduler's next arrival (the numbers
    the deadline gate reads on the worker itself). Written when the backlog changes: a preload queued, a preload over. Never raises."""
    try:
        import rlkv_sched_rule as S
        with _lock:
            backlog = _net["backlog"]
        NF.write_book(S.DIR, S.KEY, S._rank(), backlog, net_chunk_bytes(), S.held_rate("S"), S._rates_ts.get("S"), S._rates_last.get("S"),
                      own_fast=S.own_fastest() if S.NET_TWIN_OWN_ON else None)                       # T289
    except Exception:  # noqa: BLE001
        pass


def _net_loop():
    while True:
        item = _npq.get()
        _engine_ref["engine"] = item[2]
        try:
            net_serve_one(item)
        except Exception as exc:  # noqa: BLE001 -- a failed preload must never break the worker
            with _lock:
                stats["pf_errors"] += 1
                _pending.pop(item[4], None)
            _emit("RLKV-PF-NET-W preload failed for %s: %r" % (item[4], exc))
            _unpin_lookup(item[2], item[3])


def _start_net_promoter():
    if _net["started"]:
        return
    _net["started"] = True
    threading.Thread(target=_net_loop, name="rlkv-prefetch-net", daemon=True).start()


# ------------------------------------------------------------------------------------------------------ the reporter
def stats_line():
    return "RLKV-PF-STATS " + " ".join("%s=%s" % (k, v) for k, v in stats.items())


def _start_reporter():
    global _reporter_started
    if _reporter_started or STATS_PERIOD_S <= 0:
        return
    _reporter_started = True

    def loop():
        while True:
            time.sleep(STATS_PERIOD_S)
            try:
                eng = _engine_ref["engine"]
                if eng is not None:
                    cpu, _d = _backends(eng)
                    if cpu is not None:
                        sweep(cpu)
            except Exception:  # noqa: BLE001
                pass
            with _lock:
                if PIN_ACCT:
                    _acct_tick()
                line = stats_line()
            _emit(line)
    threading.Thread(target=loop, name="rlkv-prefetch-stats", daemon=True).start()
    atexit.register(lambda: _emit(stats_line() + " final=1"))


# -------------------------------------------------------------------------------------------------------- the install
def install_prefetch() -> bool:
    """Wrap what this process has. Returns True if anything was wrapped. Never raises into the host."""
    if not ON:
        return False
    global _installed
    if _installed:
        return True                                        # sitecustomize installed it at interpreter start; a second call is a no-op
    if os.environ.get("RLKV_SCHED_RULE", "0") != "1":
        _emit("RLKV: PREFETCH AT ARRIVAL INERT -- RLKV_SCHED_RULE is not 1; a prefetch nobody prices is not installed")
        return False
    wrapped = []
    # ---- scheduler: the lookup at arrival, when the request will wait
    try:
        from vllm.v1.core.sched.scheduler import Scheduler
        if not Scheduler.__dict__.get("_rlkv_pf", False):
            real_add = Scheduler.add_request

            def add_request(self, request, *a, **kw):
                r = real_add(self, request, *a, **kw)
                try:
                    at_arrival(self, request)
                except Exception as exc:  # noqa: BLE001 -- a failed prefetch must never break an arrival
                    with _lock:
                        stats["pf_errors"] += 1
                    if stats["pf_errors"] <= 3:
                        _emit("RLKV-PF arrival hook failed: %r" % (exc,))
                return r
            Scheduler.add_request = add_request
            if LEVERS or (NET_ON and (NET_GATE in ("deadline", NF.FIT) or NET_SELF_GATE in ("deadline", NF.FIT))) or NET_LSKIP:   # T281: the deadline gate needs the admission rate too (T284: and the lookup skip)
                real_schedule = Scheduler.schedule

                def schedule(self, *a, **kw):
                    out = real_schedule(self, *a, **kw)
                    try:
                        note_admissions(len(getattr(out, "scheduled_new_reqs", ()) or ()))
                    except Exception:  # noqa: BLE001 -- a failed count must never break a step
                        pass
                    return out
                Scheduler.schedule = schedule
                wrapped.append("Scheduler.schedule")
            Scheduler._rlkv_pf = True
            wrapped.append("Scheduler.add_request")
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: PREFETCH could not wrap the scheduler's arrival (%r)" % (exc,))
    # ---- the rule's decision line says pf=1 and the admission split is counted
    try:
        import rlkv_sched_rule as S
        if getattr(S, "_pf_note", None) is not pf_note:
            S._pf_note = pf_note
            wrapped.append("rlkv_sched_rule._pf_note")
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: PREFETCH could not attach to the rule's decision (%r)" % (exc,))
    if RATE_RULE:                                         # T239: every disk read the rule's wrap times feeds the current rate
        try:
            import rlkv_sched_rule as S
            S._read_listener = _rule_read
            wrapped.append("rlkv_sched_rule._read_listener (the rate rule hears every drive read)")
        except Exception as exc:  # noqa: BLE001
            _emit("RLKV: PREFETCH RATE RULE could not attach to the rule's reads (%r)" % (exc,))
    # ---- worker: the prefetch lookup's pins go to the promotion thread; the admission lookup releases ours first
    try:
        from lmcache.v1.cache_engine import LMCacheEngine
        if not LMCacheEngine.__dict__.get("_rlkv_pf", False):
            inner = LMCacheEngine.lookup

            def lookup(self, *a, **kw):
                lid = kw.get("lookup_id")
                if lid is None and len(a) >= 5:
                    lid = a[4]
                lid = None if lid is None else str(lid)
                if lid is not None and not lid.startswith(PREFIX):
                    try:
                        before_admission(self, lid)
                    except Exception:  # noqa: BLE001
                        pass
                if NET_ON:                                # T281: a lookup is one round trip a remote chunk on the worker's connection
                    net_fg(1)
                    if NET_BL:                            # T284: the remote backend's contains learns which lookup it serves
                        NL.set_kind(None if lid is None else ("arrival" if lid.startswith(PREFIX) else "admission"))
                    try:
                        hits = inner(self, *a, **kw)
                    finally:
                        if NET_BL:
                            NL.set_kind(None)
                        net_fg(-1)
                else:
                    hits = inner(self, *a, **kw)
                if lid is not None and lid.startswith(PREFIX):
                    try:
                        after_prefetch_lookup(self, lid, hits)
                    except Exception as exc:  # noqa: BLE001
                        with _lock:
                            stats["pf_errors"] += 1
                        _emit("RLKV-PF-W prefetch lookup hook failed: %r" % (exc,))
                return hits
            LMCacheEngine.lookup = lookup
            LMCacheEngine._rlkv_pf = True
            wrapped.append("LMCacheEngine.lookup")
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: PREFETCH could not wrap the worker lookup (%r)" % (exc,))
    # ---- worker, T281: the admission-time loads on the remote connection, so the remote promoter yields to them
    if NET_ON:
        try:
            from lmcache.v1.storage_backend.remote_backend import RemoteBackend
            if not RemoteBackend.__dict__.get("_rlkv_pf_net", False):
                real_rb = RemoteBackend.batched_get_blocking

                def batched_get_blocking(self, keys, *a, **kw):
                    net_fg(1)
                    try:
                        return real_rb(self, keys, *a, **kw)
                    finally:
                        net_fg(-1)
                RemoteBackend.batched_get_blocking = batched_get_blocking
                real_rnb = RemoteBackend.batched_get_non_blocking

                async def batched_get_non_blocking(self, lookup_id, keys, *a, **kw):
                    net_fg(1)
                    try:
                        return await real_rnb(self, lookup_id, keys, *a, **kw)
                    finally:
                        net_fg(-1)
                RemoteBackend.batched_get_non_blocking = batched_get_non_blocking
                if NET_BL:                                # T284: the lookup's remote part from one exchange with our cache server
                    real_bc = RemoteBackend.batched_contains

                    def batched_contains(self, keys, pin=False):
                        which = NL.kind()
                        if (which == "arrival" and NET_BATCH_ON) or (which == "admission" and NET_SCHED_BATCH_ON):
                            return NL.contains_prefix(self, keys, pin, real_bc, which, stats, _lock, _emit)
                        return real_bc(self, keys, pin)
                    RemoteBackend.batched_contains = batched_contains
                    _bl["wrapped"] = True
                RemoteBackend._rlkv_pf_net = True
            wrapped.append("RemoteBackend.batched_get_blocking / batched_get_non_blocking (the remote promoter yields to them)")
            if NET_BL and _bl["wrapped"]:
                wrapped.append("RemoteBackend.batched_contains (a lookup's remote part in one exchange)")
        except Exception as exc:  # noqa: BLE001
            _emit("RLKV: PREFETCH NET could not wrap the remote backend's reads (%r) -- the promoter yields to lookups only" % (exc,))
    # ---- worker, T212: the CPU tier's store path waiting for room, counted where LMCache counts its failed evictions
    if CPU_ROOM:
        try:
            from lmcache.observability import LMCStatsMonitor
            if not LMCStatsMonitor.__dict__.get("_rlkv_cpu_room", False):
                real_failed = LMCStatsMonitor.update_local_cpu_evict_failed_count

                def update_local_cpu_evict_failed_count(self, evict_failed_count, *a, **kw):
                    try:
                        if not threading.current_thread().name.startswith("rlkv-prefetch"):   # our promoters' no-room is pf_no_room
                            note_cpu_stall()
                    except Exception:  # noqa: BLE001 -- a count must never break a store
                        pass
                    return real_failed(self, evict_failed_count, *a, **kw)
                LMCStatsMonitor.update_local_cpu_evict_failed_count = update_local_cpu_evict_failed_count
                LMCStatsMonitor._rlkv_cpu_room = True
            wrapped.append("LMCStatsMonitor.update_local_cpu_evict_failed_count (the store path's waits for room)")
        except Exception as exc:  # noqa: BLE001
            _emit("RLKV: PREFETCH CPU ROOM could not wrap the stats monitor (%r)" % (exc,))
    if wrapped:
        _emit("RLKV: PREFETCH AT ARRIVAL ACTIVE -- " + ", ".join(wrapped)
              + " (at arrival, when the running set is full or >= %d wait ahead, the hit is looked up and its disk chunks move into "
                "the CPU tier, pinned until admission; pinned at most %.1f GB of the %.0f GB tier, released after %.0f s; the rule "
                "prices the hit at admission; nothing reordered)" % (MIN_AHEAD, budget_bytes() / 1024 ** 3, TIER_GB, TTL_S))
        if LEVERS and RATE_MODE == "realized":
            _emit("RLKV: PREFETCH REALIZED RATE ACTIVE -- the fit, the backlog and the deadline re-check price a promotion at the rate the "
                  "promotions realize (an EMA of their bytes over their reads' wall time; R_S x %.2f until %d have completed); the decision "
                  "note carries the wait in line (T154)" % (REAL_BOOT, REAL_MIN))
        if LEVERS and RATE_MODE == "full":
            _emit("RLKV: PREFETCH FULL RATE ACTIVE -- the fit, the backlog and the deadline re-check price a promotion at the rate the "
                  "promotions COMPLETE (an EMA of their bytes over their full wall time, allocation and pin included; R_S x %.2f until %d "
                  "have completed); the backlog ahead is charged at the same rate (T187)" % (REAL_BOOT, REAL_MIN))
        if LEVERS and OUTCOME > 0:
            _emit("RLKV: PREFETCH OUTCOME GATE ACTIVE target=%.2f window=%d explore=1/%d -- the worker records whether each started "
                  "preload was done at its admission; while fewer than the target of the last %d were, a preload the fit would start "
                  "is refused unless the request is an exploration slot (T193)" % (OUTCOME, OUTCOME_N, OUTCOME_EXPLORE, OUTCOME_N))
        if LEVERS and WHOLE:
            _emit("RLKV: PREFETCH WHOLE HIT ACTIVE -- a promotion is started only when the whole hit fits the budget: a prefix that would "
                  "be trimmed is refused (pf_skip_partial), and a hit no longer fitting whole at dequeue is skipped (T187)")
        if LEVERS:
            _emit("RLKV: PREFETCH LEVERS ACTIVE -- (a) the hit's disk prefix that fits %.2f of the predicted wait (ahead + 1 over the "
                  "admission rate in the last %.0f s), priced as the rule prices a load (W_S + bytes / R_S); (b) the promotions queued "
                  "ahead charged first; (c) %d promoters by deadline, a late request trimmed or skipped" % (FIT_FRAC, RATE_WINDOW_S, PARALLEL))
        if CPU_ROOM:
            _emit("RLKV: PREFETCH CPU ROOM ACTIVE hold_s=%g -- the worker counts the CPU tier's store path waiting for room (LMCache's "
                  "failed evictions, never our promoters'); a preload is refused, before the fit, while such a wait happened within the "
                  "last %g s (T212)" % (CPU_ROOM_HOLD_S, CPU_ROOM_HOLD_S))
        if DRIVE_MS > 0:
            _emit("RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=%g -- a preload is refused, before the fit, while the drive's measured wait "
                  "(decision 1's W_S, the last loads' wait in the drive's queue) exceeds %g ms; a queued preload not yet started is dropped "
                  "at dequeue for the same reason (T224)" % (DRIVE_MS, DRIVE_MS))
        if DRIVE_RECENT_N > 0 or ABANDON or INFLIGHT_MB > 0:
            _emit("RLKV: PREFETCH DRIVE GATE v2 ACTIVE recent_n=%d abandon=%d inflight_mb=%g -- the gate judges the max of the last %d finished-load "
                  "waits (it re-opens as soon as the drive is quiet); a promotion in flight stops at its next batch once the gate closes, its unread "
                  "buffers released; a new preload is refused while promoters hold more than %g MB in flight (T233, E2)"
                  % (DRIVE_RECENT_N, int(ABANDON), INFLIGHT_MB, DRIVE_RECENT_N, INFLIGHT_MB))
        if RATE_RULE and LEVERS:
            _emit("RLKV: PREFETCH RATE RULE ACTIVE window_s=%g stale_s=%g min_reads=%d batch=%d -- a preload is priced at k x D (D: the bytes over "
                  "the seconds of this worker's drive reads in the last %g s; k: a preload's full rate over D); it starts only if it pays (its "
                  "drive time under the prefill it saves), fits %.2f of the predicted wait after the backlog, and pushes no queued preload "
                  "past its deadline; before each read batch the rest is re-priced and abandoned when it no longer fits; the wait-based "
                  "gates are not consulted (T239)" % (RR_WINDOW_S, RR_STALE_S, RR_MIN, READ_BATCH, RR_WINDOW_S, FIT_FRAC))
            if RR_DEVQ:
                _emit("RLKV: PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE -- with the scheduler's drive flag quiet (q=1 in the lookup id) the "
                      "pay test prices the bytes at max(D, the quiet drive's rate); the fit and headroom tests keep D; on q=0 or no flag, "
                      "as before (T261)")
            if READ_BATCH <= 0:
                _emit("RLKV: PREFETCH RATE RULE WARNING -- RLKV_PREFETCH_READ_BATCH is 0: a preload in flight is never re-priced")
        elif RATE_RULE:
            _emit("RLKV: PREFETCH RATE RULE INERT -- RLKV_PREFETCH_LEVERS is not 1")
        if NET_ON:
            _emit("RLKV: PREFETCH NET ACTIVE -- a waiting request's chunks on the remote backend (%s) are fetched into the CPU tier and "
                  "pinned until admission, like a promoted disk chunk; one chunk in flight a worker on its one connection, the promoter "
                  "waits up to %g s before each chunk for the lookups and admission-time loads in flight (and %g ms after the last); a "
                  "preload stops between chunks at its request's admission (T281)" % (REMOTE_NAME, NET_YIELD_S, NET_LINGER_S * 1e3))
            if NET_GATE == NF.FIT and net_gate_mode():    # T285
                _emit("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=fit -- %s (T285)"
                      % (NF.BANNER % (FIT_FRAC, "the calibrated quiet rate while decision 1's busy flag reads quiet; while busy that worker's "
                                                "own fresh rate, else no more than the twin's left bandwidth over the workers")))
            elif NET_GATE and net_gate_mode():
                _emit("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=%s -- %s (T281)"
                      % (NET_GATE, "no preload starts while decision 1's busy flag (the twin's fresh record, the interface's counters "
                                   "without one) reads busy" if NET_GATE == "skip" else
                         "a preload starts only when the whole hit's transfer fits %.2f of the request's predicted wait after the "
                         "preloads queued ahead, at the rate one worker can expect: the calibrated quiet rate while decision 1's busy "
                         "flag reads quiet; while busy the worker's own fresh rate, else no more than the twin's left bandwidth over "
                         "the workers" % FIT_FRAC))
            elif NET_GATE:
                _emit("RLKV: PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE=%s needs skip, deadline or fit, and "
                      "RLKV_SCHED_NET_TWIN active (with RLKV_SCHED_NET_TIER=1, RLKV_SCHED_DEVQ=1, RLKV_SCHED_NET_DEV) (T281)" % NET_GATE)
            if NET_SELF_GATE == NF.FIT and net_gate_self():   # T285
                _emit("RLKV: PREFETCH NET SELF GATE ACTIVE mode=fit -- %s; no twin and no port counter is read (T285)"
                      % (NF.BANNER % (FIT_FRAC, "from the host's own measurements alone: that worker's own rate while its last remote read "
                                                "is fresh; else the calibrated quiet rate while the rule's self flag reads quiet; while it "
                                                "reads busy the last slow read held, else the slow threshold")))
            elif NET_SELF_GATE and net_gate_self():       # 12-09: the deadline gate without the twin (arm d)
                try:
                    import rlkv_sched_rule as S
                    _sf, _sq, _ss = S.NET_SELF_FRAC, float(S.DEVQ_RS_MBPS), S.NOW_STALE_S
                except Exception:  # noqa: BLE001
                    _sf, _sq, _ss = 0.0, 0.0, 0.0
                _emit("RLKV: PREFETCH NET SELF GATE ACTIVE mode=%s -- a preload starts only when the whole hit's transfer fits %.2f of the "
                      "request's predicted wait after the preloads queued ahead, at a rate from the host's own measurements alone: the "
                      "worker's own rate while its last remote read is under %g s old; else the calibrated quiet rate (%g MB/s) while the "
                      "rule's self flag (RLKV_SCHED_NET_SELF_FLAG, as decision 1 last stepped it) reads quiet; while it reads busy the last "
                      "slow read held, else %.2f of the quiet rate; no twin and no port counter is read (T281)"
                      % (NET_SELF_GATE, FIT_FRAC, _ss, _sq, _sf))
            elif NET_SELF_GATE:
                _emit("RLKV: PREFETCH NET SELF GATE NOT ACTIVE -- RLKV_PREFETCH_NET_SELF_GATE=%s needs deadline and RLKV_SCHED_NET_SELF_FLAG "
                      "active (with RLKV_SCHED_NET_TIER=1, RLKV_SCHED_DEVQ=1), and is refused beside RLKV_SCHED_NET_TWIN and "
                      "RLKV_PREFETCH_NET_TWIN_GATE (one source for the path's state); fit needs the same (T281)" % NET_SELF_GATE)
        elif NET:
            _emit("RLKV: PREFETCH NET NOT ACTIVE -- RLKV_PREFETCH_NET=1 needs RLKV_SCHED_NET_TIER=1 (the rule must price the remote "
                  "slot); the remote chunks are not preloaded (T281)")
            if NET_GATE:
                _emit("RLKV: PREFETCH NET TWIN GATE NOT ACTIVE -- the preload from the remote tier is not active (T281)")
            if NET_SELF_GATE:
                _emit("RLKV: PREFETCH NET SELF GATE NOT ACTIVE -- the preload from the remote tier is not active (T281)")
        elif NET_GATE:
            _emit("RLKV: PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE needs RLKV_PREFETCH_NET=1 (T281)")
        if NET_SELF_GATE and not NET:
            _emit("RLKV: PREFETCH NET SELF GATE NOT ACTIVE -- RLKV_PREFETCH_NET_SELF_GATE needs RLKV_PREFETCH_NET=1 (T281)")
        if JIT_ON:
            _emit("RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=%g -- a preload accepted at arrival is started at max(arrival, arrival + "
                  "predicted wait - estimated read time - %g s) instead of at arrival (the read time: the drive's wait plus the bytes "
                  "over the rate the preload was priced at); held, it is in no book of the drive's queue and pins no CPU memory; it is "
                  "released to the same deadline queue; a request admitted before its preload's start gets none (T283)"
                  % (JIT_MARGIN_S, JIT_MARGIN_S))
        elif JIT:
            _emit("RLKV: PREFETCH JUST IN TIME NOT ACTIVE -- RLKV_PREFETCH_JIT=1 needs RLKV_PREFETCH_LEVERS=1 (the predicted wait, the "
                  "deadline queue) and is refused beside RLKV_PREFETCH_OUTCOME, RLKV_PREFETCH_DEFER and RLKV_PREFETCH_NET; every "
                  "preload starts at arrival (T283)")
        if PIN_ACCT:
            _emit("RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d -- accounting only: the pinned bytes integrated over "
                  "time (pf_pin_mbs, MB x s), the same with the promoters' buffers in flight (pf_hold_mbs), their peaks (T283)"
                  % budget_bytes())
        if NL.BATCH or NL.SCHED_BATCH or NL.SKIP:         # T284: a banner per switch, ACTIVE or NOT ACTIVE with what it needs
            _addr = NL.ctl_addr(os.environ.get("LMCACHE_REMOTE_URL", ""), NL.ADDR)
            _at = "%s:%d" % _addr if _addr else "the remote URL's host, its port + 1"
            for _sw, _on, _name, _what in (
                    (NL.BATCH, NET_BATCH_ON, "PREFETCH NET BATCH LOOKUP", "the ARRIVAL lookup's"),
                    (NL.SCHED_BATCH, NET_SCHED_BATCH_ON, "SCHED NET BATCH LOOKUP", "the ADMISSION-time lookup's")):
                if _sw and _on and _bl["wrapped"]:
                    _emit("RLKV: %s ACTIVE timeout_ms=%d ctl=%s -- %s remote part is answered from ONE exchange with the cache server "
                          "(EXISTS on its control port, a connection of the worker's own) instead of one EXIST a chunk on the worker's "
                          "data socket; the hit is the keys present before the first miss, as LMCache counts it; any error falls back "
                          "to LMCache's own path, counted, and the batched path rests %g s (T284)"
                          % (_name, int(NL.TIMEOUT_S * 1e3), _at, _what, NL.RETRY_S))
                elif _sw:
                    _emit("RLKV: %s NOT ACTIVE -- its switch needs the remote preload active (RLKV_PREFETCH_NET=1 with "
                          "RLKV_SCHED_NET_TIER=1) and LMCache's remote backend to wrap (T284)" % _name)
            if NL.SKIP and net_lskip_src():
                _emit("RLKV: PREFETCH NET LOOKUP SKIP ACTIVE src=%s fit_frac=%.2f -- no arrival lookup is sent while the path reads busy "
                      "(%s) and not even one chunk fits %.2f of the request's predicted wait at the rate one worker can expect on the "
                      "busy path; an unknown wait, chunk size or rate skips nothing; a skipped request has no preload (T284)"
                      % (net_lskip_src(), FIT_FRAC, "the twin's flag, decision 1's" if net_lskip_src() == "twin" else
                         "the rule's self flag, as decision 1 last stepped it", FIT_FRAC))
            elif NL.SKIP:
                _emit("RLKV: PREFETCH NET LOOKUP SKIP NOT ACTIVE -- RLKV_PREFETCH_NET_LOOKUP_SKIP=1 needs the remote preload active and a "
                      "source of the path's state: RLKV_SCHED_NET_TWIN active, or RLKV_SCHED_NET_SELF_FLAG active (T284)")
        if NET_ROOM_ON:
            _emit("RLKV: PREFETCH NET ROOM WAIT ACTIVE max_s=%g -- a fetch from the remote tier that finds the pinned budget full waits "
                  "for room instead of ending: until an admission (or the sweep) took pins off, its own request is admitted, or %g s "
                  "passed (then it ends no_room, as before); the promoter fetches nothing meanwhile; no wait and no rate is forecast "
                  "(T286)" % (NET_ROOM_MAX_S, NET_ROOM_MAX_S))
        elif NET_ROOM:
            _emit("RLKV: PREFETCH NET ROOM WAIT NOT ACTIVE -- RLKV_PREFETCH_NET_ROOM_WAIT=1 needs the remote preload active "
                  "(RLKV_PREFETCH_NET=1 with RLKV_SCHED_NET_TIER=1); a fetch that finds no pinned room ends, as before (T286)")
        if NET_TAIL_ON:
            _emit("RLKV: PREFETCH NET FIT TAIL ACTIVE -- the chunks of a hit past the number that fits (K) are queued behind every "
                  "first-pass preload of the worker and fetched a chunk at a time while none is queued, the request still waits and "
                  "the pinned budget has room; a tail never waits for room and is not in the backlog the scheduler reads (T288)")
        elif NET_TAIL:
            _emit("RLKV: PREFETCH NET FIT TAIL NOT ACTIVE -- RLKV_PREFETCH_NET_FIT_TAIL=1 needs the remote preload active and its gate in "
                  "fit mode (RLKV_PREFETCH_NET_TWIN_GATE=fit or RLKV_PREFETCH_NET_SELF_GATE=fit); what the gate cuts off is not fetched, "
                  "as before (T288)")
        if READ_BATCH > 0:
            _emit("RLKV: PREFETCH READ BATCHES ACTIVE k=%d stop_at_admission=%d -- a preload is read %d chunk(s) at a time%s (T170)"
                  % (READ_BATCH, int(STOP_AT_ADMISSION), READ_BATCH,
                     "; once its request is admitted it stops before the next batch" if STOP_AT_ADMISSION else ""))
        _start_reporter()
        _installed = True
    else:
        _emit("RLKV: PREFETCH AT ARRIVAL INERT -- nothing was wrapped")
    return bool(wrapped)
