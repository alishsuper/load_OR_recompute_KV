"""T117 -- DECIDE ON THE SCHEDULER SIDE, pricing all five terms from what the running engine measures (2026-09-23).

Design and every line number: docs/notes/t117_design_2026-09-23.md (verified at source on LMCache 0.5.4 / vLLM 0.27.1).
User's two decisions, 09-23: ties go to LOAD LESS; the first run (T118) prices its own request only, the externality is
measured in that run and priced next (T92).

WHERE. vllm_v1_adapter.LMCacheConnectorV1Impl.get_num_new_matched_tokens (line 1359) calls self.lookup_client.lookup(...)
(1428) and THEN reads self.config.min_retrieve_tokens (1457) and sets need_to_allocate / capped_lmcache_tokens /
LoadSpec (1489-1522). Two wraps in the SCHEDULER process:
  * the outer wrap of get_num_new_matched_tokens stashes (adapter, num_computed_tokens) for the inner one and restores
    config.min_retrieve_tokens afterwards;
  * the inner wrap of LMCacheLookupClient.lookup times the round trip, reads the tier split of THIS lookup from the side
    channel, prices the three cuts and returns the cut as the hit count -- LMCache's own chunk-aligned partial-load path then
    loads exactly that prefix. A DECLINE returns the full hit count and raises config.min_retrieve_tokens above it for the
    rest of that one call, so the adapter takes its own below-min branch: "skip retrieve but record hit tokens ... to avoid
    re-storing existing chunks" (1453-1455). That is what makes a scheduler-side decline free of T110's +40 % re-store.
    reqs_status[lookup_id] is set to the returned value so lookup_cache() on a preempted request agrees.
And one wrap of build_connector_meta (1612), which sees every step's scheduled tokens and running set: the engine's realised
prefill cost under its current load, p(g), and B_used, with no new IPC.

In the WORKER process: a wrap of LMCacheEngine.lookup (cache_engine.py 1130) publishes, for each lookup_id, the hit count
and the per-tier chunk split it pinned (lookup_pins[lookup_id] = block_mapping, a {backend_name: keys} dict, 1235) BEFORE
the lookup server sends its 4-byte reply; and wraps of both backends' batched_get_non_blocking (the read path 0.5.4 actually
uses, storage_manager.py 766 -- NOT get_blocking, which T113 wrapped and which never fires) measure each tier's service rate
and bytes per chunk. The finished-load wait comes from the gate in its measure-only mode (RLKV_LMCACHE_GATE_MODE=measure).

The side channel is one JSON file per worker rank under RLKV_SCHED_DIR (/dev/shm), keyed by RLKV_SCHED_KEY (the arm name,
set identically for engine and client by the runner), written atomically, read once per decision; its age is bounded by
RLKV_SCHED_STALE_S. A missing or stale record is COUNTED and falls back to LMCache's own behaviour for that request.

NOTHING HERE REORDERS, DELAYS OR DROPS ANYTHING. It changes one integer for one request at the point LMCache already changes
it. Default off: RLKV_SCHED_RULE unset installs nothing, so every banked arm reproduces.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import collections
import os
import re
import threading
import time

ON = os.environ.get("RLKV_SCHED_RULE", "0") == "1"
KEY = os.environ.get("RLKV_SCHED_KEY", "default")
DIR = os.environ.get("RLKV_SCHED_DIR", "/dev/shm")
STALE_S = float(os.environ.get("RLKV_SCHED_STALE_S", "60"))
TIE_FRAC = float(os.environ.get("RLKV_SCHED_TIE_FRAC", "0.10"))
# T276 (step 21, 11-30): the CPU tier's rate MEASURED. rlkv_fused_copy times every load from CPU memory to the GPU (its
# batched_to_gpu: the queueing and the stream wait); the worker turns each into a tier-C sample (_note_rate), published as r_c_bps,
# so the CPU part is priced at the measured rate (cpu_rate: no faster than the link) instead of the link's 13.47 GB/s -- slide 56's
# logs: 9.3-9.8 GB/s a GPU with the CPU quiet, 0.7-0.8 with the CPU job on. And the SSD part, which reaches the GPU through CPU memory
# too, is charged that stage as well (blocking stages: the times add, A3). Off (default): every arm before T276 unchanged.
CPU_LIVE = os.environ.get("RLKV_SCHED_CPU_LIVE", "0") == "1"
# 12-16 (step 21b): THE CPU TIER'S RATE OF THE LAST LOADS. With CPU_LIVE the published rate was the per-load average (0.9 / 0.1 of the RATES):
# it needs ~10 loads to follow a change, and an average of rates leans to the fast ones. T276's u arms priced the CPU part at 0.71 (CPU
# busy) and 0.55 (CPU and SSD busy) of its measured time; replayed on the same logs, the bytes over the seconds of the loads of the last
# NOW_WINDOW_S -- how RATE_NOW prices the drive (T239) -- give 0.92 and 0.94 and leave the quiet phases at 0.97 and 1.03. With fewer than
# NOW_MIN loads in the window: the last load alone, whatever its age (older loads say less, not more). Only with CPU_LIVE. Off (default): as T276 ran.
CPU_LIVE_NOW = CPU_LIVE and os.environ.get("RLKV_SCHED_CPU_LIVE_NOW", "0") == "1"
STATS_PERIOD_S = float(os.environ.get("RLKV_SCHED_STATS_PERIOD_S", "30"))
CHUNK = int(os.environ.get("RLKV_LMCACHE_CHUNK_TOKENS", "256"))
P_FALLBACK_US = float(os.environ.get("RLKV_LMCACHE_PREFILL_US_PER_TOKEN", "300"))
COIN = float(os.environ.get("RLKV_SCHED_COIN", "0"))          # T136: P(load) per hit; 0 = off (see coin_loads)
# T155 step b (10-12): the probe. A rule that declines every disk hit stops measuring the drive -- its rate and the finished-load wait
# are averages of COMPLETED loads, and nothing completes -- so after a co-tenant's writes stop it stays a never-load arm (T108's trap).
# With PROBE_S > 0, a hit with a disk part that the rule would decline loads its CPU part and ONE disk chunk instead, when the rule's
# last disk sample is older than PROBE_S and no probe went out in the last PROBE_S: one chunk (14 MB on Qwen2.5) costs about 0.36 s
# beside a writer at full speed (T155a: 39 MB/s) and a few ms without. 0 = off (every arm before T155b).
PROBE_S = float(os.environ.get("RLKV_SCHED_PROBE_S", "0"))
_probe = {"last": 0.0}
# T239 (11-10): THE CURRENT RATE. After another job's writes stop, the rule's disk rate stayed at ~250-300 MB/s while the drive delivered
# 500-650: it is an EMA (0.9 / 0.1) fed only by the rule's own reads, and while the rule recomputes its only reads are the probe's ONE
# chunk, whose fixed cost reads as a slow drive whatever the drive does -- so "load does not pay" confirmed itself (Qwen3-8B, the phase
# after the writer: decision 1 alone recomputed the first ~80 requests in both sessions; under E2 in j5 it loaded 0 hits of 126 and the
# phase ran 4.3 s slower than in f5, where a full load came early; ~/rlkv_ops/d2rate/diagnosis.md). With RATE_NOW:
#   * the disk rate the worker publishes is D = bytes / seconds over ALL its drive reads that ended in the last NOW_WINDOW_S (the rule's
#     loads, the probe, and the preloads' reads, which the rule never heard); fewer than NOW_MIN of them: the last read alone while it is
#     younger than NOW_STALE_S; else the EMA as before;
#   * the wait it publishes is the mean of the finished-load waits in the same window (else the last within NOW_STALE_S, else the EMA);
#   * PROBE_BUDGET_MS > 0: the probe reads as many disk chunks as fit that many ms at the published rate (at least one, at most the
#     hit) -- one chunk while the drive is slow, as today; more as soon as a read says it is faster, so the sample outgrows its fixed cost.
# Off (default): every arm before T239 unchanged.
RATE_NOW = os.environ.get("RLKV_SCHED_RATE_NOW", "0") == "1"
NOW_WINDOW_S = float(os.environ.get("RLKV_SCHED_NOW_WINDOW_S", "20") or 20)
NOW_STALE_S = float(os.environ.get("RLKV_SCHED_NOW_STALE_S", "60") or 60)
NOW_MIN = max(1, int(os.environ.get("RLKV_SCHED_NOW_MIN", "2") or 2))
PROBE_BUDGET_MS = float(os.environ.get("RLKV_SCHED_PROBE_BUDGET_MS", "0") or 0)
_now_reads = collections.deque(maxlen=4096)   # worker: (wall time at the read's end, bytes, seconds) of every drive read
_c_loads = collections.deque(maxlen=1024)     # 12-16, CPU_LIVE_NOW: the same of every load from CPU memory to the GPU
# T191 (10-22): the probe PRICED. With PROBE_DUTY = K > 0 the interval between probes is at least K times the expected read of
# one chunk at the held disk rate (bytes_per_chunk / r_s_bps), floored at PROBE_S and capped at PROBE_MAX_S: a probe may take at
# most 1/K of the time it covers. On a quiet drive a chunk reads in ms and nothing changes; on a saturated drive a 128 MB Llama-2
# chunk (seconds, T184: the probing requests 13.5 s against 6.9 s, the engine held meanwhile) spaces the probes out to the cap.
# 0 = the fixed interval (every arm before T191). The model never enters: the bytes per chunk and the measured rate do.
PROBE_DUTY = float(os.environ.get("RLKV_SCHED_PROBE_DUTY", "0"))
PROBE_MAX_S = float(os.environ.get("RLKV_SCHED_PROBE_MAX_S", "300"))
# T192 (10-24): the probe priced from the LAST disk sample. T191 priced the interval from the held disk rate, an EMA (0.9 / 0.1) of
# every disk read; one slow probe under the writer (39 MB/s) moves it by a tenth, so the interval sat at its 15 s floor for most of
# the arm (T191 w0: 15-18 s until request ~380, 73 s at the end, never the 300 s cap) while each probe read at 39 MB/s. With
# PROBE_LAST = 1 the interval is priced from the rate of the worker's LAST disk read instead: after one slow probe the next is 100 x
# 128 MB / 39 MB/s -> the 300 s cap; after one fast read it is back at the floor. Only the probe's spacing changes -- the decision
# still prices loads at the held rate. 0 = T191's pricing (every arm before T192).
PROBE_LAST = os.environ.get("RLKV_SCHED_PROBE_LAST", "0") == "1"
# T194 (10-25): the CPU part counted BEYOND the GPU's prefix. The worker reports h_c / h_s, the hit's chunks resident in CPU memory /
# on disk, over the WHOLE hit from token 0, the CPU chunks taken as its prefix; the cut is applied beyond num_computed, the tokens
# vLLM's GPU prefix cache already holds. So when the GPU holds the CPU chunks (T190, Llama-2 under the trace: 142 of 144 and 132 of
# 134 "CPU part" decisions, gpu = 512 = hC x 256), the "CPU part" the rule loaded was the NEXT chunks, on the SSD -- priced at the
# host link rate (9 ms) and measured by LMCache at 328-382 ms a load, replacing no recompute. With CPU_BEYOND_GPU = 1 the chunks the
# GPU covers come off the CPU count first, then off the disk count, before the three cuts are priced (beyond_gpu()). 0 = every arm
# before T194 (the decision lines carry the raw counts either way; the adjusted ones as hCb / hSb).
CPU_BEYOND_GPU = os.environ.get("RLKV_SCHED_CPU_BEYOND_GPU", "0") == "1"
# T274 (11-28): a chunk counted as in CPU memory only if EVERY rank holds it there. Under tensor parallelism each rank holds half of
# every chunk's KV and loads its own half; the engine's step waits for the slower rank. read_split took ONE rank's counts (the
# smallest hit, the first listed on a tie), so when decision 2 had promoted a hit on one rank only (the other's 2 GB pin budget full,
# or its promotion still reading), the "CPU part" was priced at the link rate (~17 ms) while the other rank read it from the SSD --
# T273's busy phases: lm_ab1 s request 1204, TP0 5.94 s at 38 MB/s, TP1 0.02 s; 3 such loads in s, 8 in v over two sessions. With
# CPU_EVERY_RANK = 1 the CPU count is the smallest over the ranks that published the lookup (each rank's CPU chunks taken as its
# prefix, as _cands assumes) and the rest of the hit's chunks count as on disk: the slower rank's split. The hit (LMCache's minimum)
# and the rates (the same rank as before) are unchanged. 0 = every arm before T274 (the decision lines carry the one-rank counts
# either way; the every-rank ones as hCe / hSe with the ranks counted).
CPU_EVERY_RANK = os.environ.get("RLKV_SCHED_CPU_EVERY_RANK", "0") == "1"
# T277 (12-04) -- KEEP A DECLINE ACROSS REPEAT ASKS. The decline works for ONE get_num_new_matched_tokens call: the lookup returns the
# full hit and min_retrieve_tokens is raised above it so LMCache takes its below-min branch. When vLLM asks again for the same request
# (a long prompt waiting for KV blocks), LMCache 0.5.4 answers from lookup_client.lookup_cache(req_id) and never calls lookup
# (vllm_v1_adapter.py 1398-1431): the deciding wrap does not run, min_retrieve_tokens stays at its default, and the declined hit is
# loaded in full (step 23, lm_tc1vs request 318: one "skip retrieve" line, then "Retrieved 20480" in 39.9 s with the SSD busy; 1-2 a
# chat session, none in slide 56's runs). With KEEP_DECLINE = 1 the outer wrap raises min_retrieve_tokens for a request the rule
# declined; a fresh lookup in that call first puts the original back (so a new decision decides on the real value), and the original
# is restored after the call either way. 0 = every arm before T277 unchanged.
KEEP_DECLINE = os.environ.get("RLKV_SCHED_KEEP_DECLINE", "0") == "1"
# T195 (10-25): a disk read priced as a FIXED COST plus its bytes over the drive's rate. Every LMCache disk read pays a fixed cost
# (T178, Llama-3: a 16 MB one-chunk probe took 72 ms where a whole hit's 203 MB took 139 ms; a fit over the quiet drive's whole loads
# reads 59-63 ms + bytes / 3 GB/s a rank and predicts the probes at 65-69 ms). Taken as bytes / time, a probe reads ~8x slower than
# the drive delivers, so after another job stops writing -- when only probes measure the drive -- the held rate stays at 250-305
# MB/s while LMCache as shipped loads at 4.1-4.3 s a request: the rule recomputes the whole quiet phase (7.1-8.0 s). With
# READ_AFFINE = 1 the worker fits time = t0 + bytes / R over its last AFFINE_N disk reads (least squares; held when the sizes
# span less than AFFINE_MIN_SPAN x, the slope is not positive or t0 is outside [0, READ_T0_MAX]: a window mixing a saturated
# drive's small reads with a quiet drive's large ones fits a large t0 and is rejected), takes each read's rate net of t0, and
# publishes t0; the scheduler adds t0 to an SSD load's price. 0 = every arm before T195 (bytes / time, no fixed cost).
READ_AFFINE = os.environ.get("RLKV_SCHED_READ_AFFINE", "0") == "1"
READ_T0_MAX = float(os.environ.get("RLKV_SCHED_READ_T0_MAX", "0.2"))
# T205 (10-29): the held disk rate FROM THE FIT'S SLOPE. The probe check (results/notes/probe_check_2026-10-29.md): on the Llama-2
# trace the probe's one-chunk reads (~210 ms, mostly fixed cost) sat beside the whole loads in the fit's window, the fit settled on
# t0 = 189-199 ms, and every read's rate taken net of it (a 210 ms probe as a ~20 ms read) pushed the held rate to 7.5-9.3 GB/s a
# rank: the rule loaded twice as many hits whole and the requests behind them paid (T201 +375 / +388 ms from never-load; T204, the
# probe off, +222 / +65). A probe's time is mostly overhead that is not on the whole loads' line, so a line fitted THROUGH the probes
# tilts (replayed 10-29: its slope inflates as well). With READ_SLOPE = 1 (READ_AFFINE on): (1) the fit's window takes reads of two
# chunks or more only -- a probe never shapes the line; (2) the published disk rate is 1 / slope of that line while the fit holds,
# how time grows with bytes across whole loads, which no single short read can inflate; each read's own rate net of t0, as before,
# while no fit holds; (3) a read that takes more than SLOPE_DROP times what the line predicts for its bytes -- another job started
# writing -- drops the slope and empties the window: the per-read rate governs until AFFINE_MIN_N fresh whole loads fit again (the
# window would otherwise keep a quiet drive's loads while the rule, recomputing, adds none). A quiet Llama-3 probe (16 MB, 72 ms
# against a predicted 65) or a trace probe (64 MB a rank, ~205 ms against 120-280) stays well under it; a probe under the writer
# (1.7 s) is 20x over. READ_AFFINE_N is the window (64 before T205; 24 for T205).
# Every read the rule sees is logged as RLKV-READ, slope or not, so the next pricing question is a replay on real reads, not a run.
# 0 = every arm before T205.
READ_SLOPE = os.environ.get("RLKV_SCHED_READ_SLOPE", "0") == "1"
# T206 (10-30): the probe KEYED ON THE DRIVE'S OWN COUNTERS. The recovery replay (results/notes/t205_recovery_replay_2026-10-30.md):
# after another job stops writing, the probe priced from its last read (T192) stays withheld for minutes -- the last reads were the
# saturated drive's -- so the finished-load wait W_S stays frozen at ~2 s and the rule recomputes the quiet quarter (T201, T205: the
# quiet half 1.0 s behind always-load; T195, probing every 15 s flat: 0.45 s). The device itself says when it is busy, for free:
# /proc/diskstats' io_ticks over a one-second window is 98-102 % while the job writes and 13-50 % otherwise (logs/tier_await.csv, T205
# x6). With DEVICE set, a daemon thread in the deciding process samples that every DEV_PERIOD_S and holds a busy flag with hysteresis
# (busy at >= DEV_BUSY, quiet again at <= DEV_QUIET for two samples): while busy no probe goes out (the priced interval is not consulted);
# when the device goes quiet after the rule's last disk sample, one probe goes out at the next eligible hit; otherwise the flat PROBE_S
# cadence. Unset = every arm before T206 unchanged.
DEVICE = os.environ.get("RLKV_SCHED_DEVICE", "")
DEV_BUSY = float(os.environ.get("RLKV_SCHED_DEV_BUSY", "0.80"))
DEV_QUIET = float(os.environ.get("RLKV_SCHED_DEV_QUIET", "0.60"))
DEV_PERIOD_S = float(os.environ.get("RLKV_SCHED_DEV_PERIOD_S", "1.0"))
DEV_LOG_S = 10.0
AFFINE_N = int(os.environ.get("RLKV_SCHED_READ_AFFINE_N", "64"))
AFFINE_MIN_N, AFFINE_MIN_SPAN = 12, 1.5
SLOPE_MIN_KEYS, SLOPE_DROP = 2, 3.0
COIN_SEED = os.environ.get("RLKV_SCHED_COIN_SEED", "136")
# T92 (10-08): the coin's share of loads ALTERNATES by request index in blocks -- "<block>:<p_high>:<p_low>", e.g. "50:0.9:0.1":
# requests 0-49 load with P 0.9, 50-99 with 0.1, 100-149 with 0.9 ... The requests the coin RECOMPUTES then sit among many loads in
# one block and few in the next: their TTFT difference between blocks is what the others' loads cost them, inside one arm.
COIN_BLOCKS = os.environ.get("RLKV_SCHED_COIN_BLOCKS", "")
# T215 (11-02): the OFFLINE-ESTIMATE rule, after Mooncake's Algorithm 1 (the closest named prior rule; the user, 11-02: "put this on
# slide 30"). Mooncake loads when an estimated transfer time is below an estimated prefill time, both from estimates fitted BEFORE the
# run (a bandwidth figure; "a polynomial regression model fitted with offline data" for the prefill); nothing is read at the hit. With
# OFFLINE = 1 the SAME three cuts are priced from constants set before the run -- OFFLINE_P_US for the engine's prefill cost,
# OFFLINE_RS_MBPS for the drive's read rate, OFFLINE_WS_MS for its queue wait (0: Mooncake's transfer estimate has no queue term),
# OFFLINE_T0_MS for a read's fixed cost, OFFLINE_RC_MBPS for the CPU tier (0 = the host link) -- and the measured terms the worker
# publishes are logged beside the decision (mp_us, mrS_mbps, mwaitS_ms, mt0S_ms) but never used. Everything else is the rule's:
# the tier split, the cut sizes, the tie rule. 0 = every arm before T215 unchanged.
OFFLINE = os.environ.get("RLKV_SCHED_OFFLINE", "0") == "1"
OFFLINE_P_US = float(os.environ.get("RLKV_SCHED_OFFLINE_P_US", "0") or 0)
OFFLINE_RS_MBPS = float(os.environ.get("RLKV_SCHED_OFFLINE_RS_MBPS", "0") or 0)
OFFLINE_WS_MS = float(os.environ.get("RLKV_SCHED_OFFLINE_WS_MS", "0") or 0)
OFFLINE_T0_MS = float(os.environ.get("RLKV_SCHED_OFFLINE_T0_MS", "60") or 0)
OFFLINE_RC_MBPS = float(os.environ.get("RLKV_SCHED_OFFLINE_RC_MBPS", "0") or 0)
# T260 (11-16): the CPU fix, two parts, each behind its own switch (unset = every arm before T260 unchanged). T256 (another job
# copying memory on 44 of 48 CPUs, the SSD quiet) found decision 1 0.82 s behind always load, for two reasons:
# (A) FAST_SPLIT -- the rule's own code took a median 21-25 ms a decision on the busy requests (1.4 ms quiet): read_split listed
#     /dev/shm (200+ files) and parsed both ranks' side-channel files (512 lookups, ~38 KB each: 0.85 ms on a quiet CPU), and every
#     worker lookup re-wrote its file before the reply (1.6 ms on a quiet CPU). With FAST_SPLIT the workers keep the last FAST_KEEP
#     lookups (the scheduler reads only the one it just asked for; nothing else reads the file) and the scheduler keeps the list of
#     rank files for FAST_LIST_S, listing again on a miss. The decisions are the same; only their cost changes.
FAST_SPLIT = os.environ.get("RLKV_SCHED_FAST_SPLIT", "0") == "1"
FAST_KEEP = int(os.environ.get("RLKV_SCHED_FAST_KEEP", "32") or 32)
FAST_LIST_S = float(os.environ.get("RLKV_SCHED_FAST_LIST_S", "5") or 5)
# (B) DEVQ -- on the busy requests decision 1 measured the SSD at 374-492 MB/s with a 365-592 ms wait while the drive itself was
#     quiet, priced the busy CPU's slow copies as a slow SSD, and recomputed hits that the policies loading everything loaded
#     (x - e +0.49 s, s - h +1.17 s on the busy requests). The drive's own read latency tells the two apart: in logs/tier_await.csv's
#     30 s windows it was 0.2-0.9 ms a read with the CPU job on (p10-p90; utilisation 0.11-0.36) and 19-30 ms while the other job
#     wrote (utilisation 1.00). With DEVQ the deciding process samples DEVQ_DEV's read latency (/proc/diskstats: ms reading / reads)
#     every DEVQ_PERIOD_S. One window at or above DEVQ_LAT_MS (or, with fewer than DEVQ_MIN_READS reads, utilisation at or above
#     DEVQ_UTIL) makes the drive busy at once; DEVQ_N windows in a row below both make it quiet. While quiet, the SSD part is priced
#     no worse than the quiet drive -- the read rate at least DEVQ_RS_MBPS, the wait at most DEVQ_WS_MS -- and everything else as
#     measured; while busy (and until the first DEVQ_N quiet windows) exactly as before.
DEVQ = os.environ.get("RLKV_SCHED_DEVQ", "0") == "1"
DEVQ_DEV = os.environ.get("RLKV_SCHED_DEVQ_DEV", "")
DEVQ_LAT_MS = float(os.environ.get("RLKV_SCHED_DEVQ_LAT_MS", "5") or 5)
DEVQ_UTIL = float(os.environ.get("RLKV_SCHED_DEVQ_UTIL", "0.80") or 0.8)
DEVQ_MIN_READS = int(os.environ.get("RLKV_SCHED_DEVQ_MIN_READS", "8") or 8)
DEVQ_N = int(os.environ.get("RLKV_SCHED_DEVQ_N", "3") or 3)
DEVQ_PERIOD_S = float(os.environ.get("RLKV_SCHED_DEVQ_PERIOD_S", "1.0") or 1.0)
DEVQ_RS_MBPS = float(os.environ.get("RLKV_SCHED_DEVQ_RS_MBPS", "2198") or 2198)
DEVQ_WS_MS = float(os.environ.get("RLKV_SCHED_DEVQ_WS_MS", "50") or 50)
# T267 (11-18): NO PROBE WHILE THE DRIVE READS BUSY. T266 session 1 (the writer on for the whole busy phase): with the SSD busy the rule
# recomputes, correctly, and sends a probe about every 20 s (PROBE_S = 15) -- 63 probes in the two both-busy phases, ~1 s each at
# 16 MB/s with the engine held, 66 s of a phase 121 s longer than always-recompute's (s - n +3.35 +- 0.67 s there, +0.52 with the SSD
# busy alone). The probe exists to notice that the drive recovered; with DEVQ the drive's own counters say so within three seconds and
# a quiet drive is priced as quiet without any read, so a probe on a busy drive buys nothing. With DEVQ_NOPROBE = 1 (and DEVQ on with
# its device) a due probe is withheld while the flag reads busy; while it reads quiet the probe is as before.
# THE RATE IS HELD meanwhile (devq_hold): without probes the worker's current rate goes stale after NOW_STALE_S and falls back to the
# EMA, which a busy spell's few slow reads barely move (0.9 x 2,198 + 0.1 x 59 MB/s is still four times the break-even) -- the rule
# would send a whole load to the busy drive about once a minute, dearer than the probes it replaced. So while the flag reads busy the
# scheduler keeps the last disk rate and wait it saw FRESH in this busy spell and prices the SSD part no better than that; the first
# reads of a busy spell measure it, the measure stands until the flag reads quiet, and then the quiet pricing of T260 (B) takes over.
# Off: every arm before unchanged.
DEVQ_NOPROBE = os.environ.get("RLKV_SCHED_DEVQ_NOPROBE", "0") == "1"
# T273 (11-26) BUSY ONSET -- in T262 / T265 every busy phase began with one load decided as the writer started: either before the flag
# (sampled every DEVQ_PERIOD_S) flipped, or just after it, priced at a rate the worker measured on the QUIET drive seconds before (fresh
# by NOW_STALE_S, 60 s). That load read at 34-81 MB/s a worker for 5-7 s while the engine's step waited. With DEVQ_ONSET = 1 (and DEVQ on),
# while the flag reads busy and the SSD rate was not measured since the flag turned busy, the SSD part is priced out (DEVQ_ONSET_RS_BPS),
# so the hit is recomputed or cut to its CPU part; a rate measured inside the busy spell prices it as before. Off (default): unchanged.
DEVQ_ONSET = os.environ.get("RLKV_SCHED_DEVQ_ONSET", "0") == "1"
DEVQ_ONSET_RS_BPS = 1.0
KEEP_LOOKUPS = FAST_KEEP if FAST_SPLIT else 512
CPU_NAME, DISK_NAME = "LocalCPUBackend", "LocalDiskBackend"
# T279 (12-05) THE NETWORK TIER (step 29): the KV cache on another machine, reached over a shared link through LMCache's remote
# backend (remote_url lm://..., experiments/network_tier/). With NET_TIER = 1 the remote backend's chunks are counted in the disk
# slot of the per-tier split and its reads are timed into the disk tier's rate, so the rule prices "load over the link" exactly as
# it prices "load from the SSD" (rate, held rate, wait, the three cuts). The busy flag: with NET_DEV set (and DEVQ on) the deciding
# process samples /sys/class/net/<NET_DEV>/statistics (rx and tx bytes) instead of /proc/diskstats: a window whose larger direction
# carries at least NET_UTIL of NET_CAP_GBIT makes the link busy at once; DEVQ_N windows below make it quiet (the DEVQ hysteresis).
# The probe is the existing one (the CPU prefix plus one chunk of the slot, here a remote chunk). Off (default): unchanged.
NET_TIER = os.environ.get("RLKV_SCHED_NET_TIER", "0") == "1"
NET_DEV = os.environ.get("RLKV_SCHED_NET_DEV", "")
NET_CAP_GBIT = float(os.environ.get("RLKV_SCHED_NET_CAP_GBIT", "10") or 10)
NET_UTIL = float(os.environ.get("RLKV_SCHED_NET_UTIL", "0.5") or 0.5)
REMOTE_NAME = "RemoteBackend"            # str(RemoteBackend) in LMCache 0.5.4: its key in the storage manager and in lookup_pins
if NET_TIER and NET_DEV:
    DEVQ_DEV = "net:" + NET_DEV          # the quiet/busy machinery of DEVQ, fed by the link's counters (_devq_sample_once)
# T280 (12-07) THE PATH'S STATE FROM A NETWORK TWIN (step 29, stage 2): when the congestion sits on a link in the MIDDLE of the path,
# NET_DEV's counters carry only our own bytes and the busy flag reads quiet for ever. NET_TWIN = <a state file> (written every second
# by experiments/network_tier/twin_poller.py from NDTwin's REST API: {"t", "ok", "path_util", "path_left_bps", "path_up", ...})
# replaces the SOURCE of that flag, nothing else: a record is busy when path_util >= NET_TWIN_UTIL (or the path is down); busy at
# once, quiet after DEVQ_N quiet records in a row (the same hysteresis, one step per NEW record). A file that is missing, says
# ok = false or is older than NET_TWIN_STALE_S is absent: the flag is then stepped from NET_DEV's counters exactly as without the
# switch, and the window is counted (sched_net_twin_stale) -- a dead twin never freezes the flag. Needs NET_TIER, DEVQ and NET_DEV
# (the fallback source). NET_TWIN_MODE = "flag" (default): only the flag. "rate": also, while the fresh record reads busy and the rule
# has no fresh sample of its own (s_ts older than NOW_STALE_S), the remote part is priced at no more than path_left_bps / 8 / the
# number of GPU workers (each worker fetches its own half; the rates here are per worker). The file is read with one os.stat a
# decision and parsed only when it changed; nothing here can raise into the scheduler. Unset (default): unchanged.
NET_TWIN = os.environ.get("RLKV_SCHED_NET_TWIN", "")
NET_TWIN_STALE_S = float(os.environ.get("RLKV_SCHED_NET_TWIN_STALE_S", "3") or 3)
NET_TWIN_UTIL = float(os.environ.get("RLKV_SCHED_NET_TWIN_UTIL", "0.5") or 0.5)
NET_TWIN_MODE = (os.environ.get("RLKV_SCHED_NET_TWIN_MODE", "flag") or "flag").strip().lower()
NET_TWIN_ON = bool(NET_TWIN) and NET_TIER and DEVQ and bool(NET_DEV) and NET_TWIN_MODE in ("flag", "rate")
NET_TWIN_WORKERS_DEFAULT = 2             # the GPU workers sharing the path when no rank file says how many (this box: TP = 2)
# T289 (12-12) THE SLOWER OF THE TWIN'S VIEW AND THE HOST'S OWN RATE. The twin sees the link and nothing else. With another job on 44 of
# 48 CPU cores (session lm_uc1, docs/notes/network_cpu_busy_phases_2026-12-11.md) a remote read fell from 310-370 MB/s to 57-64 with the
# link free: the twin read quiet, a load was priced at the calibrated 540 MB/s -- 0.44 s predicted, 2.9 measured, where recomputing
# cost 1.2 -- and 179 / 185 of them ran a run. With NET_TWIN_OWN = 1 (needs the twin active and RATE_NOW), while the flag reads quiet the
# remote part is priced at the smaller of that rate and the worker's OWN FRESH RATE: the FASTEST of its remote reads (loads, probes,
# preload chunks) that ended in the last NET_TWIN_OWN_S seconds, at least NOW_MIN of them. The fastest and not the mean (the published
# rate): a worker has one connection, so one read waits behind a store or another read -- slow, and no news of the path -- while a busy
# CPU (or a busy drive behind the cache server) slows every read; and one fast read says at once that it is over. 30 s because the
# link's busy spells of the on-off traffic last 20: a window longer than a spell always holds reads of the free path. Replayed on the
# banked runs (the case in docs/notes/network_twin_and_own_rate_2026-12-12.md): 166 / 174 of the CPU-busy phases' loads changed, every
# one slower than its recompute, and none in the quiet and link-only phases, where the mean would have changed 19-38 a run, wrongly.
# The worker publishes it beside its rates (decision 1) and in its book (decision 2, rlkv_prefetch.net_gate_rate). No fresh own rate:
# exactly as without the switch. Busy flag: exactly as without it. Unset (default): nothing is computed or published.
NET_TWIN_OWN = os.environ.get("RLKV_SCHED_NET_TWIN_OWN", "0") == "1"
NET_TWIN_OWN_S = float(os.environ.get("RLKV_SCHED_NET_TWIN_OWN_WINDOW_S", "30") or 30)
NET_TWIN_OWN_ON = NET_TWIN_OWN and NET_TWIN_ON and RATE_NOW
# T281 (12-08) THE BUSY FLAG FROM THE RULE'S OWN REMOTE LOADS (step 29, stage 3: "the smarter blind rule", the hardest fair baseline
# against the twin). Stage 2's blind arm measured its slow loads (down to ~45 MB/s a worker) and still priced 93 of 107 remote hits at the
# quiet rate and loaded: a slow sample is trusted only while the busy flag reads busy, and its flag came from its own port, which never
# shows the middle link. NET_SELF = 1 derives the flag from the worker's remote reads themselves, as the scheduler sees them in the side
# channel (each new sample: the LAST read's own rate, r_s_last_bps, with its time s_ts): busy after NET_SELF_K new samples in a row
# slower than NET_SELF_FRAC of the quiet path's rate (DEVQ_RS_MBPS); quiet again at once on one sample at or above it. While this flag
# reads busy the rule declines remote hits, so the way back is the existing bounded probe (RLKV_SCHED_PROBE_S: one remote chunk of a hit
# it would decline, when its last sample is older than that) -- which is therefore NOT withheld by DEVQ_NOPROBE in this mode (its
# pricing hold still applies). K defaults to NOW_MIN (2: the reads the current-rate window asks for before it trusts itself -- one slow
# read can be a store in front of it on the connection); FRAC to 0.5, the utilisation at which the port's and the twin's flags turn
# busy (0.5 x 540 = 270 MB/s a worker, just above the ~230 MB/s break-even). Needs NET_TIER and DEVQ; NOT with NET_TWIN (the twin's
# switch set: this one is refused). No port counter is read. Unset (default): unchanged.
# 12-09 (arms c and d: the self flag BESIDE the remote preload, RLKV_PREFETCH_NET=1): a preload's read of a remote chunk reaches
# note_drive_read(sample=True), which stamps the sample's time s_ts. Without more, the flag would be stepped by that new time with the
# rate of the last admission-time load or probe (r_s_last_bps is _note_rate's), so one slow load followed by one preload chunk would
# count as K = 2 slow samples, and while preloads read no probe would ever be owed to clear a busy flag. Under NET_SELF_ON the
# preload's read therefore carries its own rate into r_s_last_bps: it is a sample of the path like a probe (one chunk on the worker's
# connection). Arm b (no preload) never reaches that line; the arms that read the twin are not NET_SELF_ON.
NET_SELF = os.environ.get("RLKV_SCHED_NET_SELF_FLAG", "0") == "1"
NET_SELF_K = max(1, int(os.environ.get("RLKV_SCHED_NET_SELF_K", str(NOW_MIN)) or NOW_MIN))
NET_SELF_FRAC = float(os.environ.get("RLKV_SCHED_NET_SELF_FRAC", "0.5") or 0.5)
NET_SELF_ON = NET_SELF and NET_TIER and DEVQ and not NET_TWIN
# 12-17 BUSY WHEN EITHER SAYS SO (docs/notes/network_twin_or_own_flag_2026-12-17.md). In session lm_wg1 the decisions using the twin (arm
# eo, NET_TWIN_OWN) lost 2.0 s to the decisions without it (arm l, NET_SELF), all of it in the CPU-busy phases: the twin read the link
# free, so the path was priced as quiet at the FASTEST own read of 30 s (median 174 MB/s; the own flag's arm priced 23) and at the quiet
# path's 50 ms of wait (the measured one was 2.4 s), and 93 hits were loaded whole where the other arm loaded 3. NET_EITHER = 1 keeps the
# twin's flag and steps a SECOND flag beside it from the rule's own remote reads, exactly as NET_SELF steps its one (self_step: the same
# K, FRAC and quiet rate): the path is quiet only when BOTH say so. While either reads busy nothing is priced as quiet: the published rate
# and the measured wait stand, as on NET_SELF's busy flag. The own flag is cleared by one fast read -- a load, a preload's chunk or the
# bounded probe, which the twin's busy flag still withholds (no probe into a link the twin shows busy). Decision 2 prices with the
# worker's own fresh rate and falls back to the twin's left bandwidth while its record reads busy (rlkv_prefetch.net_either_gate_rate).
# Needs the twin active and RATE_NOW; refused beside NET_TWIN_OWN (another price for the same case). Unset (default): unchanged.
NET_EITHER = os.environ.get("RLKV_SCHED_NET_TWIN_OR_SELF", "0") == "1"
NET_EITHER_ON = NET_EITHER and NET_TWIN_ON and RATE_NOW and not NET_TWIN_OWN
_own_flag = {"quiet": True, "busy_since": None}      # the second flag; _devq stays the twin's
if NET_SELF_ON:
    DEVQ_DEV = "self:remote"             # the quiet/busy machinery of DEVQ, fed by the rule's own remote reads (self_apply)

_lock = threading.Lock()
stats = {"sched_rule_on": int(ON), "sched_h2d_samples": 0, "sched_decisions": 0, "sched_recompute": 0, "sched_cut_cpu": 0, "sched_load_all": 0,
         "sched_tie": 0, "sched_split_missing": 0, "sched_wait_missing": 0, "sched_rule_us_max": 0, "sched_rule_us": 0,
         "sched_rtt_us": 0, "sched_rtt_us_max": 0, "sched_p_us": 0, "sched_p_step_us": 0, "sched_p_reqs": 0, "sched_p_skipped_loads": 0, "sched_b_used": 0, "sched_steps": 0,
         "sched_published": 0, "term_cpu_reads": 0, "term_cpu_bytes": 0, "term_cpu_us": 0,
         "sched_r_c_mbps": 0, "sched_r_s_mbps": 0, "sched_wait_s_ms": 0,
         "sched_p_small_skipped": 0, "sched_p_sample_last_us": 0, "sched_p_sample_max_us": 0,
         "sched_r_c_fallback": 0,
         "sched_coin_on": int(ON and COIN > 0), "sched_coin_load": 0, "sched_coin_rec": 0,
         "sched_probe": 0,                                       # T155b: one-chunk probes sent (0 unless RLKV_SCHED_PROBE_S > 0)
         "sched_rate_now": int(ON and RATE_NOW), "sched_now_reads": 0, "sched_probe_chunks": 0,   # T239: the current rate; the chunks the probes read
         "sched_probe_held": 0, "sched_probe_iv_s": 0,           # T191: probes the pricing withheld; the last priced interval, s
         "sched_probe_last": 0, "sched_probe_last_mbps": 0,      # T192: pricings from the last disk sample; that sample's rate, MB/s
         "sched_beyond_gpu": 0, "sched_beyond_gpu_cpu_chunks": 0,
         "sched_net_remote_chunks": 0, "sched_net_reads": 0, "sched_net_bytes": 0,   # T279: the network tier's split and reads
         "sched_decline_kept": 0, "sched_decline_relooked": 0,   # T277: repeat asks of a declined request served from the cache / looked up afresh  # T194: decisions whose counts the GPU prefix moved; CPU chunks it removed
         "sched_every_rank": 0, "sched_every_rank_cpu_chunks": 0,  # T274: decisions whose CPU count another rank lowered; CPU chunks moved to disk
         "sched_read_fits": 0, "sched_read_fit_rejects": 0, "sched_read_t0_us": 0,   # T195: accepted / rejected fits; the held fixed cost
         "sched_read_slope_held": 0, "sched_read_slope_mbps": 0, "sched_read_slope_drops": 0,   # T205: reads published at the slope's rate; that rate; slopes dropped by a slow read
         "sched_dev_samples": 0, "sched_dev_busy_samples": 0, "sched_dev_transitions": 0, "sched_dev_util_pct": 0,   # T206: the device sampler
         "sched_split_relist": 0, "sched_devq_samples": 0, "sched_devq_busy_samples": 0, "sched_devq_transitions": 0,       # T260
         "sched_devq_quiet": 0, "sched_devq_busy": 0, "sched_devq_repriced": 0, "sched_devq_lat_us": 0,
         "sched_probe_dev_held": 0, "sched_probe_dev_trig": 0,   # T206: probes withheld while the device was busy; probes sent because it went quiet
         "sched_probe_devq_held": 0,                             # T267: due probes withheld while the drive flag (DEVQ) read busy
         "sched_devq_held": 0,                                   # T267: decisions priced at the busy spell's held rate (the sample was stale)
         "sched_devq_onset": 0,                                  # T273: decisions with the SSD priced out at a busy spell's onset
         "sched_coin_h_load": 0, "sched_coin_h_rec": 0, "sched_coin_l_load": 0, "sched_coin_l_rec": 0,   # T92: per block
         "sched_offline_on": int(ON and OFFLINE), "sched_offline_decisions": 0}   # T215: decisions priced from the offline constants
if NET_SELF:                             # T281: only with the switch set, so the stats line is unchanged without it
    stats.update({"sched_net_self_samples": 0, "sched_net_self_slow": 0, "sched_net_self_streaks": 0, "sched_net_self_flips": 0,
                  "sched_net_self_probes": 0, "sched_net_self_last_mbps": 0})
if NET_TWIN:                             # T280: only with the switch set, so the stats line is unchanged without it
    stats.update({"sched_net_twin_reads": 0, "sched_net_twin_busy": 0, "sched_net_twin_stale": 0, "sched_net_twin_priced": 0,
                  "sched_net_twin_errors": 0})
if NET_EITHER:                           # 12-17: only with the switch set, so the stats line is unchanged without it
    stats.update({"sched_net_either_samples": 0, "sched_net_either_slow": 0, "sched_net_either_flips": 0, "sched_net_either_own_busy": 0,
                  "sched_net_either_probes": 0})
if NET_TWIN_OWN:                         # T289: only with the switch set, so the stats line is unchanged without it
    stats.update({"sched_net_own_checks": 0, "sched_net_own_none": 0, "sched_net_own_used": 0, "sched_net_own_changed": 0,
                  "sched_net_own_last_mbps": 0})
_stash = {"adapter": None, "num_computed": 0, "min_retrieve_saved": None, "arrival": None, "keep_orig": None}
_p = {"last_t": None, "ema_us": None, "ema_step_us": None, "reqs": {}, "n": 0, "step_wall_ema": None, "loaded": {}, "skipped": 0,
      "small": 0, "sample_last_us": None, "sample_max_us": None}
P_LOADED_KEEP = 4096        # request ids the rule chose to load, awaiting their admission; bounded
_declined = {}              # T277: request ids the rule declined (recompute), most recent last; bounded by P_LOADED_KEEP
P_IDLE_GAP_S = 1.0          # a call this long after the previous one is an idle engine, not a long step
# T132 (09-30): a request with fewer tokens to prefill than this is NOT a p sample. T131's Qwen arms: one request with a small
# denominator whose wall spanned a scheduler stall read ~21,000 us/token and moved the EMA 270 -> 2,346 in one step. One chunk.
P_MIN_TOKENS = int(os.environ.get("RLKV_SCHED_P_MIN_TOKENS", "256"))
# T132 (09-30): the CPU tier was priced FREE. In every rule session (T118/T127/T129/T131) the rate wrap never saw a CPU read, so
# r_c_bps stayed 0 and decide() priced the CPU cut at zero load time (Qwen: 202 cpu cuts per arm). The CPU part now moves at no more
# than the host-to-GPU link: the measured rate when there is one, capped at the link, and the link itself when there is none.
# Default = this box's measured pinned H2D ceiling (13.47 GB/s per GPU, PCIe gen4 x8; results/notes/roofline_2026-09-30.md).
H2D_BPS = float(os.environ.get("RLKV_SCHED_H2D_BPS", "13.47e9"))
# T136 (09-30): COIN MODE -- a MEASUREMENT, not a policy. Each hit is loaded whole or recomputed whole by a coin keyed on the
# request, so both paths are observed under the SAME engine state in one arm (no always-load arm flooding its own SSD, T68's
# footprint) and proposition 1's break-even is read from the difference. The rule still prices every hit, and the per-lookup line
# logs what it WOULD have chosen and the priced totals of both sides: the same arm scores the rule and any length-only threshold
# offline (the propensity is known) and checks the model's prices against the measured difference. 0 = off: the rule decides.
_RID = re.compile(r"rlkv\d+")
# T150 (10-09): set by rlkv_prefetch.install_prefetch -- (lookup_id, h_c, h_s) -> a suffix for the decision line (" pf=1" for a
# request whose hit was prefetched into the CPU tier during its wait), counting where the hit sat at admission. None = off.
_pf_note = None
# T170 (10-17): set by rlkv_defer.install_defer -- () -> {field: value} merged into this rank's side-channel record. None = off.
_publish_extra = None


def coin_blocks(spec=None):
    """(block size in requests, P(load) in even blocks, P(load) in odd blocks) or None when the share does not alternate."""
    spec = COIN_BLOCKS if spec is None else spec
    if not spec:
        return None
    b, hi, lo = spec.split(":")
    return int(b), float(hi), float(lo)


def block_of(lookup_id, block):
    """'H' for an even block, 'L' for an odd one, by the client's request index; None when the id carries no index."""
    m = _RID.search(str(lookup_id))
    if not m:
        return None
    return "H" if (int(m.group(0)[4:]) // block) % 2 == 0 else "L"


def coin_loads(lookup_id, p_load=None, seed=None):
    """True = heads = load the whole hit. Keyed on the client's request id (rlkvNNNNNN) when the lookup id carries one, else on the
    lookup id itself: a request re-examined while it waits for blocks gets the SAME side every time (a fresh draw per call would
    let its last retry, not the coin, pick the side), and a request gets the same side in every arm of a session. A new seed
    re-randomises (session 2)."""
    blocks = coin_blocks() if p_load is None else None
    if blocks is not None:
        blk = block_of(lookup_id, blocks[0])
        p_load = blocks[1] if blk == "H" else blocks[2] if blk == "L" else COIN
    p_load = COIN if p_load is None else p_load
    seed = COIN_SEED if seed is None else seed
    m = _RID.search(str(lookup_id))
    key = m.group(0) if m else str(lookup_id)
    h = hashlib.sha256(("%s:%s" % (seed, key)).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2.0 ** 64 < p_load


def _p_observe(scheduler_output, now):
    """p(g) PER REQUEST, T114's definition: the wall from the step that schedules a request's first prefill chunk to the step
    after its last one, over the tokens the GPU prefills for it (its prompt minus what was computed at admission -- the GPU
    prefix and the tokens LMCache loads are both in num_computed_tokens). That is what one request EXPERIENCES under the
    current sharing, the quantity T114 measured (341-427 us/token on Llama-2 at these loads) and the gate's band checks.

    09-24, the live smoke: the step-loop ratio this replaces (step wall / tokens scheduled, times B) mixed DECODE steps --
    ~25 ms for a handful of tokens -- into the average and read 8,642 us/token, so every decision was "load all". Decode
    steps schedule one token per running request and are never a request's prefill, so a per-request wall ignores them.

    A request whose last chunk was scheduled at the previous call completes at THIS call; if the engine idled in between
    (gap > P_IDLE_GAP_S) the last step is priced at the running step-wall EMA rather than the idle time. Preempted or
    finished-early requests are dropped, not measured. Never raises: the caller wraps it, and a broken estimate must never
    break a step."""
    reqs = _p["reqs"]
    last_t = _p["last_t"]
    if last_t is not None:
        gap = now - last_t
        if gap < P_IDLE_GAP_S:
            _p["step_wall_ema"] = gap if _p["step_wall_ema"] is None else 0.9 * _p["step_wall_ema"] + 0.1 * gap
    # 1. requests whose last chunk went out at the previous step finish now
    for rid, r in list(reqs.items()):
        if r["done"] >= r["need"]:
            end = now
            if last_t is not None and now - r["t_last"] > P_IDLE_GAP_S and _p["step_wall_ema"]:
                end = r["t_last"] + _p["step_wall_ema"]
            us = (end - r["t0"]) * 1e6 / max(r["need"], 1)
            _p["ema_us"] = us if _p["ema_us"] is None else 0.9 * _p["ema_us"] + 0.1 * us
            # T132: the per-request sample is kept, so a jump in the estimate is attributable to the request that caused it
            _p["sample_last_us"] = us
            _p["sample_max_us"] = us if _p["sample_max_us"] is None else max(_p["sample_max_us"], us)
            _p["n"] += 1
            del reqs[rid]
    # 2. new requests: what the GPU must prefill for them -- EXCEPT the ones this rule chose to LOAD. 09-24, the smoke's
    #    fifth reading: a loading request's prefill step carries LMCache's load inside it, so its wall priced the load as
    #    compute (624-761 us/token against 358-379 from the histogram on the same cell). p(g) is the GPU's cost per token;
    #    it is read from the requests that recompute or had no hit, which every load-heavy arm still has in numbers.
    loaded = _p["loaded"]
    for nr in getattr(scheduler_output, "scheduled_new_reqs", None) or []:
        rid = getattr(nr, "req_id", None)
        if rid is not None and loaded.pop(rid, False):
            _p["skipped"] += 1
            continue
        toks = getattr(nr, "prompt_token_ids", None)
        if toks is None:
            toks = getattr(nr, "prefill_token_ids", None)
        need = (len(toks) if toks is not None else 0) - int(getattr(nr, "num_computed_tokens", 0) or 0)
        if rid is not None and 0 < need < P_MIN_TOKENS:
            _p["small"] += 1                              # T132: too few tokens to price -- one stall would dominate the sample
            continue
        if rid is not None and need > 0:
            reqs[rid] = {"t0": now, "t_last": now, "need": need, "done": 0}
    # 3. this step's chunks
    for rid, n in (getattr(scheduler_output, "num_scheduled_tokens", None) or {}).items():
        r = reqs.get(rid)
        if r is not None:
            r["done"] += int(n or 0); r["t_last"] = now
    # 4. gone before their prefill completed: not measured
    for attr in ("finished_req_ids", "preempted_req_ids"):
        for rid in (getattr(scheduler_output, attr, None) or ()):
            reqs.pop(rid, None)
    _p["last_t"] = now
_rates = {"C": None, "S": None, "bytes_per_chunk": None}
_rates_ts = {"C": None, "S": None}                             # T155b: when each tier's rate last took a sample (wall clock)
_rates_last = {"S": None}                                      # T192: the rate of the LAST disk read alone, bytes/s (no average)
_s_reads = collections.deque(maxlen=AFFINE_N)                  # T195: (bytes, seconds) of the worker's recent disk reads
_t0 = {"S": 0.0}                                               # T195: the held fixed cost of a disk read, seconds
_slope = {"S": None}                                           # T205: 1 / slope of the held fit, bytes/s; None while the fit is rejected
_lookups = {}                              # worker: lookup_id -> [hits_tok, hC, hS, ts]


def admit_ms(arrival, now=None):
    """T156: ms from a request's arrival (vLLM's wall-clock arrival_time) to now; -1 when unknown or not a past time."""
    try:
        if arrival is None or isinstance(arrival, bool):
            return -1
        dt = (time.time() if now is None else now) - float(arrival)
        return int(dt * 1000) if 0 <= dt < 86400 else -1
    except Exception:  # noqa: BLE001 -- a note must never break a decision
        return -1


def _emit(msg):
    try:
        print(msg, flush=True)
    except (ValueError, OSError):  # T170 (10-18): stdout already closed -- a helper process at start-up, or interpreter exit
        pass


# ------------------------------------------------------------------------------------------------ the arithmetic (pure)
def cpu_rate(r_c_bps, h2d_bps=None):
    """The rate the CPU part is priced at: the measured one capped at the host-to-GPU link, or the link when none was measured.
    Never 0 -- a CPU load is never free (the professors' rule, 09-21)."""
    link = H2D_BPS if h2d_bps is None else h2d_bps
    return min(r_c_bps, link) if r_c_bps else link


def beyond_gpu(h_c, h_s, num_computed, chunk):
    """T194: the hit's CPU / disk chunk counts beyond the prefix the GPU already holds. The worker counts both over the whole hit
    from token 0, the CPU chunks first (the prefix, _cands' own assumption); the GPU's num_computed tokens cover the first
    num_computed // chunk chunks, which come off the CPU count first and, past it, off the disk count. Returns (h_c, h_s)."""
    g = max(0, int(num_computed or 0)) // chunk if chunk else 0
    h_c, h_s = int(h_c or 0), int(h_s or 0)
    c = max(0, h_c - g)
    d = max(0, h_s - max(0, g - h_c))
    return c, d


def offline_terms(p_us, r_c_bps, r_s_bps, wait_s_s, t0_s, consts=None):
    """T215: the terms the offline-estimate rule prices with, and the suffix that logs the measured ones it set aside.
    consts = (p_us, r_s_mbps, wait_ms, t0_ms, r_c_mbps), the constants fitted before the run; r_c 0 = the host link (cpu_rate's default).
    Returns (p_us, r_c_bps, r_s_bps, wait_s_s, t0_s, note)."""
    c = consts or (OFFLINE_P_US, OFFLINE_RS_MBPS, OFFLINE_WS_MS, OFFLINE_T0_MS, OFFLINE_RC_MBPS)
    note = " off=1 mp_us=%d mrS_mbps=%d mwaitS_ms=%d mt0S_ms=%d" % (p_us or 0, (r_s_bps or 0) / 1e6, (wait_s_s or 0) * 1e3, (t0_s or 0) * 1e3)
    return (float(c[0]), float(c[4]) * 1e6, float(c[1]) * 1e6, float(c[2]) / 1e3, float(c[3]) / 1e3, note)


def _cands(hits_beyond, h_c, h_s, chunk, bytes_per_chunk, p_us, r_c_bps, r_s_bps, wait_s_s, h2d_bps=None, t0_s=0.0):
    """The three cuts, priced: [(loaded tokens, class, T_load_s, T_rec_s)] for recompute / the CPU prefix / everything cached."""
    hc_tok = min(hits_beyond, h_c * chunk)
    hs_tok = max(0, min(hits_beyond - hc_tok, h_s * chunk))
    bpt = float(bytes_per_chunk) / chunk if bytes_per_chunk else 0.0
    p = p_us / 1e6
    load_c = (hc_tok * bpt / cpu_rate(r_c_bps, h2d_bps)) if hc_tok else 0.0      # T132: never free
    load_s = ((wait_s_s or 0.0) + (t0_s or 0.0) + hs_tok * bpt / r_s_bps) if (hs_tok and r_s_bps) else 0.0   # T195: + the read's fixed cost
    if CPU_LIVE and load_s:                                                   # T276: the SSD part also crosses CPU memory to the GPU
        load_s += hs_tok * bpt / cpu_rate(r_c_bps, h2d_bps)
    return [
        (0, "recompute", 0.0, p * hits_beyond),
        (hc_tok, "cpu", load_c, p * (hits_beyond - hc_tok)),
        (hc_tok + hs_tok, "all", load_c + load_s, p * (hits_beyond - hc_tok - hs_tok)),
    ]


def side_totals(hits_beyond, h_c, h_s, chunk, bytes_per_chunk, p_us, r_c_bps, r_s_bps, wait_s_s, h2d_bps=None):
    """T136: the model's priced TTFT share of the coin's two sides, (load everything cached, recompute everything), in seconds --
    what the coin arm's measured difference is checked against."""
    if hits_beyond <= 0:
        return 0.0, 0.0
    c = _cands(hits_beyond, h_c, h_s, chunk, bytes_per_chunk, p_us, r_c_bps, r_s_bps, wait_s_s, h2d_bps)
    return c[2][2] + c[2][3], c[0][2] + c[0][3]


def decide(hits_beyond, h_c, h_s, chunk, bytes_per_chunk, p_us, r_c_bps, r_s_bps, wait_s_s, tie_frac=TIE_FRAC, h2d_bps=None, t0_s=0.0):
    """Price the three cuts for the hit beyond the GPU's own match and choose. Returns (cut_tokens, cls, tie, T_load_s, T_rec_s).

    hits_beyond: hit tokens not already computed by vLLM; h_c / h_s: chunks of the hit resident in CPU memory / on disk;
    the CPU-resident chunks are taken as the PREFIX (assumption, logged by the caller); tokens beyond the hit are recomputed
    whichever cut is chosen, so they cancel and are not priced. Ties (within tie_frac of the larger) go to the cut that loads
    FEWER tokens (user, 09-23): a load holds GPU blocks and the fatter tail is the load's."""
    if hits_beyond <= 0:
        return 0, "none", False, 0.0, 0.0
    cands = _cands(hits_beyond, h_c, h_s, chunk, bytes_per_chunk, p_us, r_c_bps, r_s_bps, wait_s_s, h2d_bps, t0_s)
    # a cut that loads nothing new is not a distinct option
    seen, opts = set(), []
    for c in cands:
        if c[0] not in seen:
            seen.add(c[0]); opts.append(c)
    best = min(opts, key=lambda c: (c[2] + c[3], c[0]))            # least total; then fewer loaded tokens
    total_best = best[2] + best[3]
    tie = False
    for c in opts:
        if c is best:
            continue
        tot = c[2] + c[3]
        if abs(tot - total_best) <= tie_frac * max(tot, total_best, 1e-9):
            tie = True
            if c[0] < best[0]:
                best = c; total_best = tot
    return best[0], best[1], tie, best[2], best[3]


# --------------------------------------------------------------------------------------------------- the side channel
def _path(rank):
    return os.path.join(DIR, "rlkv_sched.%s.rank%s.json" % (KEY, rank))


def trim_lookups(d, keep, fast):
    """Worker: keep `d` (lookup_id -> [hits, hC, hS, ts]) at most `keep` long, dropping the oldest. T260 (A) `fast`: in insertion order,
    one pop per extra entry; otherwise as before every T260 arm (sorted by the time stamp)."""
    if fast:
        while len(d) > keep:
            d.pop(next(iter(d)), None)
    elif len(d) > keep:
        for k in sorted(d, key=lambda k: d[k][3])[: len(d) - keep]:
            d.pop(k, None)


def publish(rank):
    """Worker: write this rank's rates and its recent lookups, atomically."""
    rec = {"ts": time.time(), "rank": rank, "r_c_bps": held_rate("C"), "r_s_bps": held_rate("S"),
           "bytes_per_chunk": _rates["bytes_per_chunk"], "wait_s_s": _gate_wait_s(), "s_ts": _rates_ts["S"],
           "r_s_last_bps": _rates_last["S"], "t0_s_s": _t0["S"] if READ_AFFINE else 0.0, "lookups": _lookups}
    if NET_TWIN_OWN_ON:
        rec["own_fast"] = own_fastest()               # T289: the worker's own fresh rate, for the scheduler's price on a quiet flag
    if _publish_extra is not None:
        try:
            rec.update(_publish_extra())              # T170: the worker's unfinished preloads (rlkv_defer), beside the rates
        except Exception:  # noqa: BLE001 -- an extra field must never break the side channel
            pass
    p = _path(rank); tmp = "%s.%d.tmp" % (p, os.getpid())
    with open(tmp, "w") as fh:
        json.dump(rec, fh)
    os.replace(tmp, p)
    with _lock:
        stats["sched_published"] += 1


def every_rank_split(ents):
    """T274: (hits, h_c, h_s) over the ranks' lookup entries ([hits, h_c, h_s, ...] each). The hit is the smallest (LMCache's), its
    chunks the smallest-hit rank's (the first listed on a tie, the rank read_split takes); a chunk counts as in CPU memory only if
    every rank holds it there -- the smallest CPU count, never more than those chunks -- and the rest count as on disk."""
    best = None
    for e in ents:
        if best is None or e[0] < best[0]:
            best = e
    if best is None:
        return None
    t = int(best[1] or 0) + int(best[2] or 0)
    h_c = min(min(int(e[1] or 0) for e in ents), t)
    return int(best[0]), h_c, t - h_c


def read_split(lookup_id, now=None):
    """Scheduler: (hits_tok, h_c, h_s, rates) for this lookup from every fresh rank, taking the minimum hit like LMCache does.
    None when no fresh rank has it. T274 (CPU_EVERY_RANK): h_c / h_s counted on every rank (every_rank_split), the one rank's counts
    kept in rates["one_rank_split"] as (h_c, h_s, ranks) for the decision line."""
    now = time.time() if now is None else now
    for attempt in ((0, 1) if FAST_SPLIT else (1,)):           # T260 (A): the cached list first; on a miss, list once more
        best, rates, ents = None, None, []
        names = _rank_names(now, fresh=bool(attempt))
        if names is None:
            return None
        for n in names:
            p = os.path.join(DIR, n)
            try:
                if now - os.path.getmtime(p) > STALE_S:
                    continue
                with open(p) as fh:
                    rec = json.load(fh)
            except (OSError, ValueError):
                continue
            ent = rec.get("lookups", {}).get(lookup_id)
            if not ent:
                continue
            ents.append(ent)
            if best is None or ent[0] < best[0]:
                best = ent
                rates = {"r_c_bps": rec.get("r_c_bps"), "r_s_bps": rec.get("r_s_bps"),
                         "bytes_per_chunk": rec.get("bytes_per_chunk"), "wait_s_s": rec.get("wait_s_s"), "s_ts": rec.get("s_ts"),
                         "r_s_last_bps": rec.get("r_s_last_bps"), "t0_s_s": rec.get("t0_s_s") or 0.0}
                if NET_TWIN_OWN_ON:                                # T289: the same worker's own fresh rate
                    rates["own_fast"] = rec.get("own_fast")
        if best is not None:
            if CPU_EVERY_RANK:                                     # T274: the CPU part only where every rank holds it
                rates["one_rank_split"] = (best[1], best[2], len(ents))
                return every_rank_split(ents) + (rates,)
            return best[0], best[1], best[2], rates
        if attempt == 0:
            with _lock:
                stats["sched_split_relist"] += 1
    return None


_split_names = {"t": None, "names": None}


def _rank_names(now, fresh=True):
    """The side channel's rank files for this run's key. T260 (A): with FAST_SPLIT the listing is kept for FAST_LIST_S unless `fresh`;
    without it, listed at every call as before. None when the directory cannot be listed."""
    if FAST_SPLIT and not fresh and _split_names["names"] is not None and _split_names["t"] is not None \
            and 0 <= now - _split_names["t"] < FAST_LIST_S:
        return _split_names["names"]
    try:
        names = [n for n in os.listdir(DIR) if n.startswith("rlkv_sched.%s.rank" % KEY) and n.endswith(".json")]
    except OSError:
        return None
    if FAST_SPLIT:
        _split_names["t"] = now; _split_names["names"] = names
    return names


def probe_interval(probe_s, duty, max_s, bytes_per_chunk, r_s_bps):
    """T191: the probe priced -- the interval between probes: probe_s when duty <= 0 or no disk rate is held; otherwise at
    least duty times the expected read of one chunk at the held rate (bytes_per_chunk / r_s_bps), never below probe_s nor
    above max_s."""
    if duty <= 0 or not bytes_per_chunk or not r_s_bps or float(r_s_bps) <= 0:
        return probe_s
    return min(max_s, max(probe_s, duty * float(bytes_per_chunk) / float(r_s_bps)))


def probe_rate(r_s_bps, r_s_last_bps, use_last):
    """T192: the disk rate the probe's interval is priced at -- the last disk read's own rate when use_last and one is held, else
    the held rate (T191's EMA). Returns (rate, used_last)."""
    if use_last and r_s_last_bps and float(r_s_last_bps) > 0:
        return float(r_s_last_bps), True
    return r_s_bps, False


_dev = {"busy": False, "quiet_since": None, "last_util": None, "prev": None, "quiet_run": 0, "started": False, "last_log": 0.0}


def diskstats_io_ticks(text, dev):
    """io_ticks (ms spent doing I/O) for `dev` from /proc/diskstats' text; None when the device is not listed."""
    for line in text.splitlines():
        f = line.split()
        if len(f) >= 13 and f[2] == dev:
            return int(f[12])
    return None


def dev_step(state, io_ticks, now, busy_at=None, quiet_at=None):
    """One sample into the busy flag with hysteresis: util = the share of the window the device spent doing I/O; busy at >= busy_at,
    quiet again after two samples at <= quiet_at. Returns the util (None on the first sample or a counter wrap)."""
    busy_at = DEV_BUSY if busy_at is None else busy_at; quiet_at = DEV_QUIET if quiet_at is None else quiet_at
    prev = state["prev"]; state["prev"] = (io_ticks, now)
    if prev is None or now <= prev[1] or io_ticks < prev[0]:
        return None
    util = min(1.0, (io_ticks - prev[0]) / ((now - prev[1]) * 1000.0))
    state["last_util"] = util
    if state["busy"]:
        if util <= quiet_at:
            state["quiet_run"] += 1
            if state["quiet_run"] >= 2:
                state["busy"] = False; state["quiet_since"] = now; state["quiet_run"] = 0
        else:
            state["quiet_run"] = 0
    elif util >= busy_at:
        state["busy"] = True; state["quiet_run"] = 0
    return util


_devq = {"prev": None, "quiet": False, "run": 0, "lat_ms": None, "util": None, "started": False, "last_log": 0.0, "busy_since": None}
_devq_held = {}                                                  # T267: the busy spell's last fresh disk rate and wait (scheduler side)


def diskstats_reads(text, dev):
    """T260 (B): (reads completed, ms spent reading, io_ticks) for `dev` from /proc/diskstats' text; None when it is not listed."""
    for line in text.splitlines():
        f = line.split()
        if len(f) >= 13 and f[2] == dev:
            return int(f[3]), int(f[6]), int(f[12])
    return None


def devq_step(state, sample, now, lat_ms=None, util_at=None, min_reads=None, n_quiet=None):
    """T260 (B): one (reads, read_ms, io_ticks) sample into the quiet flag. Busy at once on a window whose read latency (ms reading /
    reads) is >= lat_ms or, with fewer than min_reads reads, whose utilisation is >= util_at; quiet after n_quiet windows in a row
    that are neither. Starts busy (measured pricing) until then. Returns (latency_ms or None, util), or None on the first sample or
    a counter that went backwards."""
    lat_ms = DEVQ_LAT_MS if lat_ms is None else lat_ms; util_at = DEVQ_UTIL if util_at is None else util_at
    min_reads = DEVQ_MIN_READS if min_reads is None else min_reads; n_quiet = DEVQ_N if n_quiet is None else n_quiet
    prev = state["prev"]; state["prev"] = (tuple(sample), now)
    if prev is None or now <= prev[1] or any(b < a for a, b in zip(prev[0], sample)):
        return None
    d_reads, d_ms, d_ticks = (b - a for a, b in zip(prev[0], sample))
    util = min(1.0, d_ticks / ((now - prev[1]) * 1000.0))
    lat = (float(d_ms) / d_reads) if d_reads >= max(1, min_reads) else None
    busy = (lat is not None and lat >= lat_ms) or (lat is None and util >= util_at)
    if busy:
        if state["quiet"]:
            state["busy_since"] = now                                # T273: a busy spell starts (quiet -> busy; not the start-up)
        state["quiet"] = False; state["run"] = 0
    else:
        state["run"] += 1
        if state["run"] >= n_quiet:
            state["quiet"] = True
    state["lat_ms"] = lat; state["util"] = util
    return lat, util


def _objs_bytes(objs):
    """T279: the bytes of the memory objects a read returned (a remote backend keeps no dict of sizes). Never raises."""
    n = 0
    try:
        for m in objs or []:
            if m is None:
                continue
            sz = getattr(m, "size", None) if not hasattr(m, "get_size") else m.get_size()
            n += int(sz or 0)
    except Exception:  # noqa: BLE001 -- accounting must never break a read
        return 0
    return n


def net_bytes(iface, root="/sys/class/net"):
    """T279: (rx_bytes, tx_bytes) of iface from sysfs; None when the interface or a counter is missing."""
    try:
        with open(os.path.join(root, iface, "statistics", "rx_bytes")) as fh:
            rx = int(fh.read().strip())
        with open(os.path.join(root, iface, "statistics", "tx_bytes")) as fh:
            tx = int(fh.read().strip())
    except (OSError, ValueError):
        return None
    return rx, tx


def net_step(state, sample, now, util_at=None, cap_gbit=None, n_quiet=None):
    """T279: one (rx_bytes, tx_bytes) sample into the quiet flag, with DEVQ's hysteresis: busy at once on a window whose larger
    direction carried at least util_at of the link (cap_gbit), quiet after n_quiet windows in a row below it. Starts busy until then.
    Returns (None, util) -- no latency on a link -- or None on the first sample or a counter that went backwards."""
    util_at = NET_UTIL if util_at is None else util_at; cap = (NET_CAP_GBIT if cap_gbit is None else cap_gbit) * 1e9 / 8
    n_quiet = DEVQ_N if n_quiet is None else n_quiet
    prev = state["prev"]; state["prev"] = (tuple(sample), now)
    if prev is None or now <= prev[1] or any(b < a for a, b in zip(prev[0], sample)):
        return None
    d = max(b - a for a, b in zip(prev[0], sample))
    util = min(1.0, d / ((now - prev[1]) * cap)) if cap > 0 else 0.0
    if util >= util_at:
        if state["quiet"]:
            state["busy_since"] = now
        state["quiet"] = False; state["run"] = 0
    else:
        state["run"] += 1
        if state["run"] >= n_quiet:
            state["quiet"] = True
    state["lat_ms"] = None; state["util"] = util
    return None, util


_twin = {"key": None, "rec": None, "t": None}                    # T280: the state file's identity, its parsed record, the last record stepped
_twin_lock = threading.Lock()


def twin_busy(rec, util_at=None):
    """T280: does this record read busy? The worst hop at or above util_at of its capacity, or the path not up."""
    util_at = NET_TWIN_UTIL if util_at is None else util_at
    return (rec.get("path_up") is False) or float(rec["path_util"]) >= util_at


def twin_read(path, cache, now, stale_s=None):
    """T280: the twin's record when the state file is there, parses, says ok, carries a number for path_util and is at most stale_s
    old by its own t (or ahead by no more than that); otherwise None. One os.stat a call; the file is parsed only when its identity
    (inode, mtime, size) changed since the last call (`cache`). Raises nothing but what a broken `cache` would."""
    stale_s = NET_TWIN_STALE_S if stale_s is None else stale_s
    try:
        st = os.stat(path)
    except OSError:
        cache["key"] = None; cache["rec"] = None
        return None
    key = (st.st_ino, st.st_mtime_ns, st.st_size)
    if cache.get("key") != key:
        rec = None
        try:
            with open(path) as fh:
                rec = json.load(fh)
            if not (isinstance(rec, dict) and rec.get("ok") is True):
                rec = None
            else:
                rec["t"] = float(rec["t"]); rec["path_util"] = float(rec["path_util"])
                if rec["t"] != rec["t"] or rec["path_util"] != rec["path_util"]:      # NaN
                    rec = None
        except (OSError, ValueError, KeyError, TypeError):
            rec = None
        cache["key"] = key; cache["rec"] = rec
    rec = cache.get("rec")
    if rec is None or abs(now - rec["t"]) > stale_s:
        return None
    return rec


def twin_step(state, rec, util_at=None, n_quiet=None):
    """T280: one NEW record of the twin into the quiet flag, with DEVQ's hysteresis (net_step's): busy at once, quiet after n_quiet
    quiet records in a row. Returns (None, path_util) like net_step."""
    n_quiet = DEVQ_N if n_quiet is None else n_quiet
    if twin_busy(rec, util_at):
        if state["quiet"]:
            state["busy_since"] = rec["t"]
        state["quiet"] = False; state["run"] = 0
    else:
        state["run"] += 1
        if state["run"] >= n_quiet:
            state["quiet"] = True
    state["lat_ms"] = None; state["util"] = float(rec["path_util"])
    return None, state["util"]


def twin_rate(rates, left_bps, n_workers, now, stale_s):
    """T280 (mode "rate"): the remote part priced at no more than the path's left bandwidth shared by the GPU workers
    (left_bps / 8 / n_workers bytes a second a worker, never below 1) -- unless the rule holds a fresh sample of its own (s_ts within
    stale_s with a rate) or the record carries no left bandwidth. Returns (rates, moved?)."""
    s_ts = rates.get("s_ts"); r_s = rates.get("r_s_bps")
    if left_bps is None or (s_ts is not None and r_s and now - float(s_ts) <= stale_s):
        return rates, False
    cap = max(1.0, float(left_bps) / 8.0 / max(1, int(n_workers or 1)))
    new_r = min(float(r_s), cap) if r_s else cap
    return dict(rates, r_s_bps=new_r), new_r != r_s


def twin_workers(now):
    """T280: the GPU workers that share the path = the worker ranks publishing on the side channel for this run's key (each rank
    reads its own half of a chunk, and r_s_bps is one rank's rate); NET_TWIN_WORKERS_DEFAULT when none is listed."""
    try:
        n = len(_rank_names(now, fresh=False) or [])
    except Exception:  # noqa: BLE001
        n = 0
    return n if n >= 1 else NET_TWIN_WORKERS_DEFAULT


def own_fastest(now=None, reads=None, window=None, min_reads=None):
    """T289, worker: [the fastest of the remote reads that ended in the last `window` seconds (bytes / s), the newest one's end] --
    None with fewer than `min_reads` of them. `reads` as _now_reads: (the wall time at a read's end, bytes, seconds), in order."""
    now = time.time() if now is None else now
    window = NET_TWIN_OWN_S if window is None else window
    min_reads = NOW_MIN if min_reads is None else min_reads
    best, newest, n = None, None, 0
    for t, b, s in reversed(list(_now_reads) if reads is None else reads):
        if now - t > window:
            break
        n += 1
        r = b / s
        best = r if best is None or r > best else best
        newest = t if newest is None else newest
    return [best, newest] if n >= min_reads else None


def own_fresh(rec, now, window=None):
    """T289: the own rate of a published record ([bytes / s, the newest read's end]) when that read ended at most `window` seconds
    before `now`; None for a missing, unreadable or older one."""
    window = NET_TWIN_OWN_S if window is None else window
    try:
        bps, ts = float(rec[0]), float(rec[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return bps if bps > 0 and now - ts <= window else None


def _twin_count(key, n=1):
    with _lock:
        stats[key] = stats.get(key, 0) + n


def _twin_apply(now=None):
    """T280: the twin's fresh record or None; a record not yet seen is stepped into the quiet flag (once, whoever reads it first:
    the sampler thread or a decision). Never raises."""
    try:
        now = time.time() if now is None else now
        with _twin_lock:
            rec = twin_read(NET_TWIN, _twin, now)
            if rec is None:
                return None
            new = rec["t"] != _twin["t"]
            if new:
                _twin["t"] = rec["t"]
        if new:
            with _lock:
                was = _devq["quiet"]
                r = twin_step(_devq, rec)
                stats["sched_net_twin_reads"] = stats.get("sched_net_twin_reads", 0) + 1
                if twin_busy(rec):
                    stats["sched_net_twin_busy"] = stats.get("sched_net_twin_busy", 0) + 1
                stats["sched_devq_samples"] += 1
                if not _devq["quiet"]:
                    stats["sched_devq_busy_samples"] += 1
                changed = was != _devq["quiet"]
                if changed:
                    stats["sched_devq_transitions"] += 1
            if changed or now - _devq["last_log"] >= DEV_LOG_S:
                _devq["last_log"] = now
                _emit("RLKV-DEVQ dev=%s lat_ms=- util=%.2f quiet=%d src=twin" % (DEVQ_DEV, r[1], int(_devq["quiet"])))
        return rec
    except Exception:  # noqa: BLE001 -- the twin must never break a decision or the sampler
        try:
            _twin_count("sched_net_twin_errors")
        except Exception:  # noqa: BLE001
            pass
        return None


def self_step(state, s_ts, last_bps, quiet_bps, frac=None, k=None):
    """T281: one sample of the rule's own remote reads into the quiet flag. A sample is NEW when its time s_ts differs from the last one
    stepped. Slow (below frac of the quiet path's rate): the streak grows, and at k in a row the flag turns busy. At or above it: the
    streak ends and the flag reads quiet at once. Returns 'slow', 'fast', or None (no new sample, or nothing to judge it against)."""
    frac = NET_SELF_FRAC if frac is None else frac; k = NET_SELF_K if k is None else k
    if s_ts is None or not last_bps or not quiet_bps or s_ts == state.get("self_ts"):
        return None
    state["self_ts"] = s_ts
    state["util"] = float(last_bps) / float(quiet_bps); state["lat_ms"] = None
    if float(last_bps) < frac * float(quiet_bps):
        state["self_run"] = state.get("self_run", 0) + 1
        if state["self_run"] >= k and state["quiet"]:
            state["quiet"] = False; state["busy_since"] = float(s_ts)
        return "slow"
    state["self_run"] = 0
    state["quiet"] = True
    return "fast"


def self_apply(rates):
    """T281: step the flag from the side channel's newest sample (the chosen rank's last remote read), count it, and say so on a change.
    Never raises into a decision."""
    try:
        with _lock:
            was, run0 = _devq["quiet"], _devq.get("self_run", 0)
            r = self_step(_devq, rates.get("s_ts"), rates.get("r_s_last_bps"), DEVQ_RS_MBPS * 1e6)
            if r is None:
                return None
            stats["sched_net_self_samples"] += 1; stats["sched_net_self_last_mbps"] = int(float(rates.get("r_s_last_bps")) / 1e6)
            stats["sched_devq_samples"] += 1
            if r == "slow":
                stats["sched_net_self_slow"] += 1
                if run0 == 0:
                    stats["sched_net_self_streaks"] += 1
            if not _devq["quiet"]:
                stats["sched_devq_busy_samples"] += 1
            changed = was != _devq["quiet"]
            if changed:
                stats["sched_net_self_flips"] += 1; stats["sched_devq_transitions"] += 1
            util, run = _devq["util"], _devq.get("self_run", 0)
        if changed:
            _emit("RLKV-DEVQ dev=%s lat_ms=- util=%.2f quiet=%d src=self last_mbps=%d run=%d"
                  % (DEVQ_DEV, util, int(_devq["quiet"]), int(float(rates.get("r_s_last_bps")) / 1e6), run))
        return r
    except Exception:  # noqa: BLE001 -- the flag must never break a decision
        return None


def either_apply(rates):
    """12-17: step the rule's own flag (_own_flag) from the side channel's newest sample, beside the twin's -> does it read quiet? Never
    raises into a decision: on an error the flag stands as it was."""
    try:
        with _lock:
            was = _own_flag["quiet"]
            r = self_step(_own_flag, rates.get("s_ts"), rates.get("r_s_last_bps"), DEVQ_RS_MBPS * 1e6)
            if r is not None:
                stats["sched_net_either_samples"] += 1
                if r == "slow":
                    stats["sched_net_either_slow"] += 1
            changed = was != _own_flag["quiet"]
            if changed:
                stats["sched_net_either_flips"] += 1
        if changed:
            _emit("RLKV-DEVQ dev=self:remote lat_ms=- util=%.2f quiet=%d src=either last_mbps=%d run=%d"
                  % (_own_flag["util"], int(_own_flag["quiet"]), int(float(rates.get("r_s_last_bps")) / 1e6), _own_flag.get("self_run", 0)))
    except Exception:  # noqa: BLE001 -- the flag must never break a decision
        pass
    return bool(_own_flag["quiet"])


def devq_rates(rates, rs_mbps=None, ws_ms=None):
    """T260 (B): the published terms with the SSD part priced no worse than the quiet drive -- the read rate at least rs_mbps, the
    wait at most ws_ms (a missing rate becomes rs_mbps; a missing wait stays missing). Returns (new rates, whether anything moved)."""
    rs = (DEVQ_RS_MBPS if rs_mbps is None else rs_mbps) * 1e6; ws = (DEVQ_WS_MS if ws_ms is None else ws_ms) / 1e3
    r_s = rates.get("r_s_bps") or 0; w = rates.get("wait_s_s")
    new_r = max(float(r_s), rs); new_w = None if w is None else min(float(w), ws)
    moved = new_r != r_s or (w is not None and new_w != w)
    return dict(rates, r_s_bps=new_r, wait_s_s=new_w), moved


def dev_probe_due(state, s_ts, now, last, probe_s):
    """T206: with the device sampled -- never while it is busy; at once when it went quiet after the rule's last disk sample (and no
    probe since); otherwise the flat probe_s cadence. Returns (due, why) with why in 'busy', 'quiet', 'stale', ''."""
    if state["busy"]:
        return False, "busy"
    q = state["quiet_since"]
    if q is not None and (s_ts is None or q > float(s_ts)) and last < q:
        return True, "quiet"
    return (True, "stale") if probe_due(s_ts, now, last, probe_s) else (False, "")


def _dev_sample_once(now=None):
    now = time.time() if now is None else now
    try:
        with open("/proc/diskstats") as fh:
            ticks = diskstats_io_ticks(fh.read(), DEVICE)
    except OSError:
        return
    if ticks is None:
        return
    was = _dev["busy"]
    util = dev_step(_dev, ticks, now)
    if util is None:
        return
    with _lock:
        stats["sched_dev_samples"] += 1; stats["sched_dev_util_pct"] = int(util * 100)
        if _dev["busy"]:
            stats["sched_dev_busy_samples"] += 1
        if was != _dev["busy"]:
            stats["sched_dev_transitions"] += 1
    if was != _dev["busy"] or now - _dev["last_log"] >= DEV_LOG_S:
        _dev["last_log"] = now
        _emit("RLKV-DEV dev=%s util=%.2f busy=%d" % (DEVICE, util, int(_dev["busy"])))


def devq_hold(rates, hold, quiet, now, stale_s):
    """T267: while the drive flag reads busy, the SSD part is priced no better than the last FRESH sample of this busy spell.
    `hold` is the scheduler's own dict ({} until a fresh busy sample). Quiet: the hold is dropped, the rates pass. Busy with a fresh
    sample (s_ts within stale_s): it is remembered, the rates pass. Busy with a stale sample and a hold: the held rate caps r_s_bps and
    the held wait floors wait_s_s. Returns (rates, held?)."""
    if quiet:
        hold.clear()
        return rates, False
    s_ts = rates.get("s_ts"); r_s = rates.get("r_s_bps")
    if s_ts is not None and r_s and now - float(s_ts) <= stale_s:
        hold["r_s_bps"] = float(r_s); hold["wait_s_s"] = rates.get("wait_s_s")
        return rates, False
    if not hold.get("r_s_bps"):
        return rates, False
    new_r = min(float(r_s), hold["r_s_bps"]) if r_s else hold["r_s_bps"]
    w, hw = rates.get("wait_s_s"), hold.get("wait_s_s")
    new_w = w if hw is None else (hw if w is None else max(float(w), float(hw)))
    return dict(rates, r_s_bps=new_r, wait_s_s=new_w), (new_r != r_s or new_w != w)


def devq_onset(rates, busy_since, quiet, rs_bps=None):
    """T273: busy, and the SSD rate not measured since the spell began (s_ts missing or before busy_since): the SSD part is priced out.
    Quiet, no spell seen yet (busy_since None: the start-up), or a rate measured inside the spell: the rates pass. Returns (rates, onset?)."""
    if quiet or busy_since is None:
        return rates, False
    s_ts = rates.get("s_ts")
    if s_ts is not None and float(s_ts) >= float(busy_since):
        return rates, False
    return dict(rates, r_s_bps=DEVQ_ONSET_RS_BPS if rs_bps is None else rs_bps), True


def devq_probe_ok(due, noprobe, devq_on, quiet):
    """T267: (send the probe?, withheld by the drive flag?). A due probe is withheld only while NOPROBE and DEVQ are on and the drive
    flag reads busy; a probe that is not due stays not due, and with the switch off or the flag quiet nothing changes."""
    if due and noprobe and devq_on and not quiet:
        return False, True
    return bool(due), False


def probe_due(s_ts, now, last, probe_s):
    """T155b: True when the rule's last disk sample (s_ts; None = never) is older than probe_s AND no probe went out in the last
    probe_s seconds. probe_s <= 0 = never."""
    if probe_s <= 0:
        return False
    stale = s_ts is None or (now - float(s_ts)) > probe_s
    return stale and (now - last) > probe_s


def _gate_wait_s():
    """The finished-load wait EMA from the gate (measure mode), or None when the gate is not installed here. T239, RATE_NOW: the mean
    of the waits of the loads that finished in the current window (else the last within NOW_STALE_S), the EMA only without one."""
    try:
        import rlkv_lmcache_gate as G
        if RATE_NOW:
            w = G.fin_wait_now(NOW_WINDOW_S, NOW_STALE_S)
            if w is not None:
                return w
        return G._fin_wait_s
    except Exception:  # noqa: BLE001
        return None


def affine_fit(samples, min_n=AFFINE_MIN_N, min_span=AFFINE_MIN_SPAN, t0_max=None):
    """T195: least squares time = t0 + bytes / R over (bytes, seconds) samples. Returns (t0, R) or None: fewer than min_n samples,
    sizes spanning less than min_span x, a slope that is not positive, or t0 outside [0, t0_max] (a window mixing a saturated
    drive's small reads with a quiet drive's large ones fits a large t0)."""
    t0_max = READ_T0_MAX if t0_max is None else t0_max
    n = len(samples)
    if n < min_n:
        return None
    xs = [float(b) for b, _ in samples]; ys = [float(d) for _, d in samples]
    if min(xs) <= 0 or max(xs) < min_span * min(xs):
        return None
    mx = sum(xs) / n; my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs); sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 0 or sxy <= 0:
        return None
    slope = sxy / sxx; t0 = my - slope * mx
    if t0 < 0 or t0 > t0_max:
        return None
    return t0, 1.0 / slope


def read_rate(nbytes, dt, t0):
    """T195: one read's rate net of the fixed cost, the fixed cost capped at 90 % of the read."""
    return nbytes / max(dt - min(max(t0, 0.0), 0.9 * dt), 1e-9)


def held_rate(tier):
    """The rate the scheduler is given for a tier: the fit's slope while it holds (T205, disk only), else the per-read average."""
    if tier == "S" and READ_SLOPE and _slope["S"] is not None:
        return _slope["S"]
    if tier == "S" and RATE_NOW:                             # T239: what the drive delivers now, when a recent read says
        d = now_rate()
        if d:
            return d
    if tier == "C" and CPU_LIVE_NOW:                         # 12-16: the loads of the last window, else the last load
        d = now_rate(reads=_c_loads, stale=float("inf"))
        if d:
            return d
    return _rates[tier]


_read_listener = None                      # T239: set by rlkv_prefetch (the rate rule): called (bytes, seconds) for each disk read


def note_drive_read(nbytes, seconds, now=None, sample=True):
    """T239: one drive read of this worker, whoever made it (the rule's load, its probe, a preload). sample: it also counts as a fresh
    disk sample for the probe's clock (a preload's read does: no probe is owed while preloads read the drive)."""
    if nbytes <= 0 or seconds <= 0:
        return
    now = time.time() if now is None else now
    _now_reads.append((now, int(nbytes), float(seconds)))
    stats["sched_now_reads"] += 1
    if sample and RATE_NOW:
        if NET_SELF_ON or NET_EITHER_ON:                     # T281 (12-09): under the self flag a preload's read is a SAMPLE of the path --
            _rates_last["S"] = nbytes / seconds              # its time alone would re-step the flag with the last LOAD's rate
        _rates_ts["S"] = now                                 # the time last: a record published in between carries no new time with the old rate


def now_rate(now=None, reads=None, window=None, stale=None, min_reads=None):
    """T239: D, the drive's delivered rate now (bytes / s): bytes over seconds of the reads that ended within `window`; with fewer than
    `min_reads`, the last read alone while younger than `stale`; else None."""
    now = time.time() if now is None else now
    window = NOW_WINDOW_S if window is None else window
    stale = NOW_STALE_S if stale is None else stale
    min_reads = NOW_MIN if min_reads is None else min_reads
    reads = list(_now_reads) if reads is None else reads
    recent = [(b, s) for t, b, s in reads if now - t <= window]
    if len(recent) >= min_reads:
        return sum(b for b, _s in recent) / sum(s for _b, s in recent)
    if reads and now - reads[-1][0] <= stale:
        return reads[-1][1] / reads[-1][2]
    return None


def probe_chunks(budget_ms, r_s_bps, bytes_per_chunk, h_s):
    """T239: how many disk chunks the probe reads -- as many as fit budget_ms at the published rate, at least one, at most the hit's
    disk chunks; budget 0 (off) or an unknown rate or chunk size: one, as before."""
    if budget_ms <= 0 or not r_s_bps or not bytes_per_chunk or float(bytes_per_chunk) <= 0:
        return 1
    n = int(float(r_s_bps) * (budget_ms / 1e3) / float(bytes_per_chunk))
    return max(1, min(n, int(h_s or 1)))


def _note_rate(tier, nbytes, dt, nkeys):
    if nbytes <= 0 or dt <= 0:
        return
    r = nbytes / dt
    if READ_AFFINE and tier == "S":                          # T195: the fixed cost off each disk read
        if not READ_SLOPE or nkeys >= SLOPE_MIN_KEYS:         # T205: a probe never shapes the line
            _s_reads.append((nbytes, dt))
        fit = affine_fit(list(_s_reads))
        if fit is not None:
            _t0["S"] = fit[0]; stats["sched_read_fits"] += 1; stats["sched_read_t0_us"] = int(fit[0] * 1e6)
            if READ_SLOPE:
                _slope["S"] = fit[1]                          # T205: the line's own rate
        elif len(_s_reads) >= AFFINE_MIN_N:
            stats["sched_read_fit_rejects"] += 1
            _slope["S"] = None                                # T205: no line through this window -- each read speaks for itself again
        r = read_rate(nbytes, dt, _t0["S"])
        if READ_SLOPE and _slope["S"] is not None and dt > SLOPE_DROP * (_t0["S"] + nbytes / _slope["S"]):   # T205: the drive changed under the line
            _slope["S"] = None; _s_reads.clear(); stats["sched_read_slope_drops"] += 1
    _rates[tier] = r if _rates[tier] is None else 0.9 * _rates[tier] + 0.1 * r
    if tier in _rates_last:
        _rates_last[tier] = r                                   # T192: the last read alone, beside the average
    if tier in _rates_ts:
        _rates_ts[tier] = time.time()
    if nkeys:
        bpc = nbytes / nkeys
        _rates["bytes_per_chunk"] = bpc if _rates["bytes_per_chunk"] is None else 0.9 * _rates["bytes_per_chunk"] + 0.1 * bpc
    if tier == "S" and READ_SLOPE and _slope["S"] is not None:
        stats["sched_read_slope_held"] += 1; stats["sched_read_slope_mbps"] = int(_slope["S"] / 1e6)
    stats["sched_r_c_mbps"] = int((held_rate("C") or 0) / 1e6); stats["sched_r_s_mbps"] = int((held_rate("S") or 0) / 1e6)
    # T205: one line per read the rule sees (the probe check could not replay the workers from LMCache's per-request lines)
    _emit("RLKV-READ tier=%s bytes=%d ms=%d keys=%d r_mbps=%d t0_ms=%d held_mbps=%d" % (
        tier, nbytes, dt * 1e3, nkeys, r / 1e6, (_t0["S"] * 1e3) if tier == "S" else 0, (held_rate(tier) or 0) / 1e6))


# ------------------------------------------------------------------------------------------------------- the reporter
def stats_line():
    return "RLKV-SCHED " + " ".join("%s=%s" % (k, v) for k, v in stats.items())


_reporter_started = False


def _start_reporter():
    global _reporter_started
    if _reporter_started or STATS_PERIOD_S <= 0:
        return
    _reporter_started = True

    def loop():
        while True:
            time.sleep(STATS_PERIOD_S)
            with _lock:
                line = stats_line()
            _emit(line)
    threading.Thread(target=loop, name="rlkv-sched-stats", daemon=True).start()
    atexit.register(lambda: _emit(stats_line() + " final=1"))


def _decide_at_lookup(self, real_lookup, token_ids, lookup_id, request_configs=None):
    """The decision, at the lookup, for one request. `self` is the client instance (any class); `real_lookup` its bound lookup."""
    t0 = time.monotonic()
    hits = real_lookup(token_ids, lookup_id, request_configs)
    rtt_us = int((time.monotonic() - t0) * 1e6)
    t1 = time.monotonic()
    adapter = _stash["adapter"]
    if _stash.get("keep_orig") is not None and adapter is not None:   # T277: a fresh lookup decides on the real minimum
        try:
            adapter.config.min_retrieve_tokens = _stash["keep_orig"]
        except Exception:  # noqa: BLE001
            pass
        _stash["keep_orig"] = None
    if hits is None or adapter is None:
        return hits
    num_computed = _stash["num_computed"]
    hits_beyond = int(hits) - num_computed
    L = len(token_ids) if hasattr(token_ids, "__len__") else 0
    decision, ret = "passthrough", hits
    rec = read_split(lookup_id)
    if hits_beyond <= 0:
        decision = "no_hit"
    elif rec is None:
        with _lock:
            stats["sched_split_missing"] += 1
        decision = "split_missing"
    else:
        hits_w, h_c, h_s, rates = rec
        one_rank = rates.pop("one_rank_split", None)               # T274: the one rank's counts, when counted on every rank
        devq_note = ""
        own_rs = None                                              # T289: the quiet price the host's own rate replaced, when it did
        if DEVQ and DEVQ_DEV:                                      # T260 (B): a quiet drive's SSD part is priced as a quiet drive's
            _devq_start()
            twin_rec = _twin_apply() if NET_TWIN_ON else None      # T280: a new record of the twin steps the flag before it is read
            if NET_SELF_ON:                                        # T281: the rule's own newest remote read steps the flag
                self_apply(rates)
            quiet = _devq["quiet"]
            own_busy = NET_EITHER_ON and not either_apply(rates)   # 12-17: the rule's own flag beside the twin's: busy when either says so
            if own_busy and quiet:
                quiet = False
                with _lock:
                    stats["sched_net_either_own_busy"] += 1
            moved = False
            if quiet:
                rates, moved = devq_rates(rates)
            held = False
            if DEVQ_NOPROBE:                                       # T267: a busy drive keeps this busy spell's last fresh measure
                rates, held = devq_hold(rates, _devq_held, quiet, time.time(), NOW_STALE_S)
            onset = False
            if DEVQ_ONSET:                                         # T273: the busy spell's onset, before any rate measured inside it
                rates, onset = devq_onset(rates, _devq.get("busy_since"), quiet)
            devq_note = " devq=%d" % int(quiet) + (" hold=1" if held else "") + (" onset=1" if onset else "")
            if NET_TWIN_ON:                                        # T280: 1 / 0 = the fresh record reads busy / quiet, - = absent
                try:
                    tb = None if twin_rec is None else twin_busy(twin_rec)
                    if NET_TWIN_MODE == "rate" and tb:             # busy, and no fresh sample of our own: no more than the path's left
                        now_t = time.time()
                        rates, priced = twin_rate(rates, twin_rec.get("path_left_bps"), twin_workers(now_t), now_t, NOW_STALE_S)
                        if priced:
                            _twin_count("sched_net_twin_priced")
                    devq_note += " twin=%s" % ("-" if tb is None else int(tb))
                except Exception:  # noqa: BLE001 -- the twin must never break a decision
                    _twin_count("sched_net_twin_errors"); devq_note += " twin=-"
            if NET_EITHER_ON:
                devq_note += " self=%d" % int(own_busy)            # 12-17: 1 = the rule's own flag reads busy
            if NET_TWIN_OWN_ON and quiet and h_s:                  # T289: the slower of the quiet path's rate and the host's own fresh one
                own = own_fresh(rates.get("own_fast"), time.time())
                if own is not None and own < float(rates.get("r_s_bps") or 0):
                    own_rs = float(rates["r_s_bps"]); rates = dict(rates, r_s_bps=own)
                devq_note += " own_mbps=%s" % ("-" if own is None else int(own / 1e6))
                with _lock:
                    stats["sched_net_own_checks"] += 1
                    if own is None:
                        stats["sched_net_own_none"] += 1
                    elif own_rs is not None:
                        stats["sched_net_own_used"] += 1; stats["sched_net_own_last_mbps"] = int(own / 1e6)
            with _lock:
                if onset:
                    stats["sched_devq_onset"] += 1
                stats["sched_devq_quiet" if quiet else "sched_devq_busy"] += 1
                if moved:
                    stats["sched_devq_repriced"] += 1
                if held:
                    stats["sched_devq_held"] += 1
        p_us = _p["ema_us"] or P_FALLBACK_US
        wait_s = rates.get("wait_s_s")
        if wait_s is None:
            with _lock:
                stats["sched_wait_missing"] += 1
            wait_s = 0.0
        # the decision line's hC / hS stay the one rank's raw counts (every reader of them unchanged)
        h_c_raw, h_s_raw = (one_rank[0], one_rank[1]) if one_rank is not None else (h_c, h_s)
        bg = devq_note                                             # T274 (11-28): KEPT under T194 -- it had replaced devq / onset
        if one_rank is not None:                                   # T274: the counts on every rank, and how many ranks published
            bg += " hCe=%d hSe=%d ranks=%d" % (h_c, h_s, one_rank[2])
            if (h_c, h_s) != (h_c_raw, h_s_raw):
                with _lock:
                    stats["sched_every_rank"] += 1; stats["sched_every_rank_cpu_chunks"] += (h_c_raw or 0) - h_c
        if CPU_BEYOND_GPU:                                         # T194: price the cuts on the chunks beyond the GPU's prefix
            h_c_e, h_s_e = h_c, h_s                                # (T274: applied to the every-rank counts when those are on)
            h_c, h_s = beyond_gpu(h_c_e, h_s_e, num_computed, CHUNK)
            bg += " hCb=%d hSb=%d" % (h_c, h_s)
            if (h_c, h_s) != (h_c_e, h_s_e):
                with _lock:
                    stats["sched_beyond_gpu"] += 1; stats["sched_beyond_gpu_cpu_chunks"] += (h_c_e or 0) - h_c
        if h_c and not rates.get("r_c_bps"):
            with _lock:
                stats["sched_r_c_fallback"] += 1                   # T132: the CPU part priced at the link rate, not measured
        t0_s = (rates.get("t0_s_s") or 0.0) if READ_AFFINE else 0.0     # T195: the read's fixed cost, published by the worker
        if READ_AFFINE:
            bg += " t0S_ms=%d" % (t0_s * 1e3)
        if OFFLINE:                                                # T215: the constants decide; the measured terms are logged beside
            p_us, r_c0, r_s0, wait_s, t0_s, off_note = offline_terms(p_us, rates.get("r_c_bps") or 0, rates.get("r_s_bps") or 0, wait_s, t0_s)
            rates = dict(rates, r_c_bps=r_c0, r_s_bps=r_s0)        # a copy: the side-channel record keeps the measured rates
            bg += off_note
            with _lock:
                stats["sched_offline_decisions"] += 1
        cut, cls, tie, t_load, t_rec = decide(hits_beyond, h_c, h_s, CHUNK, rates.get("bytes_per_chunk") or 0,
                                              p_us, rates.get("r_c_bps") or 0, rates.get("r_s_bps") or 0, wait_s, t0_s=t0_s)
        if own_rs is not None:                                     # T289: is it another choice than the quiet price's?
            was = decide(hits_beyond, h_c, h_s, CHUNK, rates.get("bytes_per_chunk") or 0, p_us, rates.get("r_c_bps") or 0, own_rs, wait_s, t0_s=t0_s)[1]
            bg += " own_used=1" + (" own_was=%s" % was if was != cls else "")
            if was != cls:
                with _lock:
                    stats["sched_net_own_changed"] += 1
        decision = cls
        coin = ""
        if COIN > 0:
            # T136: the coin replaces the CHOICE, never the pricing -- the rule's choice and both sides' prices are logged
            would = cls
            pr_all, pr_none = side_totals(hits_beyond, h_c, h_s, CHUNK, rates.get("bytes_per_chunk") or 0, p_us,
                                          rates.get("r_c_bps") or 0, rates.get("r_s_bps") or 0, wait_s)
            heads = coin_loads(lookup_id)
            cls = "all" if heads else "recompute"
            decision = "coin_load" if heads else "coin_rec"
            coin = " would=%s pr_load_ms=%d pr_rec_ms=%d" % (would, pr_all * 1e3, pr_none * 1e3)
            blocks = coin_blocks()
            blk = block_of(lookup_id, blocks[0]) if blocks else None
            if blk:
                coin += " blk=%s" % blk
            with _lock:
                stats["sched_coin_load" if heads else "sched_coin_rec"] += 1
                if blk:
                    stats["sched_coin_%s_%s" % (blk.lower(), "load" if heads else "rec")] += 1
        if PROBE_S > 0 and COIN <= 0 and h_s and cls in ("recompute", "cpu"):
            now_p = time.time()
            iv = PROBE_S
            if DEVICE:                                               # T206: the device says when, not the priced interval
                _dev_start()
                due, why = dev_probe_due(_dev, rates.get("s_ts"), now_p, _probe["last"], PROBE_S)
                with _lock:
                    if why == "busy":
                        stats["sched_probe_dev_held"] += 1
                    elif why == "quiet":
                        stats["sched_probe_dev_trig"] += 1
            else:
                if PROBE_DUTY > 0:                                   # T191: the interval priced from the held disk rate
                    r_pr, used_last = probe_rate(rates.get("r_s_bps") or 0, rates.get("r_s_last_bps"), PROBE_LAST)   # T192: or the last read's
                    iv = probe_interval(PROBE_S, PROBE_DUTY, PROBE_MAX_S, rates.get("bytes_per_chunk") or 0, r_pr or 0)
                    with _lock:
                        stats["sched_probe_iv_s"] = int(iv)
                        if used_last:
                            stats["sched_probe_last"] += 1; stats["sched_probe_last_mbps"] = int(r_pr / 1e6)
                        if probe_due(rates.get("s_ts"), now_p, _probe["last"], PROBE_S) and not probe_due(rates.get("s_ts"), now_p, _probe["last"], iv):
                            stats["sched_probe_held"] += 1
                due = probe_due(rates.get("s_ts"), now_p, _probe["last"], iv)
            due0 = due
            due, held_q = devq_probe_ok(due, DEVQ_NOPROBE, DEVQ and bool(DEVQ_DEV), _devq["quiet"])   # T267: not on a busy drive
            if held_q and NET_SELF_ON:                               # T281: under the self flag the probe is the only way the flag can clear
                due, held_q = due0, False
            if held_q:
                with _lock:
                    stats["sched_probe_devq_held"] += 1
            if due:
                # load the CPU prefix and ONE disk chunk: a fresh disk sample at the cost of one chunk, not a whole hit
                # (T239, PROBE_BUDGET_MS: as many chunks as fit the budget at the published rate -- still one while the drive is slow)
                n_probe = probe_chunks(PROBE_BUDGET_MS, rates.get("r_s_bps") or 0, rates.get("bytes_per_chunk") or 0, h_s)
                cut = min(hits_beyond, ((h_c or 0) + n_probe) * CHUNK); cls = "cpu"; decision = "probe"
                _probe["last"] = now_p
                with _lock:
                    stats["sched_probe"] += 1; stats["sched_probe_chunks"] += n_probe
                    if NET_SELF_ON and not _devq["quiet"]:           # T281: a probe sent to learn whether the path has cleared
                        stats["sched_net_self_probes"] += 1
                    if NET_EITHER_ON and not _own_flag["quiet"]:
                        stats["sched_net_either_probes"] += 1
        with _lock:
            stats["sched_decisions"] += 1
            if tie:
                stats["sched_tie"] += 1
            if KEEP_DECLINE:                                       # T277: remember a decline; a later load decision forgets it
                if cls == "recompute":
                    _declined.pop(lookup_id, None); _declined[lookup_id] = True
                    while len(_declined) > P_LOADED_KEEP:
                        _declined.pop(next(iter(_declined)))
                else:
                    _declined.pop(lookup_id, None)
            if cls in ("all", "cpu"):
                _p["loaded"][lookup_id] = True
                if len(_p["loaded"]) > P_LOADED_KEEP:
                    for k in list(_p["loaded"])[: len(_p["loaded"]) - P_LOADED_KEEP]:
                        _p["loaded"].pop(k, None)
        if cls == "recompute":
            # decline through LMCache's own below-min branch: full hit recorded for save-skip, nothing loaded
            try:
                _stash["min_retrieve_saved"] = adapter.config.min_retrieve_tokens
                adapter.config.min_retrieve_tokens = hits_beyond + 1
            except Exception:  # noqa: BLE001
                pass
            ret = hits
            with _lock:
                stats["sched_recompute"] += 1
        elif cls == "cpu":
            ret = num_computed + (cut // CHUNK) * CHUNK
            with _lock:
                stats["sched_cut_cpu"] += 1
        else:
            ret = hits
            with _lock:
                stats["sched_load_all"] += 1
        coin += bg                                                   # T194: the counts beyond the GPU prefix, when adjusted
        if _pf_note is not None:
            try:
                coin += _pf_note(lookup_id, h_c_raw, h_s_raw)        # T194: the preload's notes keep the worker's raw counts
            except Exception:  # noqa: BLE001 -- a note must never break a decision
                pass
        # T156 (10-12): admit_ms LAST on the line (parsers read rtt_us/rule_us adjacent and the coin's suffix after them): the
        # request's wait from its arrival to this decision, -1 when the request carries no arrival time.
        _emit("RLKV-DEC req=%s L=%d gpu=%d hits=%d hC=%d hS=%d p_us=%d rC_mbps=%d rS_mbps=%d waitS_ms=%d "
              "cut=%d class=%s tie=%d t_load_ms=%d t_rec_ms=%d rtt_us=%d rule_us=%d%s admit_ms=%d"
              % (lookup_id, L, num_computed, hits, h_c_raw, h_s_raw, p_us, (rates.get("r_c_bps") or 0) / 1e6,
                 (rates.get("r_s_bps") or 0) / 1e6, wait_s * 1e3, ret - num_computed, decision, int(tie),
                 t_load * 1e3, t_rec * 1e3, rtt_us, int((time.monotonic() - t1) * 1e6), coin, admit_ms(_stash.get("arrival"))))
    try:
        if hasattr(self, "reqs_status"):
            self.reqs_status[lookup_id] = ret
    except Exception:  # noqa: BLE001
        pass
    rule_us = int((time.monotonic() - t1) * 1e6)
    with _lock:
        stats["sched_rtt_us"] += rtt_us; stats["sched_rtt_us_max"] = max(stats["sched_rtt_us_max"], rtt_us)
        stats["sched_rule_us"] += rule_us; stats["sched_rule_us_max"] = max(stats["sched_rule_us_max"], rule_us)
    return ret


# ------------------------------------------------------------------------------------------------------------ install
def install_admit_log() -> bool:
    """T158 (10-13): ACCOUNTING ONLY. Each admission attempt prints the request's wait in line up to that attempt:
        RLKV-ADMIT req=<request id> admit_ms=<ms>      (-1 when the request carries no arrival time)
    and returns LMCache's own answer unchanged -- nothing here decides, loads or declines. For arms that do not run the rule (the
    GPU-hit cells: never-load, the coin in the prompt), so their TTFT can be read after the wait as T156 read the CPU term. Where
    the rule is installed its decision line already ends in admit_ms, and this does not install (no double wrap)."""
    try:
        from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as Impl
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: ADMIT LOG install FAILED (%r) -- no admit_ms lines in this arm" % (exc,))
        return False
    if Impl.__dict__.get("_rlkv_sched", False):
        _emit("RLKV: ADMIT LOG not installed: the rule is, and its decision line already carries admit_ms")
        return False
    if Impl.__dict__.get("_rlkv_admit", False):
        return True
    real = Impl.get_num_new_matched_tokens

    def get_num_new_matched_tokens(self, request, num_computed_tokens):
        try:
            return real(self, request, num_computed_tokens)
        finally:
            try:
                _emit("RLKV-ADMIT req=%s admit_ms=%d" % (getattr(request, "request_id", "?"),
                                                           admit_ms(getattr(request, "arrival_time", None))))
            except Exception:  # noqa: BLE001 -- a note must never break an admission
                pass

    Impl.get_num_new_matched_tokens = get_num_new_matched_tokens
    Impl._rlkv_admit = True
    _emit("RLKV: ADMIT LOG ACTIVE -- accounting only: each admission attempt prints the request's wait in line (admit_ms); "
          "nothing decides (T158)")
    return True


def _dev_start():
    """The sampler thread, started once in the process that decides (not in every worker). It sits with the reporter: the only
    sleeps in this module are on these two daemon threads, never on a request path (tests/test_sched_rule.py, the safety property)."""
    if not DEVICE or _dev["started"]:
        return
    _dev["started"] = True

    def loop():
        while True:
            _dev_sample_once()
            time.sleep(DEV_PERIOD_S)
    threading.Thread(target=loop, name="rlkv-sched-dev", daemon=True).start()


def _devq_sample_once(now=None):
    """T260 (B): one sample of DEVQ_DEV into the quiet flag; a line on every change and every DEV_LOG_S."""
    now = time.time() if now is None else now
    if DEVQ_DEV.startswith("self:"):                                # T281: the flag is stepped at the decisions, from the rule's own reads
        return
    net = DEVQ_DEV.startswith("net:")                               # T279: the link's counters instead of the drive's
    try:
        if net:
            s = net_bytes(DEVQ_DEV[4:])
        else:
            with open("/proc/diskstats") as fh:
                s = diskstats_reads(fh.read(), DEVQ_DEV)
    except OSError:
        return
    if net and NET_TWIN_ON:                                         # T280: the twin is the flag's source while its record is fresh
        if _twin_apply(now) is not None:
            if s is not None:
                with _lock:
                    _devq["prev"] = (tuple(s), now)                 # the counters' window stays current for a fallback
            return
        _twin_count("sched_net_twin_stale")                         # absent / not ok / stale: this window comes from the counters
    if s is None:
        return
    with _lock:
        was = _devq["quiet"]
        r = net_step(_devq, s, now) if net else devq_step(_devq, s, now)
        if r is None:
            return
        stats["sched_devq_samples"] += 1
        if not _devq["quiet"]:
            stats["sched_devq_busy_samples"] += 1
        if r[0] is not None:
            stats["sched_devq_lat_us"] = int(r[0] * 1000)
        changed = was != _devq["quiet"]
        if changed:
            stats["sched_devq_transitions"] += 1
    if changed or now - _devq["last_log"] >= DEV_LOG_S:
        _devq["last_log"] = now
        _emit("RLKV-DEVQ dev=%s lat_ms=%s util=%.2f quiet=%d" % (DEVQ_DEV, "-" if r[0] is None else "%.2f" % r[0], r[1], int(_devq["quiet"])))


def _devq_start():
    """T260 (B): the drive's sampler, started once in the process that decides, on its own daemon thread (the safety property: the
    only sleeps in this module are on daemon threads, never on a request path)."""
    if not DEVQ or not DEVQ_DEV or _devq["started"]:
        return
    _devq["started"] = True
    if DEVQ_DEV.startswith("self:"):                                # T281: nothing to sample -- no thread
        return

    def loop():
        while True:
            _devq_sample_once()
            time.sleep(DEVQ_PERIOD_S)
    threading.Thread(target=loop, name="rlkv-sched-devq", daemon=True).start()


def note_h2d_load(nbytes, launch_s, sync_s, nchunks):
    """T276: one timed load from CPU memory to the GPU (queueing + the stream wait) -> a tier-C rate sample. Never raises."""
    try:
        with _lock:
            if CPU_LIVE_NOW and nbytes > 0 and launch_s + sync_s > 0:
                _c_loads.append((time.time(), int(nbytes), float(launch_s + sync_s)))
            _note_rate("C", nbytes, launch_s + sync_s, nchunks)
            stats["sched_h2d_samples"] += 1
    except Exception:  # noqa: BLE001 -- a rate sample must never break a load
        pass


def install_sched_rule() -> bool:
    """Wrap what this process has. Returns True if anything was wrapped. Never raises into the host."""
    if not ON:
        return False
    wrapped = []

    # ---- worker: the split per lookup, published before the reply
    try:
        from lmcache.v1.cache_engine import LMCacheEngine
        if not LMCacheEngine.__dict__.get("_rlkv_sched", False):
            real_lookup = LMCacheEngine.lookup

            def lookup(self, *a, **kw):
                hits = real_lookup(self, *a, **kw)
                lid = kw.get("lookup_id")
                if lid is None and len(a) >= 5:
                    lid = a[4]
                try:
                    mapping = getattr(self, "lookup_pins", {}).get(lid) or {}
                    h_c = len(mapping.get(CPU_NAME, []) or []); h_s = len(mapping.get(DISK_NAME, []) or [])
                    if NET_TIER:                                     # T279: the remote chunks ride in the disk slot
                        h_r = len(mapping.get(REMOTE_NAME, []) or []); h_s += h_r
                        if h_r:
                            with _lock:
                                stats["sched_net_remote_chunks"] += h_r
                    with _lock:
                        if FAST_SPLIT:                               # T260 (A): a request looked up again becomes the newest entry,
                            _lookups.pop(lid, None)                  # so the trim never drops the one the scheduler is about to read
                        _lookups[lid] = [int(hits or 0), h_c, h_s, time.time()]
                        trim_lookups(_lookups, KEEP_LOOKUPS, FAST_SPLIT)
                    publish(_rank())
                except Exception as exc:  # noqa: BLE001 -- publishing must never break a lookup
                    _emit("RLKV-SCHED publish failed: %r" % (exc,))
                return hits
            LMCacheEngine.lookup = lookup
            LMCacheEngine._rlkv_sched = True
            wrapped.append("LMCacheEngine.lookup")
    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: SCHED RULE could not wrap the worker lookup (%r) -- no split will be published here" % (exc,))

    # ---- worker: T276, the CPU tier's rate from rlkv_fused_copy's timer of every load from CPU memory to the GPU
    if CPU_LIVE:
        try:
            import rlkv_fused_copy as _fc
            _fc.h2d_listener = note_h2d_load
            wrapped.append("rlkv_fused_copy.h2d_listener")
        except Exception as exc:  # noqa: BLE001
            _emit("RLKV: SCHED CPU LIVE could not set the H2D listener (%r) -- the CPU part stays at the link's rate" % (exc,))

    # ---- worker: each tier's service rate on the read path 0.5.4 actually uses
    _tiers = [(CPU_NAME, "C", "lmcache.v1.storage_backend.local_cpu_backend"),
              (DISK_NAME, "S", "lmcache.v1.storage_backend.local_disk_backend")]
    if NET_TIER:                                                     # T279: the remote backend's reads price the disk slot
        _tiers.append((REMOTE_NAME, "S", "lmcache.v1.storage_backend.remote_backend"))
    for name, tier, mod in _tiers:
        try:
            cls = getattr(__import__(mod, fromlist=[name]), name)
            if cls.__dict__.get("_rlkv_sched_rate", False):
                continue
            # 09-24, the live smoke: LMCacheEngine.retrieve -> storage_manager.batched_get -> backend.batched_get_blocking(keys),
            # the SYNC batched read (storage_manager.py 492). Only the async batched_get_non_blocking was wrapped before, which
            # retrieve never takes, so the rates stayed None and every decision took the cold-fetch escape. Both are wrapped now;
            # tests/test_sched_rule.py pins the method batched_get actually calls against the installed LMCache.
            def _bytes(self, keys):
                n = 0
                try:
                    d = getattr(self, "dict", None) or {}
                    for k in keys:
                        m = d.get(k)
                        if m is None:
                            continue
                        sz = getattr(m, "size", None)
                        if sz is None and hasattr(m, "get_size"):
                            sz = m.get_size()
                        n += int(sz or 0)
                except Exception:  # noqa: BLE001 -- accounting must never break a read
                    n = 0
                return n

            def _record(self, keys, dt, tier=tier, result=None, remote=(name == REMOTE_NAME)):
                n = _objs_bytes(result) if remote else _bytes(self, keys)   # T279: a remote backend has no dict; its objects say
                if remote:
                    with _lock:
                        stats["sched_net_reads"] += len(keys); stats["sched_net_bytes"] += n
                if tier == "S":
                    note_drive_read(n, dt, sample=False)            # T239: the current rate (the sample's clock is _note_rate's)
                if tier == "S" and _read_listener is not None:      # T239: decision 2's throughput rule hears every drive read
                    try:
                        _read_listener(n, dt)
                    except Exception:  # noqa: BLE001 -- a listener must never break a read
                        pass
                with _lock:
                    _note_rate(tier, n, dt, len(keys))
                    if tier == "C":
                        stats["term_cpu_reads"] += len(keys); stats["term_cpu_bytes"] += n
                        stats["term_cpu_us"] += int(dt * 1e6)

            real_get = getattr(cls, "batched_get_non_blocking", None)
            if real_get is not None:
                def _mk(real, rec=_record):          # bound per iteration: a free variable would see the LAST tier's recorder
                    async def batched_get_non_blocking(self, lookup_id, keys, *a, **kw):
                        t0 = time.monotonic(); res = None
                        try:
                            res = await real(self, lookup_id, keys, *a, **kw)
                            return res
                        finally:
                            rec(self, keys, time.monotonic() - t0, result=res)
                    return batched_get_non_blocking
                setattr(cls, "batched_get_non_blocking", _mk(real_get))
                wrapped.append("%s.batched_get_non_blocking" % name)
            real_get_b = getattr(cls, "batched_get_blocking", None)
            if real_get_b is not None:
                def _mkb(real, rec=_record):
                    def batched_get_blocking(self, keys, *a, **kw):
                        t0 = time.monotonic(); res = None
                        try:
                            res = real(self, keys, *a, **kw)
                            return res
                        finally:
                            rec(self, keys, time.monotonic() - t0, result=res)
                    return batched_get_blocking
                setattr(cls, "batched_get_blocking", _mkb(real_get_b))
                wrapped.append("%s.batched_get_blocking" % name)
            cls._rlkv_sched_rate = True
        except Exception as exc:  # noqa: BLE001
            _emit("RLKV: SCHED RULE could not wrap %s reads (%r)" % (name, exc))

    # ---- scheduler: the decision, at the lookup, with the stash from the outer wrap
    try:
        from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as Impl
        if not Impl.__dict__.get("_rlkv_sched", False):
            real_gnnmt = Impl.get_num_new_matched_tokens
            real_bcm = Impl.build_connector_meta

            def get_num_new_matched_tokens(self, request, num_computed_tokens):
                _stash["adapter"] = self; _stash["num_computed"] = int(num_computed_tokens or 0)
                _stash["min_retrieve_saved"] = None
                # T156 (10-12): the request's arrival (vLLM sets it from time.time() at the API front end), so the decision line
                # can carry the wait in line up to THIS decision -- TTFT minus it is the time the chosen path itself took.
                _stash["arrival"] = getattr(request, "arrival_time", None)
                kept = None                                          # T277: a declined request asked again keeps its decline
                _stash["keep_orig"] = None
                if KEEP_DECLINE:
                    rid = getattr(request, "request_id", None)
                    if rid is not None and rid in _declined:
                        try:
                            kept = self.config.min_retrieve_tokens
                            self.config.min_retrieve_tokens = int(getattr(request, "num_tokens", 0) or 0) + 1
                            _stash["keep_orig"] = kept
                        except Exception:  # noqa: BLE001 -- keeping a decline must never break the scheduler
                            kept = None
                # The deciding lookup is set on the client INSTANCE for this one call, whatever its class: LMCache's factory
                # may hand the adapter a wrapper client (HitLimit, ChunkStatistics), and a class-level wrap on one client
                # type would be bypassed by all the others. Restored in finally, so nothing leaks across requests.
                client = getattr(self, "lookup_client", None)
                real_lookup = getattr(client, "lookup", None) if client is not None else None
                installed = False
                if real_lookup is not None and not getattr(real_lookup, "_rlkv_deciding", False):
                    def deciding(token_ids, lookup_id, request_configs=None, _real=real_lookup, _client=client):
                        return _decide_at_lookup(_client, _real, token_ids, lookup_id, request_configs)
                    deciding._rlkv_deciding = True
                    try:
                        client.lookup = deciding; installed = True
                    except Exception:  # noqa: BLE001 -- a client that refuses the attribute keeps LMCache's own lookup
                        installed = False
                try:
                    return real_gnnmt(self, request, num_computed_tokens)
                finally:
                    if installed:
                        try:
                            del client.lookup
                        except Exception:  # noqa: BLE001
                            client.lookup = real_lookup
                    if _stash["min_retrieve_saved"] is not None:
                        try:
                            self.config.min_retrieve_tokens = _stash["min_retrieve_saved"]
                        except Exception:  # noqa: BLE001
                            pass
                        _stash["min_retrieve_saved"] = None
                    if kept is not None:                             # T277: the original back, whichever path the call took
                        served = _stash.get("keep_orig") is not None   # still set: the inner never ran -> answered from the cache
                        try:
                            self.config.min_retrieve_tokens = kept
                        except Exception:  # noqa: BLE001
                            pass
                        _stash["keep_orig"] = None
                        with _lock:
                            stats["sched_decline_kept" if served else "sched_decline_relooked"] += 1
                        if served:
                            _emit("RLKV-KEEP req=%s -- a declined request asked again, answered from LMCache's lookup cache: kept "
                                  "declined (T277)" % getattr(request, "request_id", "?"))
                    _stash["adapter"] = None
                    _stash["arrival"] = None

            def build_connector_meta(self, scheduler_output):
                try:
                    now = time.monotonic()
                    tot = int(getattr(scheduler_output, "total_num_scheduled_tokens", 0) or 0)
                    new = list(getattr(scheduler_output, "scheduled_new_reqs", []) or [])
                    cached = getattr(scheduler_output, "scheduled_cached_reqs", None)
                    b_used = len(new) + len(getattr(cached, "req_ids", []) or [])
                    last_t = _p["last_t"]
                    if last_t is not None and tot > 0 and new:
                        # the raw step ratio is kept as a NOTE (sched_p_step_us); it is not what prices a decision
                        step_us = (now - last_t) * 1e6 / tot
                        _p["ema_step_us"] = step_us if _p["ema_step_us"] is None else 0.9 * _p["ema_step_us"] + 0.1 * step_us
                    _p_observe(scheduler_output, now)                          # p(g) per request -- the price
                    with _lock:
                        if _p["ema_us"] is not None:
                            stats["sched_p_us"] = int(_p["ema_us"])
                        if _p["ema_step_us"] is not None:
                            stats["sched_p_step_us"] = int(_p["ema_step_us"])
                        stats["sched_p_reqs"] = _p["n"]; stats["sched_p_skipped_loads"] = _p["skipped"]
                        stats["sched_p_small_skipped"] = _p["small"]                                 # T132
                        if _p["sample_last_us"] is not None:
                            stats["sched_p_sample_last_us"] = int(_p["sample_last_us"])
                            stats["sched_p_sample_max_us"] = int(_p["sample_max_us"])
                        stats["sched_b_used"] = b_used; stats["sched_steps"] += 1
                except Exception:  # noqa: BLE001 -- estimating must never break a step
                    pass
                return real_bcm(self, scheduler_output)

            Impl.get_num_new_matched_tokens = get_num_new_matched_tokens
            Impl.build_connector_meta = build_connector_meta
            Impl._rlkv_sched = True
            wrapped.append("LMCacheConnectorV1Impl.get_num_new_matched_tokens (the deciding lookup on the client instance per call) + build_connector_meta")

    except Exception as exc:  # noqa: BLE001
        _emit("RLKV: SCHED RULE could not wrap the scheduler side (%r) -- the decision stays LMCache's own" % (exc,))

    if wrapped and CPU_LIVE:                                                  # T276
        _emit("RLKV: SCHED CPU LIVE ACTIVE -- the CPU part is priced at the measured rate of loads from CPU memory to the GPU (rlkv_fused_copy's timer, published as r_c_bps; no faster than the link), and the SSD part is charged that stage too (T276)")
    if wrapped and CPU_LIVE_NOW:                                              # 12-16, step 21b
        _emit("RLKV: SCHED CPU LIVE NOW ACTIVE window_s=%g min_loads=%d -- the CPU tier's rate is the bytes over the seconds of the loads of the "
              "last %g s, the last load alone with fewer; not the per-load average" % (NOW_WINDOW_S, NOW_MIN, NOW_WINDOW_S))
    if wrapped and RATE_NOW:
        _emit("RLKV: SCHED CURRENT RATE ACTIVE window_s=%g stale_s=%g min_reads=%d probe_budget_ms=%g -- the disk rate the rule prices at is "
              "the bytes over the seconds of every drive read of the worker in the last %g s (its loads, its probe, the preloads' reads); the "
              "wait is the mean of the loads finished in the same window; the probe reads as many chunks as fit the budget at that rate "
              "(T239)" % (NOW_WINDOW_S, NOW_STALE_S, NOW_MIN, PROBE_BUDGET_MS, NOW_WINDOW_S))
    if wrapped and PROBE_S > 0 and COIN <= 0:
        _emit("RLKV: SCHED PROBE ACTIVE probe_s=%g -- a disk hit the rule would decline loads one disk chunk when its last disk "
              "sample is older than that (T155b)" % PROBE_S)
    if wrapped and PROBE_S > 0 and COIN <= 0 and PROBE_DUTY > 0:
        _emit("RLKV: SCHED PROBE PRICED duty=%g max_s=%g -- the interval between probes is at least duty times the expected read of "
              "one chunk at the held disk rate, capped; a probe may take at most 1/duty of the time it covers (T191)" % (PROBE_DUTY, PROBE_MAX_S))
    if wrapped and PROBE_S > 0 and COIN <= 0 and PROBE_DUTY > 0 and PROBE_LAST:
        _emit("RLKV: SCHED PROBE PRICED FROM THE LAST READ -- the probe's interval is priced at the rate of the worker's LAST disk "
              "read, not the held average: one slow probe spaces the next to the cap, one fast read brings it back (T192)")
    if wrapped and READ_AFFINE:
        _emit("RLKV: SCHED READ PRICED AS A FIXED COST PLUS BYTES t0_max=%g -- each disk read's rate net of a fitted fixed cost "
              "(time = t0 + bytes / R over the last %d reads), the fixed cost added to an SSD load's price (T195)" % (READ_T0_MAX, AFFINE_N))
    if wrapped and PROBE_S > 0 and COIN <= 0 and DEVICE:
        _emit("RLKV: SCHED PROBE KEYED ON THE DEVICE dev=%s busy>=%.2f quiet<=%.2f period=%gs -- no probe while the drive is busy, one at "
              "once when it goes quiet after the last sample, the flat %g s cadence otherwise; the priced interval is not consulted (T206)"
              % (DEVICE, DEV_BUSY, DEV_QUIET, DEV_PERIOD_S, PROBE_S))
    if wrapped and READ_AFFINE and READ_SLOPE:
        _emit("RLKV: SCHED READ RATE FROM THE FIT'S SLOPE n=%d -- the line fitted over whole loads only (>= %d chunks); the published "
              "disk rate is 1 / its slope while the fit holds, each read's own rate net of the fixed cost otherwise; a read over %.1fx the "
              "line's prediction drops the slope; every read logged as RLKV-READ (T205)" % (AFFINE_N, SLOPE_MIN_KEYS, SLOPE_DROP))
    if wrapped and CPU_BEYOND_GPU:
        _emit("RLKV: SCHED CPU PART COUNTED BEYOND THE GPU PREFIX -- the chunks vLLM's GPU prefix cache already holds come off the "
              "CPU count, then the disk count, before the cuts are priced: a CPU part the GPU covers is no CPU part (T194)")
    if wrapped and NET_TIER:                                                  # T279
        _emit("RLKV: SCHED NET TIER ACTIVE -- the remote backend (%s) is priced in the disk slot: its chunks counted there, its reads "
              "timed into the disk rate; busy flag %s; the probe reads one remote chunk (T279)"
              % (REMOTE_NAME, ("/sys/class/net/%s (util >= %.2f of %.0f Gbit/s busy at once, %d quiet windows to clear)"
                               % (NET_DEV, NET_UTIL, NET_CAP_GBIT, DEVQ_N)) if (NET_DEV and DEVQ and not NET_SELF_ON)
                 else ("the rule's own remote reads (RLKV_SCHED_NET_SELF_FLAG)" if NET_SELF_ON else "off (RLKV_SCHED_NET_DEV / RLKV_SCHED_DEVQ unset)")))
    if wrapped and NET_SELF:                                                  # T281
        if NET_SELF_ON:
            _emit("RLKV: SCHED NET SELF FLAG ACTIVE k=%d frac=%.2f quiet_mbps=%g probe_s=%g -- the link's busy flag comes from the rule's "
                  "own remote reads: busy after %d new samples in a row below %.0f MB/s a worker (the last read's own rate), quiet at once "
                  "on one at or above it; no port counter and no twin is read; while it reads busy a due probe is NOT withheld (it is the "
                  "way the flag clears)%s (T281)"
                  % (NET_SELF_K, NET_SELF_FRAC, DEVQ_RS_MBPS, PROBE_S, NET_SELF_K, NET_SELF_FRAC * DEVQ_RS_MBPS,
                     "" if PROBE_S > 0 else " -- WARNING: RLKV_SCHED_PROBE_S is 0, a busy flag can never clear"))
        else:
            _emit("RLKV: SCHED NET SELF FLAG NOT ACTIVE -- RLKV_SCHED_NET_SELF_FLAG=1 needs RLKV_SCHED_NET_TIER=1 and RLKV_SCHED_DEVQ=1 "
                  "and is refused together with RLKV_SCHED_NET_TWIN (one source for the flag) (T281)")
    if wrapped and NET_TWIN:                                                  # T280
        if NET_TWIN_ON:
            _emit("RLKV: SCHED NET TWIN ACTIVE mode=%s file=%s -- the link's busy flag is read from the twin's state file: busy at once "
                  "when path_util >= %.2f or the path is down, quiet after %d quiet records; a missing, not-ok or older-than-%g-s file "
                  "falls back to /sys/class/net/%s%s (T280)"
                  % (NET_TWIN_MODE, NET_TWIN, NET_TWIN_UTIL, DEVQ_N, NET_TWIN_STALE_S, NET_DEV,
                     "; while busy with no fresh sample of our own the remote part is priced at no more than path_left_bps / 8 / the GPU workers"
                     if NET_TWIN_MODE == "rate" else ""))
        else:
            _emit("RLKV: SCHED NET TWIN NOT ACTIVE -- RLKV_SCHED_NET_TWIN needs RLKV_SCHED_NET_TIER=1, RLKV_SCHED_DEVQ=1, "
                  "RLKV_SCHED_NET_DEV (the fallback source) and RLKV_SCHED_NET_TWIN_MODE flag or rate (got %r) (T280)" % NET_TWIN_MODE)
    if wrapped and NET_TWIN_OWN:                                              # T289
        if NET_TWIN_OWN_ON:
            _emit("RLKV: SCHED NET TWIN AND OWN RATE ACTIVE window_s=%g min_reads=%d quiet_mbps=%g -- while the busy flag reads quiet the "
                  "remote part is priced at the slower of the quiet path's rate and the worker's own fresh rate, the fastest of its "
                  "remote reads in the last %g s (at least %d): a link the twin reads free does not price a slow CPU or a slow drive "
                  "behind it as fast (T289)" % (NET_TWIN_OWN_S, NOW_MIN, DEVQ_RS_MBPS, NET_TWIN_OWN_S, NOW_MIN))
        else:
            _emit("RLKV: SCHED NET TWIN AND OWN RATE NOT ACTIVE -- RLKV_SCHED_NET_TWIN_OWN=1 needs RLKV_SCHED_NET_TWIN active and "
                  "RLKV_SCHED_RATE_NOW=1 (the worker's current reads) (T289)")
    if wrapped and NET_EITHER:                                                # 12-17
        if NET_EITHER_ON:
            _emit("RLKV: SCHED NET TWIN OR OWN FLAG ACTIVE k=%d frac=%.2f quiet_mbps=%g probe_s=%g -- the path reads busy when EITHER the "
                  "twin's flag or the rule's own does: the own one turns busy after %d new remote reads in a row below %.0f MB/s a worker and "
                  "quiet at once on one at or above it; while either reads busy the published rate and the measured wait are the price%s"
                  % (NET_SELF_K, NET_SELF_FRAC, DEVQ_RS_MBPS, PROBE_S, NET_SELF_K, NET_SELF_FRAC * DEVQ_RS_MBPS,
                     "" if PROBE_S > 0 else " -- WARNING: RLKV_SCHED_PROBE_S is 0, a busy own flag may never clear"))
        else:
            _emit("RLKV: SCHED NET TWIN OR OWN FLAG NOT ACTIVE -- RLKV_SCHED_NET_TWIN_OR_SELF=1 needs RLKV_SCHED_NET_TWIN active and "
                  "RLKV_SCHED_RATE_NOW=1, and is refused beside RLKV_SCHED_NET_TWIN_OWN (one price for a slow path behind a free link)")
    if wrapped and KEEP_DECLINE:                                              # T277
        _emit("RLKV: SCHED KEEP DECLINE ACTIVE -- a request the rule declined stays declined when vLLM asks again and LMCache answers "
              "from its lookup cache: min_retrieve_tokens is raised for that call and restored after it (T277)")
    if wrapped and CPU_EVERY_RANK:
        _emit("RLKV: SCHED CPU PART COUNTED ON EVERY RANK -- a chunk counts as in CPU memory only if every rank that published the "
              "lookup holds it there; the rest of the hit's chunks are priced as on disk: the slower rank's split (T274)")
    if wrapped and FAST_SPLIT:
        _emit("RLKV: SCHED FAST SPLIT ACTIVE keep=%d list_s=%g -- the workers publish their last %d lookups, the scheduler keeps the "
              "list of rank files for %g s and lists again on a miss; the same decisions at a fraction of the rule's own cost (T260 A)"
              % (FAST_KEEP, FAST_LIST_S, FAST_KEEP, FAST_LIST_S))
    if wrapped and DEVQ:
        if DEVQ_DEV:
            _emit("RLKV: SCHED DEVICE QUIET PRICING ACTIVE dev=%s lat_ms=%g util=%.2f min_reads=%d n=%d period=%gs rS_mbps=%g wS_ms=%g -- "
                  "while the drive's own read latency stays below %g ms (%d windows in a row) the SSD part is priced no worse than the "
                  "quiet drive; at once as measured when it rises: a busy CPU is not priced as a busy SSD (T260 B)"
                  % (DEVQ_DEV, DEVQ_LAT_MS, DEVQ_UTIL, DEVQ_MIN_READS, DEVQ_N, DEVQ_PERIOD_S, DEVQ_RS_MBPS, DEVQ_WS_MS, DEVQ_LAT_MS, DEVQ_N))
        else:
            _emit("RLKV: SCHED DEVICE QUIET PRICING NOT ACTIVE -- RLKV_SCHED_DEVQ=1 but RLKV_SCHED_DEVQ_DEV is unset (T260 B)")
    if wrapped and DEVQ_NOPROBE:
        if DEVQ and DEVQ_DEV and PROBE_S > 0:
            _emit("RLKV: SCHED NO PROBE ON A BUSY DRIVE ACTIVE dev=%s -- a due probe is withheld while the drive's own read latency reads "
                  "busy and the SSD part is priced no better than this busy spell's last fresh read; the flag, not a read, says when the drive recovered (T267)" % DEVQ_DEV)
        else:
            _emit("RLKV: SCHED NO PROBE ON A BUSY DRIVE NOT ACTIVE -- RLKV_SCHED_DEVQ_NOPROBE=1 needs RLKV_SCHED_DEVQ=1 with its device and a probe (T267)")
    if wrapped and DEVQ_ONSET:
        if DEVQ and DEVQ_DEV:
            _emit("RLKV: SCHED DEVICE BUSY ONSET ACTIVE dev=%s period_s=%.2f -- while the drive flag reads busy and no SSD rate was measured "
                  "since it turned busy, the SSD part is priced out (the hit is recomputed or cut to its CPU part) (T273)" % (DEVQ_DEV, DEVQ_PERIOD_S))
        else:
            _emit("RLKV: SCHED DEVICE BUSY ONSET NOT ACTIVE -- RLKV_SCHED_DEVQ_ONSET=1 needs RLKV_SCHED_DEVQ=1 with its device (T273)")
    if wrapped and OFFLINE:
        _emit("RLKV: SCHED OFFLINE ESTIMATE ACTIVE p_us=%g rS_mbps=%g wS_ms=%g t0_ms=%g rC_mbps=%g -- the three cuts priced from "
              "constants fitted before the run, after Mooncake's Algorithm 1 (an estimated transfer time against an estimated prefill "
              "time); the measured terms are logged beside each decision (mp_us, mrS_mbps, mwaitS_ms, mt0S_ms), never used (T215)"
              % (OFFLINE_P_US, OFFLINE_RS_MBPS, OFFLINE_WS_MS, OFFLINE_T0_MS, OFFLINE_RC_MBPS))
    if wrapped and COIN > 0:
        _emit("RLKV: SCHED COIN MODE ACTIVE p_load=%.2f seed=%s -- each hit is loaded whole or recomputed whole by a coin keyed "
              "on the request; the rule prices every hit and logs what it would have chosen, it does not choose" % (COIN, COIN_SEED))
        if coin_blocks():
            b, hi, lo = coin_blocks()
            _emit("RLKV: SCHED COIN BLOCKS ACTIVE block=%d p_high=%.2f p_low=%.2f -- the coin's share of loads alternates by request "
                  "index; the recomputed requests' TTFT between blocks is what the others' loads cost them (T92)" % (b, hi, lo))
    if wrapped:
        _emit("RLKV: SCHED RULE ACTIVE -- " + ", ".join(wrapped)
              + " (one decision per engine at the lookup; prices the tier split, the measured rates, the finished-load wait and "
                "the engine's own prefill cost; ties load less; reads the scheduler's state, reorders nothing)")
        _start_reporter()
    else:
        _emit("RLKV: SCHED RULE INERT -- nothing was wrapped; the arm decides nothing under this name")
    return bool(wrapped)


def _rank():
    for k in ("RANK", "LOCAL_RANK", "LMCACHE_WORKER_ID"):
        v = os.environ.get(k)
        if v is not None:
            return v
    return str(os.getpid())
