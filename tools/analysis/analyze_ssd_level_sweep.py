#!/usr/bin/env python3
"""T294 (registered 2027-01-01 in docs/notes/ssd_level_sweep_2027-01-01.md, before any arm): THE SWEEP OVER HOW BUSY THE SSD IS,
Llama-3.1-8B. The main run (hiloc4800T3L, 2,000 requests, ten co-tenant phases q s c b q c s q b q, up to 16 clients, B = 4, the
T500, CPU tier 4 GB a worker) with the other job on the SSD -- the reading job of the phases s and b -- at other strengths than the
128 threads of every run since 12-16. One session a level (the number of reading threads), three sessions: the first at 64
threads (lm_sl064), each next one at the level the registered rule gives from the sessions read so far (next_level: the middle,
on the grid of 16 threads, of the highest level where recomputing does not pay and the lowest where it does; a session is named
lm_sl<threads in three digits>). Four arms a session, in the order s e a n:
  s  both decisions (ours)        e  the offline estimate        a  always load (LMCache as shipped)        n  never load
The 128-thread level is the 12-25 session lm_k16 (the same setting, another day): shown beside the sweep's levels, never pooled.

Per level and arm (TTFT per request from the arm's result file, joined by request index): mean TTFT over the run and per phase
kind (quiet / SSD busy / CPU busy / both busy; a request's phase is its index, 200 a phase).
Per level, from the first decision line of each request that had a part of its hit on the SSD:
  - what a load got from the SSD: the read speed arm e measured (it loads every such hit), median and quartiles per phase kind;
  - the break-even speed: the bytes of a token on one worker over the recompute price arm e measured (a load slower than this
    costs more than recomputing);
  - what ours did: the share of those hits arm s loaded from the SSD, and the SSD speed its rule held, per phase kind.
The differences a - n, s - n, s - a, s - e, e - a: the mean over the requests both arms served, +- the 25-request block-bootstrap
standard error, whole run and per phase kind. THE BAR of a difference is the client-count sweep's: the larger of two standard
errors and the run-to-run floor of the pair (analyze_client_count_sweep.FLOOR). AHEAD below minus the bar, BEHIND above it, LEVEL
inside.

REGISTERED READINGS, per level (RUNNING while an arm is missing; NOT READ when an arm of the pair failed a check):
  L1  which choice pays while the SSD is busy: a - n in the SSD-busy phases. LOADING PAYS (a AHEAD), LEVEL, or RECOMPUTING PAYS
      (a BEHIND). Predicted from the level check without the GPU: see the registration.
  L2  ours follows the better baseline while the SSD is busy: s against the fastest of n, a, e in the SSD-busy phases.
      FOLLOWS unless s is BEHIND it. fails if BEHIND.
  L3  the rule's choice agrees with L1: the share of SSD hits arm s loaded in the SSD-busy phases. AGREES if it is at least
      half where loading pays, at most half where recomputing pays, and either where L1 is LEVEL. fails if it DISAGREES.
  L4  ours follows the best baseline over the whole run (the client-count sweep's R1): FOLLOWS unless s is BEHIND the fastest
      of n, a, e. fails if BEHIND.
Over the levels (described, with the 12-25 session at 128 threads beside): a - n in the SSD-busy phases against the level, and
THE CROSSING -- between the highest level where recomputing does not pay and the lowest where it does -- and THE NEXT SESSION by
the registered rule.
NOT READ: an arm missing its banners or switches, another quiet-drive rate than 2,733 MB/s, the other jobs off the schedule, the
reading job at another number of threads than the session's level, or an offered load declared for another number of clients.

    tools/analysis/analyze_ssd_level_sweep.py [--json FILE]          every level run, the table over the levels, the next level
    tools/analysis/analyze_ssd_level_sweep.py --session PREFIX       one session (the runner's end line); the level is read from
                                                                     the prefix (lm_sl064 -> 64) or given after it
"""
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))   # tools/
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_client_count_sweep as C  # noqa: E402 -- the main run's per-arm pieces, its checks, floors and the pooled block bootstrap

