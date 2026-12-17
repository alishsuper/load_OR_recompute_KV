#!/usr/bin/env python3
"""T281 -- both decisions on the network tier (experiments/network_tier/run_network_preload.sh; registration
docs/notes/network_preload_2026-12-08.md, a DRAFT until the pilot).

The cache is three switches away (stage 2's network, T280). Arms: t decision 1 + the twin (the control: no preload), u t + the
preload from the remote tier (not gated by the twin), v u + the twin's deadline gate, b the smarter blind rule (decision 1 with
its busy flag from its own remote loads: no twin, no preload), n always recompute, a always load; k (only if run) u + the twin's
skip gate. ADDED 12-09 (the registration's addendum; run after the other cells of each session): c b + the preload, not gated
(decision 1 + always preload, no twin), d c + the deadline gate on the host's own measurements (both decisions, no twin). Phase letters: q quiet, t the middle link steadily busy, o the middle link switching on and off.

  --effect-live ARM      during an arm: the middle link follows the schedule so far (stage 2's check); exit 1 otherwise
  --effect ARM           at the arm's end: the same, the middle link carried the traffic, and -- any arm whose engine announced
                         the twin (the banner SCHED NET TWIN ACTIVE) -- the twin's poller answered (>= 90 % of its records ok).
                         What the PRELOAD must show (started, bytes, the gate consulted; none in the control) is the effect
                         gate's, at the same points (tools/guards/effect_gate.py, keyed on the preload's banners)
  --pilot PREFIX         the pilot's summary (arms t u v b): mean TTFT per phase type; per arm and phase type the preloads queued,
                         started, finished before / after admission, abandoned, refused by the gate; the share of hits in CPU
                         memory at admission; the bytes and seconds preloaded; the guard's and the gate's counters; the wait
                         predictor's error; and the noise of v - t and v - u (the bootstrap SE the bars are set against)
  --session P [P ...]    the registered reading, pooled over the named sessions, per phase type and the whole run:
                         R1  v - t : HELPS if < -2 SE, LEVEL within 2 SE, HURTS if > +2 SE     (both decisions against decision 1)
                         R2  v - u : HELPS / LEVEL / HURTS, the same bar                        (does the twin's gate matter?)
                         R3  v - the best of n / a : LEADS / FOLLOWS / BEHIND                   (against the best fixed policy)
                         R4  t - b and v - b : HELPS / LEVEL / HURTS    (does the twin still help against a rule that learns
                                               the path's state from its own slow loads?)
                         and, described, u - t (the preload without the gate); then, per arm, the reaction delay after every
                         switch of the middle link (stage 2's measure) for b, t and v
                         ADDED 12-09, described (not registered as primary), the same three words at 2 SE:
                         d - v (both decisions: without against with the twin), c - u (always preload: without against with
                         the twin), d - c (does deciding help without the twin?), d - b (both decisions against decision 1
                         alone, without the twin); c and d in the preload's table, the self flag's lines and the reaction
                         (per request by index, 25-request block bootstrap SE: stage 2's), then the preload's table per arm;
                         --json FILE writes it
  T282 (12-09), the same network with the remote cache ON A DRIVE behind the cache server (400 GB where the sessions above held
  45 GB in memory; experiments/network_tier/run_network_cache_on_a_drive.sh, docs/notes/network_cache_on_a_drive_2026-12-09.md):
  --drive-pilot PREFIX   the pilot (arm u only): mean TTFT per phase type, the share of requests with a hit, what the server
                         served and the drive read, the drive guard's summary, the preload's table
  --drive-session PREFIX [--reuse-recompute P [P ...]] [--controls P [P ...]]   (--controls, 12-10: the lookup's arms p q y against
                         u c v of the named earlier sessions, labelled as not run side by side)
                         ONE SESSION (arms v d u c a), so everything is DESCRIBED: per phase type and the whole run each arm's
                         mean with its within-run SE (the 25-request block bootstrap), then d - v, c - u, v - u, d - c and each
                         of v d u c against a (always load), by request index, HELPS / LEVEL / HURTS at 2 within-run SE; per
                         arm the share of requests with a hit (LMCache's own line per request; and the rule's decision lines,
                         the measure of the 27 % at 45 GB), the server's GET bytes and the drive's read bytes, the drive
                         guard's summary (median / worst read of a chunk, the largest write backlog). Always recompute is not
                         run on the drive (it never loads): with --reuse-recompute its mean from the named stage 3 sessions is
                         shown, labelled reused, and no difference against it is tested
  T285 (12-10), decision 2 fetches what fits (docs/notes/network_decision2_fetches_what_fits_2026-12-10.md; the gate's third mode):
  --fit-session PREFIX [--controls P [P ...]] [--reuse-recompute P [P ...]]
                         ONE SESSION on the drive store, everything DESCRIBED: arms f (v with the twin's gate in fit mode), g (d
                         with the gate without the twin in fit mode), h (f + the arrival lookup in one exchange) i (g + the same) and whichever
                         of v u d c a p q y the session ran; an arm it did not run is taken from the first --controls session that has
                         it and labelled as not run side by side. Per phase type and the whole run: each arm's mean with its
                         within-run SE, then f - v (does it beat all-or-nothing), f - u (does deciding how much to fetch beat
                         always fetching), g - d, g - c, g - f, h - f, i - g, and with the
                         lookup in one exchange h - p, h - y, i - q, by request index, HELPS / LEVEL / HURTS at 2 SE. Per arm:
                         the hits recomputed at admission, in CPU memory at admission whole / in part / not at all; the fit's
                         counters (kept whole, cut to a prefix with the chunks kept of asked, nothing fits, cut again at the
                         start) and the requests whose two workers were given, or kept, different numbers
  T286 (12-11), the remote fetch waits for pinned room (docs/notes/network_preload_waits_for_room_2026-12-11.md):
  --room-session PREFIX [PREFIX ...]
                         the drive store; arms m (p + the wait for pinned room: decision 1 with the twin), x (q + the wait: no twin)
                         and, when run, z (h + the wait) and j (i + the wait), beside their controls p q h i IN THE SAME SESSIONS.
                         Per phase type and the whole run: each arm's mean; then m - p, x - q, x - m, z - h, z - p, j - i, j - q by
                         request index, POOLED over the named sessions (the 25-request block bootstrap over all their blocks),
                         HELPS / LEVEL / HURTS at 2 SE, with each session's own difference beside it and whether the sessions
                         share the sign. Then the mechanism, per arm and session: the wait's counters (waits, how each ended,
                         seconds, the fetches that waited and then finished whole), the fetches ended for room, the store
                         path's waits for room; and per phase type the requests with a preload whole in CPU memory on every
                         worker at admission, cut by the budget, still loading, and those a fetch of which waited
  T288 (12-11), decision 2 as on the local tier (docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md):
  --port-session PREFIX [PREFIX ...]
                         the drive store; arms s (always preload on the better path: the lookup at admission in one exchange, the
                         fetch waits for pinned room) and e (s + decision 2: fetches what fits, the rest behind every first-pass
                         preload), with the twin; w and l the same two without it; p and q when the session ran them. Per phase
                         type (the session's own: the default schedule's or the CPU-busy one's) and the whole run: the means; then
                         e - s and l - w (decision 2 on the same path: the registered pair), s - p, w - q, e - p, l - q, s - w, e - l
                         by request index, POOLED over the named sessions (the 25-request block bootstrap over all their blocks),
                         HELPS / LEVEL / HURTS at 2 SE, each session's own beside it. Then per arm and session: the tail's counters,
                         the waits for pinned room, the lookup at admission (one exchange's mean, the fallbacks, the rule's own
                         reading of it per decision), and per phase type the hits whole / in part / not in CPU memory at admission,
                         the hits recomputed, the chunks one worker held at admission and the other did not
  T289 (12-12), the twin and the host's own rate (docs/notes/network_twin_and_own_rate_2026-12-12.md):
  --port-session PREFIX [PREFIX ...]
                         when a named session ran so (s + the own rate) or eo (e + it), AFTER everything above, which stays what it
                         was: the means of s so e eo, then so - s, eo - e (what the own rate is worth), eo - so and e - s (decision 2
                         against always preload, with and without it) by request index, by phase type, over the CPU-busy and the
                         link + CPU phases together and the whole run; the registered bar; then per arm and phase type the hits with a
                         remote part: loaded, recomputed, how many were priced at the host's own rate and what the quiet price would
                         have chosen, and the loaded ones' predicted time against the measured one (LMCache's own line, the slower
                         worker) and the recompute's; and the arrivals decision 2 priced at it
  12-15, the cache server's drive busy (docs/notes/network_busy_cache_drive_2026-12-15.md; the drive-store runner's
  RLKV_T282_SCHEDULE=ssd: q,t,q,s,q,y,q,s,q,y -- s the writer on the tier drive, y the middle link steadily busy and the writer):
  every reading above reads such a session by ITS phase types (quiet / steady busy / drive busy / link + drive / whole run), and
  --port-session adds so - s and eo - e over the drive-busy and the link + drive phases together; --effect also asks that the
  writer ran in its phases and in no other at the driver's writer level, never reached its cap and wrote without an error, that
  no other job ran, that the own rate's banner is in so and eo and in no other arm (and was used by the end in them), and that
  the arm's start stamp names the tier drive (RLKV_T282_TIER_SERIAL, else RLKV_T282_TIER_DRIVE: a name or a serial)
  --drive-busy-session PREFIX [PREFIX ...]
                         the mechanism per arm and session, by phase type: the writer's starts (GB, seconds, MB/s, capped), the cache
                         server's slowest chunk read per guard sample, the drive's write rate, the share of hits the twin read quiet,
                         the host's own rate and the preload's fetch rate; each arm's start stamp
  --drive-busy-pilot PREFIX
                         the pilot (arm so only, q,s,q,y of 200) against its three conditions: (1) the twin reads the path quiet in
                         the drive-busy phases (>= 90 % of the hits with a remote part); (2) the cache server's chunk reads slow down
                         there (median slowest read per guard sample >= 2 x the quiet phases') and the host's own rate falls (median
                         <= 0.9 x the quiet phases'); (3) the writer never reaches its cap and the guard (watch only) marks no sample
                         that would have stopped the arm; then the numbers the registration's open slots take
Phase of a request = its index // phase_reqs into the arm's schedule (the driver switches on completions). A request's preload
is read from the engine's log: the workers' lines RLKV-PF-NET (queued / refused / dropped), RLKV-PF-NET-W (the fetch's end) and
RLKV-PF-NET-ADM (its state at the request's admission), and the rule's decision line (hC / hS: the hit's chunks in CPU memory /
on the remote tier at admission). Each GPU worker preloads its own half of a hit: a request's preload "finished before admission"
only if it had on every worker that queued it. Decision 1 reads ONE rank's split unless RLKV_SCHED_CPU_EVERY_RANK=1, so the table
also counts the hits it saw whole in CPU memory while another worker's half was unfinished. Standard library only."""
import csv
import json
import os
import random
import re
import statistics as st
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_network_tier as S1  # noqa: E402 -- stage 1's reader: the TTFT, feed and server-stats loaders
import analyze_twin_network as A  # noqa: E402 -- stage 2's reader: the schedule, the phases, the paired bootstrap, the link's checks
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guards"))
import kv_drive_guard as G  # noqa: E402 -- T282: the drive guard's CSV in a few numbers (standard library only)

REPO = A.REPO
ARMS = ("t", "u", "v", "b", "c", "d", "k", "n", "a")
# 12-10 (T284, docs/notes/network_lookup_one_round_trip_2026-12-10.md): the lookup's arms, run only when a session names them --
# p = u, q = c, y = v, each with the arrival lookup's remote part in one exchange with the cache server; r = p + no lookup when it cannot help
LOOKUP_ARMS = ("p", "q", "r", "y")
ALL_ARMS = ARMS + LOOKUP_ARMS             # what a session is loaded for; ARMS stays the nine it was
LOOKUP = (("p_u", "p", "u", "the arrival lookup in one exchange, with the twin"),
          ("q_c", "q", "c", "the arrival lookup in one exchange, without the twin"),
          ("r_p", "r", "p", "no arrival lookup when it cannot help"),
          ("y_v", "y", "v", "decision 2 with the twin: the arrival lookup in one exchange"),
          ("y_p", "y", "p", "does deciding when to preload help once the lookup is cheap"))
LOOKUP_COST_ARMS = ("u", "p", "r", "c", "q", "v", "y")           # the arrival lookup's cost is read in these: each pair side by side
PF_L = re.compile(r"RLKV-PF req=cmpl-rlkv(\d+)-\S+ .*?rtt_us=(\d+)")
PF_S = re.compile(r"RLKV-PF-LSKIP req=cmpl-rlkv(\d+)-")
PRELOAD_ARMS = ("u", "v", "k")
REACT_ARMS = ("b", "t", "v")
ADDED_ARMS = ("c", "d")                  # 12-09, the addendum: the two rows without the twin (both preload; both carry the self flag)
ADDED = (("d_v", "d", "v", "both decisions: without against with the twin"),
         ("c_u", "c", "u", "always preload: without against with the twin"),
         ("d_c", "d", "c", "does deciding help without the twin"),
         ("d_b", "d", "b", "both decisions against decision 1 alone, without the twin"))
FIXED = ("n", "a")
KEYS = ("q", "t", "o", "whole")
# 12-11 (the network tier with CPU-busy phases): a schedule with the co-tenant driver's letters c (the CPU busy: the dynamic run's
# job, 44 workers copying memory) or x (the middle link steadily busy AND the CPU busy) is read by ITS phase types; every other
# schedule is read by KEYS, as before
CPU_LETTERS = ("c", "x")
# 12-15 (the cache server's drive busy): the letters s (the writer on the tier drive) and y (the middle link steadily busy AND the
# writer) are read the same way -- in a schedule of the drive-busy network run, whose letters are q t s y only (_drive_sched). Every
# other schedule is read as before, the local changing-load run's (q,s,c,b,...: its s is the same writer) included
DRIVE_LETTERS = ("s", "y")
DRIVE_SCHED_LETTERS = ("q", "t", "s", "y")
NAME = dict(A.NAME, c="CPU busy", x="link + CPU", s="drive busy", y="link + drive")
CPU_MAX_QUIET = 30.0                     # the whole box under this (%) on average while no CPU job runs (the network runs without one: 10-11 %, no 5 s sample above 16 %)


def _drive_sched(sched):
    """12-15: a schedule of the drive-busy network run -- a drive-busy letter (s, y) and no letter but q t s y."""
    return bool(sched) and any(c in DRIVE_LETTERS for c in sched) and all(c in DRIVE_SCHED_LETTERS for c in sched)


def keys_of(sched):
    """The phase types a session is read by: KEYS, or -- for a schedule with a CPU-busy letter -- the types the schedule has, in
    the order quiet, link busy, on-off, CPU busy, link + CPU, then the whole run; 12-15: for a drive-busy schedule (_drive_sched)
    quiet, link busy, drive busy, link + drive, then the whole run."""
    if _drive_sched(sched):
        return tuple(k for k in ("q", "t", "s", "y") if k in sched) + ("whole",)
    if not sched or not any(c in CPU_LETTERS for c in sched):
        return KEYS
    return tuple(k for k in ("q", "t", "o", "c", "x") if k in sched) + ("whole",)
MIN_TWIN_OK = A.MIN_TWIN_OK
PROC = re.compile(r"^\(?([A-Za-z_0-9]+ pid=\d+)\)?")
DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) hC=(\d+) hS=(\d+) .*?class=(\w+)")
PF_Q = re.compile(r"RLKV-PF-NET req=cmpl-rlkv(\d+)-\S+ act=(\w+)(?: why=(\w+))?")
PF_W = re.compile(r"RLKV-PF-NET-W req=cmpl-rlkv(\d+)-\S+ keys=(\d+) got=(\d+) pinned=(\d+) bytes=(\d+) ms=(\d+) end=(\w+)")
PF_A = re.compile(r"RLKV-PF-NET-ADM req=cmpl-rlkv(\d+)-\S+ state=(\w+) pinned=(\d+) of=(\d+)")
STAT = re.compile(r"\b(pf_[a-z_0-9]+|sched_net_twin_[a-z]+|sched_net_self_[a-z_]+|sched_probe)=(-?\d+)")
RANK = {"queued": 0, "loading": 1, "partial": 2, "done": 3}       # a request's state at admission = its slowest worker's
# T285 (12-10): decision 2 fetches what fits -- the worker's queue / refusal line in fit mode, and its second cut at the start
PF_C = re.compile(r"RLKV-PF-NET req=cmpl-rlkv(\d+)-\S+ act=(?:queue|skip) .*?fit=(\w+) k=(\S+) kept=(\d+) of=(\d+)")
PF_R = re.compile(r"RLKV-PF-NET req=cmpl-rlkv(\d+)-\S+ act=recut .*?keys=(\d+) of=(\d+)")
ADMIT = re.compile(r" admit_ms=(\d+)")
FIT_ARMS = ("f", "g", "h", "i")
FIT_BASE = ("v", "u", "d", "c", "a", "p", "q", "y")
FIT_WHAT = {"f": "v with the twin's gate in fit mode (decision 1 + decision 2 with the twin, decision 2 fetching what fits)",
            "g": "d with the gate without the twin in fit mode", "h": "f + the arrival lookup in one exchange",
            "i": "g + the arrival lookup in one exchange (no twin)", "p": "u + the arrival lookup in one exchange",
            "q": "c + the arrival lookup in one exchange", "y": "v + the arrival lookup in one exchange",
            "v": "decision 1 + decision 2 (all or nothing), both using the twin", "u": "decision 1 using the twin + always preload",
            "d": "decision 1 + decision 2 (all or nothing), own measurements", "c": "decision 1 + always preload", "a": "always load"}
FIT_READINGS = (("f_v", "f", "v", "does fetching what fits beat all-or-nothing, with the twin"),
                ("f_u", "f", "u", "does deciding how much to fetch beat always fetching, with the twin"),
                ("g_d", "g", "d", "does fetching what fits beat all-or-nothing, without the twin"),
                ("g_c", "g", "c", "does deciding how much to fetch beat always fetching, without the twin"),
                ("g_f", "g", "f", "fetching what fits: without against with the twin"),
                ("h_f", "h", "f", "the arrival lookup in one exchange, on top of the fit"),
                ("i_g", "i", "g", "the arrival lookup in one exchange, on top of the fit, without the twin"),
                ("h_p", "h", "p", "with the lookup in one exchange: does deciding how much to fetch beat always fetching, with the twin"),
                ("i_q", "i", "q", "with the lookup in one exchange: does deciding how much to fetch beat always fetching, without the twin"),
                ("h_y", "h", "y", "with the lookup in one exchange: does fetching what fits beat all-or-nothing, with the twin"),
                ("i_h", "i", "h", "fetching what fits with the lookup in one exchange: without against with the twin"))


def arm_name(prefix, k):
    return f"{prefix}v{k}_s16b4"


