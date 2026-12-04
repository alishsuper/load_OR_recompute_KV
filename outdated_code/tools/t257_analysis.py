#!/usr/bin/env python3
"""T257 -- K3: the rate variant of decision 2 on the second SSD (the Kingston), Llama-3.1-8B.

REGISTERED 2026-11-15 (docs/notes/t257_kingston_rate_variant_2026-11-15.md), before any arm ran; HELD -- NOT RUN before the user's
word and a time window (the Kingston is the box's system disk).

T254's runner and setting on the Kingston (Llama-3.1-8B TP=2, hiloc4800T3L, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB
per rank, LMCache's disk 200 GB a rank; the other job writes 430 GB a start, not paced, at completions 250 and 750) with ONE named
change, the arm list. FOUR arms, one session (o2, forward): x decision 1 at the current rate; q = x + the plain preload; j = x +
the drive gate and the outcome gate, 2 GB pinned (today's decision 2); s = x + the throughput rule, pinned share 0.5 (the rate
variant, as T242 and T256 run it). No serving-path change.
THE CASE (T254, session k8, described -- that session was TOO UNSTABLE TO READ by its own rules): on this drive a preload still
completes at 350-470 MB/s while the other job writes; q ended 1.94 +- 0.36 s ahead of x and j 0.81 +- 0.27 s BEHIND q (j started
274 preloads in the writing phases, q 352). A replay of the throughput rule's arithmetic over q's own reads (indicative: the
rule's refusals would change the reads) starts 567 of its 634 preloads and refuses 66 as "does not pay", 52 of them in the second
writing phase at a current rate of about 310 MB/s; over j's reads it starts 466 of 519.
THE QUESTION: is the rate variant at least level with preloading every hit where the current decision 2 was behind it?
Differences per request joined by id, s, +- the 25-request block standard error (T241's). One session: "pooled" is that session.
THE BARS (the noise is T254's on this drive: a session's q - x +- 0.36 s, j - x +- 0.29 s, j - q +- 0.27 s):
R1  s - q: LEVEL OR AHEAD if the difference is not more than two standard errors above zero; BEHIND if it is.
R2  s - j: AHEAD if more than two standard errors below zero; BEHIND if more than two above; else LEVEL.
Described, no bar: s - x, j - q, q - x; per arm and phase (the other job writing or not, from the arm's own driver log) the
preloads rank 0 finished, their GB and MB/s; the throughput rule's own counters for arm s; pf_no_room and pf_skip_drive.
TOO UNSTABLE TO READ, by T254's rules unchanged: the 8 GB reference before each arm differs by more than 1.5 x between the fastest
and the slowest arm in write or in read speed; or a pair of a bar (s - q, s - j) has arms whose throttled seconds (T1 + T2) differ
by more than 120 s or whose T2 seconds differ by more than 60 s, or a stamp is missing. T254's session WAS too unstable by these
rules (throttled 628-1,298 s an arm, the reference write speed 1.56 x apart), and nothing about the drive has changed: THIS
SESSION IS EXPECTED TO BE TOO UNSTABLE TO READ AS WELL. Registered in advance: in that case the differences are printed and NOT
read as an outcome, and what is reported is the description -- the preloads per phase of q, j and s and the three pairs s - q,
s - j, j - q with their standard errors, beside each arm's throttled seconds and the other job's seconds a start.
THE OUTCOME: RUNNING until x q j s are read; NOT READ if an arm fails a check; TOO UNSTABLE TO READ as above;
RATE VARIANT KEEPS THE PRELOAD'S GAIN if R1 is LEVEL OR AHEAD and R2 is AHEAD;
LEVEL WITH THE CURRENT RULE if R2 is LEVEL;
BEHIND if R2 is BEHIND;
AHEAD OF THE CURRENT RULE, BEHIND THE PLAIN PRELOAD if R2 is AHEAD and R1 is BEHIND.
CHECKS before any bar: every arm's result is stamped with the Kingston (the drive in the stamp; the serial from the line the
runner logged, T254's amended form); T241's banners for x q j and T242's for s (the throughput rule's banner present, no drive
gate and no outcome gate beside it); the pinned bytes of q, j and s above 0 and at most the 2 GB cap; the writer two starts of
430 GB +-2 % with no overlap. An arm that fails a check is NOT READ.
Expected by the author before the run: readable about 20 %; described or read, s - q inside two standard errors about 60 %,
s - j below zero about 65 %.

usage: tools/t257_analysis.py [PREFIX ...] [--json FILE]
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import t242_analysis as TC  # noqa: E402
import analyze_heavy_writer_second_ssd as K  # noqa: E402

REPO = TH.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].split("\nusage:", 1)[0].strip()
LETTER = "v"                                   # Llama-3.1-8B's arm letter (T231)
SESSIONS = ("lm_o2",)
KINDS = ("x", "q", "j", "s")
NAMES = {"x": "decision 1", "q": "decision 1 + preload", "j": "decision 1 + decision 2 (drive gate)", "s": "decision 1 + the rate variant"}
PAIRS = (("s", "x"), ("s", "q"), ("s", "j"), ("j", "q"), ("q", "x"))
BAR_PAIRS = ("sq", "sj")
PINNED = {"q": 2 << 30, "j": 2 << 30, "s": 2 << 30}
RR_COUNTERS = ("pf_rr_checks", "pf_rr_started", "pf_rr_skip_pay", "pf_rr_skip_fit", "pf_rr_skip_headroom", "pf_rr_no_rate", "pf_rr_abandon",
               "pf_rr_d_mbps", "pf_rr_k_pct")
_SERIAL = re.compile(r"substrate PRE-REGISTERED \(Kingston[^\n]*?; serial (\S+);")
_PFW = re.compile(r"Worker_TP0.*RLKV-PF-W req=cmpl-rlkv(\d+)-\S+ disk_keys=\d+ promoted=\d+ pinned=\d+ bytes=(\d+) ms=(\d+)")


def chain_log(prefix, root=REPO):
    return os.path.join(root, "logs", f"t257_kingston_rate_variant_{prefix[3:]}llama31_chain.log")


def _chain(prefix, root=REPO):
    return TH.A._text(chain_log(prefix, root)) or ""


def logged_serial(prefix, root=REPO):
    m = _SERIAL.search(_chain(prefix, root))
    return m.group(1) if m else None


def reference(prefix, root=REPO):
    """{arm: (write MB/s, read MB/s)} from this run's K2 REF lines (T254's pattern; the last line an arm)."""
    return {m.group(1): (int(m.group(2)), int(m.group(3))) for m in K._REF.finditer(_chain(prefix, root))}


def throttling(prefix, root=REPO):
    """{arm: (T1 s, T2 s, T1 transitions, T2 transitions) during the arm} from this run's K2 THERMAL lines (T254's pattern)."""
    seen = {}
    for m in K._THERM.finditer(_chain(prefix, root)):
        seen.setdefault(m.group(1), {})[m.group(2)] = tuple(int(x) for x in m.groups()[2:])
    return {a: tuple(v["after"][i] - v["before"][i] for i in range(4)) for a, v in seen.items() if "before" in v and "after" in v}


def preloads(serve_text, under):
    """{'writing' | 'quiet': (preloads rank 0 finished, GB, MB/s)} -- a preload counts in the phase of its request's completion."""
    out = {}
    for name, sel in (("writing", under), ("quiet", lambda i: not under(i))):
        v = [(int(b), int(ms)) for i, b, ms in _PFW.findall(serve_text or "") if sel(int(i)) and int(b) > 0]
        secs = sum(ms for _, ms in v) / 1e3
        out[name] = (len(v), sum(b for b, _ in v) / 1e9, (sum(b for b, _ in v) / 1e6 / secs) if secs > 0 else None)
    return out


