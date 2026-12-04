#!/usr/bin/env python3
"""T143 -- the Qwen coin with the tier's files evicted from the page cache, so that a "disk" load reads the device.

    tools/t143_analysis.py lm_k1               (one session: PENDING)
    tools/t143_analysis.py lm_k1 lm_k2         (both: the registered verdict)

REGISTERED 2026-10-05, before any arm ran (docs/notes/t143_qwen_evicted_coin_2026-10-05.md).

Why. T137's coin said loading is faster than recomputing on Qwen2.5 at every hit length. The block layer's counters say where
  those loads came from: on T137's short-hit arms the device read 0.0 GB (the page cache served every "disk" load), on its
  long-hit arms the device served 20-27 % of the SSD bytes the coin loaded. T143 repeats T137's s and l cells (hits of
  1,536 / 3,328 and 3,328 / 6,656 tokens) x load {anchor, deep waiting} x B {4, 8} with tools/pagecache_evictor.py running
  for the whole arm: each settled tier file is flushed and dropped from the page cache, again whenever a load reads it back.

  d = mean TTFT(loaded) - mean TTFT(recomputed), per cell, on hits that have SSD chunks (hS > 0); interval = d +/- 1.96 se.
  PREDICTION: at the anchor load loading is still faster in every cell -- d's interval wholly below zero. The idle drive
  reads at 6.11 GB/s (9.4 us per Qwen token) against 280-324 us to recompute one.
  CONFIRMS "loading wins on Qwen2.5 with every load read from the device": in BOTH sessions at least 3 of the 4 anchor-load
    cells have d wholly below zero and none has d wholly above zero.
  REFUTES it (T137's sign was the page cache's): in BOTH sessions at least 2 of the 4 anchor-load cells have d wholly above
    zero.
  INCONCLUSIVE otherwise. The deep-waiting cells are tabulated and NOT judged: in T137 their intervals were +/- 800 to
    +/- 1,550 ms (d / se between -0.5 and -2.6), against d / se of -4.3 to -11.5 at the anchor load -- the power check that
    T141's registration lacked.
  Reported beside it, not judged: the per-token gap g = d / mean hit tokens against T137's g in the cell of the same name,
    and what LMCache's own retrieve cost per token on the loaded SSD hits.
  VALID per arm as T136's coin arm (banked, the rule and coin banners, measure mode, the worker deciding nothing, decisions
    with a fresh split, p in the gate's band, both coin sides present, the feed joined) AND at least MIN_SSD hits with SSD
    chunks on each coin side AND THE LOADS WERE THE DEVICE'S: the evictor ran and evicted, and the device read at least
    DEVICE_SHARE_FLOOR of the SSD bytes the coin's loads retrieved (LMCache's own "Retrieved ... size" per loaded hit, times
    the hit's SSD share hS / (hC + hS); T137's arms: 0.00-0.27).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402

LENGTHS = ("s", "l")
ANCHOR, DEEP = "s8", "s32"
MIN_SSD = 15                       # hits with SSD chunks per coin side, per cell
DEVICE_SHARE_FLOOR = 0.8           # of the SSD bytes the coin's loads retrieved, read from the device during the arm
T137_PREFIXES = ("lm_d1", "lm_d2")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
RET = re.compile(r"req_id=cmpl-(rlkv\d+)-\S*\] Retrieved (\d+) out of \d+ required tokens .*?size: ([0-9.]+) gb, cost ([0-9.]+) ms")

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def cells(prefix):
    """T137's cells of the two lengths, in its naming: <prefix>q<s|l>_s<8|32>b<4|8>."""
    return [c for c in A.cells(prefix, "qwengrid") if c[1] in LENGTHS]


def ssd_rows(r):
    """[(heads, ttft_ms, hit tokens)] for the hits with SSD chunks, joined to the feed by request id."""
    out = []
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is not None and d["beyond"] > 0 and d["hS"] > 0:
            out.append((d["heads"], t * 1e3, d["beyond"]))
    return out


def diff(rows):
    """(d, lo, hi, n_loaded, n_recomputed, g us/token) or None when a side is under MIN_SSD."""
    h = [t for heads, t, _ in rows if heads]; tl = [t for heads, t, _ in rows if not heads]
    if len(h) < MIN_SSD or len(tl) < MIN_SSD:
        return None
    d = st.mean(h) - st.mean(tl)
    se = (st.variance(h) / len(h) + st.variance(tl) / len(tl)) ** 0.5
    return d, d - 1.96 * se, d + 1.96 * se, len(h), len(tl), 1000.0 * d / st.mean(n for _, _, n in rows)