def serve_log(arm, root=None):
    try:
        with open(A.lg(root, f"serve_lmcache_{arm}.log"), errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def proc_stats(text):
    """{process: {counter: its largest value}} from the RLKV-PF-STATS and RLKV-SCHED lines (every process prints its own)."""
    out = {}
    for ln in text.splitlines():
        if "RLKV-PF-STATS " not in ln and "RLKV-SCHED " not in ln:
            continue
        m = PROC.match(ln); who = m.group(1) if m else "?"
        d = out.setdefault(who, {})
        for k, v in STAT.findall(ln):
            d[k] = max(d.get(k, int(v)), int(v))
    return out


def counter(stats, key, how="sum"):
    vals = [d[key] for d in stats.values() if key in d]
    if not vals:
        return 0
    return sum(vals) if how == "sum" else max(vals)


def requests(text):
    """{request index: {...}} -- what the log says of each request's preload and of its hit at admission.
    queued / refused / dropped: workers that queued its preload, were refused by the gate (or had no wait estimate / no rate), or
    dropped it at its start; started: workers that fetched at least one chunk for it; bytes, ms: fetched for it; adm: its state at
    admission on the slowest worker (done / partial / loading / queued) or None when no worker held a preload for it then;
    hits, hc, hs, cls: the rule's decision line (the last one)."""
    out = {}

    def r(i):
        return out.setdefault(int(i), {"queued": 0, "refused": 0, "dropped": 0, "why": {}, "started": 0, "bytes": 0, "ms": 0, "ends": [],
                                       "adm": None, "hits": None, "hc": None, "hs": None, "cls": None})
    for ln in text.splitlines():
        if "RLKV-" not in ln:
            continue
        m = PF_W.search(ln)
        if m:
            d = r(m.group(1)); d["bytes"] += int(m.group(5)); d["ms"] += int(m.group(6)); d["ends"].append(m.group(7))
            if int(m.group(3)) > 0:
                d["started"] += 1
            continue
        m = PF_A.search(ln)
        if m:
            d = r(m.group(1)); s = m.group(2)
            w = PROC.match(ln); w = w.group(1) if w else "?"     # T285: what THIS worker held at the request's admission
            d.setdefault("pins", {})[w] = max(d.get("pins", {}).get(w, 0), int(m.group(3)))
            if s in RANK and (d["adm"] is None or RANK[s] < RANK[d["adm"]]):
                d["adm"] = s
            continue
        m = PF_C.search(ln)                                   # T285: the cut a worker made of the scheduler's number (the line is also read below)
        if m:
            r(m.group(1)).setdefault("fit", []).append((m.group(2), m.group(3), int(m.group(4)), int(m.group(5))))
        m = PF_R.search(ln)
        if m:
            r(m.group(1)).setdefault("recut", []).append((int(m.group(2)), int(m.group(3))))
            continue
        m = PF_Q.search(ln)
        if m:
            d = r(m.group(1)); act, why = m.group(2), m.group(3) or ""
            w = PROC.match(ln); w = w.group(1) if w else "?"     # T285: which worker queued it, which refused or dropped it
            if act in ("queue", "skip", "drop"):
                d.setdefault("by_queued" if act == "queue" else "by_refused", set()).add(w)
            if act == "queue":
                d["queued"] += 1
            elif act == "drop":
                d["dropped"] += 1; d["why"][why] = d["why"].get(why, 0) + 1
            elif act == "skip":
                d["refused"] += 1; d["why"][why] = d["why"].get(why, 0) + 1
            continue
        m = DEC.search(ln)
        if m:
            d = r(m.group(1)); d["hits"], d["hc"], d["hs"], d["cls"] = int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)
            a = ADMIT.search(ln)                              # T285: the wait before admission, for the time after it
            d["admit_ms"] = int(a.group(1)) if a else None
    return out


def preload_table(arm, root=None):
    """{phase type or 'whole': counts over the arm's requests}; None without a serve log."""
    text = serve_log(arm, root)
    if not text:
        return None
    sched, ph, _ = A.schedule_of(arm, root)
    reqs = requests(text)
    out = {}
    for key in keys_of(sched):
        sel = [d for i, d in reqs.items() if key == "whole" or A.phase(i, sched, ph) == key]
        hit = [d for d in sel if d["hits"] is not None and (d["hc"] + d["hs"]) > 0]
        wanted = [d for d in sel if d["queued"] or d["refused"] or d["dropped"]]            # a remote part some worker saw while it waited
        queued = [d for d in sel if d["queued"]]
        row = {"decisions": sum(1 for d in sel if d["hits"] is not None), "hits": len(hit),
               "hits_all_cpu": sum(1 for d in hit if d["hs"] == 0),
               "chunks_cpu": sum(d["hc"] for d in hit), "chunks_remote": sum(d["hs"] for d in hit),
               "loaded": sum(1 for d in hit if d["cls"] == "all"), "recomputed": sum(1 for d in hit if d["cls"] == "recompute"),
               "remote_waiting": len(wanted), "queued": len(queued),
               "started": sum(1 for d in sel if d["started"]),
               "finished_before": sum(1 for d in queued if d["adm"] == "done"),
               "partial_before": sum(1 for d in queued if d["adm"] == "partial"),
               "in_flight_at_admission": sum(1 for d in queued if d["adm"] == "loading"),
               "not_started_at_admission": sum(1 for d in queued if d["adm"] == "queued"),
               "abandoned": sum(1 for d in sel if "admitted" in d["ends"] or d["dropped"]),
               "gate_refused": sum(1 for d in sel if d["why"].get("skip") or d["why"].get("busy_at_arrival") or d["why"].get("nothing_fits")),
               "gate_dropped": sum(1 for d in sel if d["dropped"]),
               "no_estimate": sum(1 for d in sel if d["why"].get("no_wait") or d["why"].get("no_rate")),
               "cpu_room_refused": sum(1 for d in sel if d["why"].get("cpu_room")),
               "queued_all_cpu_at_admission": sum(1 for d in queued if d["hits"] is not None and (d["hc"] + d["hs"]) > 0 and d["hs"] == 0),
               "queued_decided": sum(1 for d in queued if d["hits"] is not None and (d["hc"] + d["hs"]) > 0),
               # decision 1 reads ONE rank's split (unless RLKV_SCHED_CPU_EVERY_RANK=1): a hit it saw whole in CPU memory while
               # another worker's half was still being fetched, or not started -- that worker then loads its half over the link
               "cpu_seen_unfinished": sum(1 for d in queued if d["hits"] is not None and (d["hc"] + d["hs"]) > 0 and d["hs"] == 0
                                          and d["adm"] in ("loading", "queued", "partial")),
               "bytes": sum(d["bytes"] for d in sel), "seconds": sum(d["ms"] for d in sel) / 1000.0}
        row["finished_after"] = row["in_flight_at_admission"] + row["not_started_at_admission"]   # not finished when the request was admitted
        row["share_hits_cpu"] = (row["hits_all_cpu"] / row["hits"]) if row["hits"] else None
        row.update(fit_row(sel, hit))                         # T285: the hits in part / not at all in CPU memory, and the fit's cuts
        out[key] = row
    return out


def fit_row(sel, hit):
    """T285, one phase type's requests: where the hits were at admission beyond "whole in CPU memory" (in part: a CPU prefix and a
    remote rest; none: nothing in CPU memory), and -- an arm in fit mode -- what the workers did with the scheduler's number: requests
    with a worker's preload cut to a prefix (and the chunks kept of asked, summed over the workers), kept whole on every worker,
    with nothing fetched on a worker, without a number, cut again at the start; uneven_k: requests whose workers were GIVEN
    different numbers (the rule says none); uneven_kept: requests whose workers kept different numbers of chunks."""
    fits = [d for d in sel if d.get("fit")]
    cut = [(w, k, kept, of) for d in fits for (w, k, kept, of) in d["fit"] if w == "cut"]
    return {"hits_part_cpu": sum(1 for d in hit if d["hc"] > 0 and d["hs"] > 0), "hits_no_cpu": sum(1 for d in hit if d["hc"] == 0 and d["hs"] > 0),
            "chunks_cpu_of_part": sum(d["hc"] for d in hit if d["hc"] > 0 and d["hs"] > 0),
            "chunks_of_part": sum(d["hc"] + d["hs"] for d in hit if d["hc"] > 0 and d["hs"] > 0),
            "fit_mode": bool(fits), "fit_requests": len(fits),
            "fit_cut": sum(1 for d in fits if any(x[0] == "cut" for x in d["fit"])), "fit_kept": sum(x[2] for x in cut), "fit_asked": sum(x[3] for x in cut),
            "fit_whole": sum(1 for d in fits if all(x[0] == "whole" for x in d["fit"])),
            "fit_none": sum(1 for d in fits if any(x[0] == "none" for x in d["fit"])),
            "fit_blind": sum(1 for d in fits if any(x[0] == "blind" for x in d["fit"])),
            "fit_recut": sum(1 for d in sel if d.get("recut")), "fit_recut_chunks": sum(of - k for d in sel for (k, of) in d.get("recut", ())),
            "fit_uneven_k": sum(1 for d in fits if len({x[1] for x in d["fit"]}) > 1),
            "fit_uneven_kept": sum(1 for d in fits if len({x[2] for x in d["fit"]}) > 1)}


def workers_of(reqs):
    """T285: the workers that wrote any preload line in the arm (each GPU worker preloads its own half of a hit)."""
    out = set()
    for d in reqs.values():
        out |= set(d.get("pins", ())) | d.get("by_queued", set()) | d.get("by_refused", set())
    return {w for w in out if not w.startswith("EngineCore")} or out     # the scheduler's own refusal (no wait estimate) is no worker's


def one_sided(arm, root=None):
    """T285: {phase type or 'whole': counts} of what one worker did and the other did not, from the arm's log and its TTFTs.
    refused_some / refused_all: requests whose preload was refused or dropped by some but not all workers / by every worker;
    chunks: the chunks held at admission by one worker and not by another (the largest worker's count less the smallest's, a
    worker with no preload for the request holding none), summed; cpu_both / cpu_not_both: hits the rule priced as whole in CPU
    memory where every worker held that many chunks / where some worker held fewer, each as (requests, mean seconds from
    admission to the first token); None for a mean without requests, and for everything without a log or with one worker."""
    text = serve_log(arm, root)
    if not text:
        return None
    reqs = requests(text); ws = workers_of(reqs)
    if len(ws) < 2:
        return None
    sched, ph, _ = A.schedule_of(arm, root)
    ttft = S1.ttft_by_index(arm, root)
    out = {}
    for key in keys_of(sched):
        sel = [(i, d) for i, d in reqs.items() if key == "whole" or A.phase(i, sched, ph) == key]
        row = {"refused_some": 0, "refused_all": 0, "chunks": 0}
        both, notb = [], []
        for i, d in sel:
            ref, que = d.get("by_refused", set()) & ws, d.get("by_queued", set()) & ws
            if d.get("by_refused"):                           # no worker's name on it: the scheduler sent no lookup, so no worker fetched
                row["refused_all" if (not ref or len(ref) >= len(ws)) and not que else "refused_some"] += 1
            pins = [d.get("pins", {}).get(w, 0) for w in ws]
            if d.get("pins"):
                row["chunks"] += max(pins) - min(pins)
            if d.get("cls") == "cpu" and d.get("hs") == 0 and d.get("hc") and (ref or que) and d.get("admit_ms") is not None and i in ttft:
                (both if min(pins) >= d["hc"] else notb).append(ttft[i] - d["admit_ms"] / 1000.0)
        row["cpu_both"] = (len(both), st.mean(both) if both else None); row["cpu_not_both"] = (len(notb), st.mean(notb) if notb else None)
        out[key] = row
    return out


def _cut_note(r):
    """T285: beside "the gate refused", in an arm whose workers cut (fit mode); nothing in any other arm."""
    return f", cut to a prefix {r['fit_cut']} ({r['fit_kept']} of {r['fit_asked']} chunks kept)" if r.get("fit_mode") else ""


def hook_counters(arm, root=None):
    """The whole arm's counters: the guard, the gate, the wait predictor, the lookups at arrival (summed over the processes that count
    them; the scheduler's are its own)."""
    stats = proc_stats(serve_log(arm, root))
    s = lambda k: counter(stats, k, "sum")  # noqa: E731
    m = lambda k: counter(stats, k, "max")  # noqa: E731
    pn = m("pf_pred_n")
    return {"sent": m("pf_sent"), "lookup_ms_mean": (m("pf_lookup_us") / m("pf_sent") / 1000.0) if m("pf_sent") else None,
            "lookup_ms_max": m("pf_lookup_us_max") / 1000.0, "admit_cpu_only": m("pf_admit_cpu_only"), "admit_mixed": m("pf_admit_mixed"),
            "admit_remote_only": m("pf_admit_disk_only"),
            "net_started": s("pf_net_started"), "net_done": s("pf_net_done"), "net_partial": s("pf_net_partial"), "net_bytes": s("pf_net_bytes"),
            "net_keys": s("pf_net_keys"), "net_seconds": s("pf_net_ms") / 1000.0, "net_fail": s("pf_net_fail"), "no_room": s("pf_no_room"),
            "cpu_stalls": s("pf_cpu_stalls"), "errors": s("pf_errors"),
            "fg_ops": s("pf_net_fg_ops"), "yields": s("pf_net_yields"), "yield_s": s("pf_net_yield_ms") / 1000.0,
            "yield_max_ms": m("pf_net_yield_max_ms"), "yield_timeouts": s("pf_net_yield_timeouts"),
            "gate_checks": m("pf_net_gate_checks"), "gate_quiet": m("pf_net_gate_quiet"), "gate_busy": m("pf_net_gate_busy"),
            "gate_fallback": m("pf_net_gate_fallback"), "gate_fit": s("pf_net_gate_fit"), "gate_fit_busy": s("pf_net_gate_fit_busy"),
            "gate_skip": s("pf_net_gate_skip"), "gate_drop": s("pf_net_gate_drop"), "gate_left_priced": s("pf_net_gate_left_priced"),
            "gate_no_wait": s("pf_net_gate_no_wait"), "gate_no_rate": s("pf_net_gate_no_rate"),
            "gate_self": m("pf_net_gate_self"), "gate_own_priced": s("pf_net_gate_own_priced"), "gate_quiet_priced": s("pf_net_gate_quiet_priced"),
            "gate_held_priced": s("pf_net_gate_held_priced"), "gate_floor_priced": s("pf_net_gate_floor_priced"),
            "pred_s": (m("pf_pred_ms_sum") / pn / 1000.0) if pn else None, "actual_s": (m("pf_actual_ms_sum") / pn / 1000.0) if pn else None,
            "abs_err_s": (m("pf_abs_err_ms_sum") / pn / 1000.0) if pn else None, "twin_busy_records": m("sched_net_twin_busy"),
            "self_samples": m("sched_net_self_samples"), "self_slow": m("sched_net_self_slow"), "self_streaks": m("sched_net_self_streaks"),
            "self_flips": m("sched_net_self_flips"), "self_probes": m("sched_net_self_probes"), "probes": m("sched_probe"),
            # T284: the arrival lookup's whole time on the scheduler's path, and -- only in an arm whose engine carried the switches --
            # the workers' batched exchanges (summed over the workers; each worker asks for its own half), the admission-time
            # lookup's, and the scheduler's skip
            "lookup_s": m("pf_lookup_us") / 1e6,
            "bl_set": any("pf_net_bl_on" in d for d in stats.values()), "bl_lookups": s("pf_net_bl_lookups"), "bl_keys": s("pf_net_bl_keys"),
            "bl_found": s("pf_net_bl_found"), "bl_hits": s("pf_net_bl_hits"),
            "bl_ms_mean": (s("pf_net_bl_us") / s("pf_net_bl_lookups") / 1000.0) if s("pf_net_bl_lookups") else None,
            "bl_ms_max": m("pf_net_bl_us_max") / 1000.0, "bl_fallbacks": s("pf_net_bl_fallbacks"), "bl_errors": s("pf_net_bl_errors"),
            "abl_set": any("pf_net_abl_on" in d for d in stats.values()), "abl_lookups": s("pf_net_abl_lookups"), "abl_keys": s("pf_net_abl_keys"),
            "abl_ms_mean": (s("pf_net_abl_us") / s("pf_net_abl_lookups") / 1000.0) if s("pf_net_abl_lookups") else None,
            "abl_ms_max": m("pf_net_abl_us_max") / 1000.0, "abl_fallbacks": s("pf_net_abl_fallbacks"), "abl_errors": s("pf_net_abl_errors"),
            "lskip_set": any("pf_net_lskip_on" in d for d in stats.values()), "lskip_checks": m("pf_net_lskip_checks"), "lskips": m("pf_net_lskips"),
            "lskip_quiet": m("pf_net_lskip_quiet"), "lskip_fits": m("pf_net_lskip_fits"), "lskip_no_est": m("pf_net_lskip_no_est")}


