#!/usr/bin/env python3
"""T283 (step 26b; registered 12-09 in docs/notes/just_in_time_preload_2026-12-09.md, a DRAFT until the pilot): THE PRELOAD STARTED
JUST IN TIME at two sizes of the CPU tier, Llama-3.1-8B. The published table's setting (hiloc4800T3L, 2,000 requests, stoch_a_w16, the
local SSD tier, the full system's switches), the schedule q,c,q,c,q,c,q,c,q,c (ten phases of 200 completions: quiet / CPU busy; no
SSD-busy phase). Four arms a session, all with the pinned-memory accounting:
    h4  the preload at arrival, CPU tier 4 GB a worker (the published full system)     j4  h4 + the just-in-time start (margin 4 s)
    h2  the preload at arrival, CPU tier 2 GB a worker (the tight tier)                j2  h2 + the just-in-time start (margin 4 s)
Two sessions (lm_jt1 forward, lm_jt2 reverse). The pilot (lm_jtp1): h2 and j2, 600 requests, q,c,q.

The readings (TTFT per request joined by index within a session; the 25-request block bootstrap SE, over all the sessions' blocks
when two sessions exist):
  R1, THE TIGHT TIER, TTFT:   j2 - h2 over the whole run    HELPS if < -2 SE, HURTS if > +2 SE, LEVEL otherwise
  R2, PINNED MEMORY:          j against h at each tier, the pinned MB x s a request (a worker's integral of its pinned bytes over
                              time, over the requests served): at 4 GB FREES if j4 <= 0.75 x h4 in every session; at 2 GB FREES if
                              j2 is below h2 in every session; NOT FREED otherwise
  R3, THE REGISTERED TIER, TTFT: j4 - h4 over the whole run, the same three words; the replay predicts LEVEL
  NOT READ: an arm failed a check (its banners at its tier, the pinned budget in its stats, the other job against the schedule,
            the CPU >= 85 % busy while its job ran). RUNNING: a session or an arm is missing.
Described beside, no bar: per arm and phase type (quiet, CPU busy) and whole run the mean TTFT +- its block SE; j - h per phase type
and per session; a worker's mean and peak pinned bytes; the same with the promoters' buffers in flight; pf_no_room; the share of hits
in CPU memory at admission (requests and chunks); preloads finished before / after admission and never started; the store path's
waits for room.

    tools/analysis/analyze_just_in_time_preload.py [--json FILE]          the registered sessions
    tools/analysis/analyze_just_in_time_preload.py --session PREFIX       one session (the runner's end line)
    tools/analysis/analyze_just_in_time_preload.py --pilot [PREFIX]       the pilot (default lm_jtp1): h2 and j2, 600 requests, q,c,q
"""
import json
import os
import random
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as R  # noqa: E402

A, REPO = R.A, R.REPO
PH = 200
SCHEDULE = tuple("qcqcqcqcqc")
PILOT_SCHEDULE = tuple("qcq")
SESSIONS = ("lm_jt1", "lm_jt2")
PILOT = "lm_jtp1"
KINDS = ("h4", "j4", "h2", "j2")
TIER_GB = {"h4": 4, "j4": 4, "h2": 2, "j2": 2, "k4": 4}
JIT = {"h4": False, "j4": True, "h2": False, "j2": True, "k4": True}
PAIRS = (("j4", "h4"), ("j2", "h2"))
COND = {"q": "quiet", "c": "CPU busy"}
NAMES = {"h4": "at arrival, 4 GB", "j4": "just in time, 4 GB", "h2": "at arrival, 2 GB", "j2": "just in time, 2 GB",
         "k4": "just in time, margin 6 s, 4 GB"}
JIT_BANNER, ACCT_BANNER = "PREFETCH JUST IN TIME ACTIVE margin_s=4 ", "PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d "
JIT6_BANNER = "PREFETCH JUST IN TIME ACTIVE margin_s=6 "            # T283-7 (12-15): the arm k4
MARGIN_SESSIONS = ("lm_jm1", "lm_jm2")
WANT = ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH RATE RULE ACTIVE", "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE",
        "SCHED CURRENT RATE ACTIVE", "RLKV FUSED COPY FIX ACTIVE")
NEVER = ("JUST IN TIME NOT ACTIVE", "PREFETCH OUTCOME GATE ACTIVE", "PREFETCH DRIVE GATE ACTIVE", "PREFETCH NET ACTIVE")
R2_FACTOR_4GB = 0.75
_STATS = re.compile(r"\((\w+) pid=(\d+)\) RLKV-PF-STATS ([^\n]*)")
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ [^\n]*? hC=(\d+) hS=(\d+) ")