def session(prefix, root=REPO):
    """T241's session() over x q j s (s with T242's banners), the pinned check in T249's form, and the Kingston's identity."""
    keep = (TH.A.LETTER, TH.KINDS, TH.PINNED, TH.BANNERS)
    TH.A.LETTER, TH.KINDS, TH.PINNED = LETTER, KINDS, {}
    TH.BANNERS = dict(TH.BANNERS); TH.BANNERS["s"] = TC.BANNERS["s"]
    try:
        s = TH.session(prefix, root)
    finally:
        TH.A.LETTER, TH.KINDS, TH.PINNED, TH.BANNERS = keep
    for k, v in s.items():
        serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
        if k in PINNED:
            bad = K.pinned_bad(TH.counter(serve, "pf_pinned_bytes"), PINNED[k])
            if bad:
                v["bad"].append(bad)
        d, sn = K.tier_of(v["arm"], root)
        if sn is None:
            sn = logged_serial(prefix, root)
        if d != K.DRIVE or sn != K.SERIAL:
            v["bad"].append(f"stamped with drive {d} serial {sn}, registered {K.DRIVE} {K.SERIAL}")
        v["pre"] = preloads(serve, v["under"]) if k != "x" else None
        v["no_room"], v["rr"] = TH.counter(serve, "pf_no_room"), ({c: TH.counter(serve, c) for c in RR_COUNTERS} if k == "s" else None)
    return {k: v for k, v in s.items() if k in KINDS}