def lookup_cost(arm, root=None):
    """T284: {phase type or 'whole': {'n', 'mean_ms', 'median_ms', 'max_ms', 'total_s', 'skipped'}} -- the arrival lookup's time on the
    scheduler's path per request (the scheduler's line RLKV-PF ... rtt_us=, the SAME measure whichever way the worker answered: the
    whole RPC to every worker), by the request's phase; skipped = the arrivals the skip sent no lookup for. None without a serve log."""
    text = serve_log(arm, root)
    if not text:
        return None
    sched, ph, _ = A.schedule_of(arm, root)
    ms, skipped = {}, set()
    for ln in text.splitlines():
        if "RLKV-PF" not in ln:
            continue
        m = PF_L.search(ln)
        if m:
            ms[int(m.group(1))] = int(m.group(2)) / 1000.0
            continue
        m = PF_S.search(ln)
        if m:
            skipped.add(int(m.group(1)))
    out = {}
    for key in keys_of(sched):
        v = sorted(x for i, x in ms.items() if key == "whole" or A.phase(i, sched, ph) == key)
        out[key] = {"n": len(v), "mean_ms": st.mean(v) if v else None, "median_ms": v[len(v) // 2] if v else None, "max_ms": v[-1] if v else None,
                    "total_s": sum(v) / 1000.0, "skipped": sum(1 for i in skipped if key == "whole" or A.phase(i, sched, ph) == key)}
    return out


def busy_phases(arm, root=None):
    """T284: [{'phase': its number in the schedule, 'type': 't' | 'o', 'ttft': the mean TTFT of its requests, 'own_mb_s', 'mid_mb_s',
    'share': the host's own port over the middle link, both while the other traffic was on}] -- one entry per busy phase of the arm,
    in order. A busy phase's time span is the traffic agent's: from the command that starts its traffic to the next such command;
    the j-th span is the schedule's j-th busy phase. [] without the schedule, the TTFTs or the agent's events."""
    sched, ph, _ = A.schedule_of(arm, root)
    t = S1.ttft_by_index(arm, root)
    ev = A.traffic_events(arm, root)
    if not sched or not t or not ev:
        return []
    # a busy phase starts at a COMMAND that turns the traffic on; its end is not always logged (an "off" command that arrives in the
    # off half of an on-off cycle switches nothing), so a span runs to the next such command and only the samples taken while the
    # traffic was on are read
    starts = [e["t"] for e in ev if str(e.get("why", "")).startswith("command") and str(e.get("cmd", "")) != "off"]   # "command-only": it arrived with the traffic already on
    spans = list(zip(starts, starts[1:] + [float("inf")]))
    rates = A.mid_rates(arm, root)
    busy = [j for j, c in enumerate(sched) if c in ("t", "o", "x", "y")]   # the phases with traffic on the middle link (12-11: c has none; 12-15: s none, y has)
    out = []
    for (t0, t1), j in zip(spans, busy):
        on = [(mid, own) for a, b, mid, own in rates if a >= t0 and b <= t1 and A.state_at(ev, a) in ("steady", "on")
              and not any(a < e["t"] <= b for e in ev)]
        vals = [v for i, v in t.items() if i // ph == j]
        mid = st.mean(x[0] for x in on) if on else None; own = st.mean(x[1] for x in on) if on else None
        out.append({"phase": j, "type": sched[j], "ttft": st.mean(vals) if vals else None, "own_mb_s": own, "mid_mb_s": mid,
                    "share": (own / mid) if (on and mid) else None})
    return out


def corr(xs, ys):
    """Pearson's r of two equal lists, None under 3 points or with no spread."""
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    mx, my = st.mean(xs), st.mean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5; sy = sum((y - my) ** 2 for y in ys) ** 0.5
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy) if sx and sy else None


def lookup_lines(label, arm, root=None, out=print):
    """T284, one arm: the arrival lookup's cost per phase type, the batched exchange's and the skip's counters when the arm carried
    them, and its busy phases' mean TTFT beside the host's share of the link in each."""
    cost = lookup_cost(arm, root)
    if cost is None:
        return None
    c = hook_counters(arm, root)
    out(f"    {label} the arrival lookup on the scheduler's path: "
        + "; ".join(f"{NAME[k]} {cost[k]['n']} lookups, mean {_f(cost[k]['mean_ms'], 1)} ms, median {_f(cost[k]['median_ms'], 1)} ms, longest "
                    f"{_f(cost[k]['max_ms'], 0)} ms, {cost[k]['total_s']:.1f} s in all" + (f", {cost[k]['skipped']} not sent" if c["lskip_set"] else "")
                    for k in cost))
    tab = preload_table(arm, root) or {}
    if tab:
        out(f"    {label} hits at admission: " + "; ".join(f"{NAME[k]} {tab[k]['hits']} hit(s), loaded {tab[k]['loaded']}, recomputed {tab[k]['recomputed']}, "
                                                        f"in CPU memory {tab[k]['hits_all_cpu']}" for k in tab))
    if c["bl_set"]:
        out(f"    {label} in one exchange (the workers, each for its own half): {c['bl_lookups']} batched lookup(s), {c['bl_keys']} key(s) asked, "
            f"{c['bl_found']} found, {c['bl_hits']} before the first miss; the exchange mean {_f(c['bl_ms_mean'], 2)} ms, longest "
            f"{_f(c['bl_ms_max'], 1)} ms; fell back to LMCache's per-key path {c['bl_fallbacks']} time(s) ({c['bl_errors']} failed exchange(s))")
    if c["abl_set"]:
        out(f"    {label} the admission-time lookup in one exchange: {c['abl_lookups']} batched lookup(s), {c['abl_keys']} key(s) asked; the exchange "
            f"mean {_f(c['abl_ms_mean'], 2)} ms, longest {_f(c['abl_ms_max'], 1)} ms; fell back {c['abl_fallbacks']} time(s) "
            f"({c['abl_errors']} failed exchange(s))")
    if c["lskip_set"]:
        out(f"    {label} the lookup skip: consulted {c['lskip_checks']} (the path read quiet {c['lskip_quiet']}; busy and one chunk fits "
            f"{c['lskip_fits']}; busy with the wait, the chunk's size or the rate unknown {c['lskip_no_est']}); no lookup sent {c['lskips']}")
    bp = busy_phases(arm, root)
    if bp:
        pts = [(b["share"], b["ttft"]) for b in bp if b["share"] is not None and b["ttft"] is not None]
        r = corr([p[0] for p in pts], [p[1] for p in pts])
        out(f"    {label} its busy phases (mean TTFT s / the host's share of the middle link while the traffic was on): "
            + ", ".join(f"{b['phase'] + 1}{b['type']} {_f(b['ttft'])} / {_f(None if b['share'] is None else 100 * b['share'], 1)} %" for b in bp)
            + f"; r(share, TTFT) = {_f(r)} over {len(pts)} phase(s)")
    return {"cost": cost, "counters": {k: v for k, v in c.items() if k.startswith(("bl_", "abl_", "lskip")) or k in ("sent", "lookup_s")}, "busy_phases": bp,
            "hits": {k: {x: tab[k][x] for x in ("hits", "loaded", "recomputed", "hits_all_cpu")} for k in tab}}


# ---------------------------------------------------------------------------------------------- the checks per arm
def effect(arm, live=False, root=None):
    """(ok, reasons): stage 2's check of the middle link, plus -- keyed on the engine's banner, not on the arm's letter -- the twin's
    poller for every arm that reads the twin."""
    ok, reasons = A.effect(arm, live=live, root=root)
    reasons = list(reasons)
    if not live and "SCHED NET TWIN ACTIVE" in serve_log(arm, root) and not any("the twin's poller answered" in r for r in reasons):
        _, share = A.twin_by_state(arm, root)
        if share is None or share < MIN_TWIN_OK:
            reasons.append("the twin's poller answered in %s of its records (< %.0f %%)"
                           % ("none" if share is None else "%.0f %%" % (100 * share), 100 * MIN_TWIN_OK))
    reasons += cpu_effect(arm, live=live, root=root)
    reasons += ssd_effect(arm, live=live, root=root)          # 12-15: [] for every schedule without a drive-busy letter
    return not reasons, reasons


def cpu_effect(arm, live=False, root=None):
    """12-11, a schedule with CPU-busy phases (letters c, x): the reasons the CPU job did NOT run as the schedule says -- [] when it
    did, and [] for every schedule without such a letter. The dynamic run's checks (analyze_changing_load_pilot.other_jobs: the job
    started in exactly the phases that want it and in no other, it did not die, the driver ended, no writer started, the whole box
    at least its CPU_MIN, 85 %, busy while it ran), and two of this experiment's: every start carried the driver's worker count, and
    the box was under CPU_MAX_QUIET % busy on average while no CPU job ran."""
    sched, _ph, txt = A.schedule_of(arm, root)
    if not sched or not any(c in CPU_LETTERS for c in sched):
        return []
    import analyze_changing_load_pilot as R  # noqa: E402 -- the dynamic run's reader: its check of the other jobs against a schedule
    try:
        with open(A.lg(root, f"cpu_busy_{arm}.csv"), errors="replace") as fh:
            cpu_csv = fh.read()
    except OSError:
        cpu_csv = ""
    as_cpu = tuple("c" if c in CPU_LETTERS else "q" for c in sched)           # the CPU job's phases, in the dynamic run's letters
    oj = R.other_jobs(txt, cpu_csv, live=live, schedule=as_cpu)
    reasons = list(oj["bad"])
    m = re.search(r"DRIVER START .*?cpu_workers=(\d+)", txt)
    got = re.findall(r"CPUJOB START t=\d+ workers=(\d+)", txt)
    if m and any(w != m.group(1) for w in got):
        reasons.append(f"a CPU job started with {sorted(set(got))} workers, the driver's count is {m.group(1)}")
    if not live and not got:
        reasons.append("no CPU job wrote its START line")
    starts = [int(x) for x in re.findall(r"CPUJOB START t=(\d+)", txt)]; ends = [int(x) for x in re.findall(r"CPUJOB END t=(\d+)", txt)]
    spans = list(zip(starts, ends + [float("inf")] * (len(starts) - len(ends))))
    rows = []
    for line in cpu_csv.splitlines()[1:]:
        try:
            t, u = line.split(","); rows.append((int(t), float(u)))
        except ValueError:
            pass
    outside = [u for t, u in rows if not any(a - 10 <= t <= b + 10 for a, b in spans)]
    if len(outside) >= 12 and st.mean(outside) >= CPU_MAX_QUIET:
        reasons.append(f"CPU {st.mean(outside):.0f} % busy on average while no CPU job ran, registered under {CPU_MAX_QUIET:.0f} %")
    return reasons


# ---------------------------------------------------------------------------------------------- the readings
def load_session(p, root=None):
    sched, ph = None, 200
    for k in ALL_ARMS:
        sched, ph, _ = A.schedule_of(arm_name(p, k), root)
        if sched:
            break
    return sched, ph, {k: S1.ttft_by_index(arm_name(p, k), root) for k in ALL_ARMS}


def pooled(sessions, root=None, seed=0, n=2000):
    """{phase type or 'whole': {'means', 'r1', 'r2', 'r3', 'u_t', 'r4', 'added'}} pooled over the sessions (stage 2's paired block
    bootstrap). The readings added on 12-09 draw from a generator of their own, so the registered readings' numbers are the ones this
    reader gave before the addendum."""
    data = {p: load_session(p, root) for p in sessions}
    rng = random.Random(seed)
    rng_added = random.Random(seed + 1)
    rng_lookup = random.Random(seed + 2)                     # T284: the lookup's readings draw from a generator of their own, too
    out = {}
    for key in KEYS:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        means = {}
        for k in ALL_ARMS:
            vals = [v for (s, ph, arms) in data.values() for i, v in arms[k].items() if sel(i, s, ph)]
            means[k] = st.mean(vals) if vals else None
        row = {"means": means}
        d1 = A.paired(data, "v", "t", sel, rng, n)
        row["r1"] = {"d": d1, "verdict": A.verdict(d1, "HELPS", "LEVEL", "HURTS")}
        d2 = A.paired(data, "v", "u", sel, rng, n)
        row["r2"] = {"d": d2, "verdict": A.verdict(d2, "HELPS", "LEVEL", "HURTS")}
        base = {k: means[k] for k in FIXED if means[k] is not None}
        if means["v"] is not None and len(base) == len(FIXED):
            best = min(base, key=base.get); d3 = A.paired(data, "v", best, sel, rng, n)
            row["r3"] = {"best": best, "d": d3, "verdict": A.verdict(d3, "LEADS", "FOLLOWS", "BEHIND")}
        else:
            row["r3"] = {"best": None, "d": None, "verdict": "RUNNING"}
        du = A.paired(data, "u", "t", sel, rng, n)
        row["u_t"] = {"d": du, "verdict": A.verdict(du, "HELPS", "LEVEL", "HURTS")}
        d4t = A.paired(data, "t", "b", sel, rng, n); d4v = A.paired(data, "v", "b", sel, rng, n)
        row["r4"] = {"t_b": {"d": d4t, "verdict": A.verdict(d4t, "HELPS", "LEVEL", "HURTS")},
                     "v_b": {"d": d4v, "verdict": A.verdict(d4v, "HELPS", "LEVEL", "HURTS")}}
        row["added"] = {}
        for name, ka, kb, _what in ADDED:                    # 12-09, described: the rows without the twin
            dd = A.paired(data, ka, kb, sel, rng_added, n)
            row["added"][name] = {"d": dd, "verdict": A.verdict(dd, "HELPS", "LEVEL", "HURTS")}
        row["lookup"] = {}
        for name, ka, kb, _what in LOOKUP:                   # 12-10 (T284), described: the lookup in one exchange, and the skip
            dd = A.paired(data, ka, kb, sel, rng_lookup, n)
            row["lookup"][name] = {"d": dd, "verdict": A.verdict(dd, "HELPS", "LEVEL", "HURTS")}
        out[key] = row
    return out


def lookup_section(pairs, root=None, out=print):
    """T284: the lookup's lines for [(label, arm)] -- nothing at all unless one of them carried a switch of the lookup or is one of
    its arms with a log (a session without p, q and r prints what it printed before)."""
    res = {}
    if not any(serve_log(arm, root) and arm_letter(arm) in LOOKUP_ARMS for _l, arm in pairs):
        return res
    out("  the lookup at arrival (added 12-10, described): its cost per arm on the scheduler's path, the batched exchange, the skip, "
        "and each arm's busy phases beside the host's share of the link")
    for label, arm in pairs:
        x = lookup_lines(label, arm, root, out)
        if x is not None:
            res[label] = x
    # each pair phase by phase: the same busy phase in both arms (the same requests by index), so the phase's place in the run -- the
    # cache fills, later phases are faster in every arm -- cancels; what is left to compare is the TTFT's difference beside the share's
    by = {}
    for label, arm in pairs:
        by.setdefault(arm[:-len("vX_s16b4")], {})[arm_letter(arm)] = (label, arm)
    for _p, arms in by.items():
        for name, ka, kb, _what in LOOKUP:
            if ka not in arms or kb not in arms:
                continue
            a, b = busy_phases(arms[ka][1], root), busy_phases(arms[kb][1], root)
            rows = [(x["phase"], x["type"], x["ttft"] - y["ttft"], None if x["share"] is None or y["share"] is None else 100 * (x["share"] - y["share"]))
                    for x, y in zip(a, b) if x["phase"] == y["phase"] and x["ttft"] is not None and y["ttft"] is not None]
            if not rows:
                continue
            pts = [(r[3], r[2]) for r in rows if r[3] is not None]
            rr = corr([p[0] for p in pts], [p[1] for p in pts])
            out(f"    {arms[ka][0]} - {arms[kb][0]} per busy phase (TTFT s / the host's share of the link, points): "
                + ", ".join(f"{j + 1}{c} {d:+.2f} / {_f(s, 1) if s is None else format(s, '+.1f')}" for j, c, d, s in rows)
                + f"; r(share's difference, TTFT's difference) = {_f(rr)} over {len(pts)} phase(s)")
            res[f"{arms[ka][0]} - {arms[kb][0]}"] = {"phases": rows, "r": rr}
    return res


def arm_letter(arm):
    m = re.search(r"v([a-z])_s16b4$", arm)
    return m.group(1) if m else ""


_f, _d = A._f, A._d


def _pct(a, b):
    return "--" if not b else f"{100.0 * a / b:.0f} %"


def preload_lines(label, arm, root=None, out=print):
    """The preload's table for one arm: a line per phase type and the whole run, then the hook's counters."""
    tab = preload_table(arm, root)
    if tab is None:
        return None
    for key in tab:
        r = tab[key]
        out(f"    {label} {NAME[key]:11s}: hits {r['hits']}, in CPU memory at admission {r['hits_all_cpu']} ({_pct(r['hits_all_cpu'], r['hits'])}); "
            f"loaded {r['loaded']}, recomputed {r['recomputed']} | preloads: a remote part while waiting {r['remote_waiting']}, queued {r['queued']}, "
            f"started {r['started']}, finished before admission {r['finished_before']} (+ {r['partial_before']} in part), after {r['finished_after']} "
            f"(in flight {r['in_flight_at_admission']}, not started {r['not_started_at_admission']}), abandoned {r['abandoned']}; the gate refused "
            f"{r['gate_refused']}{_cut_note(r)}, dropped at the start {r['gate_dropped']}, no estimate {r['no_estimate']}, the CPU tier's room {r['cpu_room_refused']}; "
            f"of the queued, in CPU memory at admission {r['queued_all_cpu_at_admission']} of {r['queued_decided']} "
            f"({r['cpu_seen_unfinished']} of them with a worker's half unfinished: the rule read the other rank); "
            f"{r['bytes'] / 1e9:.2f} GB in {r['seconds']:.1f} s")
    c = hook_counters(arm, root)
    out(f"    {label} the hook: lookups at arrival {c['sent']} (mean {_f(c['lookup_ms_mean'], 1)} ms, longest {_f(c['lookup_ms_max'], 1)} ms); "
        f"preloads started {c['net_started']} (per worker), whole {c['net_done']}, in part {c['net_partial']}, a chunk did not come {c['net_fail']}, "
        f"no room in the pinned budget {c['no_room']}, store-path waits for CPU room {c['cpu_stalls']}, errors {c['errors']}; "
        f"{c['net_bytes'] / 1e9:.2f} GB in {c['net_seconds']:.1f} s")
    out(f"    {label} the guard: {c['fg_ops']} lookups / admission-time loads on the workers' connections; the promoter waited {c['yields']} time(s), "
        f"{c['yield_s']:.1f} s in all, longest {c['yield_max_ms']} ms, gave up waiting {c['yield_timeouts']} time(s)")
    if c["gate_checks"] and c["gate_self"]:              # 12-09: the deadline gate without the twin (arm d)
        out(f"    {label} the gate (no twin): consulted {c['gate_checks']} (the self flag read quiet {c['gate_quiet']}, busy {c['gate_busy']}); "
            f"fits {c['gate_fit']} ({c['gate_fit_busy']} on a busy path), refused {c['gate_skip']}, dropped at the start {c['gate_drop']}, "
            f"no wait estimate {c['gate_no_wait']}, no rate {c['gate_no_rate']}; priced at the worker's own fresh rate {c['gate_own_priced']}, "
            f"the quiet rate {c['gate_quiet_priced']}, the last slow read held {c['gate_held_priced']}, the slow threshold {c['gate_floor_priced']}")
    elif c["gate_checks"]:
        out(f"    {label} the gate: consulted {c['gate_checks']} (quiet {c['gate_quiet']}, busy {c['gate_busy']}, the flag from the host's own port "
            f"{c['gate_fallback']}); fits {c['gate_fit']} ({c['gate_fit_busy']} on a busy path), refused {c['gate_skip']}, dropped at the start "
            f"{c['gate_drop']}, no wait estimate {c['gate_no_wait']}, no rate {c['gate_no_rate']}, priced at the twin's left bandwidth "
            f"{c['gate_left_priced']}; the twin read busy in {c['twin_busy_records']} record(s)")
    if c["pred_s"] is not None:
        out(f"    {label} the wait predictor: predicted {_f(c['pred_s'])} s, actual {_f(c['actual_s'])} s, mean absolute error {_f(c['abs_err_s'])} s")
    return {"phases": tab, "counters": c}


def blind_lines(label, arm, root=None, out=print):
    """The smarter blind rule's own lines: its flag's counters and its decisions against the middle link's state."""
    if not serve_log(arm, root):
        return None
    c = hook_counters(arm, root); ag = A.against_state(arm, root)
    out(f"    {label} the self flag: {c['self_samples']} sample(s) of its own remote reads, {c['self_slow']} slow in {c['self_streaks']} streak(s), "
        f"{c['self_flips']} flip(s); probes {c['probes']} ({c['self_probes']} while the flag read busy)")
    out(f"    {label} decisions on hits with a remote part, AGAINST the middle link's state / all: "
        + ", ".join(f"{s} {ag[s][1]}/{ag[s][0]}" for s in ("quiet", "steady", "on", "off")))
    return {"self": {k: c[k] for k in ("self_samples", "self_slow", "self_streaks", "self_flips", "self_probes", "probes")}, "against_state": ag}


def report(sessions, root=None, out=print, n=2000):
    r = pooled(sessions, root, n=n)
    out(f"T281 both decisions on the network tier, sessions {' '.join(sessions)} (t decision 1 + the twin; u + the preload; v + the twin's "
        f"deadline gate; b the blind rule with its flag from its own loads; n always recompute; a always load; added 12-09, run after "
        f"the other cells: c b + the preload, d c + the deadline gate on the host's own measurements)")
    for key, row in r.items():
        m = row["means"]
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {_f(m[k])}" for k in ALL_ARMS if m[k] is not None))
        out(f"               R1 v - t {_d(row['r1']['d'])} -> {row['r1']['verdict']}"
            + f" | R2 v - u {_d(row['r2']['d'])} -> {row['r2']['verdict']}"
            + f" | R3 v - best fixed ({row['r3']['best']}) {_d(row['r3']['d'])} -> {row['r3']['verdict']}"
            + f" | u - t {_d(row['u_t']['d'])} -> {row['u_t']['verdict']} (described)")
        out(f"               R4 t - b {_d(row['r4']['t_b']['d'])} -> {row['r4']['t_b']['verdict']} | v - b {_d(row['r4']['v_b']['d'])} -> {row['r4']['v_b']['verdict']}")
        ad = row["added"]
        out("               added 12-09 (described; c and d ran after the cells they are compared with): "
            + " | ".join(f"{ka} - {kb} {_d(ad[name]['d'])} -> {ad[name]['verdict']}" for name, ka, kb, _what in ADDED))
        if any(m[k] is not None for k in LOOKUP_ARMS):       # 12-10 (T284): only in a session that ran one of the lookup's arms
            lk = row["lookup"]
            out("               added 12-10 (described; the lookup in one exchange, and the skip): "
                + " | ".join(f"{ka} - {kb} {_d(lk[name]['d'])} -> {lk[name]['verdict']}" for name, ka, kb, _what in LOOKUP))
    out("  the preload, per session and arm:")
    pre, blind, react, blind_added = {}, {}, {}, {}
    for p in sessions:
        for k in ("t",) + PRELOAD_ARMS + ADDED_ARMS + LOOKUP_ARMS:
            x = preload_lines(f"{p} {k}", arm_name(p, k), root, out)
            if x is not None:
                pre[f"{p} {k}"] = x
    out("  the smarter blind rule and the reaction to the middle link's switches (per session):")
    for p in sessions:
        x = blind_lines(f"{p} b", arm_name(p, "b"), root, out)
        if x is not None:
            blind[p] = x
        for k in ADDED_ARMS:                                 # 12-09: c and d carry the self flag too, fed by their preloads' reads as well
            x = blind_lines(f"{p} {k}", arm_name(p, k), root, out)
            if x is not None:
                blind_added[f"{p} {k}"] = x
        react[p] = A.reaction_lines([(f"{p} {k}", arm_name(p, k)) for k in REACT_ARMS + ADDED_ARMS], root, out)
    res = {"readings": r, "preload": pre, "blind": blind, "blind_added": blind_added, "reaction": react}
    look = lookup_section([(f"{p} {k}", arm_name(p, k)) for p in sessions for k in LOOKUP_COST_ARMS], root, out)
    if look:                                                 # T284: only in a session that ran one of the lookup's arms
        res["lookup"] = look
    return res


def pilot(prefix, root=None, out=print, n=2000):
    out(f"T281 PILOT {prefix} (t decision 1 + the twin; u + the preload from the remote tier; v + the twin's deadline gate; b the blind "
        f"rule with its flag from its own loads)")
    res = {}
    for k in ("t",) + PRELOAD_ARMS + ("b",):
        arm = arm_name(prefix, k)
        sched, ph, _ = A.schedule_of(arm, root)
        t = S1.ttft_by_index(arm, root)
        if not t and not sched:
            continue
        per = {c: [v for i, v in t.items() if A.phase(i, sched, ph) == c] for c in ("q", "t", "o")}
        row = {"requests": len(t), "ttft": {c: (st.mean(v) if v else None) for c, v in per.items()}}
        out(f"  {k}: {row['requests']} requests; mean TTFT quiet {_f(row['ttft']['q'])} s, steady busy {_f(row['ttft']['t'])} s, on-off {_f(row['ttft']['o'])} s")
        row["preload"] = preload_lines(k, arm, root, out)
        if k == "b":
            row["blind"] = blind_lines(k, arm, root, out)
        if k in REACT_ARMS:
            row["reaction"] = A.reaction_lines([(k, arm)], root, out).get(k)
        res[k] = row
    noise = pooled([prefix], root, n=n)
    out("  the noise the bars are set against (one session, per request by index, the 25-request block bootstrap SE):")
    for key in KEYS:
        row = noise[key]
        out(f"    {NAME[key]:11s}: v - t {_d(row['r1']['d'])} | v - u {_d(row['r2']['d'])} | u - t {_d(row['u_t']['d'])} | t - b {_d(row['r4']['t_b']['d'])} "
            f"| v - b {_d(row['r4']['v_b']['d'])}")
    res["noise"] = noise
    out("  read from it before the registration binds: the preload runs (started, bytes, finished before admission) and the control "
        "shows none; the guard holds (the promoter waited, nothing in the lookups' or the loads' times says they queued behind it); "
        "what the deadline gate refused in the busy phases and at which rate it priced; whether u already differs from t; and for b: "
        "does its flag turn busy after its slow loads and clear on a probe (its flips, its decisions against the link's state, its "
        "reaction delay beside t's)")
    return res


# ---------------------------------------------------------------------------------------------- T282: the remote cache on a drive
DRIVE_ARMS = ("v", "d", "u", "c", "a")                     # one session; always recompute is reused from stage 3 (it never loads)
DRIVE_WHAT = {"v": "decision 1 + decision 2, both using the twin", "d": "decision 1 + decision 2, own measurements",
              "u": "decision 1 using the twin + always preload", "c": "decision 1 + always preload", "a": "always load"}
DRIVE_READINGS = (("d_v", "d", "v", "both decisions: without against with the twin"),
                  ("c_u", "c", "u", "always preload: without against with the twin"),
                  ("v_u", "v", "u", "does deciding when to preload help, with the twin"),
                  ("d_c", "d", "c", "does deciding when to preload help, without the twin"))
HIT = re.compile(r"Reqid: cmpl-rlkv(\d+)-[^,\s]+,? Total tokens \d+, .*?LMCache hit tokens: (\d+)")
BLOCK = A.BLOCK


def hit_share(arm, root=None):
    """The share of the arm's requests with a hit. `share`: LMCache's own line per request (hit tokens > 0; every arm has it).
    `share_decisions`: the requests whose decision line shows a hit over the same requests -- the measure behind "about 27 %" at
    45 GB (None in an arm with no rule: always load prints no decision line). None without a serve log."""
    text = serve_log(arm, root)
    if not text:
        return None
    hit = {}
    for m in HIT.finditer(text):
        i = int(m.group(1)); hit[i] = max(hit.get(i, 0), int(m.group(2)))
    n = len(hit); k = sum(1 for v in hit.values() if v > 0)
    dec = [d for d in requests(text).values() if d["hits"] is not None]
    kd = sum(1 for d in dec if (d["hc"] + d["hs"]) > 0)
    return {"requests": n, "with_hit": k, "share": (k / n) if n else None, "decisions": len(dec), "decisions_with_hit": kd,
            "share_decisions": (kd / n) if (n and dec) else None}


def server_io(arm, root=None):
    """What the cache server moved during the arm (its STATS after minus before): GETs and their bytes, PUT bytes, evictions, and
    -- the disk store -- the bytes read from the drive and what the store held at the end. None without both records."""
    s = S1.server_stats(arm, root)
    b, a = s.get("before"), s.get("after")
    if not b or not a:
        return None
    d = lambda k: a.get(k, 0) - b.get(k, 0)  # noqa: E731
    return {"store": a.get("store", "memory"), "bypass": a.get("bypass"), "cap_bytes": a.get("cap_bytes"), "gets": d("gets"),
            "get_hits": d("get_hits"), "get_misses": d("get_misses"), "get_bytes": d("bytes_out"), "put_bytes": d("bytes_in"),
            "evictions": d("evictions"), "drive_read_bytes": d("read_bytes") if "read_bytes" in a else None,
            "drive_write_bytes": d("write_bytes") if "write_bytes" in a else None, "read_errors": d("read_errors") if "read_errors" in a else None,
            "write_errors": d("write_errors") if "write_errors" in a else None, "held_bytes_at_end": a.get("disk_bytes", a.get("bytes")),
            "keys_at_end": a.get("keys")}


def mean_se(t, sel, sched, ph, rng, n):
    """(mean, within-run SE, requests) of one arm's TTFT over the requests sel() keeps: the SE is the 25-request block bootstrap's,
    the same blocks the paired readings draw. None with under 30 requests."""
    d = {i: v for i, v in t.items() if sel(i, sched, ph)}
    if len(d) < 30:
        return None
    blocks = []
    for b0 in range(0, max(d) + 1, BLOCK):
        bl = [d[i] for i in range(b0, b0 + BLOCK) if i in d]
        if bl:
            blocks.append(bl)
    bs = [st.mean(v for bl in rng.choices(blocks, k=len(blocks)) for v in bl) for _ in range(n)]
    return st.mean(d.values()), st.stdev(bs), len(d)


def drive_arm_lines(label, arm, root=None, out=print):
    """Per arm: the share of requests with a hit, what the server served, the drive guard's summary."""
    res = {"hit": hit_share(arm, root), "server": server_io(arm, root), "guard": G.summary(arm, root)}
    h, s, g = res["hit"], res["server"], res["guard"]
    if h:
        out(f"    {label} requests with a hit: {h['with_hit']} of {h['requests']} ({_pct(h['with_hit'], h['requests'])}; LMCache's line per request)"
            + (f"; by the rule's decision lines {h['decisions_with_hit']} of {h['requests']} ({_pct(h['decisions_with_hit'], h['requests'])})"
               if h["share_decisions"] is not None else "; no decision lines (no rule in this arm)")
            + " -- at 45 GB in memory: about 27 % (decision lines); the local tier of the published table: about 86 %")
    if s:
        out(f"    {label} the cache server ({s['store']}"
            + (f", reads past the page cache by {s['bypass']}" if s["bypass"] else "") + f"): {s['gets']} GETs, {s['get_hits']} served, "
            f"{s['get_bytes'] / 1e9:.1f} GB out; {s['put_bytes'] / 1e9:.1f} GB stored, {s['evictions']} evicted; "
            + (f"the drive read {s['drive_read_bytes'] / 1e9:.1f} GB and wrote {s['drive_write_bytes'] / 1e9:.1f} GB "
               f"(read errors {s['read_errors']}, write errors {s['write_errors']}); " if s["drive_read_bytes"] is not None else "")
            + f"held at the end {(s['held_bytes_at_end'] or 0) / 1e9:.1f} GB in {s['keys_at_end']} chunks")
    if g:
        out(f"    {label} the drive guard: {g['answered']} of {g['samples']} samples answered; the slowest read of a chunk per sample: median "
            f"{_f(g['read_ms_median'], 1)} ms, worst {_f(g['read_ms_worst'], 1)} ms; the slowest write {_f(g['write_ms_worst'], 1)} ms; the largest "
            f"write backlog {g['backlog_max_bytes'] / 1e9:.2f} GB; the device up to {_f(g['dev_read_mb_s_max'], 0)} MB/s read, "
            f"{_f(g['dev_write_mb_s_max'], 0)} MB/s written; errors {g['errors']}, no room {g['put_no_room']}; "
            + (f"STOPPED THE ARM: {g['stopped']}" if g["stopped"] else "no stop"))
    return res


def drive_session(prefix, reuse=(), root=None, seed=0, n=2000, controls=()):
    """{phase type or 'whole': {'means': {arm: (mean, SE, requests) | None}, 'readings': {name: {'d', 'verdict'}}, 'against_a':
    {arm: {'d', 'verdict'}}, 'recompute': (mean, requests) | None}} for ONE session. Every difference is by request index with the
    within-run block bootstrap SE; the words are described, not registered across sessions."""
    sched, ph = None, 200
    for k in DRIVE_ARMS + LOOKUP_ARMS:                       # T284: a session of the lookup's arms alone has its schedule too
        sched, ph, _ = A.schedule_of(arm_name(prefix, k), root)
        if sched:
            break
    arms = {k: S1.ttft_by_index(arm_name(prefix, k), root) for k in DRIVE_ARMS}
    data = {prefix: (sched, ph, arms)}
    old = [load_session(p, root) for p in reuse]
    rng = random.Random(seed)
    # 12-10 (T284): the lookup's arms, when the session ran them -- from a generator of their own, so every number above them is the
    # one this reader gave before
    look = {k: S1.ttft_by_index(arm_name(prefix, k), root) for k in LOOKUP_ARMS}
    data_l = {prefix: (sched, ph, dict(arms, **look))}
    rng_l = random.Random(seed + 2)
    # the lookup's arms against their controls in ANOTHER session of the same setting (--controls): by request index like every
    # other difference, but the two arms did not run side by side -- the SE is within-run and the run-to-run variation is not in it
    ctrl = {p: load_session(p, root)[2] for p in controls}
    rng_c = random.Random(seed + 3)
    out = {}
    for key in keys_of(sched):
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        row = {"means": {k: mean_se(arms[k], sel, sched, ph, rng, n) for k in DRIVE_ARMS}, "readings": {}, "against_a": {}}
        if any(look.values()):
            row["lookup_means"] = {k: mean_se(look[k], sel, sched, ph, rng_l, n) for k in LOOKUP_ARMS}
            row["lookup"] = {}
            for name, ka, kb, _what in LOOKUP:
                d = A.paired(data_l, ka, kb, sel, rng_l, n)
                row["lookup"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS")}
            row["lookup_against_a"] = {}
            for k in LOOKUP_ARMS:
                d = A.paired(data_l, k, "a", sel, rng_l, n)
                row["lookup_against_a"][k] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS")}
            row["lookup_controls"] = {}
            for p, carms in ctrl.items():
                row["lookup_controls"][p] = {}
                for name, ka, kb, _what in LOOKUP:
                    if kb in LOOKUP_ARMS:
                        continue
                    d = A.paired({prefix: (sched, ph, {ka: look[ka], kb: carms[kb]})}, ka, kb, sel, rng_c, n)
                    row["lookup_controls"][p][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS")}
        for name, ka, kb, _what in DRIVE_READINGS:
            d = A.paired(data, ka, kb, sel, rng, n)
            row["readings"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS")}
        for k in DRIVE_ARMS[:-1]:
            d = A.paired(data, k, "a", sel, rng, n)
            row["against_a"][k] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS")}
        vals = [v for (s, p2, o) in old for i, v in o["n"].items() if sel(i, s, p2)]
        row["recompute"] = (st.mean(vals), len(vals)) if vals else None
        out[key] = row
    return out


def _m(x):
    return "--" if x is None else f"{x[0]:.2f} +- {x[1]:.2f}"


def drive_report(prefix, reuse=(), root=None, out=print, n=2000, controls=()):
    r = drive_session(prefix, reuse, root, n=n, controls=controls)
    out(f"T282 the network tier with the remote cache on a drive (400 GB behind the cache server), session {prefix} -- ONE SESSION: "
        f"every SE below is WITHIN THE RUN (the 25-request block bootstrap) and carries no run-to-run variation; the words are "
        f"DESCRIBED at 2 such SE, none is a registered verdict")
    out("  arms: " + "; ".join(f"{k} {DRIVE_WHAT[k]}" for k in DRIVE_ARMS)
        + ("; always recompute is NOT run here -- reused from stage 3 (" + " ".join(reuse) + ", the 45 GB memory store: it never loads)"
           if reuse else "; always recompute is not run here (it never loads) and no stage 3 session was named to reuse it from"))
    for key, row in r.items():
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {_m(row['means'][k])}" for k in DRIVE_ARMS)
            + (f"  | n (reused from stage 3) {row['recompute'][0]:.2f}" if row["recompute"] else ""))
        out("               " + " | ".join(f"{ka} - {kb} {_d(row['readings'][name]['d'])} -> {row['readings'][name]['verdict']}"
                                           for name, ka, kb, _what in DRIVE_READINGS))
        out("               against always load: " + " | ".join(f"{k} - a {_d(row['against_a'][k]['d'])} -> {row['against_a'][k]['verdict']}"
                                                                for k in DRIVE_ARMS[:-1]))
        if "lookup" in row:                                  # 12-10 (T284): only in a session that ran one of the lookup's arms
            out("               added 12-10 (the lookup in one exchange: p = u, q = c, y = v with it; r = p + the skip): "
                + "  ".join(f"{k} {_m(row['lookup_means'][k])}" for k in LOOKUP_ARMS if row["lookup_means"][k] is not None) + " | "
                + " | ".join(f"{ka} - {kb} {_d(row['lookup'][name]['d'])} -> {row['lookup'][name]['verdict']}" for name, ka, kb, _what in LOOKUP)
                + " | against always load: " + " | ".join(f"{k} - a {_d(row['lookup_against_a'][k]['d'])} -> {row['lookup_against_a'][k]['verdict']}"
                                                          for k in LOOKUP_ARMS))
            for p, rows in row["lookup_controls"].items():
                out(f"               against the controls of ANOTHER session ({p}; not run side by side: the SE is within-run and does not carry "
                    f"the run-to-run variation): " + " | ".join(f"{ka} - {kb}[{p}] {_d(rows[name]['d'])} -> {rows[name]['verdict']}"
                                                                for name, ka, kb, _what in LOOKUP if name in rows))
    ran = [k for k in LOOKUP_ARMS if serve_log(arm_name(prefix, k), root) or S1.ttft_by_index(arm_name(prefix, k), root)]
    out("  per arm: the hit share, the cache server, the drive guard")
    per, pre = {}, {}
    for k in DRIVE_ARMS + tuple(ran):
        arm = arm_name(prefix, k)
        if not serve_log(arm, root) and not S1.ttft_by_index(arm, root):
            out(f"    {k}: RUNNING (no log yet)")
            continue
        per[k] = drive_arm_lines(k, arm, root, out)
    out("  the preload, per arm:")
    for k in DRIVE_ARMS[:-1] + tuple(ran):
        x = preload_lines(k, arm_name(prefix, k), root, out)
        if x is not None:
            pre[k] = x
    res = {"one_session": True, "session": prefix, "reused_recompute_from": list(reuse), "readings": r, "arms": per, "preload": pre}
    look = lookup_section([(k, arm_name(prefix, k)) for k in LOOKUP_COST_ARMS]
                          + [(f"{k}[{p}]", arm_name(p, k)) for p in controls for k in ("u", "c", "v")], root, out)
    if look:
        res["lookup"] = look
    if controls:
        res["controls_from"] = list(controls)
    return res


def drive_pilot(prefix, root=None, out=print):
    arm = arm_name(prefix, "u")
    out(f"T282 PILOT {prefix} -- the remote cache on a drive, arm u only (decision 1 using the twin + always preload); NOT a result")
    sched, ph, _ = A.schedule_of(arm, root)
    t = S1.ttft_by_index(arm, root)
    if not t and not sched and not serve_log(arm, root):
        out("  u: RUNNING (no log yet)")
        return {}
    per = {c: [v for i, v in t.items() if A.phase(i, sched, ph) == c] for c in ("q", "t", "o")}
    row = {"requests": len(t), "ttft": {c: (st.mean(v) if v else None) for c, v in per.items()}}
    out(f"  u: {row['requests']} requests; mean TTFT quiet {_f(row['ttft']['q'])} s, steady busy {_f(row['ttft']['t'])} s, on-off {_f(row['ttft']['o'])} s")
    row.update(drive_arm_lines("u", arm, root, out))
    row["preload"] = preload_lines("u", arm, root, out)
    out("  read from it before the session: the store is on the drive and its reads bypass the page cache (the server's line above); "
        "the drive guard answered throughout and stopped nothing; a read of a chunk took what the quiet drive gives (the median) and "
        "the write backlog stayed small; and the hit share -- with 300 requests the store is far from its cap, so this share says "
        "only that hits are served from the drive, not what the share will be at 2,000 requests")
    return {"u": row}


# ---------------------------------------------------------------------------------------------- T285: decision 2 fetches what fits
def fit_counters(arm, root=None):
    """The fit's own counters over the arm (the scheduler's are its own; the workers' are summed: each worker cuts its own half)."""
    stats = proc_stats(serve_log(arm, root))
    s = lambda k: counter(stats, k, "sum")  # noqa: E731
    m = lambda k: counter(stats, k, "max")  # noqa: E731
    return {"set": any("pf_net_fit_checks" in d for d in stats.values()), "mode": m("pf_net_gate"), "checks": m("pf_net_fit_checks"),
            "sent_none": m("pf_net_fit_sent_none"), "sent_zero": m("pf_net_fit_sent_zero"), "books": m("pf_net_fit_books"),
            "cut": s("pf_net_fit_cut"), "asked": s("pf_net_fit_asked"), "kept": s("pf_net_fit_kept"), "whole": s("pf_net_fit_whole"),
            "none": s("pf_net_fit_none"), "blind": s("pf_net_fit_blind"), "recut": s("pf_net_fit_recut"), "recut_keys": s("pf_net_fit_recut_keys")}


def fit_lines(label, arm, root=None, out=print):
    """T285, one arm: per phase type the hits at admission -- recomputed, in CPU memory whole / in part / not at all, loaded from the
    remote tier -- and, for an arm in fit mode, the cuts (by request, from the workers' lines) and the fit's counters."""
    tab = preload_table(arm, root)
    if tab is None:
        return None
    for key in tab:
        r = tab[key]
        out(f"    {label} {NAME[key]:11s}: hits {r['hits']}: recomputed at admission {r['recomputed']}; in CPU memory at admission whole "
            f"{r['hits_all_cpu']} / in part {r['hits_part_cpu']} ({r['chunks_cpu_of_part']} of their {r['chunks_of_part']} chunks) / not at all "
            f"{r['hits_no_cpu']}; loaded from the remote tier {r['loaded']}"
            + (f" | the fit, by request: kept whole {r['fit_whole']}, cut to a prefix {r['fit_cut']} ({r['fit_kept']} of {r['fit_asked']} chunks kept, "
               f"summed over the workers), nothing fits {r['fit_none']}, without a number {r['fit_blind']}, cut again at the start {r['fit_recut']} "
               f"({r['fit_recut_chunks']} chunk(s) fewer); the two workers given different numbers {r['fit_uneven_k']}, keeping different "
               f"numbers of chunks {r['fit_uneven_kept']}" if r["fit_mode"] else ""))
    side = one_sided(arm, root)
    if side:
        for key in side:
            x = side[key]
            out(f"    {label} {NAME[key]:11s}: one worker and not the other: preloads refused or dropped by one worker only {x['refused_some']} "
                f"(by every worker {x['refused_all']}); chunks held at admission by one worker and not the other {x['chunks']}; hits priced as whole in "
                f"CPU memory: every worker held them {x['cpu_both'][0]} ({_f(x['cpu_both'][1])} s from admission to the first token), a worker did "
                f"not {x['cpu_not_both'][0]} ({_f(x['cpu_not_both'][1])} s)")
    c = fit_counters(arm, root)
    if c["set"]:
        out(f"    {label} the fit's counters: the scheduler computed a number at {c['checks']} waiting arrival(s) from {c['books']} worker book(s) "
            f"(none sent, no chunk measured yet: {c['sent_none']}; zero sent: {c['sent_zero']}); the workers (summed): kept whole {c['whole']}, "
            f"cut {c['cut']} ({c['kept']} of {c['asked']} chunks kept), nothing fits {c['none']}, without a number {c['blind']}, cut again at "
            f"the start {c['recut']} ({c['recut_keys']} chunk(s) fewer)")
    return {"phases": {k: {x: tab[k][x] for x in tab[k] if x.startswith(("fit_", "hits", "chunks_")) or x in ("recomputed", "loaded")} for k in tab},
            "counters": c, "one_sided": side}


def fit_session(prefix, controls=(), reuse=(), root=None, seed=0, n=2000):
    """{'sources': {arm: the session its numbers come from}, 'rows': {phase type or 'whole': {'means', 'readings', 'recompute'}}} for
    ONE session of the fit's arms. An arm of FIT_BASE the session did not run is taken from the first of `controls` that ran it: the
    difference is still by request index, but the two arms did not run side by side -- the SE is within-run and carries no
    run-to-run variation (stage 3: the host's share of the busy link varies between runs by more than that SE)."""
    sched, ph = None, 200
    for p in (prefix,) + tuple(controls):                     # the session's own schedule; before its first arm starts, a control's
        for k in FIT_ARMS + FIT_BASE:
            sched, ph, _ = A.schedule_of(arm_name(p, k), root)
            if sched:
                break
        if sched:
            break
    arms, src = {}, {}
    for k in FIT_ARMS + FIT_BASE:
        arms[k] = S1.ttft_by_index(arm_name(prefix, k), root)
        if arms[k]:
            src[k] = prefix
        elif k in FIT_BASE:
            for p in controls:
                t = S1.ttft_by_index(arm_name(p, k), root)
                if t:
                    arms[k], src[k] = t, p
                    break
    data = {prefix: (sched, ph, arms)}
    old = [load_session(p, root) for p in reuse]
    rng = random.Random(seed + 5)
    rows = {}
    for key in keys_of(sched):
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        row = {"means": {k: (mean_se(arms[k], sel, sched, ph, rng, n) if arms[k] else None) for k in FIT_ARMS + FIT_BASE}, "readings": {}}
        for name, ka, kb, _what in FIT_READINGS:
            d = A.paired(data, ka, kb, sel, rng, n) if (arms[ka] and arms[kb]) else None
            row["readings"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS"), "side_by_side": src.get(ka) == src.get(kb)}
        vals = [v for (s, p2, o) in old for i, v in o["n"].items() if sel(i, s, p2)]
        row["recompute"] = (st.mean(vals), len(vals)) if vals else None
        rows[key] = row
    return {"sources": src, "rows": rows}


def fit_report(prefix, controls=(), reuse=(), root=None, out=print, n=2000):
    r = fit_session(prefix, controls, reuse, root, n=n)
    src, rows = r["sources"], r["rows"]
    out(f"T285 decision 2 fetches what fits (the network tier, the remote cache on a drive), session {prefix} -- ONE SESSION: every SE below "
        f"is WITHIN THE RUN (the 25-request block bootstrap) and carries no run-to-run variation; the words are DESCRIBED at 2 such SE, "
        f"none is a registered verdict")
    shown = [k for k in FIT_ARMS + FIT_BASE if k in src]
    out("  arms: " + "; ".join(f"{k} {FIT_WHAT[k]}" + ("" if src[k] == prefix else f" [from {src[k]}: NOT run side by side]") for k in shown)
        + ("" if shown else "RUNNING (no arm has a result yet)"))
    for key, row in rows.items():
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {_m(row['means'][k])}" for k in shown)
            + (f"  | n (reused from stage 3) {row['recompute'][0]:.2f}" if row["recompute"] else ""))
        if any(ka in src and kb in src for _n, ka, kb, _w in FIT_READINGS):
            out("               " + " | ".join(
                f"{ka} - {kb} {_d(row['readings'][name]['d'])} -> {row['readings'][name]['verdict']}" + ("" if row["readings"][name]["side_by_side"] else " (not side by side)")
                for name, ka, kb, _what in FIT_READINGS if ka in src and kb in src))
    out("  the readings: " + "; ".join(f"{ka} - {kb}: {what}" for _n, ka, kb, what in FIT_READINGS if ka in src and kb in src))
    out("  per arm, the hits at admission and the fit (an arm from another session is read from that session's log):")
    per, pre = {}, {}
    for k in shown:
        if k == "a":
            continue
        x = fit_lines(k, arm_name(src[k], k), root, out)
        if x is not None:
            per[k] = x
    out("  the preload, per arm of this session:")
    for k in shown:
        if src[k] == prefix and k != "a":
            x = preload_lines(k, arm_name(prefix, k), root, out)
            if x is not None:
                pre[k] = x
    return {"one_session": True, "session": prefix, "controls_from": {k: v for k, v in src.items() if v != prefix},
            "reused_recompute_from": list(reuse), "readings": rows, "arms": per, "preload": pre}


def _names_after(rest, flag):
    out = []
    if flag in rest:
        for x in rest[rest.index(flag) + 1:]:
            if x.startswith("--"):
                break
            out.append(x)
    return out


# ------------------------------------------------------------------------------- T286: the remote fetch waits for pinned room
ROOM_ARMS = ("m", "x", "z", "j")
ROOM_BASE = ("p", "q", "h", "i")
ROOM_WHAT = {"m": "p + the wait for pinned room (decision 1 using the twin; a fetch that finds the pinned budget full waits instead of ending)",
             "x": "q + the wait for pinned room (no twin)", "z": "h + the wait for pinned room (fetches what fits, and waits for room; the twin)",
             "j": "i + the wait for pinned room (no twin)", "p": "decision 1 using the twin + always preload, the arrival lookup in one exchange",
             "q": "decision 1 + always preload, the arrival lookup in one exchange (no twin)",
             "h": "decision 2 fetches what fits, with the twin, the arrival lookup in one exchange", "i": "the same without the twin"}
ROOM_READINGS = (("m_p", "m", "p", "does waiting for pinned room beat always preload, with the twin"),
                 ("x_q", "x", "q", "does waiting for pinned room beat always preload, without the twin"),
                 ("x_m", "x", "m", "waiting for pinned room: without against with the twin"),
                 ("z_h", "z", "h", "the wait for pinned room on top of fetching what fits, with the twin"),
                 ("z_p", "z", "p", "what fits and when, against always preload, with the twin"),
                 ("j_i", "j", "i", "the wait for pinned room on top of fetching what fits, without the twin"),
                 ("j_q", "j", "q", "what fits and when, against always preload, without the twin"))
PF_RW = re.compile(r"RLKV-PF-NET-W req=cmpl-rlkv(\d+)-\S+ keys=(\d+) got=(\d+) .*? end=(\w+) .*?room_waits=(\d+) room_ms=(\d+)")
ROOM_COUNTERS = ("waits", "got", "admitted", "timeouts", "wait_ms", "fetches", "done")


def room_counters(arm, root=None):
    """The wait's own counters over the arm, summed over the workers (each waits for its own budget); 'set' only when the engine
    carried the switch; no_room / cpu_stalls / cpu_room_refused are every arm's."""
    stats = proc_stats(serve_log(arm, root))
    s = lambda k: counter(stats, k, "sum")  # noqa: E731
    out = {k: s("pf_net_room_" + k) for k in ROOM_COUNTERS}
    out.update({"set": any("pf_net_room_on" in d for d in stats.values()), "on": counter(stats, "pf_net_room_on", "max"),
                "wait_max_ms": counter(stats, "pf_net_room_wait_max_ms", "max"), "no_room": s("pf_no_room"), "cpu_stalls": s("pf_cpu_stalls"),
                "cpu_room_refused": s("pf_skip_cpu_room")})
    return out


def room_waited(text):
    """{request index: {'waits', 'ms', 'ends'}} -- the requests a fetch of which waited for pinned room (the workers' fetch lines)."""
    out = {}
    for ln in text.splitlines():
        if "room_waits=" not in ln:
            continue
        m = PF_RW.search(ln)
        if m and int(m.group(5)) > 0:
            d = out.setdefault(int(m.group(1)), {"waits": 0, "ms": 0, "ends": []})
            d["waits"] += int(m.group(5)); d["ms"] += int(m.group(6)); d["ends"].append(m.group(4))
    return out


def room_table(arm, root=None):
    """{phase type or 'whole': counts} of the arm's requests with a preload -- whole in CPU memory on every worker at admission, cut
    by the budget (a fetch ended for room), still loading, not started -- and of those a fetch of which waited for room; None
    without a serve log."""
    text = serve_log(arm, root)
    if not text:
        return None
    sched, ph, _ = A.schedule_of(arm, root)
    reqs = requests(text); waited = room_waited(text)
    out = {}
    for key in KEYS:
        sel = {i: d for i, d in reqs.items() if (key == "whole" or A.phase(i, sched, ph) == key)}
        queued = {i: d for i, d in sel.items() if d["queued"]}
        w = [i for i in queued if i in waited]
        hit = [d for d in sel.values() if d["hits"] is not None and (d["hc"] + d["hs"]) > 0]
        out[key] = {"preloaded": len(queued), "whole": sum(1 for d in queued.values() if d["adm"] == "done"),
                    "cut_by_budget": sum(1 for d in queued.values() if d["adm"] == "partial" or "no_room" in d["ends"]),
                    "loading": sum(1 for d in queued.values() if d["adm"] == "loading"), "not_started": sum(1 for d in queued.values() if d["adm"] == "queued"),
                    "waited": len(w), "waited_s": sum(waited[i]["ms"] for i in w) / 1000.0,
                    "waited_whole": sum(1 for i in w if queued[i]["adm"] == "done"),
                    "hits": len(hit), "hits_all_cpu": sum(1 for d in hit if d["hs"] == 0)}
    return out


def room_session(prefixes, root=None, seed=0, n=2000):
    """{'sessions': [...], 'arms': {arm: [the sessions that ran it]}, 'rows': {phase type or 'whole': {'means': {arm: mean | None},
    'by_session': {session: {arm: (mean, SE, requests) | None}}, 'readings': {name: {'d', 'verdict', 'by_session', 'same_sign'}}}}}.
    Every difference is by request index within a session; the pooled SE is the 25-request block bootstrap over all the named
    sessions' blocks (stage 2's paired()), a session's own over its own blocks."""
    data = {}
    for p in prefixes:
        sched, ph = None, 200
        for k in ROOM_ARMS + ROOM_BASE:
            sched, ph, _ = A.schedule_of(arm_name(p, k), root)
            if sched:
                break
        data[p] = (sched, ph, {k: S1.ttft_by_index(arm_name(p, k), root) for k in ROOM_ARMS + ROOM_BASE})
    ran = {k: [p for p in prefixes if data[p][2][k]] for k in ROOM_ARMS + ROOM_BASE}
    rng = random.Random(seed + 6)
    rows = {}
    for key in KEYS:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        means = {}
        for k in ROOM_ARMS + ROOM_BASE:
            vals = [v for (s, ph, arms) in data.values() for i, v in arms[k].items() if sel(i, s, ph)]
            means[k] = st.mean(vals) if vals else None
        row = {"means": means, "by_session": {p: {k: (mean_se(arms[k], sel, s, ph, rng, n) if arms[k] else None) for k in ROOM_ARMS + ROOM_BASE}
                                              for p, (s, ph, arms) in data.items()}, "readings": {}}
        for name, ka, kb, _what in ROOM_READINGS:
            d = A.paired(data, ka, kb, sel, rng, n)
            each = {p: A.paired({p: data[p]}, ka, kb, sel, rng, n) for p in prefixes}
            got = [e[0] for e in each.values() if e is not None]
            row["readings"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS"), "by_session": each,
                                     "same_sign": (True if (all(g < 0 for g in got) or all(g > 0 for g in got)) else
                                                   (False if (any(g < 0 for g in got) and any(g > 0 for g in got)) else None)) if len(got) >= 2 else None}
        rows[key] = row
    return {"sessions": list(prefixes), "arms": ran, "rows": rows}


def room_lines(label, arm, root=None, out=print):
    """One arm of one session: the wait's counters and, per phase type, where its preloads stood at admission."""
    tab = room_table(arm, root)
    if tab is None:
        return None
    c = room_counters(arm, root)
    out(f"    {label} " + (f"the wait for pinned room (workers summed): waited {c['waits']} time(s) -- room returned {c['got']}, ended by the request's own "
                           f"admission {c['admitted']}, by the cap {c['timeouts']}; {c['wait_ms'] / 1000.0:.1f} s in all, longest {c['wait_max_ms'] / 1000.0:.1f} s; "
                           f"fetches that waited {c['fetches']}, of them finished whole {c['done']}; " if c["set"] else "no wait for pinned room in this arm; ")
        + f"fetches ended for room (pf_no_room) {c['no_room']}; the store path's waits for room {c['cpu_stalls']}, preloads refused for them {c['cpu_room_refused']}")
    for key in KEYS:
        r = tab[key]
        out(f"    {label} {NAME[key]:11s}: requests with a preload {r['preloaded']}: whole in CPU memory on every worker at admission {r['whole']} "
            f"({_pct(r['whole'], r['preloaded'])}), cut by the budget {r['cut_by_budget']}, still loading {r['loading']}, not started {r['not_started']}; "
            f"hits the rule saw whole in CPU memory {r['hits_all_cpu']} of {r['hits']} ({_pct(r['hits_all_cpu'], r['hits'])})"
            + (f"; a fetch waited for room in {r['waited']} ({r['waited_s']:.1f} s), {r['waited_whole']} of them whole at admission" if c["set"] else ""))
    return {"counters": c, "phases": tab}


def room_report(prefixes, root=None, out=print, n=2000):
    r = room_session(prefixes, root, n=n)
    ran, rows = r["arms"], r["rows"]
    shown = [k for k in ROOM_ARMS + ROOM_BASE if ran[k]]
    out(f"T286 the remote fetch waits for pinned room (the network tier, the remote cache on a drive), session(s) {' '.join(prefixes)}: "
        f"differences by request index within a session, pooled over the sessions with the 25-request block bootstrap over all their "
        f"blocks; HELPS / LEVEL / HURTS at 2 such SE (the registration's bars decide what a word is worth)")
    out("  arms: " + ("; ".join(f"{k} {ROOM_WHAT[k]}" + ("" if len(ran[k]) == len(prefixes) else f" [only in {' '.join(ran[k])}]") for k in shown)
                      if shown else "RUNNING (no arm has a result yet)"))
    for key, row in rows.items():
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {row['means'][k]:.2f}" for k in shown)
            + ("" if len(prefixes) < 2 else "   (by session: " + " / ".join(" ".join(f"{k} {_m(row['by_session'][p][k])}" for k in shown) for p in prefixes) + ")"))
        for name, ka, kb, _what in ROOM_READINGS:
            x = row["readings"][name]
            if not (ran[ka] and ran[kb]):
                continue
            out(f"               {ka} - {kb} {_d(x['d'])} -> {x['verdict']}"
                + ("" if len(prefixes) < 2 else " (by session " + " / ".join(_d(x["by_session"][p]) for p in prefixes)
                   + (": the same sign)" if x["same_sign"] else (": the sessions DISAGREE in sign)" if x["same_sign"] is False else ")"))))
    out("  the readings: " + "; ".join(f"{ka} - {kb}: {what}" for _n, ka, kb, what in ROOM_READINGS if ran[ka] and ran[kb]))
    out("  the mechanism, per arm and session (a control shows what the budget ended; an arm with the wait shows what waited instead):")
    mech = {}
    for p in prefixes:
        for k in shown:
            if p in ran[k]:
                x = room_lines(f"{k} {p}", arm_name(p, k), root, out)
                if x is not None:
                    mech.setdefault(p, {})[k] = x
    return {"sessions": list(prefixes), "arms": ran, "readings": rows, "mechanism": mech}


# ------------------------------------------------------------------------------- T288: decision 2 as on the local tier
PORT_ARMS = ("s", "e", "w", "l")
PORT_BASE = ("p", "q")
PORT_TAIL = ("e", "l", "eo", "eb")             # the arms that carry the fit's tail (eo: T289's, read by own_report)
PORT_WHAT = {"s": "decision 1 using the twin + always preload, on the better path (the lookup at admission in one exchange, a fetch waits for pinned room)",
             "e": "s + decision 2: the number of chunks that fits first, the rest behind every first-pass preload",
             "w": "s without the twin", "l": "e without the twin",
             "p": "decision 1 using the twin + always preload, the path as it was (the arrival lookup in one exchange)", "q": "p without the twin"}
PORT_READINGS = (("e_s", "e", "s", "does decision 2 beat always preload on the same path, with the twin"),
                 ("l_w", "l", "w", "does decision 2 beat always preload on the same path, without the twin"),
                 ("s_p", "s", "p", "the better path, always preload, with the twin"),
                 ("w_q", "w", "q", "the better path, always preload, without the twin"),
                 ("e_p", "e", "p", "decision 2 on the better path against always preload on the path as it was, with the twin"),
                 ("l_q", "l", "q", "the same without the twin"),
                 ("s_w", "s", "w", "the twin, always preload on the better path"),
                 ("e_l", "e", "l", "the twin, decision 2 on the better path"))
DEC_RTT = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*? rtt_us=(\d+)")
TAIL_COUNTERS = ("queued", "started", "keys", "bytes", "ms", "stale", "gap", "nothing", "only_admitted", "end_done", "end_admitted", "end_no_room",
                 "end_preempted", "end_fail")


def tail_counters(arm, root=None):
    """The fit's tail over the arm, summed over the workers; 'set' only when the engine carried the switch."""
    stats = proc_stats(serve_log(arm, root))
    out = {k: counter(stats, "pf_net_tail_" + k, "sum") for k in TAIL_COUNTERS}
    out.update({"set": any("pf_net_tail_on" in d for d in stats.values()), "on": counter(stats, "pf_net_tail_on", "max")})
    return out


def admission_rtt(arm, root=None):
    """{phase type or 'whole': (decisions, the mean ms LMCache's own lookup took before decision 1 -- the rule's line, rtt_us)}."""
    sched, ph, _ = A.schedule_of(arm, root)
    rtt = {}
    for m in DEC_RTT.finditer(serve_log(arm, root)):
        rtt[int(m.group(1))] = int(m.group(2)) / 1000.0        # a request's last decision
    out = {}
    for key in keys_of(sched):
        v = [x for i, x in rtt.items() if key == "whole" or A.phase(i, sched, ph) == key]
        out[key] = (len(v), st.mean(v) if v else None)
    return out


def port_session(prefixes, root=None, seed=0, n=2000):
    """As room_session(), for the arms of decision 2 as on the local tier: {'sessions', 'arms': {arm: [sessions]}, 'rows': {phase type or
    'whole': {'means', 'by_session', 'readings': {name: {'d', 'verdict', 'by_session', 'same_sign'}}}}}; the phase types are the
    sessions' own (keys_of)."""
    data, keys = {}, []
    for p in prefixes:
        sched, ph = None, 200
        for k in PORT_ARMS + PORT_BASE:
            sched, ph, _ = A.schedule_of(arm_name(p, k), root)
            if sched:
                break
        data[p] = (sched, ph, {k: S1.ttft_by_index(arm_name(p, k), root) for k in PORT_ARMS + PORT_BASE})
        keys += [k for k in keys_of(sched) if k not in keys and k != "whole"]
    ran = {k: [p for p in prefixes if data[p][2][k]] for k in PORT_ARMS + PORT_BASE}
    rng = random.Random(seed + 8)
    rows = {}
    for key in [k for k in ("q", "t", "o", "c", "x") if k in keys] + ["whole"]:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        means = {}
        for k in PORT_ARMS + PORT_BASE:
            vals = [v for (s, ph, arms) in data.values() for i, v in arms[k].items() if sel(i, s, ph)]
            means[k] = st.mean(vals) if vals else None
        row = {"means": means, "by_session": {p: {k: (mean_se(arms[k], sel, s, ph, rng, n) if arms[k] else None) for k in PORT_ARMS + PORT_BASE}
                                              for p, (s, ph, arms) in data.items()}, "readings": {}}
        for name, ka, kb, _what in PORT_READINGS:
            both = {p: data[p] for p in prefixes if data[p][2][ka] and data[p][2][kb]}      # the sessions that ran the pair
            d = A.paired(both, ka, kb, sel, rng, n) if both else None
            each = {p: A.paired({p: both[p]}, ka, kb, sel, rng, n) if p in both else None for p in prefixes}
            got = [e[0] for e in each.values() if e is not None]
            row["readings"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS"), "by_session": each,
                                     "same_sign": (all(g < 0 for g in got) or all(g > 0 for g in got)) if len(got) >= 2 else None}
        rows[key] = row
    return {"sessions": list(prefixes), "arms": ran, "rows": rows}


def port_lines(k, p, arm, root=None, out=print):
    """One arm of one session: the tail, the waits for room, the lookup at admission; then per phase type the hits at admission."""
    tab = preload_table(arm, root)
    if tab is None:
        return None
    t, room, h, rtt, one = tail_counters(arm, root), room_counters(arm, root), hook_counters(arm, root), admission_rtt(arm, root), one_sided(arm, root) or {}
    label = f"{k} {p}"
    if t["set"]:
        out(f"    {label} the fit's tail (workers summed): queued {t['queued']}, taken up {t['started']} time(s), {t['keys']} chunk(s) fetched "
            f"({t['bytes'] / 1e9:.1f} GB in {t['ms'] / 1000.0:.0f} s); the turns ended: the hit's last chunk {t['end_done']}, admitted {t['end_admitted']}, no "
            f"pinned room {t['end_no_room']}, a first-pass preload came {t['end_preempted']}, a chunk did not come {t['end_fail']}; its request admitted or "
            f"dropped before its turn {t['stale']}" + ("" if k in PORT_TAIL else " -- UNEXPECTED: this arm must carry no tail"))
    elif k in PORT_TAIL:
        out(f"    {label} NO TAIL in this arm's log -- it should carry one")
    out(f"    {label} " + (f"waits for pinned room {room['waits']} ({room['wait_ms'] / 1000.0:.0f} s; room returned {room['got']}, ended by the admission "
                           f"{room['admitted']}, by the cap {room['timeouts']})" if room["set"] else "no wait for pinned room in this arm")
        + f"; fetches ended for room {room['no_room']}; the lookup at admission: "
        + (f"{h['abl_lookups']} answered in one exchange, mean {h['abl_ms_mean']:.1f} ms (longest {h['abl_ms_max']:.0f}), fallbacks {h['abl_fallbacks']} "
           f"({h['abl_errors']} failed exchange(s))" if h["abl_set"] and h["abl_lookups"] else
           (f"NONE answered in one exchange, fallbacks {h['abl_fallbacks']}" if h["abl_set"] else "LMCache's own path"))
        + (f"; as the rule timed it {rtt['whole'][1]:.0f} ms a decision ({rtt['whole'][0] * rtt['whole'][1] / 1000.0:.0f} s in all)" if rtt["whole"][1] is not None else "")
        + (f"; chunks held at admission by one worker and not the other {one['whole']['chunks']}" if one else ""))
    for key, r in tab.items():
        out(f"    {label} {NAME[key]:11s}: hits {r['hits']}: in CPU memory at admission whole {r['hits_all_cpu']} ({_pct(r['hits_all_cpu'], r['hits'])}), "
            f"in part {r['hits_part_cpu']}, none {r['hits_no_cpu']}; recomputed at admission {r['recomputed']} ({_pct(r['recomputed'], r['hits'])})"
            + (f"; the lookup at admission {rtt[key][1]:.0f} ms" if rtt.get(key) and rtt[key][1] is not None else "")
            + (f"; one worker only {one[key]['chunks']} chunk(s)" if key in one else ""))
    return {"tail": t, "room": room, "admission_lookup": {x: h[x] for x in ("abl_set", "abl_lookups", "abl_ms_mean", "abl_ms_max", "abl_fallbacks", "abl_errors")},
            "admission_rtt": rtt, "one_sided": one, "phases": tab}


def port_report(prefixes, root=None, out=print, n=2000):
    r = port_session(prefixes, root, n=n)
    ran, rows = r["arms"], r["rows"]
    shown = [k for k in PORT_ARMS + PORT_BASE if ran[k]]
    out(f"T288 decision 2 as on the local tier (the network tier, the remote cache on a drive), session(s) {' '.join(prefixes)}: differences by "
        f"request index within a session, pooled over the sessions with the 25-request block bootstrap over all their blocks (no "
        f"session-to-session variation in it); HELPS / LEVEL / HURTS at 2 such SE; the registered readings are e - s and l - w on the whole run")
    out("  arms: " + ("; ".join(f"{k} {PORT_WHAT[k]}" + ("" if len(ran[k]) == len(prefixes) else f" [only in {' '.join(ran[k])}]") for k in shown)
                      if shown else "RUNNING (no arm has a result yet)"))
    for key, row in rows.items():
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {row['means'][k]:.2f}" if row["means"][k] is not None else f"{k} -" for k in shown)
            + ("" if len(prefixes) < 2 else "   (by session: " + " / ".join(" ".join(f"{k} {_m(row['by_session'][p][k])}" for k in shown) for p in prefixes) + ")"))
        for name, ka, kb, _what in PORT_READINGS:
            x = row["readings"][name]
            if not (ran[ka] and ran[kb]):
                continue
            out(f"               {ka} - {kb} {_d(x['d'])} -> {x['verdict']}"
                + ("" if len(prefixes) < 2 else " (by session " + " / ".join(_d(x["by_session"][p]) for p in prefixes)
                   + (": the same sign)" if x["same_sign"] else (": the sessions DISAGREE in sign)" if x["same_sign"] is False else ")"))))
    out("  the readings: " + "; ".join(f"{ka} - {kb}: {what}" for _n, ka, kb, what in PORT_READINGS if ran[ka] and ran[kb]))
    claims = {}
    for name, ka, kb, row_name in (("e_s", "e", "s", "with the twin"), ("l_w", "l", "w", "without the twin")):
        x = rows["whole"]["readings"][name]
        if x["d"] is None:
            continue
        dm, se, _n = x["d"]
        claims[name] = {"beats": dm < -2 * se and x["same_sign"] is not False, "costs_nothing": dm <= 2 * se, "two_sessions": x["same_sign"] is not None}
        out(f"  the claim \"decision 2 beats always preload on the same path\", {row_name}: {'STANDS' if claims[name]['beats'] else 'FAILS'} ({ka} - {kb} {_d(x['d'])}, "
            f"the bar {-2 * se:.2f} s" + (f"; the sessions {'agree' if x['same_sign'] else 'DISAGREE'} in sign" if x["same_sign"] is not None else "; ONE session so far: no registered verdict")
            + f"); \"it costs nothing against always preload\": {'STANDS' if claims[name]['costs_nothing'] else 'FAILS'}")
    out("  the mechanism, per arm and session:")
    mech = {}
    for p in prefixes:
        for k in shown:
            if p in ran[k]:
                x = port_lines(k, p, arm_name(p, k), root, out)
                if x is not None:
                    mech.setdefault(p, {})[k] = x
    res = {"sessions": list(prefixes), "arms": ran, "readings": rows, "claims": claims, "mechanism": mech}
    own = own_report(prefixes, root, out, n)                 # T289: nothing at all unless one of its two arms ran
    if own:
        res["own_rate"] = own
    either = either_report(prefixes, root, out, n)           # 12-17: nothing at all unless eb ran
    if either:
        res["either"] = either
    return res


# ------------------------------------------------------------------------------- T289: the twin and the host's own rate
OWN_NEW = ("so", "eo")
OWN_ARMS = ("s", "so", "e", "eo")
OWN_WHAT = {"s": "decision 1 using the twin + always preload, on the better path", "so": "s + the own rate: while the twin reads quiet, the remote "
            "tier at the slower of the quiet path's rate and the host's own fresh one",
            "e": "s + decision 2 (fetches what fits first)", "eo": "e + the own rate"}
OWN_READINGS = (("so_s", "so", "s", "what the own rate is worth, always preload"), ("eo_e", "eo", "e", "what the own rate is worth, decision 1 + decision 2"),
                ("eo_so", "eo", "so", "does decision 2 beat always preload, both with the own rate"), ("e_s", "e", "s", "the same, both without it"))
OWN_BOTH = "cx"                          # the CPU-busy and the link + CPU phases together
DRIVE_BOTH = "sy"                        # 12-15: the drive-busy and the link + drive phases together
OWN_COUNTERS = ("checks", "none", "used", "changed")
DEC_OWN = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=\d+ hC=(\d+) hS=(\d+) p_us=(\d+) .*?rS_mbps=(\d+) .*?class=(\w+) .*?t_load_ms=(\d+) ([^\n]*)")
RETRIEVED = re.compile(r"\[req_id=cmpl-rlkv(\d+)-\S+\] Retrieved (\d+) out of .*?cost ([\d.]+) ms")
FIT_LINE = re.compile(r"RLKV-PF-NET-FIT req=cmpl-rlkv(\d+)-\S+ k=(\d+) .*?src=(\w+)")
CHUNK_TOKENS = 256


def _name(key):
    return "CPU busy + link + CPU" if key == OWN_BOTH else ("drive busy + link + drive" if key == DRIVE_BOTH else NAME[key])


def own_keys(sched):
    """keys_of(), with the CPU-busy and the link + CPU phases together before the whole run when the schedule has both (12-15: and
    the drive-busy and the link + drive phases the same way)."""
    ks = keys_of(sched)
    ks = ks[:-1] + (OWN_BOTH,) + ks[-1:] if "c" in ks and "x" in ks else ks
    return ks[:-1] + (DRIVE_BOTH,) + ks[-1:] if "s" in ks and "y" in ks else ks


def _in(key, c):
    return key == "whole" or c == key or (key == OWN_BOTH and c in CPU_LETTERS) or (key == DRIVE_BOTH and c in DRIVE_LETTERS)


def own_session(prefixes, root=None, seed=0, n=2000):
    """As port_session(), for s so e eo: {'arms', 'rows': {phase type, OWN_BOTH or 'whole': {'means', 'readings': {name: {'d', 'verdict',
    'by_session', 'same_sign'}}}}}; None when none of the named sessions ran so or eo. Its draws are its own: nothing above moves."""
    data, keys = {}, []
    for p in prefixes:
        sched, ph = None, 200
        for k in OWN_ARMS:
            sched, ph, _ = A.schedule_of(arm_name(p, k), root)
            if sched:
                break
        data[p] = (sched, ph, {k: S1.ttft_by_index(arm_name(p, k), root) for k in OWN_ARMS})
        keys += [k for k in own_keys(sched) if k not in keys]
    ran = {k: [p for p in prefixes if data[p][2][k]] for k in OWN_ARMS}
    if not any(ran[k] for k in OWN_NEW):
        return None
    rng = random.Random(seed + 9)
    rows = {}
    for key in [k for k in ("q", "t", "o", "c", "x", OWN_BOTH, "s", "y", DRIVE_BOTH, "whole") if k in keys]:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: _in(key, A.phase(i, s, ph)))
        means = {}
        for k in OWN_ARMS:
            vals = [v for (s, ph, arms) in data.values() for i, v in arms[k].items() if sel(i, s, ph)]
            means[k] = st.mean(vals) if vals else None
        row = {"means": means, "readings": {}}
        for name, ka, kb, _what in OWN_READINGS:
            both = {p: data[p] for p in prefixes if data[p][2][ka] and data[p][2][kb]}
            d = A.paired(both, ka, kb, sel, rng, n) if both else None
            each = {p: A.paired({p: both[p]}, ka, kb, sel, rng, n) if p in both else None for p in prefixes}
            got = [e[0] for e in each.values() if e is not None]
            row["readings"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS"), "by_session": each,
                                     "same_sign": (all(g < 0 for g in got) or all(g > 0 for g in got)) if len(got) >= 2 else None}
        rows[key] = row
    return {"arms": ran, "rows": rows}