def arm_name(prefix, k):
    return f"{prefix}v{k}_s16b4"


def budget_bytes(k):
    return TIER_GB[k] * 1024 ** 3 // 2


def cond_of(i, schedule=SCHEDULE):
    p = i // PH
    return schedule[p] if 0 <= p < len(schedule) else "q"


def blocks_of(d, nreq, blk=25):
    """The values of {index: value} in 25-request blocks by request index (the block bootstrap's units)."""
    return [x for x in ([d[i] for i in range(s, s + blk) if i in d] for s in range(0, nreq, blk)) if x]


def boot_se(blocks, n=400, seed=283):
    if len(blocks) < 2:
        return None
    rng = random.Random(seed)
    return statistics.stdev(statistics.mean(v for bl in rng.choices(blocks, k=len(blocks)) for v in bl) for _ in range(n))


def mean_se(by, sel=lambda i: True, nreq=2000):
    """(mean TTFT, its within-run block-bootstrap SE over 25-request blocks) of the requests the selector takes; None if < 30."""
    d = {i: t for i, t in by.items() if sel(i)}
    if len(d) < 30:
        return None
    return statistics.mean(d.values()), boot_se(blocks_of(d, nreq))


def pooled_pair(sessions, a, b, sel=lambda i: True, nreq=2000):
    """(mean of a - b over every session's joined requests, block-bootstrap SE over all the sessions' 25-request blocks); None if < 30."""
    blocks, alld = [], []
    for s in sessions:
        if a not in s or b not in s:
            continue
        d = {i: s[a]["by"][i] - s[b]["by"][i] for i in s[a]["by"] if i in s[b]["by"] and sel(i)}
        alld += list(d.values()); blocks += blocks_of(d, nreq)
    if len(alld) < 30:
        return None
    return statistics.mean(alld), boot_se(blocks)


def verdict(d):
    """j - h in TTFT: HELPS / LEVEL / HURTS at two standard errors."""
    if d is None or d[1] is None:
        return "NOT READ"
    return "HELPS" if d[0] < -2 * d[1] else ("HURTS" if d[0] > 2 * d[1] else "LEVEL")


def last_stats(serve):
    """{(process name, pid): {counter: int}} -- each process's LAST preload stats line (workers, the engine core, the API server)."""
    out = {}
    for who, pid, body in _STATS.findall(serve or ""):
        out[(who, pid)] = {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)(?= |$)", body)}
    return out


def memory(serve, n_requests):
    """The pinned memory of one arm from its workers' last stats lines. A WORKER's numbers are averaged over the workers (the budget
    is a worker's); None values when the accounting never printed."""
    st = last_stats(serve)
    workers = [v for (who, _pid), v in st.items() if who.startswith("Worker") and "pf_acct" in v]
    sched = max((v for (who, _pid), v in st.items() if not who.startswith("Worker")), key=lambda v: v.get("pf_sent", 0), default={})
    m = {"workers": len(workers), "budget_bytes": None, "pin_mbs": None, "hold_mbs": None, "pin_mbs_req": None, "hold_mbs_req": None,
         "mean_pinned_bytes": None, "mean_held_bytes": None, "peak_pinned_bytes": None, "peak_held_bytes": None, "no_room": None,
         "done_at_adm": None, "late_at_adm": None, "accepted": None, "skip_late": None, "jit": {}, "admit": {}, "budgets": []}
    if workers:
        avg = lambda k: statistics.mean(w.get(k, 0) for w in workers)  # noqa: E731
        secs = [w["pf_acct_ms"] / 1000.0 for w in workers if w.get("pf_acct_ms", 0) > 0]
        m.update(budget_bytes=workers[0].get("pf_budget_bytes"), budgets=sorted({w.get("pf_budget_bytes") for w in workers}),
                 pin_mbs=avg("pf_pin_mbs"), hold_mbs=avg("pf_hold_mbs"),
                 peak_pinned_bytes=max(w.get("pf_pin_peak_bytes", 0) for w in workers),
                 peak_held_bytes=max(w.get("pf_hold_peak_bytes", 0) for w in workers),
                 no_room=avg("pf_no_room"), done_at_adm=avg("pf_unpinned_at_admission"), late_at_adm=avg("pf_stale"),
                 accepted=avg("pf_rr_started"), skip_late=avg("pf_skip_late"))
        if n_requests:
            m["pin_mbs_req"] = m["pin_mbs"] / n_requests; m["hold_mbs_req"] = m["hold_mbs"] / n_requests
        if secs:
            span = statistics.mean(secs)
            m["mean_pinned_bytes"] = m["pin_mbs"] * 1e6 / span; m["mean_held_bytes"] = m["hold_mbs"] * 1e6 / span
        if any("pf_jit_on" in w for w in workers):
            m["jit"] = {k: avg("pf_jit_" + k) for k in ("delayed", "at_once", "never", "released", "gone", "done_at_adm", "late_at_adm",
                                                        "delay_ms_sum", "delay_ms_max")}
    c, mx, dk, nh = (sched.get("pf_admit_" + k, 0) for k in ("cpu_only", "mixed", "disk_only", "no_hit"))
    m["admit"] = {"cpu_only": c, "mixed": mx, "disk_only": dk, "no_hit": nh, "cpu_share": (100.0 * c / (c + mx + dk)) if (c + mx + dk) else None}
    m["room_waits"] = len(re.findall(r"No eviction candidates", serve or ""))
    return m