R, A, REPO, COND = C.R, C.A, C.REPO, C.COND
CLIENTS = 16
GRID = (16, 32, 48, 64, 80, 96, 112)                       # the levels a session may have (reading threads); 128 is the 12-25 session
FIRST = 64                                                 # the first session's level: the middle of none (0) and 128
MAX_SESSIONS = 3                                           # registered: three sessions, each level chosen by the rule in next_level()
SESSIONS = {t: ("lm_sl%03d" % t,) for t in GRID}
REFERENCE = {128: ("lm_k16",)}                             # 12-25: the same setting at 128 threads, another day
ALLOWED = (4, 8) + GRID + (128,)                           # what the runner takes (4 and 8: under the grid, for a later session)
# The lowest rate a start of the reading job may have, MB/s, by level (the runner exports it as RLKV_COTENANT_READ_MIN_MBPS; the
# registration's section 3): 0.68 of the rate measured beside the CPU job on 01-01, as 3,000 is of the 4,424 MB/s at 128 threads.
READ_FLOOR = {4: 1700, 8: 2200, 16: 2200, 32: 2200, 48: 2200, 64: 2800, 80: 2800, 96: 2800, 112: 2800, 128: 3000}
KINDS = ("s", "e", "a", "n")
NAMES = {k: C.NAMES[k] for k in KINDS}
PAIRS = (("a", "n"), ("s", "n"), ("s", "a"), ("s", "e"), ("e", "a"))
BASELINES = ("n", "a", "e")
TOKEN_BYTES = 65536                                        # one token's KV bytes on one of the two workers (a 256-token chunk: 16 MiB)
_LINE = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ ([^\n]*)")
_KV = re.compile(r"(\w+)=(-?[\w.]+)")
_DRV = re.compile(r"DRIVER START .*? ssd_job=(\S+) read_threads=(\d+)\s*$", re.M)


def arm_name(prefix, k):
    return C.arm_name(prefix, k, CLIENTS)


def level_of(prefix):
    """The level a session's name carries (lm_sl064 -> 64, lm_sl064b -> 64); None for another name."""
    m = re.fullmatch(r"lm_sl(\d{3})[a-z]?", prefix or "")
    return int(m.group(1)) if m else None


class threads_env:
    """The session's level in the environment while an arm is checked: the pilot's reader compares the driver's start line with
    RLKV_COTENANT_READ_THREADS (128 when unset) and the reading job's rate a start with RLKV_COTENANT_READ_MIN_MBPS (3,000 when
    unset; the level's READ_FLOOR here, as the runner exported it)."""

    def __init__(self, threads):
        self.want = {"RLKV_COTENANT_READ_THREADS": str(threads), "RLKV_COTENANT_READ_MIN_MBPS": str(READ_FLOOR.get(int(threads), 3000))}

    def __enter__(self):
        self.keep = {k: os.environ.get(k) for k in self.want}
        os.environ.update(self.want)

    def __exit__(self, *exc):
        for k, v in self.keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


def first_decisions(serve):
    """{request index: {field: number or word}} from the first decision line of each request."""
    out = {}
    for i, rest in _LINE.findall(serve or ""):
        if int(i) in out:
            continue
        d = {}
        for k, v in _KV.findall(rest):
            try:
                d[k] = int(v)
            except ValueError:
                try:
                    d[k] = float(v)
                except ValueError:
                    d[k] = v
        out[int(i)] = d
    return out


def _q(xs, f):
    xs = sorted(xs)
    return xs[int(f * (len(xs) - 1))] if xs else None


def ssd_view(dec, measured):
    """Per phase kind, over the requests whose hit had a part on the SSD (hS > 0): how many, the share loaded from the SSD
    (class all), the SSD speed on the line (median, quartiles) and the recompute price (median). measured=True reads the fields
    the offline estimate's arm MEASURED (mrS_mbps, mp_us; its rule decides from constants); False the rule's own (rS_mbps, p_us)."""
    out = {}
    for c in "qscb":
        v = [d for i, d in dec.items() if R.cond_of(i) == c and d.get("hS", 0) > 0]
        rs = [d[("mrS_mbps" if measured else "rS_mbps")] for d in v if isinstance(d.get("mrS_mbps" if measured else "rS_mbps"), (int, float))]
        pu = [d[("mp_us" if measured else "p_us")] for d in v if isinstance(d.get("mp_us" if measured else "p_us"), (int, float))]
        p = statistics.median(pu) if pu else None
        out[c] = {"n": len(v), "loaded": (sum(1 for d in v if d.get("class") == "all") / len(v)) if v else None,
                  "mbps": statistics.median(rs) if rs else None, "mbps_q": (_q(rs, 0.25), _q(rs, 0.75)) if rs else None,
                  "p_us": p, "break_even": (TOKEN_BYTES / p) if p else None}
    return out