def retrieved(arm, root=None):
    """{rid: (bytes over all ranks, cost ms of the slowest rank, tokens)} from LMCache's own "Retrieved" lines."""
    out = {}
    path = os.path.join(root or A.ROOT, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(path):
        return out
    with open(path, errors="replace") as fh:
        for line in fh:
            if "Retrieved" not in line:
                continue
            m = RET.search(ANSI.sub("", line))
            if m:
                b, c, n = out.get(m.group(1), (0.0, 0.0, 0))
                out[m.group(1)] = (b + float(m.group(3)) * 2 ** 30, max(c, float(m.group(4))), max(n, int(m.group(2))))
    return out


def device_share(r, root=None):
    """(device bytes read during the arm, SSD bytes the coin's loads retrieved, their ratio) or None if either is unknown."""
    try:
        with open(os.path.join(root or A.ROOT, "logs", f"device_reads_{r['arm']}.json")) as fh:
            dev = json.load(fh)["bytes_read"]
    except (OSError, KeyError, ValueError):
        return None
    ret = retrieved(r["arm"], root)
    ssd = sum(ret[rid][0] * d["hS"] / (d["hS"] + d["hC"]) for rid, d in r["dec"].items() if d["heads"] and d["hS"] > 0 and rid in ret)
    return (dev, ssd, dev / ssd) if ssd > 0 else None


def retrieve_us_per_token(r, root=None):
    """Median of LMCache's own cost per token over the loaded hits with SSD chunks (reported, not judged)."""
    ret = retrieved(r["arm"], root)
    v = [1000.0 * ret[rid][1] / ret[rid][2] for rid, d in r["dec"].items() if d["heads"] and d["hS"] > 0 and rid in ret and ret[rid][2] > 0]
    return st.median(v) if v else None


def evictor_evicted(arm, root=None):
    try:
        with open(os.path.join(root or A.ROOT, "logs", f"pagecache_evictor_{arm}.log")) as fh:
            text = fh.read()
    except OSError:
        return False
    return "PAGECACHE EVICTOR ACTIVE" in text and re.search(r"total_files=[1-9]", text) is not None


def state(x):
    """'below' (loading faster, interval clear of zero) / 'above' / 'open' / None (too few SSD hits)."""
    if x is None:
        return None
    return "below" if x[2] < 0 else ("above" if x[1] > 0 else "open")


def t137_g(lab, ld, b):
    """T137's per-token gap on SSD hits in the cell of the same name, mean over its banked sessions (this repository's arms)."""
    out = []
    for p in T137_PREFIXES:
        c = [x for x in cells(p) if (x[1], x[3], x[4]) == (lab, ld, b)][0]
        try:
            r = A.read_arm(c, None)
        except OSError:
            continue
        x = diff(ssd_rows(r)) if r["banked"] else None
        if x:
            out.append(x[5])
    return st.mean(out) if out else None


def verdict(sessions):
    """sessions: [{(length, B): state at the ANCHOR load}] -> (word, reasons)."""
    if not sessions or any(len(s) < 4 for s in sessions):
        return "INCONCLUSIVE", ["a session lacks an anchor cell"]
    reasons = [f"session {k}: " + ", ".join(f"{lab} B={b} {v or 'too few SSD hits'}" for (lab, b), v in sorted(s.items())) for k, s in enumerate(sessions, 1)]
    if all(sum(v == "below" for v in s.values()) >= 3 and "above" not in s.values() for s in sessions):
        return "CONFIRMS -- loading wins on Qwen2.5 with the loads read from the device", reasons
    if all(sum(v == "above" for v in s.values()) >= 2 for s in sessions):
        return "REFUTES -- with the loads read from the device recompute is faster: T137's sign was the page cache's", reasons
    return "INCONCLUSIVE", reasons


def session(prefix, root=None, out=print, with_t137=True):
    arms = [A.read_arm(c, root) for c in cells(prefix)]
    _, bad = A.validity(arms)
    anchor = {}
    for r in arms:
        if not r["banked"]:
            continue
        x = diff(ssd_rows(r))
        if x is None:
            rows = ssd_rows(r)
            bad.append(f"{r['arm']} has fewer than {MIN_SSD} SSD hits on a coin side ({sum(1 for h, _, _ in rows if h)} loaded / {sum(1 for h, _, _ in rows if not h)} recomputed)")
        if not evictor_evicted(r["arm"], root):
            bad.append(f"{r['arm']}: the page-cache evictor did not run or evicted nothing -- its loads may be memory copies")
        ds = device_share(r, root)
        if ds is None:
            bad.append(f"{r['arm']}: the device share is unknown (no device counters, or no retrieve line joined to a loaded SSD hit)")
        elif ds[2] < DEVICE_SHARE_FLOOR:
            bad.append(f"{r['arm']}: the device read {ds[0] / 1e9:.1f} GB of the {ds[1] / 1e9:.1f} GB of SSD bytes the coin loaded ({ds[2]:.2f} < {DEVICE_SHARE_FLOOR}) -- the page cache served the rest")
        if r["load"] == ANCHOR:
            anchor[(r["len"], r["B"])] = state(x)
        g7 = t137_g(r["len"], r["load"], r["B"]) if with_t137 else None
        us = retrieve_us_per_token(r, root)
        out(f"  {r['arm']:<16} B={r['B']} {r['load']:<4} p {r['sched']['p_us']:>4} us/token  SSD hits d = "
            + ("-" if x is None else f"{x[0]:+7,.0f} [{x[1]:+,.0f}, {x[2]:+,.0f}] ({x[3]}/{x[4]})  g {x[5]:+5.0f} us/token")
            + ("" if g7 is None else f" (T137: {g7:+.0f})")
            + "   device share " + ("?" if ds is None else f"{ds[2]:.2f} ({ds[0] / 1e9:.1f} of {ds[1] / 1e9:.1f} GB)")
            + "   retrieve " + ("-" if us is None else f"{us:.0f} us/token (median)")
            + ("" if r["load"] == ANCHOR else "   [deep waiting: not judged]"))
    word = "VALID" if not bad else "INVALID"
    out(f"== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    return word, anchor


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None, help="a copy of results/ and logs/; default: this repository")
    a = ap.parse_args(argv)
    print("(T143) REGISTERED " + REGISTRATION + "\n")
    sessions, valid = [], True
    for p in a.prefixes:
        word, anchor = session(p, a.root)
        valid = valid and word == "VALID"
        sessions.append(anchor)
    v, reasons = verdict(sessions)
    if len(a.prefixes) < 2:
        v = "PENDING (one session; the verdict needs both)"
    print(f"\nVERDICT: {v if valid else 'NOT JUDGED -- a session is INVALID'}")
    for r in reasons:
        print("  " + r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