def cpu_chunk_share(serve, schedule=SCHEDULE):
    """The share (%) of hit chunks that sat in CPU memory at admission, from the rule's decision lines (a request's last line):
    {'whole', 'q', 'c'}; None where no hit was decided."""
    last = {}
    for i, hc, hs in _DEC.findall(serve or ""):
        last[int(i)] = (int(hc), int(hs))
    out = {}
    for w, sel in (("whole", lambda i: True), ("q", lambda i: cond_of(i, schedule) == "q"), ("c", lambda i: cond_of(i, schedule) == "c")):
        hc = sum(v[0] for i, v in last.items() if sel(i)); hs = sum(v[1] for i, v in last.items() if sel(i))
        out[w] = (100.0 * hc / (hc + hs)) if (hc + hs) else None
    return out


def one_arm(prefix, k, root=REPO, schedule=SCHEDULE, nreq=2000):
    arm = arm_name(prefix, k)
    by = A.ttft_by_index(arm, root)
    if by is None:
        return None
    serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
    bad = [f"{b} missing" for b in WANT if b not in serve] + [f"{b} present" for b in NEVER if b in serve]
    if (ACCT_BANNER % budget_bytes(k)) not in serve:
        bad.append(f"no accounting banner with the budget {budget_bytes(k)} (half of the {TIER_GB[k]} GB tier)")
    if ((JIT6_BANNER if k == "k4" else JIT_BANNER) in serve) != JIT[k]:
        bad.append("the just-in-time banner is " + ("missing" if JIT[k] else "present on an arrival-time arm"))
    if k == "k4" and JIT_BANNER in serve:                            # T283-7: the margin-6 arm must not carry the 4 s start
        bad.append("the margin-6 arm carries the 4 s just-in-time banner")
    mem = memory(serve, len(by))
    if mem["budgets"] and mem["budgets"] != [budget_bytes(k)]:
        bad.append(f"the stats lines carry the pinned budget {mem['budgets']}, registered {budget_bytes(k)}")
    if not mem["workers"]:
        bad.append("no worker printed the pinned-memory accounting")
    if JIT[k] and mem["workers"] and not (mem["jit"].get("delayed", 0) > 0 and mem["done_at_adm"] > 0):
        bad.append("no preload was held, or none was done at its admission")
    if not JIT[k] and mem["jit"]:
        bad.append("an arrival-time arm prints just-in-time counters")
    oj = R.other_jobs(A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")),
                      schedule=schedule)
    bad += oj["bad"]
    if len(by) < 0.98 * nreq:
        bad.append(f"{len(by)} requests served without error, registered {nreq}")
    sel = {"whole": lambda i: True, "q": lambda i: cond_of(i, schedule) == "q", "c": lambda i: cond_of(i, schedule) == "c"}
    return {"arm": arm, "by": by, "n": len(by), "ttft": {w: mean_se(by, f, nreq) for w, f in sel.items()}, "mem": mem,
            "chunk_share": cpu_chunk_share(serve, schedule), "bad": bad, "jobs": oj}


def one_session(prefix, root=REPO, schedule=SCHEDULE, nreq=2000, kinds=KINDS):
    out = {}
    for k in kinds:
        a = one_arm(prefix, k, root, schedule, nreq)
        if a is not None:
            out[k] = a
    return out