def throttle_unread(th, s):
    """{pair: why} for this run's pairs whose two arms were not throttled alike (T254's bounds) or carry no stamp."""
    out = {}
    for x, y in PAIRS:
        if x not in s or y not in s:
            continue
        a, b = th.get(s[x]["arm"]), th.get(s[y]["arm"])
        if a is None or b is None:
            out[x + y] = "a throttling stamp is missing"
        elif abs((a[0] + a[1]) - (b[0] + b[1])) > K.THROTTLE_S or abs(a[1] - b[1]) > K.THROTTLE_T2_S:
            out[x + y] = f"throttled {a[0] + a[1]} s (T2 {a[1]}) against {b[0] + b[1]} s (T2 {b[1]})"
    return out


def differences(s):
    """{pair: (difference, se) or None} for one session -- computed for every pair whose two arms ran; reading() decides what is read."""
    return {x + y: (TH.paired(s[x]["by"], s[y]["by"]) if x in s and y in s else None) for x, y in PAIRS}


def _side(v):
    return "AHEAD" if v[0] < -2 * v[1] else "BEHIND" if v[0] > 2 * v[1] else "LEVEL"


def reading(s, ref=None, th=None):
    """The registered reading of one session: the dict report() prints and --json writes."""
    ref, th = ref or {}, th or {}
    r = {"diffs": differences(s), "R1": None, "R2": None, "throttle_unread": throttle_unread(th, s), "unstable": K.unstable(ref, s) if s else None,
         "not_read": [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for k in KINDS if k in s and s[k]["bad"]]}
    if not all(k in s for k in KINDS):
        r["outcome"] = "RUNNING"
        return r
    if r["not_read"]:
        r["outcome"] = "NOT READ"
        return r
    if r["unstable"] or any(p in r["throttle_unread"] for p in BAR_PAIRS):
        r["outcome"] = "TOO UNSTABLE TO READ"
        return r
    sq, sj = r["diffs"]["sq"], r["diffs"]["sj"]
    if sq is None or sj is None:
        r["outcome"] = "NOT READ"
        return r
    r["R1"] = "BEHIND" if sq[0] > 2 * sq[1] else "LEVEL OR AHEAD"
    r["R2"] = _side(sj)
    if r["R2"] == "BEHIND":
        r["outcome"] = "BEHIND"
    elif r["R2"] == "LEVEL":
        r["outcome"] = "LEVEL WITH THE CURRENT RULE"
    elif r["R1"] == "LEVEL OR AHEAD":
        r["outcome"] = "RATE VARIANT KEEPS THE PRELOAD'S GAIN"
    else:
        r["outcome"] = "AHEAD OF THE CURRENT RULE, BEHIND THE PLAIN PRELOAD"
    return r


