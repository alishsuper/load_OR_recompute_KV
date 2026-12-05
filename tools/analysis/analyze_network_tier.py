#!/usr/bin/env python3
"""T279 -- the network tier (experiments/network_tier/; registration docs/notes/network_tier_2026-12-05.md, a DRAFT until the pilot).

Three uses:
  --effect-live ARM   during an arm: every link-busy phase reached so far started its iperf3 job (cotenant log "NET ON ... phase K")
                      and no job died; exit 1 otherwise (the runner ends the arm, no retry)
  --effect ARM        at the arm's end: the same over every phase the arm reached, and the link carried traffic in the busy phases
                      (median rx >= MIN_BUSY_MBPS on the engine side of the veth, from logs/net_bytes_ARM.csv)
  --pilot PREFIX      the pilot's summary (arms PREFIXva / PREFIXvx): the remote hit share and the server's bytes and evictions
                      (logs/kv_server_ARM.jsonl), the link rate quiet vs busy, decision 1's priced link rate per phase type
                      (x's RLKV-DEC rS_mbps -> RLKV_T279_QUIET_MBPS), mean TTFT per phase type
  --session P [P ...] the registered reading, pooled over the named sessions: per phase type (quiet, link busy) and the whole
                      run, x against the best of n / a / e -- LEADS if x - best < -2 SE, FOLLOWS within 2 SE, BEHIND beyond
                      (per request by index, 25-request block bootstrap SE); --json FILE writes it
Phase of a request = its index // 200 into the arm's schedule (the driver switches on completions, as slide 56's runs).
Standard library only."""
import json
import os
import random
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PHASE_REQS = 200
MIN_BUSY_MBPS = 200.0
BLOCK = 25
NAME = {"q": "quiet", "n": "link busy", "m": "link + CPU busy"}
ON = re.compile(r"NET ON at feed \d+ phase (\d+)")
START = re.compile(r"DRIVER START schedule=(\S+)")
DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) hC=(\d+) hS=(\d+) .*?rS_mbps=(\d+) .*?class=(\w+)")


def path(*p):
    return os.path.join(REPO, *p)


def schedule_of(arm, root=None):
    try:
        txt = open(os.path.join(root or REPO, "logs", f"cotenant_{arm}.log"), errors="replace").read()
    except OSError:
        return None, ""
    m = START.search(txt)
    return (m.group(1).split(",") if m else None), txt