def frees(sessions, j, h, factor):
    """R2 at one tier: FREES when j's pinned MB x s a request is at most `factor` x h's in EVERY session; (word, [(j, h) a session])."""
    rows = [(s[j]["mem"]["pin_mbs_req"], s[h]["mem"]["pin_mbs_req"]) for s in sessions if j in s and h in s]
    if not rows or any(a is None or b is None for a, b in rows):
        return "NOT READ", rows
    if any(b <= 0 for _a, b in rows):
        return "NOT READ", rows
    return ("FREES" if all(a <= factor * b for a, b in rows) else "NOT FREED"), rows


def reading(root=REPO, prefixes=None, schedule=SCHEDULE, nreq=2000, kinds=KINDS):
    prefixes = list(prefixes or SESSIONS)
    sessions = [one_session(p, root, schedule, nreq, kinds) for p in prefixes]
    sel = {"whole": lambda i: True, "q": lambda i: cond_of(i, schedule) == "q", "c": lambda i: cond_of(i, schedule) == "c"}
    r = {"sessions": prefixes, "have": [sorted(s) for s in sessions], "schedule": "".join(schedule),
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]],
         "pairs": {}, "per_session": {}, "r1": "RUNNING", "r2": {"4": "RUNNING", "2": "RUNNING"}, "r3": "RUNNING", "r2_rows": {}}
    for j, h in PAIRS:
        if j not in kinds or h not in kinds:
            continue
        r["pairs"][j + "-" + h] = {w: pooled_pair(sessions, j, h, f, nreq) for w, f in sel.items()}
        r["per_session"][j + "-" + h] = [pooled_pair([s], j, h, nreq=nreq) for s in sessions]
    for (j, h), words in zip(PAIRS, (("r3", "4", R2_FACTOR_4GB), ("r1", "2", 1.0 - 1e-9))):   # each pair is read on its own arms
        key = j + "-" + h
        if key not in r["pairs"] or not sessions or not all(j in s and h in s for s in sessions):
            continue
        ttft_word, tier, factor = words
        if any(s[k]["bad"] for s in sessions for k in (j, h)):
            r[ttft_word] = "NOT READ"; r["r2"][tier] = "NOT READ"
            continue
        r[ttft_word] = verdict(r["pairs"][key]["whole"])
        r["r2"][tier], r["r2_rows"][tier] = frees(sessions, j, h, factor)
    return r, sessions


def _f(v, d=2):
    return "--" if v is None else f"{v:.{d}f}"


def _ms(v):
    return "--" if v is None else (f"{v[0]:.2f} +- " + _f(v[1]))


def _pm(v):
    return "--" if v is None else (f"{v[0]:+.2f} +- " + _f(v[1]))


def _gib(v):
    return "--" if v is None else f"{v / 2 ** 30:.2f}"


def arm_lines(k, v, out):
    m, t = v["mem"], v["ttft"]
    out(f"    {k} ({NAMES[k]}; {v['n']} requests): TTFT whole {_ms(t['whole'])} | quiet {_ms(t['q'])}  CPU busy {_ms(t['c'])}"
        + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else ""))
    out(f"        pinned memory, a worker (budget {_gib(m['budget_bytes'])} GiB): mean {_gib(m['mean_pinned_bytes'])} GiB, peak "
        f"{_gib(m['peak_pinned_bytes'])} GiB, {_f(m['pin_mbs_req'], 0)} MB x s a request | with the buffers in flight: mean "
        f"{_gib(m['mean_held_bytes'])} GiB, peak {_gib(m['peak_held_bytes'])} GiB, {_f(m['hold_mbs_req'], 0)} MB x s a request")
    a, cs = m["admit"], v["chunk_share"]
    out(f"        no room (pf_no_room) {_f(m['no_room'], 0)} a worker | preloads accepted {_f(m['accepted'], 0)}, finished before admission "
        f"{_f(m['done_at_adm'], 0)}, not finished at admission {_f(m['late_at_adm'], 0)}"
        + (f", never started {_f(m['jit'].get('never'), 0)} (held {_f(m['jit'].get('delayed'), 0)}, at once {_f(m['jit'].get('at_once'), 0)}, "
           f"mean delay {_f((m['jit'].get('delay_ms_sum', 0) / m['jit']['delayed'] / 1000.0) if m['jit'].get('delayed') else None, 1)} s)" if m["jit"] else "")
        + f", late at dequeue {_f(m['skip_late'], 0)} | hits in CPU memory at admission: {_f(a['cpu_share'], 0)} % of the preloaded requests "
        f"({a['cpu_only']} CPU / {a['mixed']} mixed / {a['disk_only']} SSD), chunks whole {_f(cs['whole'], 0)} % quiet {_f(cs['q'], 0)} % "
        f"CPU busy {_f(cs['c'], 0)} % | the store path's waits for room {m['room_waits']}")