def own_table(arm, root=None):
    """{phase type, OWN_BOTH or 'whole': the arm's hits with a remote part at admission (each request's last decision): how many, loaded
    ('all'), their remote part recomputed ('recompute', or 'cpu': the CPU part alone loaded), probes; priced while the flag read quiet,
    of these at the host's own rate, and of those another choice than the quiet price's; the loaded ones with a measured time: the
    predicted, the measured (LMCache's 'Retrieved ... cost', the slower worker) and the recompute of the remote part at the line's p, as
    lists in ms; decision 2's arrivals by the source of the rate its number was computed at}; None without a serve log."""
    text = serve_log(arm, root)
    if not text:
        return None
    sched, ph, _ = A.schedule_of(arm, root)
    cost, dec, fits = {}, {}, {}
    for m in RETRIEVED.finditer(text):
        if int(m.group(2)) > 0:
            i = int(m.group(1)); cost[i] = max(cost.get(i, 0.0), float(m.group(3)))
    for m in DEC_OWN.finditer(text):
        dec[int(m.group(1))] = {"hs": int(m.group(3)), "p_us": int(m.group(4)), "cls": m.group(6), "t_load": int(m.group(7)), "rest": m.group(8)}
    for m in FIT_LINE.finditer(text):
        fits[int(m.group(1))] = m.group(3)
    out = {}
    for key in own_keys(sched):
        sel = {i: d for i, d in dec.items() if d["hs"] > 0 and _in(key, A.phase(i, sched, ph))}
        ld = [(i, d) for i, d in sel.items() if d["cls"] == "all"]
        was = {}
        for d in sel.values():
            w = re.search(r" own_was=(\w+)", d["rest"])
            if w:
                was[w.group(1) + " -> " + d["cls"]] = was.get(w.group(1) + " -> " + d["cls"], 0) + 1
        meas = [(d["t_load"], cost[i], d["hs"] * CHUNK_TOKENS * d["p_us"] / 1000.0) for i, d in ld if i in cost]
        src = {}
        for i, s in fits.items():
            if _in(key, A.phase(i, sched, ph)):
                src[s] = src.get(s, 0) + 1
        out[key] = {"hits": len(sel), "loaded": len(ld), "recompute": sum(1 for d in sel.values() if d["cls"] == "recompute"),
                    "cpu": sum(1 for d in sel.values() if d["cls"] == "cpu"), "probe": sum(1 for d in sel.values() if d["cls"] == "probe"),
                    "quiet": sum(1 for d in sel.values() if " devq=1" in " " + d["rest"]), "own_used": sum(1 for d in sel.values() if " own_used=1" in d["rest"]),
                    "own_was": was, "predicted_ms": [m[0] for m in meas], "measured_ms": [m[1] for m in meas], "recompute_ms": [m[2] for m in meas],
                    "fit_src": src}
    return out