def feed_rows(arm, root=None):
    try:
        with open(os.path.join(root or REPO, "logs", f"ttft_feed_{arm}.jsonl")) as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def effect(arm, live=False, root=None):
    """(ok, reasons): the link job followed the schedule (and, at the end, carried traffic in the busy phases)."""
    sched, txt = schedule_of(arm, root)
    if not sched:
        return False, ["no DRIVER START line in the cotenant log"]
    reasons = []
    if "NET JOB DIED" in txt:
        reasons.append("the link job died")
    reached = min(len(sched), feed_rows(arm, root) // PHASE_REQS + (1 if live else 0))
    on = {int(k) for k in ON.findall(txt)}
    for k in range(min(reached, len(sched))):
        if sched[k] in ("n", "m") and k not in on and (not live or k < reached - 1 or feed_rows(arm, root) % PHASE_REQS > 5):
            reasons.append(f"phase {k} ({sched[k]}) has no NET ON")
    for k in on:
        if k >= len(sched) or sched[k] not in ("n", "m"):
            reasons.append(f"NET ON in phase {k}, which is not a link phase")
    if not live:
        busy = link_rates(arm, root).get("n") or []
        if any(s in ("n", "m") for s in sched[:reached]) and (not busy or st.median(busy) < MIN_BUSY_MBPS):
            reasons.append(f"the link carried a median {st.median(busy) if busy else 0:.0f} MB/s in its busy phases (< {MIN_BUSY_MBPS:.0f})")
    return not reasons, reasons


def net_on_windows(arm, root=None):
    """[(t_on, t_off)] wall-clock windows of the link job, from the cotenant log's HH:MM:SS stamps (same day)."""
    _, txt = schedule_of(arm, root)
    out, t_on = [], None
    for line in txt.splitlines():
        m = re.match(r"(\d\d):(\d\d):(\d\d) NET (ON|OFF)", line)
        if not m:
            continue
        sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if m.group(4) == "ON":
            t_on = sec
        elif t_on is not None:
            out.append((t_on, sec)); t_on = None
    return out


def link_rates(arm, root=None):
    """{'q': [MB/s ...], 'n': [...]}: the engine side's rx rate per 2-s sample, split by whether the link job ran."""
    try:
        rows = [ln.strip().split(",") for ln in open(os.path.join(root or REPO, "logs", f"net_bytes_{arm}.csv")) if ln[:1].isdigit()]
    except OSError:
        return {}
    wins = net_on_windows(arm, root)
    out = {"q": [], "n": []}
    import time as _t
    for (t0, r0, _), (t1, r1, _) in zip(rows, rows[1:]):
        dt = float(t1) - float(t0)
        if dt <= 0:
            continue
        l0, l1 = _t.localtime(float(t0)), _t.localtime(float(t1))
        s0 = l0.tm_hour * 3600 + l0.tm_min * 60 + l0.tm_sec; s1 = l1.tm_hour * 3600 + l1.tm_min * 60 + l1.tm_sec
        busy = any(a <= s0 and s1 <= b for a, b in wins)                   # the whole interval inside the job's window
        if not busy and any(s0 < b and s1 > a for a, b in wins):          # an interval across the job's start or stop: dropped
            continue
        out["n" if busy else "q"].append((int(r1) - int(r0)) / dt / 1e6)
    return out


def ttft_by_index(arm, root=None):
    try:
        d = json.load(open(os.path.join(root or REPO, "results", "prefetch_ceiling", f"{arm}.json")))
    except (OSError, ValueError):
        return {}
    return {r["index"]: r["ttft"] for r in d.get("results", []) if r.get("ttft") is not None and not r.get("error")}


def phase(i, sched):
    k = i // PHASE_REQS
    return sched[k] if sched and k < len(sched) else "q"


def server_stats(arm, root=None):
    out = {}
    try:
        for ln in open(os.path.join(root or REPO, "logs", f"kv_server_{arm}.jsonl")):
            d = json.loads(ln); out[d.get("when")] = d.get("stats") or {}
    except (OSError, ValueError):
        pass
    return out


def priced_rates(arm, sched, root=None):
    """x's decision lines: rS_mbps per phase type, and the share of hits with a remote part."""
    try:
        txt = open(os.path.join(root or REPO, "logs", f"serve_lmcache_{arm}.log"), errors="replace").read()
    except OSError:
        return {}, None
    rs, with_remote, hits = {"q": [], "n": [], "m": []}, 0, 0
    for m in DEC.finditer(txt):
        i, h, hs, r = int(m.group(1)), int(m.group(2)), int(m.group(4)), int(m.group(5))
        if h > 0:
            hits += 1; with_remote += hs > 0
        if r > 0:
            rs[phase(i, sched)].append(r)
    return rs, (with_remote / hits if hits else None)


def pilot(prefix, root=None, out=print):
    out(f"T279 PILOT {prefix} (arms {prefix}va always load, {prefix}vx decision 1 + the network tier)")
    res = {}
    for k in ("a", "x"):
        arm = f"{prefix}v{k}_s16b4"
        sched, _ = schedule_of(arm, root)
        t = ttft_by_index(arm, root); lr = link_rates(arm, root); ss = server_stats(arm, root).get("after", {})
        per = {c: [v for i, v in t.items() if phase(i, sched) == c] for c in ("q", "n")}
        ex_h, ex_m = ss.get("exist_hits", 0), ss.get("exist_misses", 0)
        row = {"requests": len(t), "ttft": {c: (st.mean(v) if v else None) for c, v in per.items()},
               "link_mbps": {c: (st.median(v) if v else None) for c, v in lr.items()},
               "server": {k2: ss.get(k2) for k2 in ("bytes_in", "bytes_out", "keys", "bytes", "cap_bytes", "evictions", "get_hits", "get_misses")},
               "remote_exist_hit_share": (ex_h / (ex_h + ex_m)) if (ex_h + ex_m) else None}
        if k == "x":
            rs, share = priced_rates(arm, sched, root)
            row["priced_link_mbps"] = {c: (st.median(v) if v else None) for c, v in rs.items() if v}
            row["hits_with_a_remote_part"] = share
        res[k] = row
        f = lambda v, p=0: "--" if v is None else (f"{v:.{p}f}")  # noqa: E731
        out(f"  {k}: {row['requests']} requests; mean TTFT quiet {f(row['ttft']['q'], 2)} s, link busy {f(row['ttft']['n'], 2)} s; "
            f"link rx median quiet {f(row['link_mbps'].get('q'))} MB/s, busy {f(row['link_mbps'].get('n'))} MB/s")
        sv = row["server"]
        out(f"     server: in {f((sv.get('bytes_in') or 0) / 1e9, 1)} GB, out {f((sv.get('bytes_out') or 0) / 1e9, 1)} GB, held "
            f"{f((sv.get('bytes') or 0) / 1e9, 1)} of {f((sv.get('cap_bytes') or 0) / 1e9, 1)} GB, evictions {sv.get('evictions')}, "
            f"lookups found remotely {f(None if row['remote_exist_hit_share'] is None else 100 * row['remote_exist_hit_share'])} %")
        if k == "x":
            out(f"     decision 1's priced link rate (median rS_mbps): {row['priced_link_mbps']} -> RLKV_T279_QUIET_MBPS = the quiet "
                f"median; hits with a remote part {f(None if row['hits_with_a_remote_part'] is None else 100 * row['hits_with_a_remote_part'])} %")
    out("  the bars are fixed only if: the busy link's rate falls below the break-even b/p (~230 MB/s a GPU) while the quiet one is "
        "above it, AND enough hits are found remotely (evictions small against the stored bytes) -- else: change the cap, the request "
        "set or the flow count and pilot again")
    return res


def pooled(sessions, root=None, seed=0, n=2000):
    """{phase type or 'whole': {'x': mean, 'n': ..., 'a': ..., 'e': ..., 'best': k, 'd': (mean, se), 'verdict': ...}}"""
    data = {}
    for p in sessions:
        sched, _ = schedule_of(f"{p}vx_s16b4", root)
        arms = {k: ttft_by_index(f"{p}v{k}_s16b4", root) for k in ("x", "n", "a", "e")}
        data[p] = (sched, arms)
    out = {}
    for key in ("q", "n", "whole"):
        sel = (lambda i, s, key=key: True) if key == "whole" else (lambda i, s, key=key: phase(i, s) == key)
        means = {}
        for k in ("x", "n", "a", "e"):
            vals = [v for (s, arms) in data.values() for i, v in arms[k].items() if sel(i, s)]
            means[k] = st.mean(vals) if vals else None
        base = {k: v for k, v in means.items() if k != "x" and v is not None}
        if means["x"] is None or not base:
            out[key] = {"means": means, "verdict": "RUNNING"}; continue
        best = min(base, key=base.get)
        blocks, alld = [], []
        for s, arms in data.values():
            d = {i: arms["x"][i] - arms[best][i] for i in arms["x"] if i in arms[best] and sel(i, s)}
            alld += list(d.values())
            idx = sorted(d)
            for b0 in range(0, (idx[-1] + 1) if idx else 0, BLOCK):
                bl = [d[i] for i in range(b0, b0 + BLOCK) if i in d]
                if bl:
                    blocks.append(bl)
        if len(alld) < 30:
            out[key] = {"means": means, "best": best, "verdict": "RUNNING"}; continue
        rng = random.Random(seed)
        bs = [st.mean(v for bl in rng.choices(blocks, k=len(blocks)) for v in bl) for _ in range(n)]
        dm, se = st.mean(alld), st.stdev(bs)
        verdict = "LEADS" if dm < -2 * se else ("FOLLOWS" if abs(dm) <= 2 * se else "BEHIND")
        out[key] = {"means": means, "best": best, "d": (dm, se), "verdict": verdict}
    return out


def report(sessions, root=None, out=print):
    r = pooled(sessions, root)
    out(f"T279 the network tier, sessions {' '.join(sessions)} (x decision 1 + the net tier; n always recompute; a always load; e the estimate)")
    for key, row in r.items():
        m = row["means"]; f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
        line = f"  {NAME.get(key, key):10s}: x {f(m['x'])}  n {f(m['n'])}  a {f(m['a'])}  e {f(m['e'])}"
        if "d" in row:
            line += f" | x - best ({row['best']}) {row['d'][0]:+.2f} +- {row['d'][1]:.2f} -> {row['verdict']}"
        else:
            line += f" | {row['verdict']}"
        out(line)
    return r


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] in (["--effect"], ["--effect-live"]) and len(a) >= 2:
        ok, why = effect(a[1], live=a[0] == "--effect-live")
        print(f"T279 EFFECT {a[1]}: {'OK' if ok else 'FAIL'}" + ("" if ok else " -- " + "; ".join(why)))
        return 0 if ok else 1
    if a[:1] == ["--pilot"] and len(a) >= 2:
        r = pilot(a[1])
        if "--json" in a:
            json.dump(r, open(a[a.index("--json") + 1], "w"), indent=1)
        return 0
    if a[:1] == ["--session"] and len(a) >= 2:
        names = [x for x in a[1:] if not x.startswith("--")]
        if "--json" in a:
            names = [x for x in names if x != a[a.index("--json") + 1]]
        r = report(names)
        if "--json" in a:
            json.dump(r, open(a[a.index("--json") + 1], "w"), indent=1, default=str)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