def report(root=REPO, out=print, prefixes=None):
    r, sessions = reading(root, prefixes)
    out("T283 the preload started just in time at two sizes of the CPU tier, Llama-3.1-8B (registered 12-09; TTFT per request, s; ten "
        "phases of 200: " + " ".join(SCHEDULE) + "; q quiet, c CPU busy)")
    for p, s in zip(r["sessions"], sessions):
        out(f"  session {p}: arms {sorted(s) or 'none yet'}")
        for k in KINDS:
            if k in s:
                arm_lines(k, s[k], out)
    for key, v in r["pairs"].items():
        out(f"  {key} (TTFT, pooled): whole {_pm(v['whole'])} | quiet {_pm(v['q'])}  CPU busy {_pm(v['c'])} | by session: "
            + "  ".join(_pm(x) for x in r["per_session"][key]))
    for t in ("4", "2"):
        rows = r["r2_rows"].get(t)
        if rows:
            out(f"  pinned MB x s a request at {t} GB, j / h by session: " + "  ".join(f"{_f(a, 0)} / {_f(b, 0)} ({_f(100.0 * a / b, 0)} %)" for a, b in rows))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  R1 THE TIGHT TIER (j2 - h2, TTFT over the whole run): {r['r1']}")
    out(f"  R2 PINNED MEMORY: at 4 GB {r['r2']['4']} (bar: j4 <= {R2_FACTOR_4GB} x h4 in every session); at 2 GB {r['r2']['2']} (bar: j2 below h2 in every session)")
    out(f"  R3 THE REGISTERED TIER (j4 - h4, TTFT over the whole run): {r['r3']} (the replay predicts LEVEL)")
    return r


def pilot(prefix=PILOT, root=REPO, out=print):
    """The pilot: h2 and j2, 600 requests, q,c,q. Described, plus four questions the registration asks before it is made binding."""
    kinds = ("h2", "j2")
    r, sessions = reading(root, [prefix], PILOT_SCHEDULE, 600, kinds)
    s = sessions[0]
    out(f"T283 PILOT {prefix}: the tight CPU tier (2 GB a worker, at most 1 GiB pinned), h2 and j2, 600 requests, phases q c q of 200")
    for k in kinds:
        if k in s:
            arm_lines(k, s[k], out)
        else:
            out(f"    {k}: not banked yet")
    q = {"banked": all(k in s for k in kinds), "checks": not r["not_read"], "binds": None, "jit_acts": None, "room_waits": None}
    if "h2" in s:
        m = s["h2"]["mem"]
        q["binds"] = bool(m["no_room"] and m["no_room"] > 0 and m["peak_pinned_bytes"] and m["budget_bytes"]
                          and m["peak_pinned_bytes"] >= 0.9 * m["budget_bytes"])
    if "j2" in s:
        j = s["j2"]["mem"]
        q["jit_acts"] = bool(j["jit"].get("delayed", 0) > 0 and (j["done_at_adm"] or 0) > 0)
    q["room_waits"] = {k: s[k]["mem"]["room_waits"] for k in kinds if k in s}
    v = r["pairs"].get("j2-h2", {})
    out(f"  j2 - h2 (TTFT): whole {_pm(v.get('whole'))} | quiet {_pm(v.get('q'))}  CPU busy {_pm(v.get('c'))}  (600 requests, one session: described, no bar)")
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    yn = lambda b: "--" if b is None else ("YES" if b else "NO")  # noqa: E731
    out(f"  P1 both arms banked and every check passed: {yn(q['banked'] and q['checks'])}")
    out(f"  P2 the tight tier binds for the preload at arrival (h2: pf_no_room > 0 and the peak within 10 % of the budget): {yn(q['binds'])}")
    out(f"  P3 the just-in-time start acts (j2: preloads held and preloads done at admission): {yn(q['jit_acts'])}")
    out(f"  P4 the store path's waits for room at 2 GB (described; the published 4 GB full-system arms showed none): {q['room_waits']}")
    r["pilot"] = q
    return r


