#!/usr/bin/env python3
"""T255 (registered 2026-11-15, docs/notes/t255_preload_room_2026-11-15.md): more CPU memory for preloads on Llama-3.1-8B -- T241's
heavy-writer setting on the Crucial (hiloc4800T3L, 1,000 requests, the other job 430 GB a start at completions 250 and 750, not paced)
with four arms in one session: x and j at 4 GB of CPU tier a rank (2 GB pinned for preloads: today's setting; prefix lm_t1), then x and
j at 8 GB a rank (4 GB pinned; prefix lm_t2). x = decision 1; j = decision 1 + decision 2 (the drive gate, pinned share 0.5).

Why: a preload is cut short when the pinned share of the CPU tier is full (pf_no_room). Does decision 2 gain from more room? The
control matters: a larger CPU tier helps decision 1 by itself, so the reading is a difference of differences.

REGISTERED before the run. Per request joined by id over the whole run, +- the 25-request block standard error:
  G = (j8 - x8) - (j4 - x4): what decision 2 adds at 8 GB a rank minus what it adds at 4 GB a rank. Negative = more room helps.
  Described, no bar: j8 - j4, x8 - x4, j4 - x4, j8 - x8; per arm pf_no_room, the pinned bytes' peak, the preloads that completed, the
  store path's waits ("No eviction candidates": T211's cost of pinning);
  per j arm the preloads cut short (promoted fewer chunks than the request had on the SSD) and what those requests did at admission
  (loaded from the SSD / recomputed / found everything in CPU memory), with the load time decision 1 priced for them.
Bars from measured noise: a session's j - x carries about +- 0.35 s in this setting, so G carries about +- 0.5 s with one session.
The logs bound the gain far below that (the registration's section 2), so ONE session is expected to read NO MEASURABLE DIFFERENCE.
Outcome: MORE ROOM HELPS (G more than two standard errors below zero) / MORE ROOM HURTS (more than two above) / NO MEASURABLE
DIFFERENCE (within two) / NOT READ (an arm failed a check) / RUNNING (an arm is missing).
CHECKS per arm: T241's banners and writer (two starts, each 430 GB +-2 %); the serve log shows the registered CPU tier
('max_local_cpu_size': 4.0 or 8.0); arm j says "pinned at most 2.0 GB of the 4 GB tier" / "4.0 GB of the 8 GB tier" and its pinned
bytes peaked above 0 and at most that cap (T249's amended form). An arm that fails a check is not read.

    tools/t255_analysis.py [prefix of the 4 GB arms] [prefix of the 8 GB arms] [--json FILE]
    tools/t255_analysis.py --case ARM [ARM ...]      the zero-cost case: preloads cut short in arms that already ran
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t241_analysis as TH  # noqa: E402

REPO = TH.REPO
P4, P8 = "lm_t1", "lm_t2"
KINDS = ("x", "j")
TIER_GB = {"4": 4, "8": 8}
SHARE = 0.5
NAMES = {"x4": "decision 1, 4 GB a rank", "j4": "decision 1 + decision 2, 4 GB a rank (2 GB pinned)",
         "x8": "decision 1, 8 GB a rank", "j8": "decision 1 + decision 2, 8 GB a rank (4 GB pinned)"}
_PFW = re.compile(r"Worker_TP0.*RLKV-PF-W req=cmpl-rlkv(\d+)-\S+ disk_keys=(\d+) promoted=(\d+) pinned=(\d+) bytes=(\d+) ms=(\d+)")
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) hC=(\d+) hS=(\d+) .*?class=(\w+) .*?t_load_ms=(\d+)")
_SIZE = re.compile(r"'max_local_cpu_size': ([0-9.]+)")


def cap_bytes(tier_gb):
    return int(tier_gb * SHARE * 1024 ** 3)


def pinned_bad(peak, cap):
    """T249's amended form: the arm pinned something and never more than the cap."""
    if peak is None or not 0 < peak <= cap:
        return f"pinned at most {peak} bytes, registered above 0 and at most {cap}"
    return None