def own_counters(arm, root=None):
    """The own rate's counters over the arm (the scheduler's alone); 'set' only when the engine carried the switch."""
    text = serve_log(arm, root)
    big = lambda key: max([int(x) for x in re.findall(r"\b%s=(\d+)" % key, text)], default=0)  # noqa: E731
    out = {k: big("sched_net_own_" + k) for k in OWN_COUNTERS}
    out.update({"set": "sched_net_own_checks=" in text, "fit": big("pf_net_gate_ownq_priced")})
    return out


def own_lines(k, p, arm, root=None, out=print):
    """One arm of one session: the own rate's counters, then per phase type the hits with a remote part and what their loads took."""
    tab = own_table(arm, root)
    if tab is None:
        return None
    c = own_counters(arm, root)
    label = f"{k} {p}"
    if c["set"]:
        out(f"    {label} the own rate: {c['checks']} remote part(s) priced while the path read quiet, {c['used']} at the host's own rate ({c['none']} without "
            f"a fresh one), the choice another than the quiet price's {c['changed']} time(s); decision 2 priced {c['fit']} arrival(s) at it"
            + ("" if k in OWN_NEW else " -- UNEXPECTED: this arm must not carry the switch"))
    elif k in OWN_NEW:
        out(f"    {label} NO OWN RATE in this arm's log -- it should carry one")
    s3 = lambda v: f"{st.median(v) / 1000.0:.2f} s (mean {st.mean(v) / 1000.0:.2f}, p90 {sorted(v)[min(len(v) - 1, int(0.9 * len(v)))] / 1000.0:.2f})"  # noqa: E731
    for key, r in tab.items():
        out(f"    {label} {_name(key):11s}: hits with a remote part {r['hits']}: loaded {r['loaded']}, the remote part recomputed {r['recompute'] + r['cpu']} "
            f"(the CPU part loaded {r['cpu']}), probes {r['probe']}; priced while the path read quiet {r['quiet']}, at the host's own rate {r['own_used']}"
            + (" (" + ", ".join(f"{a} {b}" for a, b in sorted(r["own_was"].items())) + ")" if r["own_was"] else "")
            + (f"; the loaded ones ({len(r['measured_ms'])} timed), median: predicted {s3(r['predicted_ms'])}, measured {s3(r['measured_ms'])}, recomputing "
               f"their remote part {s3(r['recompute_ms'])}" if r["measured_ms"] else "")
            + ("; decision 2's rate: " + ", ".join(f"{a} {b}" for a, b in sorted(r["fit_src"].items())) if r["fit_src"] else ""))
    return {"counters": c, "phases": tab}