def margin_report(prefixes=None, root=REPO, out=print):
    """T283-7 (12-15): the margin 6 s against 4 s at the registered 4 GB tier -- k4 - j4 per request, pooled over the sessions (the
    paired 25-request block bootstrap), HELPS / LEVEL / HURTS at two standard errors over the whole run (M1); by phase described; the
    mechanism the replay named (M2: never-started preloads a worker, k4 below j4 in every session); the memory it costs (M3, described)."""
    prefixes = list(prefixes or MARGIN_SESSIONS)
    kinds = ("j4", "k4")
    sessions = [one_session(p, root, SCHEDULE, 2000, kinds) for p in prefixes]
    sel = {"whole": lambda i: True, "q": lambda i: cond_of(i, SCHEDULE) == "q", "c": lambda i: cond_of(i, SCHEDULE) == "c"}
    out("T283-7 the just-in-time margin 6 s against 4 s, 4 GB tier, Llama-3.1-8B (registered 12-15; TTFT per request, s; ten phases of "
        "200: " + " ".join(SCHEDULE) + ")")
    for p, s in zip(prefixes, sessions):
        out(f"  session {p}: arms {sorted(s) or 'none yet'}")
        for k in kinds:
            if k in s:
                arm_lines(k, s[k], out)
    not_read = [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]]
    whole = all(all(k in s for k in kinds) for s in sessions) and bool(sessions)
    pair = {w: pooled_pair(sessions, "k4", "j4", f) for w, f in sel.items()}
    per = [pooled_pair([s], "k4", "j4") for s in sessions]
    out(f"  k4 - j4 (TTFT, pooled): whole {_pm(pair['whole'])} | quiet {_pm(pair['q'])}  CPU busy {_pm(pair['c'])} | by session: "
        + "  ".join(_pm(x) for x in per))
    never = [(s["k4"]["mem"]["jit"].get("never"), s["j4"]["mem"]["jit"].get("never")) for s in sessions if "k4" in s and "j4" in s]
    late = [(s["k4"]["mem"]["late_at_adm"], s["j4"]["mem"]["late_at_adm"]) for s in sessions if "k4" in s and "j4" in s]
    pin = [(s["k4"]["mem"]["pin_mbs_req"], s["j4"]["mem"]["pin_mbs_req"]) for s in sessions if "k4" in s and "j4" in s]
    room = [(s["k4"]["mem"]["no_room"], s["j4"]["mem"]["no_room"]) for s in sessions if "k4" in s and "j4" in s]
    fmt = lambda rows, d=0: "  ".join(f"{_f(a, d)} / {_f(b, d)}" for a, b in rows) or "--"  # noqa: E731
    out(f"  a worker, k4 / j4 by session: never started {fmt(never)} | not finished at admission {fmt(late)} | no room {fmt(room)} | "
        f"pinned MB x s a request {fmt(pin)}")
    for nr in not_read:
        out("  NOT READ " + nr)
    m1 = "RUNNING" if not whole else ("NOT READ" if not_read else verdict(pair["whole"]))
    m2 = "RUNNING" if not whole else ("NOT READ" if not_read or any(a is None or b is None for a, b in never)
                                      else ("FEWER" if all(a < b for a, b in never) else "NOT FEWER"))
    out(f"  M1 THE MARGIN 6 S (k4 - j4, TTFT over the whole run): {m1} (the replay ranks k4 ahead)")
    out(f"  M2 FEWER PRELOADS NEVER STARTED (k4 below j4 in every session): {m2} (the replay: about half)")
    out(f"  M3 THE MEMORY IT COSTS (pinned MB x s a request, k4 / j4): described (the replay: about +36 %)")
    return {"sessions": prefixes, "m1": m1, "m2": m2, "pair": pair, "per_session": per, "never": never, "late": late, "pin": pin,
            "no_room": room, "not_read": not_read}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--margin" in argv:                                           # T283-7
        i = argv.index("--margin")
        pre = []
        for a in argv[i + 1:]:
            if a.startswith("--"):
                break
            pre.append(a)
        r = margin_report(pre or None)
    elif "--pilot" in argv:
        i = argv.index("--pilot")
        pre = argv[i + 1] if len(argv) > i + 1 and not argv[i + 1].startswith("--") else PILOT
        r = pilot(pre)
    else:
        pre = [argv[argv.index("--session") + 1]] if "--session" in argv else None
        r = report(prefixes=pre)
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(r, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
