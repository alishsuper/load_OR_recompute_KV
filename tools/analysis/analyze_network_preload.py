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
  --drive-session PREFIX [--reuse-recompute P [P ...]]
                         ONE SESSION (arms v d u c a), so everything is DESCRIBED: per phase type and the whole run each arm's
                         mean with its within-run SE (the 25-request block bootstrap), then d - v, c - u, v - u, d - c and each
                         of v d u c against a (always load), by request index, HELPS / LEVEL / HURTS at 2 within-run SE; per
                         arm the share of requests with a hit (LMCache's own line per request; and the rule's decision lines,
                         the measure of the 27 % at 45 GB), the server's GET bytes and the drive's read bytes, the drive
                         guard's summary (median / worst read of a chunk, the largest write backlog). Always recompute is not
                         run on the drive (it never loads): with --reuse-recompute its mean from the named stage 3 sessions is
                         shown, labelled reused, and no difference against it is tested
Phase of a request = its index // phase_reqs into the arm's schedule (the driver switches on completions). A request's preload
is read from the engine's log: the workers' lines RLKV-PF-NET (queued / refused / dropped), RLKV-PF-NET-W (the fetch's end) and
RLKV-PF-NET-ADM (its state at the request's admission), and the rule's decision line (hC / hS: the hit's chunks in CPU memory /
on the remote tier at admission). Each GPU worker preloads its own half of a hit: a request's preload "finished before admission"
only if it had on every worker that queued it. Decision 1 reads ONE rank's split unless RLKV_SCHED_CPU_EVERY_RANK=1, so the table
also counts the hits it saw whole in CPU memory while another worker's half was unfinished. Standard library only."""
import json
import os
import random
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_network_tier as S1  # noqa: E402 -- stage 1's reader: the TTFT, feed and server-stats loaders
import analyze_twin_network as A  # noqa: E402 -- stage 2's reader: the schedule, the phases, the paired bootstrap, the link's checks
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guards"))
import kv_drive_guard as G  # noqa: E402 -- T282: the drive guard's CSV in a few numbers (standard library only)

REPO = A.REPO
ARMS = ("t", "u", "v", "b", "c", "d", "k", "n", "a")
PRELOAD_ARMS = ("u", "v", "k")
REACT_ARMS = ("b", "t", "v")
ADDED_ARMS = ("c", "d")                  # 12-09, the addendum: the two rows without the twin (both preload; both carry the self flag)
ADDED = (("d_v", "d", "v", "both decisions: without against with the twin"),
         ("c_u", "c", "u", "always preload: without against with the twin"),
         ("d_c", "d", "c", "does deciding help without the twin"),
         ("d_b", "d", "b", "both decisions against decision 1 alone, without the twin"))
FIXED = ("n", "a")
KEYS = ("q", "t", "o", "whole")
NAME = A.NAME
MIN_TWIN_OK = A.MIN_TWIN_OK
PROC = re.compile(r"^\(?([A-Za-z_0-9]+ pid=\d+)\)?")
DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) hC=(\d+) hS=(\d+) .*?class=(\w+)")
PF_Q = re.compile(r"RLKV-PF-NET req=cmpl-rlkv(\d+)-\S+ act=(\w+)(?: why=(\w+))?")
PF_W = re.compile(r"RLKV-PF-NET-W req=cmpl-rlkv(\d+)-\S+ keys=(\d+) got=(\d+) pinned=(\d+) bytes=(\d+) ms=(\d+) end=(\w+)")
PF_A = re.compile(r"RLKV-PF-NET-ADM req=cmpl-rlkv(\d+)-\S+ state=(\w+) pinned=(\d+) of=(\d+)")
STAT = re.compile(r"\b(pf_[a-z_0-9]+|sched_net_twin_[a-z]+|sched_net_self_[a-z_]+|sched_probe)=(-?\d+)")
RANK = {"queued": 0, "loading": 1, "partial": 2, "done": 3}       # a request's state at admission = its slowest worker's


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
            if s in RANK and (d["adm"] is None or RANK[s] < RANK[d["adm"]]):
                d["adm"] = s
            continue
        m = PF_Q.search(ln)
        if m:
            d = r(m.group(1)); act, why = m.group(2), m.group(3) or ""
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
    return out


def preload_table(arm, root=None):
    """{phase type or 'whole': counts over the arm's requests}; None without a serve log."""
    text = serve_log(arm, root)
    if not text:
        return None
    sched, ph, _ = A.schedule_of(arm, root)
    reqs = requests(text)
    out = {}
    for key in KEYS:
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
               "gate_refused": sum(1 for d in sel if d["why"].get("skip") or d["why"].get("busy_at_arrival")),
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
        out[key] = row
    return out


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
            "self_flips": m("sched_net_self_flips"), "self_probes": m("sched_net_self_probes"), "probes": m("sched_probe")}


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
    return not reasons, reasons


# ---------------------------------------------------------------------------------------------- the readings
def load_session(p, root=None):
    sched, ph = None, 200
    for k in ARMS:
        sched, ph, _ = A.schedule_of(arm_name(p, k), root)
        if sched:
            break
    return sched, ph, {k: S1.ttft_by_index(arm_name(p, k), root) for k in ARMS}


