"""
bench_client.py -- open-loop Poisson load generator + TTFT/E2EL metrics.

Reports the six metrics PCR reports (§6.1, Fig 14-16, Table 1) so results are
directly comparable: mean/P95/P99 TTFT and mean/P95/P99 E2EL.

Two measurement details that decide whether the numbers mean anything:

1. TTFT REQUIRES STREAMING. Time-to-first-token is only observable if the
   server streams; a non-streaming request returns once the whole completion
   is done, which measures E2EL and silently mislabels it TTFT. We set
   stream=true and stop the TTFT clock on the first chunk that carries a
   token. (SSE keep-alives and role-only chunks must not stop the clock.)

2. THE LOAD MUST BE OPEN-LOOP. Poisson arrivals mean a request is issued on
   schedule whether or not earlier ones have finished. A closed-loop client
   (send, await, send) throttles itself to server speed, so the queue never
   builds, TTFT never degrades, and the tail latencies PCR reports simply
   cannot appear. We fire each request on its own task at its scheduled
   arrival time and let concurrency grow.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import os
import json
import logging
import random
import statistics
import time
from dataclasses import dataclass, asdict, field
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bench")


@dataclass
class RequestResult:
    index: int
    prefix_key: str
    scheduled_at: float
    started_at: float
    ttft: float | None
    e2el: float | None
    output_tokens: int
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.ttft is not None


@dataclass
class BenchSummary:
    label: str
    request_rate: float
    n_requests: int
    n_ok: int
    n_failed: int
    duration_s: float
    achieved_rate: float
    ttft_mean: float = 0.0
    ttft_p50: float = 0.0
    ttft_p95: float = 0.0
    ttft_p99: float = 0.0
    e2el_mean: float = 0.0
    e2el_p50: float = 0.0
    e2el_p95: float = 0.0
    e2el_p99: float = 0.0
    # Scheduling fidelity: if the client itself fell behind the Poisson
    # schedule, the offered load was not what we claimed and the run is
    # not comparable to one that kept up.
    max_arrival_lag_s: float = 0.0
    # True when the server could not sustain the offered load. Latencies from
    # a saturated run are queueing artifacts and must not be compared.
    saturated: bool = False
    # Closed-loop worker count, 0 for open-loop Poisson. See run_closed_loop.
    concurrency: int = 0
    kv_offload: dict = field(default_factory=dict)
    # Provenance: git SHA, wall clock, kernel, and the env that defines what this arm
    # measured. Added 2026-08-27 because two of the week's five claim reversals came from
    # comparing arms banked days apart under different code, and NOTHING recorded either
    # fact -- provenance was inferred from file mtime, which had already lied once.
    provenance: dict = field(default_factory=dict)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * pct
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


async def run_closed_loop(session, args, reqs, t0):
    """Fixed-concurrency load: N workers, each issuing the next request as soon
    as its previous one finishes.

    WHY THIS EXISTS. Open-loop bursts were the only way we produced a scheduler
    queue, and they made TTFT unmeasurable: paired SE was 0.55s against 0.026s
    unloaded, so even a difference we KNOW is real (tiering vs no tiering,
    +1.11s) failed to reach significance. The cause is not the queue itself but
    its RANDOMNESS -- 16 requests arriving at one instant are admitted in an
    order the client and scheduler decide between them, and position within a
    burst is worth ~1.2s of TTFT.

    Closed-loop removes that. Workers pull from ONE shared cursor, so request i
    is always the i-th issued and its queue position is a property of the
    config rather than of a race. Queue depth sits at roughly
    (concurrency - what the server admits) instead of doing a random walk, and
    per-request pairing by index stays valid because the request ORDER is
    unchanged.

    Cost: arrival timing is no longer an independent variable, so this measures
    latency at a given concurrency rather than at a given offered rate. For
    comparing POLICIES that is the better instrument; for characterising a
    system's capacity, open-loop is still the right tool.
    """
    cursor = 0
    lock = asyncio.Lock()
    out: list[RequestResult] = []

    # -- P2b phase modulation (RLKV_PHASES) ---------------------------------
    # "90:8,45:1" = repeating cycle of 90s with 8 workers then 45s with 1.
    # Bursty offered load WITHOUT open-loop arrival randomness: the shared
    # cursor still fixes request order, so pairing by index stays valid; only
    # the number of concurrently active workers varies, on a clock that is a
    # property of the config. Troughs drain the queue and idle the engine --
    # the capacity warming needs to move work into (on a saturated engine the
    # P2 oracle arm measured warming as exactly work-conserving: net -40ms).
    # Phase at any timestamp is derivable offline from scheduled_at + this
    # spec, so RequestResult needs no schema change.
    phase_env = os.environ.get("RLKV_PHASES")
    if phase_env:
        _spec = [(float(a), int(b)) for a, b in
                 (p.split(":") for p in phase_env.split(","))]
        _cycle = sum(d for d, _ in _spec)
        _floor = min(n for _, n in _spec)

        def allowed_at(t: float) -> int:
            x = t % _cycle
            for d, n in _spec:
                if x < d:
                    return n
                x -= d
            return _spec[-1][1]
    else:
        allowed_at = None
        _floor = 0

    # -- bb3 index-locked phases (RLKV_IPHASES + RLKV_PAUSE_S) --------------
    # Wall-clock phases let the treatment shift which INDICES land in which
    # phase (bb2's paired analysis broke on exactly that). Index-locked
    # phases make the mapping a function of request index alone: each cycle
    # is sum(counts) indices (e.g. "83:8,13:1" = 83 at 8 workers, 13 at 1),
    # and every cycle boundary inserts a PAUSE_S zero-arrival pause -- the
    # engine drains fully, the warmer fires into genuinely free capacity,
    # and the cursor sits exactly at the burst boundary, so a lead of 12
    # covers the whole ~11-request retention window by construction.
    iphase_env = os.environ.get("RLKV_IPHASES")
    if iphase_env:
        _ispec = [(int(a), int(b)) for a, b in
                  (p.split(":") for p in iphase_env.split(","))]
        _icyc = sum(n for n, _ in _ispec)
        _pause_s = float(os.environ.get("RLKV_PAUSE_S", "20"))

        def iallowed(pos: int) -> int:
            for n, w in _ispec:
                if pos < n:
                    return w
                pos -= n
            return _ispec[-1][1]
    else:
        _ispec = None
    istate = {"paused_cycle": -1, "pause_until": 0.0, "paused_idx": -1}

    # -- 4A stochastic schedule (RLKV_SCHED_FILE) ---------------------------
    # Aperiodic per-index load from mk_stoch_sched.py: segments of
    # (count, workers) plus pauses keyed to ABSOLUTE request indices.
    # Index-locked exactly like RLKV_IPHASES (per-index pairing across arms
    # survives), but aperiodic: pause lengths and burst intensities vary, so
    # a warming policy must INFER regime from observables. Only the
    # clairvoyant arm may read this file (warm_policy.Clairvoyant); takes
    # precedence over RLKV_IPHASES when both are set.
    sched_env = os.environ.get("RLKV_SCHED_FILE")
    _sched_workers = None
    _sched_pause: dict[int, float] = {}
    if sched_env:
        _sj = json.load(open(sched_env))
        _sched_workers = [1] * len(reqs)
        for seg in _sj["segments"]:
            hi = min(seg["start"] + seg["count"], len(reqs))
            for k in range(seg["start"], hi):
                _sched_workers[k] = seg["workers"]
        _sched_pause = {int(p["at_index"]): float(p["seconds"])
                        for p in _sj["pauses"]}

    # -- P0 warming (RLKV_WARM_EVERY / RLKV_WARM_LEAD) ----------------------
    # The prefetch mechanism spike: for every WARM_EVERY-th request (odd
    # indices at EVERY=2), fire the SAME prompt with max_tokens=1 when the
    # cursor is LEAD requests away. The warm flows through the normal path,
    # pays tier loads and parking EARLY off the real request's critical path,
    # and leaves the prefix in the GPU cache -- so the real request should be
    # a GPU hit with no offload lookup and no parking. Group assignment is
    # deterministic from the index (odd = warmed), so the results file needs
    # no schema change; the within-run A/B is drift-immune by construction.
    # KNOWN DILUTION: hiloc requests share documents, so a warmed request's
    # blocks can spill benefit onto control requests -- the measured contrast
    # UNDERSTATES the true effect. Acceptable for a mechanism spike.
    warm_every = int(os.environ.get("RLKV_WARM_EVERY", "0"))
    warm_lead = int(os.environ.get("RLKV_WARM_LEAD", "12"))
    # RLKV_WARM_INDICES=path selects an EXPLICIT warm set (json list of request
    # indices), overriding the every-N pattern. The P1 dose-response showed
    # blanket warming is net-negative (each warm buys its target ~1.2s and
    # inflicts ~1.8s on bystanders), so net-positive warming must be
    # SELECTIVE -- this is the hook the clairvoyant and learned policies use.
    warm_set = None
    wi = os.environ.get("RLKV_WARM_INDICES")
    if wi:
        warm_set = set(json.load(open(wi)))
        warm_every = warm_every or 1          # activate the warmer loop
    # -- ONLINE selector (RLKV_WARM_ONLINE=1) -------------------------------
    # Closes the warm-target-oracle hole: no indices file, no foreknowledge.
    # WHAT to warm comes from the PAST -- a frequency/recency table of
    # prefixes this client has already issued. When the timing policy fires,
    # re-warm the most-frequent prefix not warmed within the cooldown. The
    # conservation law (oracle ~= random selection at the mean) is the bet
    # that this dumb rule loses little to the file; first occurrences are
    # unwarmable by construction (true for any online scheme).
    warm_online = os.environ.get("RLKV_WARM_ONLINE") == "1"
    if warm_online and warm_set is not None:
        raise SystemExit("RLKV_WARM_ONLINE and RLKV_WARM_INDICES are exclusive")
    # per-key cooldown and global inter-warm gap keep volume comparable to
    # the file-based arms (~100-300 warms/run) instead of one per tick.
    _online_cool = float(os.environ.get("RLKV_WARM_ONLINE_COOLDOWN_S", "300"))
    _online_gap = float(os.environ.get("RLKV_WARM_ONLINE_GAP_S", "10"))
    _online_hist: dict = {}      # prefix_key -> {count, last_seen, last_warm, idx}
    _online_last_fire = [0.0]
    if warm_online:
        warm_every = warm_every or 1          # activate the warmer loop
    # Sidecar record, one dict per warm, written to a file no downstream grep
    # can eat (iteration 1's stats line was silently filtered by
    # run_baseline.sh's output grep). Timestamps share t0 with RequestResult's
    # scheduled_at, so analysis can join warm completion against the twin's
    # schedule per request -- a causal split (warm-done-before vs warm-late)
    # that document spillover cannot wash out.
    warm_log: list[dict] = []

    # -- 4A policy hook (RLKV_WARM_POLICY) ----------------------------------
    # The fire/hold decision each warmer tick, from queue observables only
    # (warm_policy.py). Gate 3 fixed WHOM (the selection file); this decides
    # WHEN. Unset -> legacy trough-only/always paths below run unchanged.
    _policy = None
    _pol_env = os.environ.get("RLKV_WARM_POLICY")
    if _pol_env:
        import warm_policy as _wp
        _policy = _wp.from_env(_pol_env)
        log.info("warm policy: %s", _policy.name)
    # RLKV_WARM_OBSLOG: JSONL of EVERY policy evaluation (obs + decision),
    # holds included -- the BC trainer needs negatives, and the fire-only
    # sidecar cannot provide them. ~3 rows/s at the 0.3s tick.
    _obslog = None
    _obslog_path = os.environ.get("RLKV_WARM_OBSLOG")
    if _obslog_path and _policy is not None:
        _obslog = open(_obslog_path, "a", buffering=1)
    _ckpt_every = int(os.environ.get("RLKV_CHECKPOINT_EVERY", "0"))
    _ckpt_path = args.out + ".partial.json"
    inflight = [0]
    last_issue = [0.0]
    ewma = {"rate": 0.0, "last": None}

    async def warm_one(i: int, obs: dict | None = None):
        body = {"model": args.model, "prompt": reqs[i]["prompt"],
                "max_tokens": 1, "stream": False}
        # Queue-jumping warms: only sent when the server runs priority
        # scheduling (a nonzero priority errors otherwise, and the sidecar
        # would show it loudly -- by design).
        wp = os.environ.get("RLKV_WARM_PRIORITY")
        if wp:
            body["priority"] = int(wp)
        rec = {"i": i, "fired": time.perf_counter() - t0, "done": None,
               "ok": False}
        if obs is not None:
            # Fire-time observables: the Learned policy's training rows come
            # from exactly these records (obs -> the clairvoyant's decision).
            rec["obs"] = obs
            rec["policy"] = _policy.name
        warm_log.append(rec)
        try:
            # No explicit timeout: aiohttp is lazily imported elsewhere in
            # this module, and referencing it here raised NameError on every
            # warm -- swallowed by the fire-and-forget except. Two iterations
            # were lost to that. The session default suffices for warms.
            async with session.post(f"{args.base}/v1/completions",
                                    json=body) as resp:
                text = await resp.text()
                rec["done"] = time.perf_counter() - t0
                rec["ok"] = resp.status == 200
                if not rec["ok"]:
                    rec["err"] = f"HTTP {resp.status}: {text[:200]}"
        except Exception as e:  # noqa: BLE001 -- a failed warm is a datum
            rec["done"] = time.perf_counter() - t0
            rec["err"] = repr(e)[:200]

    warm_trough_only = bool(os.environ.get("RLKV_WARM_TROUGH_ONLY"))

    async def warmer():
        fired = -1
        while True:
            # Exit check FIRST. In index-phase mode nothing advances
            # pause_until after the last worker exits, so the trough-only
            # gate below stays closed forever and a check placed after it
            # never runs -- the bb3 leg-2 client hung exactly there, with
            # every request served and the results never written.
            async with lock:
                if cursor >= len(reqs):
                    return
            _cur_obs = None
            if _policy is not None:
                now = time.perf_counter() - t0
                async with lock:
                    c_now = cursor
                hz = min(c_now + warm_lead, len(reqs) - 1)
                budget_left = (sum(1 for t in range(fired + 1, hz + 1)
                                   if t in warm_set)
                               if warm_set is not None else 0)
                _cur_obs = {
                    "t": now, "cursor": c_now, "inflight": inflight[0],
                    "in_pause": now < istate["pause_until"],
                    "pause_remaining": max(0.0,
                                           istate["pause_until"] - now),
                    "since_issue": now - last_issue[0],
                    "ewma_rate": ewma["rate"], "budget_left": budget_left,
                }
                _allow = _policy.allow(_cur_obs)
                if _obslog is not None:
                    _obslog.write(json.dumps(
                        {"obs": _cur_obs, "decision": _allow}) + "\n")
                if not _allow:
                    # Same watermark rule as the legacy gates: indices that
                    # pass while we hold are stale, never fired late.
                    async with lock:
                        fired = max(fired, cursor - 1)
                    await asyncio.sleep(0.3)
                    continue
            elif (warm_trough_only and _ispec is not None
                    and time.perf_counter() - t0 >= istate["pause_until"]):
                # Index-phase mode: fire only inside the cycle-boundary
                # pause. Same watermark rule as below.
                async with lock:
                    fired = max(fired, cursor - 1)
                await asyncio.sleep(0.3)
                continue
            if (warm_trough_only and _ispec is None and allowed_at is not None
                    and allowed_at(time.perf_counter() - t0) > _floor):
                # Warm only in troughs: that is the entire P2b thesis --
                # inflicted cost goes to ~0 when the moved work lands in
                # capacity nobody was using. Advance the cursor watermark while
                # gated: a warm for an already-issued request is pure waste,
                # and without this the gate lifting would fire the whole
                # burst's worth of stale indices retroactively.
                async with lock:
                    fired = max(fired, cursor - 1)
                await asyncio.sleep(0.5)
                continue
            async with lock:
                c = cursor
                done = c >= len(reqs)
            if warm_online:
                # Timing gates above have all passed. Pick from history:
                # most-frequent key outside its cooldown; global gap caps
                # volume. A miss (no candidate) is a hold, not an error.
                _noww = time.perf_counter() - t0
                if _noww - _online_last_fire[0] >= _online_gap:
                    _cand = None
                    for _k, _h in _online_hist.items():
                        if _noww - _h["last_warm"] < _online_cool:
                            continue
                        if _cand is None or _h["count"] > _cand[1]["count"] \
                           or (_h["count"] == _cand[1]["count"]
                               and _h["last_warm"] < _cand[1]["last_warm"]):
                            _cand = (_k, _h)
                    if _cand is not None:
                        _cand[1]["last_warm"] = _noww
                        _online_last_fire[0] = _noww
                        _obs2 = dict(_cur_obs or {})
                        _obs2["online_key"] = str(_cand[0])
                        _obs2["online_count"] = _cand[1]["count"]
                        asyncio.create_task(
                            warm_one(_cand[1]["idx"], _obs2))
                if done:
                    return
                await asyncio.sleep(0.3)
                continue
            horizon = min(c + warm_lead, len(reqs) - 1)
            for t in range(fired + 1, horizon + 1):
                # every=1 means ALL indices; the modulo-1 form of "odd
                # indices" (t % 1 == 1) is never true and silently warmed
                # nothing -- found when the warm-all arm ran unwarmed.
                hit = (t in warm_set) if warm_set is not None else (
                    warm_every == 1 or t % warm_every == 1)
                if hit:
                    asyncio.create_task(warm_one(t, _cur_obs))
                fired = max(fired, t)
            if done:
                return
            await asyncio.sleep(0.2)

    async def worker(wid: int = 0):
        nonlocal cursor
        # ATOMIC CLAIM (ultra review bug_007): gate checks and the cursor
        # increment must share ONE lock acquisition. The old peek/re-acquire
        # pattern let contending workers validate index i and then claim
        # PAST it -- an index whose pause was never consulted -- because
        # asyncio's fair lock forces a yield between release and re-acquire
        # whenever another waiter is queued. Pauses live exactly where all
        # workers wake at once (segment boundaries), so losses concentrated
        # there and differed across arms, breaking per-index pairing.
        while True:
            claimed = None
            if _sched_workers is not None:
                async with lock:
                    i = cursor
                    if i >= len(reqs):
                        return
                    now = time.perf_counter() - t0
                    p = _sched_pause.get(i)
                    if p and istate["paused_idx"] < i:
                        # Opens exactly once, and no worker can claim past
                        # this index before the check runs: claim shares
                        # this critical section.
                        istate["paused_idx"] = i
                        istate["pause_until"] = now + p
                        print(f"PAUSE-OPEN idx={i} s={p}", flush=True)
                    if (now >= istate["pause_until"]
                            and wid < _sched_workers[i]):
                        cursor += 1
                        claimed = i
                if claimed is None:
                    await asyncio.sleep(0.3)
                    continue
            elif _ispec is not None:
                async with lock:
                    i = cursor
                    if i >= len(reqs):
                        return
                    now = time.perf_counter() - t0
                    cyc, pos = divmod(i, _icyc)
                    if pos == 0 and cyc > 0 and istate["paused_cycle"] < cyc:
                        # Opens exactly once per cycle; claim shares the
                        # critical section (same race as the sched branch).
                        istate["paused_cycle"] = cyc
                        istate["pause_until"] = now + _pause_s
                    if (now >= istate["pause_until"]
                            and wid < iallowed(pos)):
                        cursor += 1
                        claimed = i
                if claimed is None:
                    await asyncio.sleep(0.3)
                    continue
            elif allowed_at is not None:
                # Workers above the phase's allowance park. Worker identity
                # (not a semaphore) decides WHO parks, so the set of active
                # workers is deterministic within each phase.
                while wid >= allowed_at(time.perf_counter() - t0):
                    await asyncio.sleep(0.5)
            if claimed is None:
                async with lock:
                    if cursor >= len(reqs):
                        return
                    claimed = cursor
                    cursor += 1
            i = claimed
            issued = time.perf_counter() - t0
            last_issue[0] = issued
            if warm_online:
                _k = reqs[i].get("prefix_key")
                _h = _online_hist.setdefault(
                    _k, {"count": 0, "last_seen": 0.0, "last_warm": -1e9,
                         "idx": i})
                _h["count"] += 1
                _h["last_seen"] = issued
                _h["idx"] = i
            inflight[0] += 1
            try:
                res = await one_request(session, args.base, args.model,
                                        reqs[i], i, issued, t0,
                                        args.max_tokens, args.timeout)
            finally:
                inflight[0] -= 1
            out.append(res)
            # RLKV_CHECKPOINT_EVERY=N: atomically persist partial results so
            # an arm that dies yields its completed prefix (salvage, never
            # resume -- a restarted engine's cold cache makes a resumed half
            # incomparable). analyze_4a intersects ok-indices across arms, so
            # prefix-paired analysis needs no changes.
            if _ckpt_every and len(out) % _ckpt_every == 0:
                _tmp = _ckpt_path + ".tmp"
                with open(_tmp, "w") as _cf:
                    json.dump({"partial": True, "results": [
                        asdict(r) for r in
                        sorted(out, key=lambda r: r.index)]}, _cf)
                os.replace(_tmp, _ckpt_path)
            # EWMA completions/sec (tau ~10s): the rate observable that lets
            # a policy tell a drain segment from a momentary lull in a burst.
            _nowc = time.perf_counter() - t0
            if ewma["last"] is not None:
                _dt = max(_nowc - ewma["last"], 1e-3)
                _a = 1.0 - math.exp(-_dt / 10.0)
                ewma["rate"] += _a * (1.0 / _dt - ewma["rate"])
            ewma["last"] = _nowc

    warm_task = (asyncio.create_task(warmer()) if warm_every else None)
    await asyncio.gather(*[asyncio.create_task(worker(w))
                           for w in range(args.concurrency)])
    if warm_task is not None:
        await warm_task
        ok = sum(1 for r in warm_log if r["ok"])
        lat = [r["done"] - r["fired"] for r in warm_log if r["ok"]]
        import statistics as _st
        print(f"WARMSTATS sent={len(warm_log)} ok={ok} "
              f"lat_p50={_st.median(lat) if lat else 0:.2f}s "
              f"(every={warm_every}, lead={warm_lead})", flush=True)
        side = os.environ.get("RLKV_WARM_SIDECAR",
                              f"logs/warm_{args.label}.json")
        with open(side, "w") as f:
            json.dump(warm_log, f)
    duration = time.perf_counter() - t0
    # Workers finish out of order; restore index order so downstream pairing
    # and any positional reading of the list see the request sequence.
    out.sort(key=lambda r: r.index)
    return out, duration


def _ttft_feed_append(path: str, rid: str, ttft: float) -> None:
    """T20: hand the request's measured TTFT back to the tier's TTFT-reward bandit (RLKV_TTFT_FEED)."""
    try:
        with open(path, "a") as f:
            f.write(json.dumps({"rid": rid, "ttft": ttft}) + "\n")
    except OSError:
        pass


def _ttft_rid(index: int) -> str:
    return f"rlkv{index:06d}"   # fixed width: never a substring of another index's id


async def one_request(session, base: str, model: str, req: dict, index: int,
                      scheduled_at: float, t0: float, max_tokens: int,
                      timeout: float) -> RequestResult:
    import aiohttp

    body = {
        "model": model,
        "prompt": req["prompt"],
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "stream": True,  # see note 1: mandatory for real TTFT
    }
    started = time.perf_counter() - t0
    ttft = None
    ntok = 0
    feed = os.environ.get("RLKV_TTFT_FEED")
    headers = {"X-Request-Id": _ttft_rid(index)} if feed else None
    try:
        async with session.post(f"{base}/v1/completions", json=body, headers=headers,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200:
                text = await resp.text()
                return RequestResult(index, req["prefix_key"], scheduled_at,
                                     started, None, None, 0,
                                     error=f"HTTP {resp.status}: {text[:200]}")
            async for raw in resp.content:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[len("data:"):].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                # Only a chunk carrying actual text stops the TTFT clock.
                if choices[0].get("text"):
                    ntok += 1
                    if ttft is None:
                        ttft = time.perf_counter() - t0 - started
                        if feed:
                            _ttft_feed_append(feed, _ttft_rid(index), ttft)
    except Exception as e:  # noqa: BLE001 - report, don't crash the run
        return RequestResult(index, req["prefix_key"], scheduled_at, started,
                             None, None, ntok, error=f"{type(e).__name__}: {e}")

    e2el = time.perf_counter() - t0 - started
    return RequestResult(index, req["prefix_key"], scheduled_at, started,
                         ttft, e2el, ntok)


async def scrape_offload_metrics(base: str) -> dict:
    """kv_offload counters. Only `_total` series carry values (see Phase 0)."""
    import aiohttp

    out: dict[str, float] = {}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{base}/metrics",
                             timeout=aiohttp.ClientTimeout(total=30)) as r:
                text = await r.text()
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    for line in text.splitlines():
        if line.startswith("#") or "kv_offload" not in line:
            continue
        name, _, value = line.rpartition(" ")
        name = name.strip()
        # `_created` is a unix timestamp, not a measurement -- summing it
        # produces a convincing-looking ~1.79e9 "megabytes". Drop it.
        if name.split("{")[0].endswith("_created"):
            continue
        try:
            out[name] = float(value)
        except ValueError:
            continue
    return out


def plan_arrivals(reqs, args, rng) -> list[float]:
    """Arrival offsets in seconds from the first request, one per request.

    poisson (the default): burst=1 is a plain Poisson process (exponential
    inter-arrival times). burst=N groups arrivals into batches of N that
    arrive together, with the GROUP rate scaled to rate/N so the MEAN
    request rate is unchanged -- the comparison against earlier runs stays
    honest, only the clustering changes.

    WHY bursts: the 2GB sweep found `Waiting: 0` in all 107 scheduler samples,
    so PCR's look-ahead had an empty queue and degenerated into exact LRU. Any
    queue-aware policy (including the RL agent) is untestable until requests
    actually queue. Bursts do that without raising mean load past the
    saturation ceiling. NOTE: bursts alone are not sufficient -- the
    scheduler admits straight to Running until GPU KV cache is exhausted
    (~18 concurrent here), so a burst below that never populates `waiting`.
    Pair this with a --max-num-seqs cap on the server.

    trace (T182, 10-20): each request's own `arrival_s` from the workload file
    (a production trace's timestamps, tools/run/trace_workload.py), relative to the
    first request and multiplied by --time-scale. Open-loop only: the point is
    the trace's arrival pattern, which a closed loop would discard.
    """
    if getattr(args, "arrivals", "poisson") == "trace":
        if getattr(args, "concurrency", 0):
            raise SystemExit("--arrivals trace replays the workload's own arrivals (open-loop): drop --concurrency")
        missing = [i for i, r in enumerate(reqs) if "arrival_s" not in r]
        if missing:
            raise SystemExit(f"--arrivals trace needs `arrival_s` on every request; {len(missing)} lack it (first: {missing[0]})")
        scale = float(getattr(args, "time_scale", 1.0))
        t_ref = reqs[0]["arrival_s"]
        return [(r["arrival_s"] - t_ref) * scale for r in reqs]
    burst = max(1, args.burst)
    arrivals, t = [], 0.0
    for i in range(len(reqs)):
        if i and i % burst == 0:
            t += rng.expovariate(args.rate / burst)
        arrivals.append(t)
    return arrivals


async def run_bench(args: argparse.Namespace) -> BenchSummary:
    import aiohttp

    # Provenance is taken at START, not at bank time. ol44_full/ol44_gated (08-27) were
    # stamped with different commits because docs and runners were committed while they
    # ran; the code that served them was identical. What ran is what was checked out when
    # the client started.
    try:
        import sys as _sys, os as _os
        _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "tools"))
        import _paths  # noqa: F401 -- 12-12: tools/ was split into subfolders on 12-04 (provenance.py is in tools/run/); without
        # this the import failed and every arm banked from 12-05 to 12-12 stored only {"error": ...} (96 arms; restamped from logs)
        import provenance as _prov
        start_provenance = _prov.stamp()
        start_provenance["stamped_at"] = "start"
    except Exception as _e:      # never lose a banked arm to a stamp failure
        start_provenance = {"error": repr(_e), "stamped_at": "start"}

    reqs = [json.loads(l) for l in Path(args.requests).read_text().splitlines() if l]
    if args.limit:
        reqs = reqs[:args.limit]
    burst = max(1, args.burst)
    rng = random.Random(args.seed)
    arrivals = plan_arrivals(reqs, args, rng)
    if getattr(args, "arrivals", "poisson") == "trace" and len(reqs) > 1 and arrivals[-1] > 0:
        args.rate = (len(reqs) - 1) / arrivals[-1]      # the summary's request_rate: the mean offered rate of the replayed trace
    log.info("loaded %d requests; rate=%.2f req/s (%s)", len(reqs), args.rate,
             f"trace arrivals x {getattr(args, 'time_scale', 1.0)}" if getattr(args, "arrivals", "poisson") == "trace"
             else "Poisson" if burst == 1 else f"Poisson bursts of {burst}")

    results: list[RequestResult] = []
    max_lag = 0.0
    conn = aiohttp.TCPConnector(limit=0)  # no client-side concurrency cap
    async with aiohttp.ClientSession(connector=conn) as session:
        t0 = time.perf_counter()
        if args.concurrency:
            results, duration = await run_closed_loop(session, args, reqs, t0)
        else:
            tasks = []
            for i, (req, at) in enumerate(zip(reqs, arrivals)):
                delay = at - (time.perf_counter() - t0)
                if delay > 0:
                    await asyncio.sleep(delay)
                else:
                    max_lag = max(max_lag, -delay)
                tasks.append(asyncio.create_task(
                    one_request(session, args.base, args.model, req, i, at, t0,
                                args.max_tokens, args.timeout)))
            results = list(await asyncio.gather(*tasks))
            duration = time.perf_counter() - t0

    ok = [r for r in results if r.ok]
    failed = [r for r in results if not r.ok]
    if failed:
        log.warning("%d/%d requests failed; first error: %s",
                    len(failed), len(results), failed[0].error)

    ttfts = [r.ttft for r in ok if r.ttft is not None]
    e2els = [r.e2el for r in ok if r.e2el is not None]

    summary = BenchSummary(
        label=args.label, request_rate=args.rate, n_requests=len(results),
        n_ok=len(ok), n_failed=len(failed), duration_s=duration,
        achieved_rate=len(results) / duration if duration else 0.0,
        max_arrival_lag_s=max_lag,
        concurrency=args.concurrency,
        kv_offload=await scrape_offload_metrics(args.base),
    )
    if ttfts:
        summary.ttft_mean = statistics.fmean(ttfts)
        summary.ttft_p50 = percentile(ttfts, 0.50)
        summary.ttft_p95 = percentile(ttfts, 0.95)
        summary.ttft_p99 = percentile(ttfts, 0.99)
    if e2els:
        summary.e2el_mean = statistics.fmean(e2els)
        summary.e2el_p50 = percentile(e2els, 0.50)
        summary.e2el_p95 = percentile(e2els, 0.95)
        summary.e2el_p99 = percentile(e2els, 0.99)

    if max_lag > 1.0:
        log.warning(
            "client fell up to %.2fs behind the Poisson schedule -- offered "
            "load was lower than the nominal %.2f req/s, so this run is NOT "
            "comparable to one that kept up.", max_lag, args.rate)

    # SATURATION GUARD. A server that cannot keep up produces latencies
    # dominated by unbounded queueing, which look like real numbers and are
    # not. (Observed: a 2GB KV cache gave 152/200 timeouts and TTFT p95 of
    # 117s.) Fail loudly rather than let such a run be compared.
    summary.saturated = bool(
        failed or (duration and summary.achieved_rate < 0.75 * args.rate))
    if summary.saturated:
        log.error(
            "*** SATURATED RUN -- DO NOT COMPARE THESE NUMBERS *** "
            "%d/%d failed, achieved %.3f req/s vs nominal %.2f. The server "
            "could not sustain the offered load; TTFT/E2EL here measure "
            "queueing collapse, not tiering policy. Reduce --rate or raise "
            "KV cache capacity.",
            len(failed), len(results), summary.achieved_rate, args.rate)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        _archive_existing(Path(args.out), log)
        with Path(args.out).open("w") as f:
            summary.provenance = dict(start_provenance)
            summary.provenance["bank_epoch"] = time.time()
            json.dump({"summary": asdict(summary),
                       "results": [asdict(r) for r in results]}, f, indent=2)
        log.info("wrote %s", args.out)
    return summary


def _archive_existing(out: Path, log) -> None:
    """Never silently overwrite a banked result.

    Arm labels are reused across drives -- the Kingston and Crucial runs of T26 both bank as
    `adaptive_c1` -- so one path can name two different experiments. On 2026-09-02 the Crucial
    run overwrote the Kingston file; nothing was lost only because both Kingston attempts had
    guard-aborted with nothing banked. Move any COMPLETED prior run aside, tagged with the drive
    and bank time IT recorded for itself (not this run's), then write the new one.

    Partials and unreadable files are left alone: an aborted arm's leftovers are not a result,
    and archiving them on every guard retry would bury the directory.
    """
    if not out.exists():
        return
    try:
        prior = json.loads(out.read_text())
        s = prior.get("summary") or {}
    except (OSError, ValueError):
        return
    if not s:
        return
    prov = s.get("provenance") or {}
    dev = ((prov.get("tier") or {}).get("device") or "unknown")
    dev = os.path.basename(dev) or "unknown"
    when = prov.get("bank_epoch") or out.stat().st_mtime
    stamp = time.strftime("%Y%m%dT%H%M%S", time.localtime(when))
    dest = out.with_name(f"{out.stem}.{dev}.{stamp}{out.suffix}")
    n = 0
    while dest.exists():
        n += 1
        dest = out.with_name(f"{out.stem}.{dev}.{stamp}.{n}{out.suffix}")
    out.rename(dest)
    log.warning("ARCHIVED prior result %s -> %s (drive %s); results are never overwritten",
                out, dest.name, dev)


def print_summary(s: BenchSummary) -> None:
    log.info("=== %s @ %.2f req/s ===", s.label, s.request_rate)
    log.info("requests   : %d ok, %d failed, %.1fs, achieved %.2f req/s",
             s.n_ok, s.n_failed, s.duration_s, s.achieved_rate)
    log.info("TTFT  mean %.3fs  p50 %.3fs  p95 %.3fs  p99 %.3fs",
             s.ttft_mean, s.ttft_p50, s.ttft_p95, s.ttft_p99)
    log.info("E2EL  mean %.3fs  p50 %.3fs  p95 %.3fs  p99 %.3fs",
             s.e2el_mean, s.e2el_p50, s.e2el_p95, s.e2el_p99)
    if s.kv_offload:
        loads = [v for k, v in s.kv_offload.items()
                 if "total_bytes_total" in k and "CPU_to_GPU" in k]
        stores = [v for k, v in s.kv_offload.items()
                  if "total_bytes_total" in k and "GPU_to_CPU" in k]
        log.info("KV offload: load %.1f MB, store %.1f MB",
                 sum(loads) / 1e6, sum(stores) / 1e6)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--requests", default="data/workload/pcr_ds1/requests.jsonl")
    p.add_argument("--base", default="http://localhost:8770")
    p.add_argument("--model", default="Qwen/Qwen2.5-7B-Instruct")
    p.add_argument("--rate", type=float, default=0.5,
                   help="PCR tested 0.5-1.0 req/s")
    p.add_argument("--burst", type=int, default=1,
                   help="arrivals per burst; mean rate is held constant "
                        "(group rate = rate/burst). 1 = plain Poisson.")
    p.add_argument("--max-tokens", type=int, default=16)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--label", default="baseline")
    p.add_argument("--out", default="")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--arrivals", choices=("poisson", "trace"), default="poisson",
                   help="trace: replay each request's own arrival_s (T182); open-loop only")
    p.add_argument("--time-scale", type=float, default=1.0,
                   help="trace arrivals: multiply the trace's offsets (>1 slows the replay down)")
    p.add_argument("--concurrency", type=int, default=0,
                   help="closed-loop: N workers pulling from one shared "
                        "cursor, ignoring --rate/--burst. Set this to build a "
                        "scheduler queue that is MEASURABLE -- open-loop "
                        "bursts produce one, but with 20x the TTFT variance "
                        "(see run_closed_loop).")
    args = p.parse_args()
    print_summary(asyncio.run(run_bench(args)))


if __name__ == "__main__":
    main()