def own_report(prefixes, root=None, out=print, n=2000):
    r = own_session(prefixes, root, n=n)
    if r is None:
        return None
    ran, rows = r["arms"], r["rows"]
    shown = [k for k in OWN_ARMS if ran[k]]
    out(f"T289 the twin and the host's own rate, session(s) {' '.join(prefixes)}: differences by request index within a session, the 25-request block "
        f"bootstrap over all the sessions' blocks; HELPS / LEVEL / HURTS at 2 such SE")
    out("  arms: " + "; ".join(f"{k} {OWN_WHAT[k]}" + ("" if len(ran[k]) == len(prefixes) else f" [only in {' '.join(ran[k])}]") for k in shown))
    for key, row in rows.items():
        out(f"  {_name(key):11s}: " + "  ".join(f"{k} {row['means'][k]:.2f}" if row["means"][k] is not None else f"{k} -" for k in shown))
        for name, ka, kb, _what in OWN_READINGS:
            x = row["readings"][name]
            if ran[ka] and ran[kb]:
                out(f"               {ka} - {kb} {_d(x['d'])} -> {x['verdict']}"
                    + ("" if len(prefixes) < 2 else " (by session " + " / ".join(_d(x["by_session"][p]) for p in prefixes) + ")"))
    out("  the readings: " + "; ".join(f"{ka} - {kb}: {what}" for _n, ka, kb, what in OWN_READINGS if ran[ka] and ran[kb]))
    claims = {}
    for name, ka, kb, what in (("so_s", "so", "s", "always preload"), ("eo_e", "eo", "e", "decision 1 + decision 2")):
        for key in ("whole", OWN_BOTH, DRIVE_BOTH):
            x = rows[key]["readings"][name] if key in rows else None
            if x is None or x["d"] is None:
                continue
            dm, se, _n = x["d"]
            ok = dm < -2 * se and x["same_sign"] is not False
            claims.setdefault(name, {})[key] = ok
            where = {"whole": "the whole run", OWN_BOTH: "the CPU-busy and the link + CPU phases", DRIVE_BOTH: "the drive-busy and the link + drive phases"}[key]
            out(f"  the claim \"the host's own rate helps\", {what}, {where}: "
                f"{'STANDS' if ok else 'FAILS'} ({ka} - {kb} {_d(x['d'])}, the bar {-2 * se:.2f} s"
                + ("; ONE session so far: no registered verdict across sessions)" if x["same_sign"] is None else ("; the sessions agree in sign)" if x["same_sign"] else "; the sessions DISAGREE in sign)")))
    out("  the mechanism of the own rate, per arm and session:")
    mech = {}
    for p in prefixes:
        for k in shown:
            if p in ran[k]:
                x = own_lines(k, p, arm_name(p, k), root, out)
                if x is not None:
                    mech.setdefault(p, {})[k] = x
    out("  the better path and the tail in the two new arms, as above for s and e:")
    for p in prefixes:
        for k in OWN_NEW:
            if p in ran[k]:
                x = port_lines(k, p, arm_name(p, k), root, out)
                if x is not None:
                    mech[p][k]["path"] = x
    return {"arms": ran, "readings": rows, "claims": claims, "mechanism": mech}