def as_json(prefix, s, ref, th, r):
    arms = {}
    for k in KINDS:
        if k not in s:
            continue
        v = s[k]; a = v["arm"]; t = th.get(a)
        arms[k] = {"arm": a, "whole": v["whole"], "bad": v["bad"], "writer_secs": v["writer"]["secs"], "throttled_s": (t[0] + t[1]) if t else None,
                   "t2_s": t[1] if t else None, "ref_write_mbps": ref.get(a, (None, None))[0], "ref_read_mbps": ref.get(a, (None, None))[1],
                   "preloads": v["pre"], "no_room": v["no_room"], "rr": v["rr"]}
    return {"task": "T257", "session": prefix, "arms": arms, "diffs": r["diffs"], "R1": r["R1"], "R2": r["R2"], "outcome": r["outcome"],
            "unstable": r["unstable"], "throttle_unread": r["throttle_unread"], "not_read": r["not_read"]}


def report(prefix=SESSIONS[0], root=REPO, out=print):
    out("T257 -- K3: the rate variant of decision 2 on the second SSD (the Kingston). REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    s = session(prefix, root); ref = reference(prefix, root); th = throttling(prefix, root)
    r = reading(s, ref, th)
    pm = lambda v: "     --     " if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("")
    out(f"whole-run TTFT per request, s (the Kingston), {prefix}:")
    out("  " + ("  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ)" if s[k]["bad"] else "") for k in KINDS if k in s) or "no arm yet"))
    out("  the drive alone before each arm, write / read MB/s: "
        + ("  ".join(f"{k} {ref[s[k]['arm']][0]} / {ref[s[k]['arm']][1]}" for k in KINDS if k in s and s[k]["arm"] in ref) or "--"))
    out("  throttled seconds during the arm, T1 + T2 (T2): "
        + ("  ".join(f"{k} {th[s[k]['arm']][0] + th[s[k]['arm']][1]} ({th[s[k]['arm']][1]})" for k in KINDS if k in s and s[k]["arm"] in th) or "--"))
    out("  the writer's seconds a start: " + ("  ".join(f"{k} {s[k]['writer']['secs']}" for k in KINDS if k in s) or "--"))
    out("  preloads rank 0 finished (count, GB, MB/s), the other job writing | not writing:")
    for k in ("q", "j", "s"):
        if k in s and s[k]["pre"]:
            f = lambda t: f"{t[0]:4d} {t[1]:6.1f} GB " + (f"{t[2]:5.0f} MB/s" if t[2] else "    -- MB/s")  # noqa: E731
            out(f"    {k}  {f(s[k]['pre']['writing'])} | {f(s[k]['pre']['quiet'])}   pf_no_room {s[k]['no_room']}")
    if "s" in s and s["s"]["rr"]:
        out("  the throughput rule's counters (arm s): " + "  ".join(f"{c[6:]} {v}" for c, v in s["s"]["rr"].items()))
    out("  pair (per request, s; described unless the outcome reads them):")
    for x, y in PAIRS:
        out(f"    {x} - {y}   {pm(r['diffs'][x + y])}" + ("   NOT READ FOR THROTTLING: " + r["throttle_unread"][x + y] if x + y in r["throttle_unread"] else ""))
    if r["not_read"]:
        out("NOT READ -- an arm did not run as registered:")
        for b in r["not_read"]:
            out("  " + b)
    if r["unstable"]:
        out(f"UNSTABLE {prefix}: {r['unstable']}")
    out(f"R1 (s - q): {r['R1'] or 'not read'}   R2 (s - j): {r['R2'] or 'not read'}")
    out("OUTCOME: " + r["outcome"] + ("   (described above: the preloads per phase and the pairs s - q, s - j, j - q)" if r["outcome"] == "TOO UNSTABLE TO READ" else ""))
    return s, ref, th, r


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    jf = None
    if "--json" in argv:
        i = argv.index("--json")
        if i + 1 >= len(argv):
            print("usage: t257_analysis.py [PREFIX] [--json FILE]"); return 2
        jf = argv[i + 1]; del argv[i:i + 2]
    prefix = argv[0] if argv else SESSIONS[0]
    s, ref, th, r = report(prefix)
    if jf:
        with open(jf, "w") as fh:
            json.dump(as_json(prefix, s, ref, th, r), fh, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
