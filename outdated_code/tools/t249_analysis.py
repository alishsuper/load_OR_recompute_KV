#!/usr/bin/env python3
"""T249 (registered 2026-11-13, docs/notes/t249_mixed_sizes_2026-11-13.md): requests of mixed sizes beside the heavy writer on
Llama-3.1-8B -- T241's runner on hiloc4800T3M (each document cut to its own length: prompts about 600-6,300 tokens, cached prefixes
512-6,144), the other job writing 215 GB a start, arms n a x j, three sessions (q4, r4, s4).

Why: every result so far has one prompt size (about 6,770 tokens) and two cached-prefix sizes (3,328 / 6,656). Does decision 1 keep
its lead over the two fixed policies when the sizes vary within a run?

Read: differences per request joined by id over the whole run, +- the 25-request block standard error; pooled = the mean of the
sessions' differences, each session one weight, se = sqrt(sum se^2) / sessions:
  M1 decision 1 beats always-recompute: pooled x - n more than two standard errors below zero AND below zero in every session.
  M2 decision 1 beats always-load: pooled x - a more than two standard errors below zero AND below zero in every session.
  M3 decision 2 does not lose it: pooled j - x not more than two standard errors above zero.
Outcome: CARRIES (M1 and M2 hold) / CARRIES AGAINST ONE BASELINE (one holds) / DOES NOT CARRY (neither) / RUNNING (fewer than
three sessions readable); "; DECISION 2 BEHIND" is added when M3 fails.
Described, no bar: x - n and x - a by the size of the request's cached prefix (none, under 1,024, 1,024-2,047, 2,048 tokens and
up), and the share of cached prefixes decision 1 recomputed in each size class on the quiet SSD and while the other job wrote.
CHECKS: T241's banners per arm; the writer started twice and each start wrote 215 GB +-2 %. An arm that fails a check is not read.
AMENDED 11-15 (see pinned_bad): arm j's pinned preload bytes are checked as above 0 and at most the 2 GB cap, not equal to it.

    tools/t249_analysis.py [prefix ...]
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_heavy_writer_llama31 as TH  # noqa: E402

REPO = TH.REPO
SESSIONS = ('lm_q4', 'lm_r4', 'lm_s4')
KINDS = ("n", "a", "x", "j")
CAP_GB = 215
CLASSES = (("no cached prefix", 0, 1), ("under 1,024", 1, 1024), ("1,024-2,047", 1024, 2048), ("2,048 and up", 2048, 1 << 30))
DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) .*?class=(\w+)")


def session(prefix, root=REPO):
    """T241's session reader with this task's writer cap; only this task's four arms."""
    old, pin = TH.CAP_GB, TH.PINNED
    TH.CAP_GB = CAP_GB; TH.PINNED = {}
    try:
        s = TH.session(prefix, root)
        for k, cap in pin.items():
            if k in s and k in KINDS:
                bad = pinned_bad(TH.counter(TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{s[k]['arm']}.log")) or "", "pf_pinned_bytes"), cap)
                if bad:
                    s[k]["bad"].append(bad)
    finally:
        TH.CAP_GB = old; TH.PINNED = pin
    return {k: v for k, v in s.items() if k in KINDS}


def pinned_bad(peak, cap):
    """AMENDED 2026-11-15, after session q4 banked and before any difference with arm j was read (the user: "ok, amend the pinned
    bytes check"). T241's reader wants the pinned bytes' peak to EQUAL the 2 GB cap -- true when every cached prefix is 3,328 or 6,656
    tokens and the preloads fill the cap. With mixed sizes the preloads need less (q4's j: peak 1,862,270,976 bytes, pf_no_room 0: no
    preload was refused for room). Here the arm is the treatment if it pinned something and never more than the cap."""
    if peak is None or not 0 < peak <= cap:
        return f"pinned at most {peak} bytes, registered above 0 and at most {cap}"
    return None


def pool(v):
    """(mean, se, sessions below zero, sessions) of per-session (difference, se) pairs, each session one weight."""
    return (sum(d for d, _ in v) / len(v), sum(s ** 2 for _, s in v) ** 0.5 / len(v), sum(1 for d, _ in v if d < 0), len(v)) if v else None


def decisions(serve_text):
    """{request index: (cached-prefix tokens, class)} from an arm's decision lines (requests without a line have no cached prefix)."""
    return {int(m.group(1)): (int(m.group(2)), m.group(3)) for m in DEC.finditer(serve_text)}


def by_size(dec, under):
    """Per size class and phase: (cached prefixes, of them recomputed) -- the probe counts as recomputed."""
    out = {}
    for name, lo, hi in CLASSES[1:]:
        for ph, sel in (("quiet", lambda i: not under(i)), ("writing", under)):
            v = [c for i, (h, c) in dec.items() if lo <= h < hi and sel(i)]
            out[(name, ph)] = (len(v), sum(1 for c in v if c in ("recompute", "probe")))
    return out


def reading(sessions):
    """sessions: {prefix: session dict}. The registered reading."""
    ok = lambda s, k: k in s and not s[k]["bad"]  # noqa: E731
    per = {}
    for p, s in sessions.items():
        if all(ok(s, k) for k in "nax"):
            per[p] = {"xn": TH.paired(s["x"]["by"], s["n"]["by"]), "xa": TH.paired(s["x"]["by"], s["a"]["by"])}
            if ok(s, "j"):
                per[p]["jx"] = TH.paired(s["j"]["by"], s["x"]["by"])
    xn = pool([d["xn"] for d in per.values()]); xa = pool([d["xa"] for d in per.values()]); jx = pool([d["jx"] for d in per.values() if "jx" in d])
    if len(per) < len(sessions) or len(per) < 3:
        return {"per": per, "xn": xn, "xa": xa, "jx": jx, "M1": None, "M2": None, "M3": None, "outcome": "RUNNING"}
    m1 = xn[0] < -2 * xn[1] and xn[2] == xn[3]
    m2 = xa[0] < -2 * xa[1] and xa[2] == xa[3]
    m3 = None if jx is None or jx[3] < 3 else jx[0] <= 2 * jx[1]
    out = "CARRIES" if m1 and m2 else "CARRIES AGAINST ONE BASELINE" if m1 or m2 else "DOES NOT CARRY"
    if m3 is False:
        out += "; DECISION 2 BEHIND"
    st = lambda b: None if b is None else "HOLDS" if b else "FAILS"  # noqa: E731
    return {"per": per, "xn": xn, "xa": xa, "jx": jx, "M1": st(m1), "M2": st(m2), "M3": st(m3), "outcome": out}


def size_table(sessions, root=REPO):
    """Described, no bar: per size class the pooled x - n and x - a of its requests, and decision 1's recomputed share by phase."""
    rows = {}
    for name, lo, hi in CLASSES:
        xn, xa, cnt = [], [], {"quiet": [0, 0], "writing": [0, 0]}
        for p, s in sessions.items():
            if not all(k in s and not s[k]["bad"] for k in "nax"):
                continue
            dec = decisions(TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{s['x']['arm']}.log")) or "")
            sel = (lambda i: dec.get(i, (0, ""))[0] == 0) if hi == 1 else (lambda i: lo <= dec.get(i, (0, ""))[0] < hi)
            if any(sel(i) for i in s["x"]["by"]):
                xn.append(TH.paired(s["x"]["by"], s["n"]["by"], sel)); xa.append(TH.paired(s["x"]["by"], s["a"]["by"], sel))
            if hi != 1:
                for ph in ("quiet", "writing"):
                    n, r = by_size(dec, s["x"]["under"])[(name, ph)]
                    cnt[ph][0] += n; cnt[ph][1] += r
        rows[name] = {"xn": pool(xn), "xa": pool(xa), "recomputed": {ph: (c[1], c[0]) for ph, c in cnt.items()}}
    return rows


def report(prefixes=SESSIONS, root=REPO, out=print):
    out("T249: requests of mixed sizes beside the heavy writer, Llama-3.1-8B (registered 11-13; whole-run TTFT per request, s)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    ss = {p: session(p, root) for p in prefixes}; r = reading(ss)
    for p, s in ss.items():
        out(f"  {p}: " + ("  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ: " + "; ".join(s[k]["bad"]) + ")" if s[k]["bad"] else "") for k in KINDS if k in s) or "no arm yet")
            + ("   " + "   ".join(f"{a} - {b} {pm(r['per'][p][a + b])}" for a, b in (("x", "n"), ("x", "a"), ("j", "x")) if a + b in r["per"][p]) if p in r["per"] else ""))
    means = {k: [s[k]["whole"] for s in ss.values() if k in s and not s[k]["bad"]] for k in KINDS}
    out("  means: " + "  ".join(f"{k} {sum(v) / len(v):.2f} ({len(v)})" for k, v in means.items() if v))
    for key, lab in (("xn", "x - n"), ("xa", "x - a"), ("jx", "j - x")):
        out(f"  pooled {lab} {pm(r[key])}" + (f" (below zero in {r[key][2]} of {r[key][3]})" if r[key] else ""))
    if r["per"]:
        out("  by the size of the cached prefix (tokens; described, no bar): x - n | x - a | decision 1 recomputed, quiet SSD | while the other job wrote")
        for name, row in size_table(ss, root).items():
            rc = row["recomputed"]
            out(f"    {name:<16} {pm(row['xn'])} | {pm(row['xa'])} | " + " | ".join("--" if name == CLASSES[0][0] or not rc[ph][1] else f"{rc[ph][0]} of {rc[ph][1]}" for ph in ("quiet", "writing")))
    out(f"  M1: {r['M1'] or 'not readable yet'}   M2: {r['M2'] or 'not readable yet'}   M3: {r['M3'] or 'not readable yet'}   OUTCOME: {r['outcome']}")
    return ss, r


if __name__ == "__main__":
    report(tuple(sys.argv[1:]) or SESSIONS)