# ------------------------------------------------------------------------------- 12-17: busy when the twin or the own flag says so
EITHER_ARMS = ("eb", "l", "sb", "w", "eo", "n", "a")
EITHER_WHAT = {"sb": "decision 1 as in eb + always preload", "w": "decision 1 as in l + always preload", "a": "always load", "l": "decision 1 + decision 2 on the host's own measurements, no twin", "eb": "decision 1 + decision 2 using the twin, the path busy when the "
               "twin or the host's own loads say so", "eo": "the same using the twin, a quiet link priced at the host's own fastest recent read", "n": "always recompute"}
EITHER_READINGS = (("eb_l", "eb", "l"), ("eb_sb", "eb", "sb"), ("eb_w", "eb", "w"), ("eb_n", "eb", "n"), ("eb_a", "eb", "a"), ("eb_eo", "eb", "eo"),
                   ("sb_w", "sb", "w"))


def either_report(prefixes, root=None, out=print, n=2000, seed=0):
    """The session(s) of arm eb (docs/notes/network_twin_or_own_flag_2026-12-17.md): the means and eb minus each other arm by phase type,
    paired within a session; then per arm what its decisions did with the hits that had a remote part. None when eb did not run."""
    data, keys = {}, []
    for p in prefixes:
        sched, ph = None, 200
        for k in EITHER_ARMS:
            sched, ph, _ = A.schedule_of(arm_name(p, k), root)
            if sched:
                break
        data[p] = (sched, ph, {k: S1.ttft_by_index(arm_name(p, k), root) for k in EITHER_ARMS})
        keys += [k for k in own_keys(sched) if k not in keys]
    ran = {k: [p for p in prefixes if data[p][2][k]] for k in EITHER_ARMS}
    if not ran["eb"]:
        return None
    shown = [k for k in EITHER_ARMS if ran[k]]
    out(f"12-17 busy when the twin or the host's own loads say so, session(s) {' '.join(prefixes)}: differences by request index within a session, the "
        "25-request block bootstrap; HELPS / LEVEL / HURTS at 2 such SE")
    out("  arms: " + "; ".join(f"{k} {EITHER_WHAT[k]}" for k in shown))
    rng, rows = random.Random(seed + 17), {}
    for key in [k for k in ("q", "t", "o", "c", "x", OWN_BOTH, "s", "y", DRIVE_BOTH, "whole") if k in keys]:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: _in(key, A.phase(i, s, ph)))
        means = {}
        for k in shown:
            vals = [v for (s, ph, arms) in data.values() for i, v in arms[k].items() if sel(i, s, ph)]
            means[k] = st.mean(vals) if vals else None
        row = {"means": means, "readings": {}}
        out(f"  {_name(key):11s}: " + "  ".join(f"{k} {means[k]:.2f}" if means[k] is not None else f"{k} -" for k in shown))
        for name, ka, kb in EITHER_READINGS:
            both = {p: data[p] for p in prefixes if data[p][2][ka] and data[p][2][kb]}
            if not both:
                continue
            d = A.paired(both, ka, kb, sel, rng, n); each = {p: A.paired({p: both[p]}, ka, kb, sel, rng, n) for p in both}
            row["readings"][name] = {"d": d, "verdict": A.verdict(d, "HELPS", "LEVEL", "HURTS"), "by_session": each}
            out(f"               {ka} - {kb} {_d(d)} -> {row['readings'][name]['verdict']}"
                + ("" if len(both) < 2 else " (by session " + " / ".join(_d(x) for x in each.values()) + ")"))
        rows[key] = row
    mech = {}
    for p in prefixes:
        for k in shown:
            tab = own_table(arm_name(p, k), root) if p in ran[k] and k not in ("n", "a") else None
            if tab is None:
                continue
            mech.setdefault(p, {})[k] = tab
            for key, r in tab.items():
                out(f"    {k} {p} {_name(key):11s}: hits with a remote part {r['hits']}: loaded {r['loaded']}, recomputed {r['recompute'] + r['cpu']}, probes {r['probe']}; "
                    f"priced as quiet {r['quiet']}; decision 2's rate: " + (", ".join(f"{a} {b}" for a, b in sorted(r["fit_src"].items())) or "-"))
    return {"arms": ran, "readings": rows, "mechanism": mech}


# ------------------------------------------------------------------------------- 12-15: the cache server's drive busy
# docs/notes/network_busy_cache_drive_2026-12-15.md: the drive-store runner's RLKV_T282_SCHEDULE=ssd, q,t,q,s,q,y,q,s,q,y -- s the
# writer (tools/cotenants/cotenant_probe.py writer, RLKV_T282_WRITERS of them) on the tier drive, y the middle link steadily busy and
# the writer together. Arms s so e eo (T289's); the pilot runs so alone on q,s,q,y.
SSD_ON = re.compile(r"^(\d\d:\d\d:\d\d) SSD ON at feed \d+ phase (\d+) \((?:writer pid \d+|(\d+) writers, pids [\d ]+), up to (\d+) GB")
SSD_OFF = re.compile(r"^(\d\d:\d\d:\d\d) SSD OFF at feed \d+(?: phase (\d+))?(.*)$")
W_DONE = re.compile(r"^DONE (\d+) ([01]) (\d+) (.*)$")
PHASE_AT = re.compile(r"^(\d\d:\d\d:\d\d) .*? at feed \d+ phase (\d+)\b")
HMS = re.compile(r"^(\d\d:\d\d:\d\d) ")
DRIVE_PILOT = {"twin_quiet": 0.90, "read_slower": 2.0, "own_falls": 0.90}   # the pilot's three conditions (the registration's section 7)
DRIVE_KIND = re.compile(r"v([a-z]+)_s16b4$")
OWN_BANNER = "SCHED NET TWIN AND OWN RATE ACTIVE"


def writer_starts(txt):
    """The writer's starts in a driver's log, in order: [{'phase', 'writers', 'up_to_gb', 'gb' (the DONE lines' bytes), 'seconds',
    'mb_s', 'capped', 'errors', 'done' (DONE lines), 'last_error', 'off' ('phase K' | "the arm's end" | None while on)}]."""
    out, cur = [], None
    for line in txt.splitlines():
        m = SSD_ON.match(line)
        if m:
            cur = {"phase": int(m.group(2)), "writers": int(m.group(3) or 1), "up_to_gb": int(m.group(4)), "on": m.group(1), "bytes": 0,
                   "done": 0, "capped": False, "errors": 0, "last_error": "", "seconds": None, "off": None}
            out.append(cur)
            continue
        if cur is None:
            continue
        m = W_DONE.match(line)
        if m:
            cur["bytes"] += int(m.group(1)); cur["done"] += 1; cur["capped"] |= m.group(2) == "1"; cur["errors"] += int(m.group(3))
            if int(m.group(3)):
                cur["last_error"] = m.group(4)
            continue
        if "WRITER STOPPED BY ITSELF" in line:
            cur["capped"] = True
        m = SSD_OFF.match(line)
        if m and cur["off"] is None:
            a = re.search(r" after (\d+) s", line)
            if a:
                cur["seconds"] = int(a.group(1))
            else:
                h0, h1 = [sum(int(x) * f for x, f in zip(s.split(":"), (3600, 60, 1))) for s in (cur["on"], m.group(1))]
                cur["seconds"] = (h1 - h0) % 86400
            cur["capped"] |= "(its cap)" in line
            cur["off"] = f"phase {m.group(2)}" if m.group(2) else "the arm's end"
    for w in out:
        w["gb"] = w.pop("bytes") / 1e9
        w["mb_s"] = (w["gb"] * 1000.0 / w["seconds"]) if w["seconds"] else None
    return out


def _start_stamp(arm, root=None):
    """The arm's start stamp (summary.provenance of its result file): {'stamped_at', 'drive', 'serial', 'model', 'dir'}; None without the file."""
    try:
        with open(os.path.join(root or REPO, "results", "prefetch_ceiling", f"{arm}.json")) as fh:
            p = (json.load(fh).get("summary") or {}).get("provenance") or {}
    except (OSError, ValueError, AttributeError):
        return None
    tier = p.get("tier") or {}
    return {"stamped_at": p.get("stamped_at"), "drive": tier.get("drive"), "serial": tier.get("serial"), "model": tier.get("model"),
            "dir": tier.get("dir"), "error": p.get("error")}


def ssd_effect(arm, live=False, root=None, env=None):
    """12-15, a schedule with a drive-busy letter (s, y): the reasons the writer, the own rate's banner or the start stamp do NOT
    match the arm -- [] when they do, and [] for every schedule without such a letter. The writer started in exactly the phases
    that begin a drive-busy run of the schedule, at the driver's writer level, and stopped nowhere else but in a phase without it
    or at the arm's end; it never reached its cap and wrote without an error; no CPU job and no link job of stage 1 ran; at the end
    every writer of every start wrote its DONE line, the driver ended, and (RLKV_T282_WRITER_MIN_MBPS) every start wrote at least
    that rate. The own rate's banner is in so and eo and in no other arm, and so / eo used it by the end. The start stamp names the
    tier drive: its serial is RLKV_T282_TIER_SERIAL, or its serial or drive name RLKV_T282_TIER_DRIVE."""
    sched, ph, txt = A.schedule_of(arm, root)
    if not _drive_sched(sched):
        return []
    env = os.environ if env is None else env
    reasons = []
    m = re.search(r"DRIVER START .*? writers=(\d+) writer_mbps=(\S+)", txt)
    nw = int(m.group(1)) if m else None
    if m is None:
        reasons.append("the driver's start line names no writer level (writers=N writer_mbps=R): not the registered writer")
    elif env.get("RLKV_T282_WRITERS") and m.group(1) != env["RLKV_T282_WRITERS"]:
        reasons.append(f"the driver ran {m.group(1)} writer(s), the session's level is {env['RLKV_T282_WRITERS']}")
    rows = S1.feed_rows(arm, root)
    reached = min(len(sched), rows // ph + (1 if live else 0))
    starts = writer_starts(txt)
    on = {}
    for w in starts:
        on[w["phase"]] = on.get(w["phase"], 0) + 1
    first = [k for k, c in enumerate(sched) if c in DRIVE_LETTERS and (k == 0 or sched[k - 1] not in DRIVE_LETTERS)]
    for k in first:
        if k < reached and k not in on and (not live or k < reached - 1 or rows % ph > 5):
            reasons.append(f"phase {k} ({sched[k]}) has no SSD ON")
    for k, n in on.items():
        if k >= len(sched) or sched[k] not in DRIVE_LETTERS:
            reasons.append(f"SSD ON in phase {k}, which is not a drive-busy phase")
        elif k not in first:
            reasons.append(f"SSD ON in phase {k}: the writer was off inside a drive-busy run of the schedule")
        if n > 1:
            reasons.append(f"the writer started {n} times in phase {k}")
    for w in starts:
        if nw is not None and w["writers"] != nw:
            reasons.append(f"a start in phase {w['phase']} ran {w['writers']} writer(s), the driver's level is {nw}")
        if w["capped"]:
            reasons.append(f"the writer reached its cap ({w['up_to_gb']} GB a writer) in the start of phase {w['phase']}")
        if w["errors"]:
            reasons.append(f"the writer counted {w['errors']} write error(s) in the start of phase {w['phase']} ({w['last_error']})")
        off = w["off"]
        if off and off.startswith("phase "):
            k = int(off.split()[1])
            if k < len(sched) and sched[k] in DRIVE_LETTERS:
                reasons.append(f"SSD OFF in phase {k} ({sched[k]}), a drive-busy phase")
    for job in ("CPU ON", "NET ON"):
        if re.search(rf"^\d\d:\d\d:\d\d {job} ", txt, re.M):
            reasons.append(f"another job ran beside the writer ({job})")
    import analyze_changing_load_pilot as CL                          # 12-16: the job that ran (writes or reads) is the session's
    reasons += CL.ssd_job_bad(txt)
    kind = DRIVE_KIND.search(arm)
    kind = kind.group(1) if kind else ""
    text = serve_log(arm, root)
    if text and "Application startup complete" in text:
        has = OWN_BANNER in text
        if kind in OWN_NEW and not has:
            reasons.append(f"arm {kind} has no '{OWN_BANNER}' banner")
        if kind not in OWN_NEW and has:
            reasons.append(f"arm {kind} carries the own rate's banner, which only so and eo may")
    if live:
        return reasons
    if "DRIVER END" not in txt:
        reasons.append("no DRIVER END line: the driver did not end with the arm")
    if nw is not None and any(w["done"] != w["writers"] for w in starts if w["off"]):
        reasons.append("a writer of a start wrote no DONE line: " + ", ".join(f"phase {w['phase']} {w['done']} of {w['writers']}" for w in starts if w["done"] != w["writers"]))
    lo = env.get("RLKV_T282_WRITER_MIN_MBPS")
    if lo:
        slow = [w for w in starts if w["mb_s"] is not None and w["mb_s"] < float(lo)]
        if slow:
            reasons.append("the writer wrote under its level (" + lo + " MB/s): " + ", ".join(f"phase {w['phase']} {w['mb_s']:.0f} MB/s" for w in slow))
    if kind in OWN_NEW and text and OWN_BANNER in text and own_counters(arm, root)["used"] == 0:
        reasons.append(f"arm {kind} never priced a remote part at the host's own rate in a run with drive-busy phases: it ran as its control")
    stamp = _start_stamp(arm, root)
    if stamp is not None:
        why = stamp_mismatch(stamp, env)
        if why:
            reasons.append(why)
    return reasons


def stamp_mismatch(stamp, env=None):
    """Why an arm's start stamp does not name the tier drive, or None when it does. By serial when the stamp and the runner both
    have one (RLKV_T282_TIER_SERIAL, resolved by tools/drive/tier_ident.sh); otherwise the stamp's serial or drive name must be
    RLKV_T282_TIER_DRIVE (the session's word: a name or a serial) or the name the serial resolved to (RLKV_T282_TIER_NAME) -- a
    stamp taken on a partition carries no serial, and its name is the registry's for the parent disk's serial."""
    env = os.environ if env is None else env
    if stamp["stamped_at"] != "start" or stamp.get("error"):
        return f"the arm's start stamp is {stamp['stamped_at'] or 'missing'}" + (f" ({stamp['error']})" if stamp.get("error") else "")
    w_ser, w_name, want = env.get("RLKV_T282_TIER_SERIAL", ""), env.get("RLKV_T282_TIER_NAME", ""), env.get("RLKV_T282_TIER_DRIVE", "")
    if not (w_ser or w_name or want):
        return "the tier drive to compare the start stamp with is not given (RLKV_T282_TIER_DRIVE)"
    s_ser, s_drv = (stamp["serial"] or "").upper(), stamp["drive"] or ""
    if w_ser and s_ser:
        ok = s_ser == w_ser.upper()
    else:
        ok = bool(s_ser and s_ser in {x.upper() for x in (want,) if x}) or bool(s_drv and s_drv in {x for x in (w_name, want) if x})
    return None if ok else (f"the start stamp names {s_drv or 'no registered drive'} (serial {stamp['serial'] or 'none'}), not the tier drive "
                            f"{w_name or want} (serial {w_ser or 'not resolved'})")


def _epochs(hms, t0):
    """Clock times of one log (HH:MM:SS, in order) as epochs: the first within 12 h of t0, each later one not before the one ahead."""
    out, prev = [], None
    lt = time.localtime(t0)
    for h in hms:
        hh, mm, ss = (int(x) for x in h.split(":"))
        e = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, ss, 0, 0, -1))
        if prev is None:
            while e < t0 - 43200:
                e += 86400
            while e > t0 + 43200:
                e -= 86400
        else:
            while e < prev - 1:
                e += 86400
        out.append(e); prev = e
    return out