def threads_logged(root, name):
    """The reading job's threads as the other-job driver logged them at its start; None when the line is absent."""
    m = _DRV.search(A._text(os.path.join(root, "logs", f"cotenant_{name}.log")) or "")
    return int(m.group(2)) if m and m.group(1) == "reads" else None


def arm(prefix, k, threads, root=REPO):
    """The client-count sweep's arm at 16 clients, checked against THIS session's level, plus the SSD view of arms s and e."""
    with threads_env(threads):
        v = C.arm(prefix, k, CLIENTS, root)
    if v is None:
        return None
    v["threads"] = threads_logged(root, v["arm"])
    if k in ("s", "e"):
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
        v["ssd"] = ssd_view(first_decisions(serve), measured=(k == "e"))
    return v


def session(prefix, threads, root=REPO):
    out = {}
    for k in KINDS:
        v = arm(prefix, k, threads, root)
        if v is not None:
            out[k] = v
    return out


def pays(word):
    """L1's word from a - n in the SSD-busy phases."""
    return {"AHEAD": "LOADING PAYS", "BEHIND": "RECOMPUTING PAYS", "LEVEL": "LEVEL"}.get(word)


def agrees(l1, share):
    """L3: the share of SSD hits ours loaded against what pays."""
    if l1 is None or share is None:
        return None
    if l1 == "LOADING PAYS":
        return "AGREES" if share >= 0.5 else "DISAGREES"
    if l1 == "RECOMPUTING PAYS":
        return "AGREES" if share <= 0.5 else "DISAGREES"
    return "AGREES"


def reading(threads, prefix=None, root=REPO):
    prefix = prefix or (SESSIONS.get(threads) or REFERENCE.get(threads) or (None,))[0]
    s = session(prefix, threads, root) if prefix else {}
    bad = {k: [f"{s[k]['arm']}: {b}" for b in s[k]["bad"]] if k in s else [] for k in KINDS}
    r = {"threads": threads, "session": prefix, "have": [k for k in KINDS if k in s], "arms": s, "not_read": [x for k in KINDS for x in bad[k]],
         "pairs": {}, "words": {}}
    state = lambda *ks: "RUNNING" if any(k not in s for k in ks) else "NOT READ" if any(bad[k] for k in ks) else None  # noqa: E731
    for a, b in PAIRS:
        d = {"whole": C.pooled([s], a, b, seed=294), **{c: C.pooled([s], a, b, lambda i, c=c: R.cond_of(i) == c, seed=294) for c in "qscb"}}
        r["pairs"][a + b] = d
        r["words"][a + b] = {c: C.verdict(d[c], a, b, c) for c in d}
    w = r["words"]
    # L1: which choice pays while the SSD is busy
    r["l1"] = state("a", "n") or pays(w["an"]["s"]) or "NOT READ"
    # L2: ours against the fastest baseline in the SSD-busy phases; L4: over the whole run
    for key, c in (("l2", "s"), ("l4", "whole")):
        st = state("s", *BASELINES)
        if st is None:
            val = lambda k: s[k]["whole"] if c == "whole" else s[k]["cond"][c]  # noqa: E731
            best = min(BASELINES, key=lambda k: float("inf") if val(k) is None else val(k)); r["best_" + key] = best
            st = "NOT READ" if w["s" + best][c] is None else "BEHIND" if w["s" + best][c] == "BEHIND" else "FOLLOWS"
        r[key] = st
    # L3: the rule's choice against L1
    share = s["s"]["ssd"]["s"]["loaded"] if "s" in s else None
    r["loaded_share"] = share
    r["l3"] = state("s", "a", "n") or agrees(r["l1"] if r["l1"] in ("LOADING PAYS", "RECOMPUTING PAYS", "LEVEL") else None, share) or "NOT READ"
    return r