def pooled(sessions, root=None, seed=0, n=2000):
    """{phase type or 'whole': {'means', 'r1', 'r2', 'r3', 'u_t', 'r4', 'added'}} pooled over the sessions (stage 2's paired block
    bootstrap). The readings added on 12-09 draw from a generator of their own, so the registered readings' numbers are the ones this
    reader gave before the addendum."""
    data = {p: load_session(p, root) for p in sessions}
    rng = random.Random(seed)
    rng_added = random.Random(seed + 1)
    out = {}
    for key in KEYS:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        means = {}
        for k in ARMS:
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
        out[key] = row
    return out


_f, _d = A._f, A._d


def _pct(a, b):
    return "--" if not b else f"{100.0 * a / b:.0f} %"


def preload_lines(label, arm, root=None, out=print):
    """The preload's table for one arm: a line per phase type and the whole run, then the hook's counters."""
    tab = preload_table(arm, root)
    if tab is None:
        return None
    for key in KEYS:
        r = tab[key]
        out(f"    {label} {NAME[key]:11s}: hits {r['hits']}, in CPU memory at admission {r['hits_all_cpu']} ({_pct(r['hits_all_cpu'], r['hits'])}); "
            f"loaded {r['loaded']}, recomputed {r['recomputed']} | preloads: a remote part while waiting {r['remote_waiting']}, queued {r['queued']}, "
            f"started {r['started']}, finished before admission {r['finished_before']} (+ {r['partial_before']} in part), after {r['finished_after']} "
            f"(in flight {r['in_flight_at_admission']}, not started {r['not_started_at_admission']}), abandoned {r['abandoned']}; the gate refused "
            f"{r['gate_refused']}, dropped at the start {r['gate_dropped']}, no estimate {r['no_estimate']}, the CPU tier's room {r['cpu_room_refused']}; "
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
        out(f"  {NAME[key]:11s}: " + "  ".join(f"{k} {_f(m[k])}" for k in ARMS if m[k] is not None))
        out(f"               R1 v - t {_d(row['r1']['d'])} -> {row['r1']['verdict']}"
            + f" | R2 v - u {_d(row['r2']['d'])} -> {row['r2']['verdict']}"
            + f" | R3 v - best fixed ({row['r3']['best']}) {_d(row['r3']['d'])} -> {row['r3']['verdict']}"
            + f" | u - t {_d(row['u_t']['d'])} -> {row['u_t']['verdict']} (described)")
        out(f"               R4 t - b {_d(row['r4']['t_b']['d'])} -> {row['r4']['t_b']['verdict']} | v - b {_d(row['r4']['v_b']['d'])} -> {row['r4']['v_b']['verdict']}")
        ad = row["added"]
        out("               added 12-09 (described; c and d ran after the cells they are compared with): "
            + " | ".join(f"{ka} - {kb} {_d(ad[name]['d'])} -> {ad[name]['verdict']}" for name, ka, kb, _what in ADDED))
    out("  the preload, per session and arm:")
    pre, blind, react, blind_added = {}, {}, {}, {}
    for p in sessions:
        for k in ("t",) + PRELOAD_ARMS + ADDED_ARMS:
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
    return {"readings": r, "preload": pre, "blind": blind, "blind_added": blind_added, "reaction": react}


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


def drive_session(prefix, reuse=(), root=None, seed=0, n=2000):
    """{phase type or 'whole': {'means': {arm: (mean, SE, requests) | None}, 'readings': {name: {'d', 'verdict'}}, 'against_a':
    {arm: {'d', 'verdict'}}, 'recompute': (mean, requests) | None}} for ONE session. Every difference is by request index with the
    within-run block bootstrap SE; the words are described, not registered across sessions."""
    sched, ph = None, 200
    for k in DRIVE_ARMS:
        sched, ph, _ = A.schedule_of(arm_name(prefix, k), root)
        if sched:
            break
    arms = {k: S1.ttft_by_index(arm_name(prefix, k), root) for k in DRIVE_ARMS}
    data = {prefix: (sched, ph, arms)}
    old = [load_session(p, root) for p in reuse]
    rng = random.Random(seed)
    out = {}
    for key in KEYS:
        sel = (lambda i, s, ph: True) if key == "whole" else (lambda i, s, ph, key=key: A.phase(i, s, ph) == key)
        row = {"means": {k: mean_se(arms[k], sel, sched, ph, rng, n) for k in DRIVE_ARMS}, "readings": {}, "against_a": {}}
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


def drive_report(prefix, reuse=(), root=None, out=print, n=2000):
    r = drive_session(prefix, reuse, root, n=n)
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
    out("  per arm: the hit share, the cache server, the drive guard")
    per, pre = {}, {}
    for k in DRIVE_ARMS:
        arm = arm_name(prefix, k)
        if not serve_log(arm, root) and not S1.ttft_by_index(arm, root):
            out(f"    {k}: RUNNING (no log yet)")
            continue
        per[k] = drive_arm_lines(k, arm, root, out)
    out("  the preload, per arm:")
    for k in DRIVE_ARMS[:-1]:
        x = preload_lines(k, arm_name(prefix, k), root, out)
        if x is not None:
            pre[k] = x
    return {"one_session": True, "session": prefix, "reused_recompute_from": list(reuse), "readings": r, "arms": per, "preload": pre}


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


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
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
            r = drive_report(a[1], reuse)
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