def tier_bad(serve, tier_gb, k):
    """Why the arm's serve log does not show the registered CPU tier (and, for j, the pinned cap its banner states); [] if it does."""
    bad = []
    seen = sorted({float(x) for x in _SIZE.findall(serve)})
    if seen != [float(tier_gb)]:
        bad.append(f"CPU tier {seen} GB a rank in the serve log, registered {tier_gb}")
    if k == "j":
        want = f"pinned at most {tier_gb * SHARE:.1f} GB of the {tier_gb} GB tier"
        if want not in serve:
            bad.append(f"'{want}' missing")
        b = pinned_bad(TH.counter(serve, "pf_pinned_bytes"), cap_bytes(tier_gb))
        if b:
            bad.append(b)
    return bad


def cut_short(serve):
    """The preloads of one arm, from rank 0's lines: how many started, completed, were cut short (fewer chunks promoted than the
    request had on the SSD), and what the cut-short requests did at admission. A preload is also cut short when its request is
    admitted first, so 'cut short' bounds the no-room cases from above; pf_no_room is the count of the no-room cuts themselves."""
    pf = {}
    for i, dk, pr, pn, b, ms in _PFW.findall(serve):
        i, dk, pr = int(i), int(dk), int(pr)
        if dk > 0:
            o = pf.setdefault(i, [0, 0, 0]); o[0] += dk; o[1] += pr; o[2] += int(b)
    dec = {int(i): (int(h), int(hc), int(hs), c, int(t)) for i, h, hc, hs, c, t in _DEC.findall(serve)}
    cut = [i for i, (dk, pr, _) in pf.items() if pr < dk]
    did = {"loaded from the SSD": 0, "recomputed": 0, "all in CPU memory": 0, "no decision line": 0}
    load_ms = 0
    for i in cut:
        d = dec.get(i)
        if d is None:
            did["no decision line"] += 1
        elif d[3] == "recompute":
            did["recomputed"] += 1
        elif d[2] > 0:
            did["loaded from the SSD"] += 1; load_ms += d[4]
        else:
            did["all in CPU memory"] += 1
    return {"preloads": len(pf), "completed": sum(1 for dk, pr, _ in pf.values() if pr >= dk), "cut_short": len(cut),
            "chunks_left": sum(pf[i][0] - pf[i][1] for i in cut), "did": did, "ssd_load_ms": load_ms,
            "promoted_gb": sum(b for _, _, b in pf.values()) / 1e9,
            "no_room": TH.counter(serve, "pf_no_room"), "pinned_peak": TH.counter(serve, "pf_pinned_bytes"),
            "store_waits": serve.count("No eviction candidates")}       # T211: pinned preloads can starve LMCache's stores


def _serve(arm, root=REPO):
    return TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""


def half(prefix, tier_gb, root=REPO):
    """{x, j} of one half-session: T241's session reader (its banners and writer) plus this task's tier and pinned checks."""
    pin = TH.PINNED
    TH.PINNED = {}
    try:
        s = TH.session(prefix, root)
    finally:
        TH.PINNED = pin
    out = {}
    for k in KINDS:
        if k not in s:
            continue
        serve = _serve(s[k]["arm"], root)
        s[k]["bad"] += tier_bad(serve, tier_gb, k)
        s[k]["pre"] = cut_short(serve)
        out[k] = s[k]
    return out


def arms(p4=P4, p8=P8, root=REPO):
    a, b = half(p4, 4, root), half(p8, 8, root)
    return {**{k + "4": v for k, v in a.items()}, **{k + "8": v for k, v in b.items()}}


def _diff(a, b):
    return {i: a[i] - b[i] for i in a if i in b}