def crossing(rows):
    """(the highest level where recomputing does not pay, the lowest where it does) over the levels that are read; None where
    there is none. rows: [(threads, L1 word)]."""
    read = [(t, w) for t, w in rows if w in ("LOADING PAYS", "LEVEL", "RECOMPUTING PAYS")]
    lo = max([t for t, w in read if w != "RECOMPUTING PAYS"], default=None)
    hi = min([t for t, w in read if w == "RECOMPUTING PAYS"], default=None)
    return lo, hi


def levels_run(root=REPO):
    """The grid levels with at least one banked arm, in the order of the grid."""
    return tuple(t for t in GRID if any(os.path.isfile(os.path.join(root, "results", "prefetch_ceiling", arm_name(SESSIONS[t][0], k) + ".json")) for k in KINDS))


def next_level(rows):
    """The registered rule for the level of the next session: (level or None, why). rows: [(threads, L1 word)] of every session so
    far and of the 128-thread session. The bracket is [the highest level where recomputing does not pay, 0 = no reading job if
    none; the lowest where it pays]; the next level is its middle on the grid. No level while a session is not read, when the
    bracket is one grid step wide, when the levels do not order, or after MAX_SESSIONS sessions."""
    mine = [(t, w) for t, w in rows if t in GRID]
    if not mine:
        return FIRST, "the first session: the middle of no reading job and 128 threads"
    waiting = [t for t, w in mine if w not in ("LOADING PAYS", "LEVEL", "RECOMPUTING PAYS")]
    if waiting:
        return None, f"the session at {waiting[0]} threads is not read yet (or is NOT READ and is repeated first)"
    lo, hi = crossing(rows)
    lo = 0 if lo is None else lo
    if hi is None:
        return None, "no level is read as RECOMPUTING PAYS, the 128-thread session included: the rule has no upper end"
    if lo > hi:
        return None, f"the levels do not order (recomputing pays at {hi} threads and not at {lo}): no next level by the rule"
    if len(mine) >= MAX_SESSIONS:
        return None, f"the {MAX_SESSIONS} registered sessions are read: the crossing lies between {lo} and {hi} threads"
    mid = (lo + hi) // 2
    if hi - lo <= 16 or mid not in GRID:
        return None, f"the bracket is one grid step wide: the crossing lies between {lo} and {hi} threads"
    return mid, f"the middle of {lo} (recomputing does not pay) and {hi} threads (it pays)"