def phase_spans(txt, t0):
    """[(phase K, its start, its end)] in epochs from the driver's own lines: the DRIVER START begins phase 0, the first line that
    names phase K begins it, the next such line (or DRIVER END) ends it. A phase whose next line names a later phase than K + 1 (a
    boundary the driver had nothing to say at, e.g. after a writer's cap) is left out: where it ends is not known."""
    marks = []
    for line in txt.splitlines():
        if " DRIVER START " in line or line[9:22] == "DRIVER START ":
            m = HMS.match(line)
            if m:
                marks.append((0, m.group(1)))
            continue
        m = PHASE_AT.match(line)
        if m and int(m.group(2)) not in [k for k, _ in marks]:
            marks.append((int(m.group(2)), m.group(1)))
        elif line[9:19] == "DRIVER END":
            marks.append((None, line[:8]))
    if not marks:
        return []
    ep = _epochs([h for _, h in marks], t0)
    out = []
    for j, (k, _h) in enumerate(marks):
        nxt = marks[j + 1][0] if j + 1 < len(marks) else None
        if k is None or (nxt is not None and nxt != k + 1):
            continue
        out.append((k, ep[j], ep[j + 1] if j + 1 < len(marks) else float("inf")))
    return out


def _guard_rows(arm, root=None):
    try:
        with open(G.paths(arm, root)["csv"], newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def _num(r, k):
    try:
        return float(r[k])
    except (KeyError, ValueError, TypeError):
        return None


def guard_by_phase(arm, root=None):
    """{phase type: {'samples', 'read_ms' (the slowest chunk read of each sample with a read), 'dev_write_mb_s', 'dev_read_mb_s',
    'dev_read_await_ms', 'stop' (samples the guard marked STOP)}} -- each answered sample of logs/kv_drive_guard_<arm>.csv in the phase
    its whole interval lies in, by the driver's own clock; samples across a boundary or outside the schedule are left out."""
    sched, _ph, txt = A.schedule_of(arm, root)
    rows = [r for r in _guard_rows(arm, root) if _num(r, "t") is not None]
    if not sched or not rows:
        return {}
    ts = [_num(r, "t") for r in rows]
    iv = st.median([b - a for a, b in zip(ts, ts[1:])]) if len(ts) > 1 else 5.0
    spans = phase_spans(txt, ts[0])
    out = {}
    for r, t in zip(rows, ts):
        if r.get("ok") != "1":
            continue
        k = next((k for k, a, b in spans if a <= t - iv and t <= b), None)
        if k is None or k >= len(sched):
            continue
        d = out.setdefault(sched[k], {"samples": 0, "read_ms": [], "dev_write_mb_s": [], "dev_read_mb_s": [], "dev_read_await_ms": [], "stop": 0})
        d["samples"] += 1; d["stop"] += r.get("verdict") == "STOP"
        if _num(r, "slowest_read_ms"):
            d["read_ms"].append(_num(r, "slowest_read_ms"))
        for c in ("dev_write_mb_s", "dev_read_mb_s", "dev_read_await_ms"):
            if _num(r, c) is not None:
                d[c].append(_num(r, c))
    return out


def drive_rates(arm, root=None):
    """{phase type: {'hits' (requests whose last decision saw a remote part), 'twin_quiet' / 'twin_busy' (the twin's fresh record
    on them), 'flag_quiet' (the rule's flag read quiet), 'own_mbps' (the host's own rate on the decisions priced while the flag read
    quiet), 'busy_rs_mbps' (the rate a busy flag priced at: the host's own), 'fetch_mb_s' (each finished preload read, bytes over its
    time, by the request's index)}}; {} without a serve log."""
    text = serve_log(arm, root)
    sched, ph, _ = A.schedule_of(arm, root)
    if not text:
        return {}
    last = {}
    for line in text.splitlines():
        if "RLKV-DEC req=cmpl-rlkv" not in line:
            continue
        m = re.search(r"req=cmpl-rlkv(\d+)-\S+ .*? hS=(\d+) .*?rS_mbps=(\d+)", line)
        if m and int(m.group(2)) > 0:
            last[int(m.group(1))] = (int(m.group(3)), line)
    out = {}
    blank = lambda: {"hits": 0, "twin_quiet": 0, "twin_busy": 0, "flag_quiet": 0, "own_mbps": [], "busy_rs_mbps": [], "fetch_mb_s": []}  # noqa: E731
    for i, (rs, line) in last.items():
        d = out.setdefault(A.phase(i, sched, ph), blank())
        d["hits"] += 1
        tw = re.search(r" twin=([01])", line); q = re.search(r" devq=(\d)", line); own = re.search(r" own_mbps=(\d+)", line)
        d["twin_quiet"] += bool(tw and tw.group(1) == "0"); d["twin_busy"] += bool(tw and tw.group(1) == "1")
        d["flag_quiet"] += bool(q and q.group(1) == "1")
        if own:
            d["own_mbps"].append(int(own.group(1)))
        if q and q.group(1) == "0":
            d["busy_rs_mbps"].append(rs)
    for m in PF_W.finditer(text):
        b, ms = int(m.group(5)), int(m.group(6))
        if b > 0 and ms > 0:
            out.setdefault(A.phase(int(m.group(1)), sched, ph), blank())["fetch_mb_s"].append(b / ms / 1000.0)
    return out


def guard_replay(rows, th):
    """G.Rule over the CSV's answered and silent samples with the thresholds th: [(t, why)] -- every sample that would have stopped
    the arm, the rule started afresh after each (as under the guard's hold)."""
    rule, out = G.Rule(th), []
    for r in rows:
        t = _num(r, "t")
        if t is None:
            continue
        s = {"t": t, "ok": r.get("ok") == "1"}
        if s["ok"]:
            s.update(store="disk", slowest_read_ms=_num(r, "slowest_read_ms") or 0.0, drop_pending_bytes=int(_num(r, "drop_pending_bytes") or 0),
                     **{k: int(_num(r, k) or 0) for k in G.CUMULATIVE})
        why = rule.feed(s)
        if why:
            out.append((t, why)); rule = G.Rule(th)
    return out


def guard_room(rows, th):
    """The smallest slowest-read threshold (ms) and write-backlog threshold (bytes) at which guard_replay() stops nothing for that
    cause, the other numbers as th: what the guard's thresholds must exceed for these samples."""
    res = {}
    for key, col, why in (("SLOW_READ_MS", "slowest_read_ms", "the slowest read"), ("BACKLOG_BYTES", "drop_pending_bytes", "the write backlog")):
        vals = sorted({0.0} | {v for v in (_num(r, col) for r in rows if r.get("ok") == "1") if v is not None})
        res[key] = next((v for v in vals if v > 0 and not any(w.startswith(why) for _t, w in guard_replay(rows, dict(th, **{key: v})))), None)
    return res


def _med(v, p=None):
    if not v:
        return None
    v = sorted(v)
    return v[len(v) // 2] if p is None else v[min(len(v) - 1, int(p * len(v)))]


def busy_drive_lines(label, arm, root=None, out=print):
    """One arm: the writer's starts, then by phase type the guard's samples, the twin's reading, the own rate and the fetch rate."""
    sched, _ph, txt = A.schedule_of(arm, root)
    if not sched:
        return None
    ws, gp, dr, stamp = writer_starts(txt), guard_by_phase(arm, root), drive_rates(arm, root), _start_stamp(arm, root)
    out(f"    {label} the writer: {len(ws)} start(s)" + ("" if not ws else ": " + "; ".join(
        f"phase {w['phase']} {w['writers']} writer(s) {w['gb']:.0f} GB in {w['seconds'] if w['seconds'] is not None else '?'} s"
        + (f" ({w['mb_s']:.0f} MB/s)" if w["mb_s"] is not None else "") + (" CAPPED" if w["capped"] else "") + (f" {w['errors']} error(s)" if w["errors"] else "")
        for w in ws)))
    ks = [k for k in ("q", "t", "s", "y") if k in gp or k in dr]
    out(f"    {label} the cache server's slowest chunk read per guard sample, median (p90): "
        + "; ".join(f"{NAME[k]} {_f(_med(gp.get(k, {}).get('read_ms')), 0)} ({_f(_med(gp.get(k, {}).get('read_ms'), 0.9), 0)}) ms over {gp.get(k, {}).get('samples', 0)}"
                    for k in ks)
        + "; the drive written, median MB/s: " + ", ".join(f"{NAME[k]} {_f(_med(gp.get(k, {}).get('dev_write_mb_s')), 0)}" for k in ks)
        + "; samples marked STOP: " + str(sum(d["stop"] for d in gp.values())))
    out(f"    {label} the twin read the path quiet on the hits with a remote part: "
        + "; ".join(f"{NAME[k]} {_pct(dr[k]['twin_quiet'], dr[k]['twin_quiet'] + dr[k]['twin_busy'])} of {dr[k]['hits']}" for k in ks if k in dr)
        + " | the host's own rate (while the flag read quiet), median MB/s: "
        + ", ".join(f"{NAME[k]} {_f(_med(dr[k]['own_mbps']), 0)} ({len(dr[k]['own_mbps'])})" for k in ks if k in dr)
        + " | the preload's fetch, median MB/s: " + ", ".join(f"{NAME[k]} {_f(_med(dr[k]['fetch_mb_s']), 0)}" for k in ks if k in dr))
    if stamp is not None:
        out(f"    {label} the start stamp: drive {stamp['drive']}, serial {stamp['serial']}, {stamp['dir']} (stamped at {stamp['stamped_at']})")
    return {"writer": ws, "guard": gp, "rates": {k: {x: (v if not isinstance(v, list) else {"n": len(v), "median": _med(v)}) for x, v in d.items()} for k, d in dr.items()},
            "stamp": stamp}


def busy_drive_report(prefixes, root=None, out=print):
    """The mechanism of a session on the drive-busy schedule, per arm and session (the readings so - s, eo - e: --port-session)."""
    out(f"12-15 the cache server's drive busy, session(s) {' '.join(prefixes)}: the mechanism per arm (so - s and eo - e by phase type, over "
        f"the drive-busy and the link + drive phases together and the whole run: --port-session)")
    res = {}
    for p in prefixes:
        for k in OWN_ARMS + tuple(x for x in ALL_ARMS + FIT_ARMS + ROOM_ARMS + ("w", "l") if x not in OWN_ARMS):
            arm = arm_name(p, k)
            if not os.path.exists(A.lg(root, f"cotenant_{arm}.log")):
                continue
            x = busy_drive_lines(f"{k} {p}", arm, root, out)
            if x is not None:
                res.setdefault(p, {})[k] = x
    return {"sessions": list(prefixes), "arms": res}


def busy_drive_pilot(prefix, root=None, out=print, env=None):
    """The pilot (arm so, q,s,q,y of 200) against its three conditions; then the numbers for the registration's open slots."""
    env = os.environ if env is None else env
    arm = arm_name(prefix, "so")
    out(f"12-15 PILOT {prefix} -- the cache server's drive busy, arm so only (s + the host's own rate); NOT a result")
    sched, ph, txt = A.schedule_of(arm, root)
    t = S1.ttft_by_index(arm, root)
    if not sched and not t:
        out("  so: RUNNING (no log yet)")
        return {}
    per = {c: [v for i, v in t.items() if A.phase(i, sched, ph) == c] for c in ("q", "s", "y")}
    out(f"  so: {len(t)} requests, schedule {','.join(sched or [])} of {ph}; mean TTFT " + ", ".join(f"{NAME[c]} {_f(st.mean(v) if v else None)} s" for c, v in per.items()))
    x = busy_drive_lines("so", arm, root, out) or {}
    gp, dr, ws = guard_by_phase(arm, root), drive_rates(arm, root), x.get("writer") or []
    rows = _guard_rows(arm, root)
    th = G.thresholds(env)
    items = {}
    s_dr = dr.get("s", {})
    share = (s_dr.get("twin_quiet", 0) / (s_dr.get("twin_quiet", 0) + s_dr.get("twin_busy", 0))) if (s_dr.get("twin_quiet", 0) + s_dr.get("twin_busy", 0)) else None
    items["1"] = share is not None and share >= DRIVE_PILOT["twin_quiet"]
    out(f"  (1) the twin read the path quiet on {_pct(s_dr.get('twin_quiet', 0), s_dr.get('twin_quiet', 0) + s_dr.get('twin_busy', 0))} of the drive-busy phases' "
        f"hits with a remote part (the bar {100 * DRIVE_PILOT['twin_quiet']:.0f} %): {'PASS' if items['1'] else 'FAIL'}")
    rq, rs_ = _med(gp.get("q", {}).get("read_ms")), _med(gp.get("s", {}).get("read_ms"))
    items["2a"] = bool(rq and rs_ and rs_ >= DRIVE_PILOT["read_slower"] * rq)
    out(f"  (2a) the cache server's slowest chunk read per guard sample, median: quiet {_f(rq, 0)} ms, drive busy {_f(rs_, 0)} ms"
        + (f" ({rs_ / rq:.1f} x)" if rq and rs_ else "") + f", link + drive {_f(_med(gp.get('y', {}).get('read_ms')), 0)} ms "
        f"(the bar: drive busy >= {DRIVE_PILOT['read_slower']:g} x quiet): {'PASS' if items['2a'] else 'FAIL'}")
    oq, os_ = _med(dr.get("q", {}).get("own_mbps")), _med(dr.get("s", {}).get("own_mbps"))
    items["2b"] = bool(oq and os_ is not None and os_ <= DRIVE_PILOT["own_falls"] * oq)
    out(f"  (2b) the host's own rate while the path read quiet, median: quiet {_f(oq, 0)} MB/s ({len(dr.get('q', {}).get('own_mbps', []))}), drive busy "
        f"{_f(os_, 0)} MB/s ({len(dr.get('s', {}).get('own_mbps', []))}) (the bar: drive busy <= {DRIVE_PILOT['own_falls']:g} x quiet): {'PASS' if items['2b'] else 'FAIL'}"
        f"; the preload's fetch, median: " + ", ".join(f"{NAME[c]} {_f(_med(dr.get(c, {}).get('fetch_mb_s')), 0)} MB/s" for c in ("q", "s", "y"))
        + f"; a busy flag's rate in the link + drive phases {_f(_med(dr.get('y', {}).get('busy_rs_mbps')), 0)} MB/s")
    capped = [w for w in ws if w["capped"]]
    stops = [r for r in rows if r.get("verdict") == "STOP"]
    replay = guard_replay(rows, th)
    items["3"] = bool(ws) and not capped and not stops and not replay
    out(f"  (3) the writer: {len(ws)} start(s), {'reached its cap in ' + ', '.join('phase %d' % w['phase'] for w in capped) if capped else 'never at its cap'}; "
        f"the guard (watch only) marked {len(stops)} sample(s) STOP; with the thresholds {th} the rule stops at {len(replay)} sample(s)"
        + (" (" + "; ".join(w for _t, w in replay[:3]) + ")" if replay else "") + f": {'PASS' if items['3'] else 'FAIL'}")
    room = guard_room(rows, th)
    out(f"      for these samples to stop nothing the slowest-read threshold must be at least {_f(room['SLOW_READ_MS'], 0)} ms (with SLOW_K {th['SLOW_K']} of "
        f"SLOW_N {th['SLOW_N']}) and the backlog's at least {_f(None if room['BACKLOG_BYTES'] is None else room['BACKLOG_BYTES'] / 1e9, 2)} GB "
        f"(BACKLOG_M {th['BACKLOG_M']}); the largest backlog {max([_num(r, 'drop_pending_bytes') or 0 for r in rows] or [0]) / 1e9:.2f} GB")
    ok = all(items.values())
    out(f"  PILOT {'PASSES' if ok else 'FAILS'}" + ("" if ok else " -- " + ", ".join(f"({k})" for k, v in items.items() if not v)))
    m = re.search(r"DRIVER START .*? writers=(\d+) writer_mbps=(\S+)", txt or "")
    wr = [w["mb_s"] for w in ws if w["mb_s"] is not None]
    out(f"  for the registration's slots: the writer level {m.group(1) if m else '?'} writer(s) at {m.group(2) if m else '?'} MB/s each, the writers wrote "
        f"{_f(_med(wr), 0)} MB/s a start (median; RLKV_T282_WRITER_MIN_MBPS is set below it), the drive written {_f(_med(gp.get('s', {}).get('dev_write_mb_s')), 0)} "
        f"MB/s in the drive-busy phases (median per sample); the guard's thresholds above the numbers in (3)")
    return {"so": x, "items": items, "passes": ok, "guard_room": room, "thresholds": th}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["--room-session"] and len(a) >= 2 and not a[1].startswith("--"):     # T286
        js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
        names = []
        for x in a[1:]:
            if x.startswith("--"):
                break
            names.append(x)
        r = room_report(names)
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] == ["--port-session"] and len(a) >= 2 and not a[1].startswith("--"):     # T288
        js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
        r = port_report(_names_after(a, "--port-session"))
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] == ["--fit-session"] and len(a) >= 2 and not a[1].startswith("--"):      # T285
        js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
        r = fit_report(a[1], _names_after(a[2:], "--controls"), _names_after(a[2:], "--reuse-recompute"))
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] in (["--drive-session"], ["--drive-pilot"]) and len(a) >= 2 and not a[1].startswith("--"):
        js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
        if a[0] == "--drive-pilot":
            r = drive_pilot(a[1])
        else:
            rest = a[2:]
            reuse = []
            if "--reuse-recompute" in rest:
                for x in rest[rest.index("--reuse-recompute") + 1:]:
                    if x.startswith("--"):
                        break
                    reuse.append(x)
            ctl = []
            if "--controls" in rest:
                for x in rest[rest.index("--controls") + 1:]:
                    if x.startswith("--"):
                        break
                    ctl.append(x)
            r = drive_report(a[1], reuse, controls=ctl)
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] in (["--drive-busy-session"], ["--drive-busy-pilot"]) and len(a) >= 2 and not a[1].startswith("--"):   # 12-15
        js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
        r = busy_drive_pilot(a[1]) if a[0] == "--drive-busy-pilot" else busy_drive_report(_names_after(a, a[0]))
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] in (["--effect"], ["--effect-live"]) and len(a) >= 2:
        ok, why = effect(a[1], live=a[0] == "--effect-live")
        print(f"T281 EFFECT {a[1]}: {'OK' if ok else 'FAIL'}" + ("" if ok else " -- " + "; ".join(why)))
        return 0 if ok else 1
    js = a[a.index("--json") + 1] if "--json" in a and a.index("--json") + 1 < len(a) else None
    if a[:1] == ["--pilot"] and len(a) >= 2:
        r = pilot(a[1])
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    if a[:1] == ["--session"] and len(a) >= 2:
        names = [x for x in a[1:] if not x.startswith("--") and x != js]
        r = report(names)
        if js:
            with open(js, "w") as fh:
                json.dump(r, fh, indent=1, default=str)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