def reading(ar):
    r = {"G": None, "pairs": {}, "outcome": "RUNNING", "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for v in ar.values() if v["bad"]]}
    for a, b in (("j4", "x4"), ("j8", "x8"), ("j8", "j4"), ("x8", "x4")):
        if a in ar and b in ar and not ar[a]["bad"] and not ar[b]["bad"]:
            r["pairs"][a + "-" + b] = TH.paired(ar[a]["by"], ar[b]["by"])
    if not all(k in ar for k in NAMES):
        return r
    if r["not_read"]:
        r["outcome"] = "NOT READ"
        return r
    g = TH.paired(_diff(ar["j8"]["by"], ar["x8"]["by"]), _diff(ar["j4"]["by"], ar["x4"]["by"]))
    r["G"] = g
    if g is None:
        r["outcome"] = "NOT READ"
    elif g[0] < -2 * g[1]:
        r["outcome"] = "MORE ROOM HELPS"
    elif g[0] > 2 * g[1]:
        r["outcome"] = "MORE ROOM HURTS"
    else:
        r["outcome"] = "NO MEASURABLE DIFFERENCE"
    return r


def case(arm_list, root=REPO, out=print):
    """The zero-cost case: what the preloads cut short cost in arms that already ran (4 GB a rank, 2 GB pinned)."""
    rows = {}
    for arm in arm_list:
        serve = _serve(arm, root)
        if not serve:
            out(f"  {arm}: no serve log"); continue
        c = cut_short(serve); rows[arm] = c; d = c["did"]
        out(f"  {arm}: pf_no_room {c['no_room']}, preloads {c['preloads']} (completed {c['completed']}, cut short {c['cut_short']}, "
            f"{c['chunks_left']} chunks left on the SSD); the cut-short requests at admission: {d['loaded from the SSD']} loaded from the SSD "
            f"(priced {c['ssd_load_ms'] / 1e3:.1f} s in all), {d['recomputed']} recomputed, {d['all in CPU memory']} found all in CPU memory, "
            f"{d['no decision line']} without a decision line; at most {c['ssd_load_ms'] / 1e3 / 1000:.3f} s a request over 1,000")
    return rows


def report(p4=P4, p8=P8, root=REPO, out=print):
    out("T255: more CPU memory for preloads, Llama-3.1-8B beside the heavy writer (registered 11-15; whole-run TTFT per request, s)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    ar = arms(p4, p8, root); r = reading(ar)
    for k, name in NAMES.items():
        if k not in ar:
            out(f"  {k} {name}: not run yet"); continue
        v = ar[k]; c = v["pre"]
        out(f"  {k} {name}: {v['whole']:.2f}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else "")
            + f" | writer {v['writer']['secs']} s"
            + (f" | preloads {c['preloads']} (completed {c['completed']}, cut short {c['cut_short']}), pf_no_room {c['no_room']}, pinned peak {(c['pinned_peak'] or 0) / 2 ** 30:.2f} GB" if k[0] == "j" else "")
            + f" | store waits {c['store_waits']}")
    for key, v in r["pairs"].items():
        out(f"  {key.replace('-', ' - ')}: {pm(v)}")
    out(f"  G = (j8 - x8) - (j4 - x4): {pm(r['G'])}   OUTCOME: {r['outcome']}")
    return ar, r


def to_json(ar, r):
    return {"arms": {k: {"arm": v["arm"], "whole": v["whole"], "bad": v["bad"], "phases": v["phases"], "writer_secs": v["writer"]["secs"],
                         "pre": v["pre"]} for k, v in ar.items()},
            "pairs": r["pairs"], "G": r["G"], "outcome": r["outcome"], "not_read": r["not_read"], "names": NAMES}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--case":
        case(argv[1:]); return 0
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]; del argv[i:i + 2]
    p4, p8 = (argv + [P4, P8])[:2] if len(argv) < 2 else argv[:2]
    ar, r = report(p4, p8)
    if jf:
        with open(jf, "w") as fh:
            json.dump(to_json(ar, r), fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