def report_level(r, out=print):
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out(f"THE READING JOB AT {r['threads']} THREADS -- session {r['session']}; arms banked: {' '.join(r['have']) or '--'}")
    s = r["arms"]
    for k in KINDS:
        if k not in s:
            continue
        v = s[k]
        out(f"  {k} {NAMES[k]} [{v['arm']}]: TTFT {v['whole']:.2f} s ({v['n']} requests) | quiet {f(v['cond']['q'])}  SSD busy {f(v['cond']['s'])}  "
            f"CPU busy {f(v['cond']['c'])}  both busy {f(v['cond']['b'])} | the driver logged {f(v['threads'], 0)} reading threads"
            + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else ""))
    if "e" in s:
        for c in "sb":
            x = s["e"]["ssd"][c]
            out(f"  what a load got from the SSD, {COND[c]} (arm e measured, {x['n']} hits with a part on the SSD): {f(x['mbps'], 0)} MB/s"
                + ("" if not x["mbps_q"] else f" (quartiles {x['mbps_q'][0]:.0f}-{x['mbps_q'][1]:.0f})")
                + f"; recompute {f(x['p_us'], 0)} us a token, so a load pays above {f(x['break_even'], 0)} MB/s")
    if "s" in s:
        for c in "sb":
            x = s["s"]["ssd"][c]
            out(f"  ours, {COND[c]}: loaded {f(None if x['loaded'] is None else 100 * x['loaded'], 0)} % of {x['n']} hits with a part on the SSD; "
                f"its rule held {f(x['mbps'], 0)} MB/s for the SSD" + ("" if not x["mbps_q"] else f" (quartiles {x['mbps_q'][0]:.0f}-{x['mbps_q'][1]:.0f})"))
    for a, b in PAIRS:
        d, w = r["pairs"][a + b], r["words"][a + b]
        if d["whole"] is None:
            out(f"  {a} - {b}: --"); continue
        out(f"  {a} - {b}: whole {pm(d['whole'])} {w['whole']} | " + "  ".join(f"{COND[c]} {pm(d[c])} {w[c] or ''}".rstrip() for c in "qscb"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  L1 while the SSD is busy, a - n ({pm(r['pairs']['an']['s'])}): {r['l1']}")
    out(f"  L2 while the SSD is busy, ours against the fastest baseline ({r.get('best_l2', '--')}: s - it {pm(r['pairs'].get('s' + r.get('best_l2', 'n'), {}).get('s'))}; fails if BEHIND): {r['l2']}")
    out(f"  L3 the rule's choice against L1 (ours loaded {f(None if r['loaded_share'] is None else 100 * r['loaded_share'], 0)} % of the SSD hits in the SSD-busy phases; fails if it DISAGREES): {r['l3']}")
    out(f"  L4 the whole run, ours against the fastest baseline ({r.get('best_l4', '--')}: s - it {pm(r['pairs'].get('s' + r.get('best_l4', 'n'), {}).get('whole'))}; fails if BEHIND): {r['l4']}")


def sweep(root=REPO, out=print):
    """Every level that has a banked arm, then the table over the levels with the 12-25 session at 128 threads beside, the
    crossing, and the level of the next session by the registered rule."""
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    rs = {}
    for t in levels_run(root):
        rs[t] = reading(t, root=root)
        report_level(rs[t], out)
    for t in REFERENCE:
        rs[t] = reading(t, root=root)
    out("OVER THE LEVELS (SSD-busy phases; the 128-thread row is the 12-25 session, another day):")
    out("  threads | session | a load got, MB/s | a load pays above, MB/s | always load | never load | ours | a - n | L1 | ours loaded | L2 | L3")
    for t in sorted(rs):
        r = rs[t]; s = r["arms"]
        e = s["e"]["ssd"]["s"] if "e" in s else {}
        cell = lambda k: f(s[k]["cond"]["s"]) if k in s else "--"  # noqa: E731
        out(f"  {t} | {r['session']} | {f(e.get('mbps'), 0)} | {f(e.get('break_even'), 0)} | {cell('a')} | {cell('n')} | {cell('s')} | "
            f"{pm(r['pairs']['an']['s'])} | {r['l1']} | {f(None if r['loaded_share'] is None else 100 * r['loaded_share'], 0)} % | {r['l2']} | {r['l3']}")
    lo, hi = crossing([(t, rs[t]["l1"]) for t in sorted(rs)])
    out(f"  THE CROSSING: recomputing does not pay up to {lo if lo is not None else '--'} threads and pays from {hi if hi is not None else '--'} threads"
        + (" (no reading job: loading pays in the quiet phases of every run)" if lo is None else ""))
    nxt, why = next_level([(t, rs[t]["l1"]) for t in sorted(rs)])
    out(f"  THE NEXT SESSION BY THE REGISTERED RULE: " + (f"{nxt} threads (session {SESSIONS[nxt][0]}): {why}" if nxt else f"none -- {why}"))
    return rs


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    print("T294: the sweep over how busy the SSD is, Llama-3.1-8B (registered 01-01 in docs/notes/ssd_level_sweep_2027-01-01.md; "
          "TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + "; the reading job runs in the phases s and b)")
    strip = lambda v: {kk: vv for kk, vv in v.items() if kk != "by"}  # noqa: E731
    pack = lambda r: {**{k: v for k, v in r.items() if k != "arms"}, "arms": {k: strip(v) for k, v in r["arms"].items()}}  # noqa: E731
    if "--session" in argv:
        i = argv.index("--session"); prefix = argv[i + 1]
        nxt = argv[i + 2] if len(argv) > i + 2 and argv[i + 2].isdigit() else None
        threads = int(nxt) if nxt else level_of(prefix)
        if threads is None:
            print(f"the level of '{prefix}' is not in its name: give it after the prefix (--session PREFIX THREADS)"); return 2
        r = reading(threads, prefix, REPO)
        report_level(r)
        res = {"levels": {str(threads): pack(r)}}
    else:
        res = {"levels": {str(t): pack(r) for t, r in sweep(REPO).items()}}
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({**res, "names": NAMES}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
