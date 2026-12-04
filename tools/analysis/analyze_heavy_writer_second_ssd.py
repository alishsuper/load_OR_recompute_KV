#!/usr/bin/env python3
"""T254 -- K2: the heavy writer on the second SSD (the Kingston), Llama-3.1-8B: does the order of the six policies hold on another
drive?

    tools/analysis/analyze_heavy_writer_second_ssd.py                # the first registered session (lm_k8)
    tools/analysis/analyze_heavy_writer_second_ssd.py lm_k8 lm_l2    # the sessions named
    tools/analysis/analyze_heavy_writer_second_ssd.py --offc ARM     # the estimate's constants from a decision-1 arm's quiet part (the runner's step)

REGISTERED 2026-11-15 (docs/notes/t254_second_ssd_2026-11-15.md), before any arm ran; HELD -- NOT RUN before the user's word and
outside the time the other users agreed to (the user, 11-15: "let's put kingston task right after 4. i feel it's quite important").

  T241's runner and setting (Llama-3.1-8B TP=2, hiloc4800T3L, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per rank,
  LMCache's disk 200 GB a rank; the other job writes 430 GB a start, not paced, at completions 250 and 750 -- fixed work) with the
  offline estimate as T245 ran it, on ANOTHER DRIVE: the box's Kingston (SFYRD2000G, the system disk; scratch under
  /home/alisher/kingston_tier). SIX arms -- n always-recompute; a always-load; x decision 1 at the current rate; e the offline
  estimate; q = x + the plain preload; j = x + the drive gate, 2 GB pinned. No serving-path change. ONE session first (k8,
  forward); l2 (reverse) and l3 (forward) only on the user's word after it.
  THE ESTIMATE'S CONSTANTS: the recompute constant is the model's and stays (p 243 us a token, T245's). The read constant is NOT the
  Crucial's 2,198 MB/s: it is measured on the quiet Kingston by T245's procedure (T225's rule) -- the median R_S over the first 250
  requests (before the other job's first start) of arm x of this drive's first session -- so x runs before e and e does not run
  without it. A baseline tuned for another drive is not a fair baseline. No extra engine start.
  Differences per request joined by id, s, +- the 25-request block standard error (T241's); a pooled difference weighs each
  session once. With one session "pooled" is that session.
  THE BARS (the noise is T241's / T244's / T246's in this setting on the Crucial: a session's x - n +- about 0.3 s, x - a +- about
  1.3 s, j - x +- about 0.35 s):
  K1  decision 1 against the two fixed policies: x - n < 0 and x - a < 0 in every session, each pooled difference more than two
      standard errors below zero.
  K2  decision 1 against the estimate fitted on this drive's quiet part: x - e < 0 in every session and the pooled difference more
      than two standard errors below zero.
  K3  decision 2 on top of decision 1: j - x and j - q, each AHEAD if the pooled difference is more than two standard errors below
      zero, BEHIND if more than two above, else LEVEL.
  THE ORDER on the Crucial (T241's three sessions; e from T245's): j < x < q < n < a < e. Reported beside this drive's order.
  TOO UNSTABLE TO READ (this drive's speed collapsed under sustained load in August, 8.6 -> 12.8 s a lookup, 1.49 x): the fixed
      reference before each arm (8 GB written and read back with no policy beside it) differs by more than 1.5 x between the
      fastest and the slowest arm of a session, in write or in read speed. Then the session's differences are printed and NOT read.
  THROTTLING (this drive's SMART on 11-15: 1,746,012 s in T1 over 940 transitions and 303,689 s in T2 over 79 in its life; the
      Crucial: 406 s and 0): the runner stamps the T1 / T2 seconds and transition counts before and after every arm; the throttled
      seconds of each arm are reported beside its mean. A PAIR IS NOT READ if its two arms' throttled seconds (T1 + T2) differ by
      more than 120 s (a tenth of an arm's 20 minutes of requests) or their T2 seconds by more than 60 s, or a stamp is missing.
      A session with a bar's pair (x - n, x - a, x - e, j - x, j - q) not read for throttling is TOO UNSTABLE TO READ.
  THE OUTCOME: RUNNING until n a e x q j are read in every session named;
     TOO UNSTABLE TO READ if any session is;
     DECISION 1 DOES NOT CARRY if x - n or x - a is more than two standard errors ABOVE zero pooled;
     ORDER HOLDS if K1 and K2 hold and neither part of K3 is BEHIND;
     DECISION 1 HOLDS, DECISION 2 DOES NOT if K1 and K2 hold and a part of K3 is BEHIND;
     else INCONCLUSIVE (a difference inside the noise: sessions two and three are the user's call).
  CHECKS before any bar: every arm's result is stamped with the Kingston (drive and serial; a Crucial reference arm with the
  Crucial); T241's banners and min_retrieve_tokens; the pinned bytes of q and j above 0 and at most the 2 GB cap (T249's amended
  form: on another drive the preloads need not fill the cap); the writer two starts of 430 GB +-2 % with no overlap; every decision
  of e priced from the constants, and those constants are p 243 us and the R_S measured on this drive (recomputed here from the
  first session's arm x). An arm that fails a check is NOT READ.
  Expected by the author before the run: readable (not unstable, no writer overlap) about 70 %; given readable, K1 about 75 %
  (x - n is the safer half; a faster drive helps always-load), K2 about 60 % (the estimate is fitted on the quiet drive and blind to
  the other job, as on the Crucial), K3 not BEHIND about 60 %; ORDER HOLDS about 30 %
  overall.
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import analyze_heavy_writer_mistral as TM  # noqa: E402

REPO = TH.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "v"                                   # Llama-3.1-8B's arm letter (T231)
SESSIONS = ("lm_k8",)                          # one first; lm_l2 (reverse), lm_l3 (forward) on the user's word
ALL_SESSIONS = ("lm_k8", "lm_l2", "lm_l3")
KINDS = ("n", "a", "e", "x", "q", "j")
PAIRS = (("x", "n"), ("x", "a"), ("x", "e"), ("q", "x"), ("j", "x"), ("j", "q"))
DRIVE, SERIAL = "kingston", "50026B7686498AE0"
CRUCIAL = (("lm_i5", "lm_g5", "lm_h5"), "lm_c3")      # T241's three sessions (n a x q j) and T245's (e) on the Crucial
P_US = 243                                     # the recompute constant: the model's (T245), not the drive's
REF_SPREAD = 1.5                               # August's collapse on this drive was 1.49 x (data/arm_substrate.json)
_REF = re.compile(r"K2 REF (\S+): write_mbps=(\d+) read_mbps=(\d+)")
_THERM = re.compile(r"K2 THERMAL (\S+) (before|after): t1_s=(\d+) t2_s=(\d+) t1_n=(\d+) t2_n=(\d+)")
THROTTLE_S, THROTTLE_T2_S = 120, 60            # a pair's arms may differ by this much throttled time (T1 + T2; T2 alone), s
BAR_PAIRS = ("xn", "xa", "xe", "jx", "jq")


def tier_of(arm, root=REPO):
    """(drive, serial) the arm's result is stamped with; (None, None) without a stamp."""
    try:
        with open(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")) as fh:
            t = json.load(fh)["summary"]["provenance"]["tier"]
    except (OSError, KeyError, ValueError, TypeError):
        return None, None
    return t.get("drive"), t.get("serial")


_SERIAL = re.compile(r"substrate PRE-REGISTERED \(Kingston[^\n]*?; serial (\S+);")


def logged_serial(prefix, root=REPO):
    """The serial the runner read with tools/drive/tier_ident.sh and logged at the session's start (None without the line). AMENDED 11-15
    after arm n of k8 banked and before any difference was read: the client's stamp in a result carries the drive and its model but
    no serial, so the reader's serial check refused every arm; the serial is the one the runner logged for the same session."""
    text = TH.A._text(os.path.join(root, "logs", f"t254_second_ssd_{prefix[3:]}llama31_chain.log")) or ""
    m = _SERIAL.search(text)
    return m.group(1) if m else None


def pinned_bad(peak, cap):
    """T249's amended form, registered here before any arm: the arm is the treatment if it pinned something and never more than the cap."""
    if peak is None or not 0 < peak <= cap:
        return f"pinned at most {peak} bytes, registered above 0 and at most {cap}"
    return None


def offc(arm, root=REPO):
    """T245's procedure (T225's rule) on one decision-1 arm: (median p in us, median R_S in MB/s) over its first 250 requests -- the
    quiet part, before the other job's first start; None with fewer than 30 decisions or 10 measured rates."""
    ps, rs = [], []
    for line in (TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or "").splitlines():
        m = TM._DEC.search(line)
        if m and int(m.group(1)) < 250:
            ps.append(int(m.group(2)))
            if int(m.group(3)) > 0:
                rs.append(int(m.group(3)))
    if len(ps) < 30 or len(rs) < 10:
        return None
    return int(f"{statistics.median(ps):.0f}"), int(f"{statistics.median(rs):.0f}")


def offc_env(arm, root=REPO):
    """The two variables arm e runs on: the model's p and this drive's measured R_S; 'NONE' if it cannot be measured."""
    c = offc(arm, root)
    return "NONE" if c is None else f"RLKV_SCHED_OFFLINE_P_US={P_US} RLKV_SCHED_OFFLINE_RS_MBPS={c[1]}"


def priced_with(serve):
    """({p_us values}, {rS_mbps values}) over every decision of an estimate arm's serve log."""
    ps, rs = set(), set()
    for line in serve.splitlines():
        m = TM._DEC.search(line)
        if m:
            ps.add(int(m.group(2))); rs.add(int(m.group(3)))
    return ps, rs


def session(prefix, root=REPO, drive=DRIVE, serial=SERIAL, est_from="first"):
    """T241's session() (n a x q j) with the pinned check in T249's form, plus the estimate arm with T246's checks, and for every arm
    the drive its result is stamped with. est_from: the decision-1 arm whose quiet part gives the estimate's read constant ("first" =
    arm x of the first registered session; None = not checked, for the Crucial's reference arms)."""
    if est_from == "first":
        est_from = f"{ALL_SESSIONS[0]}{LETTER}x_s16b4"
    keep_l, keep_p = TH.A.LETTER, TH.PINNED
    TH.A.LETTER = LETTER; TH.PINNED = {}
    try:
        s = TH.session(prefix, root)
        for k, cap in keep_p.items():
            if k in s:
                bad = pinned_bad(TH.counter(TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{s[k]['arm']}.log")) or "", "pf_pinned_bytes"), cap)
                if bad:
                    s[k]["bad"].append(bad)
        arm = TH.A.arm_name(prefix, "e")
        by = TH.A.ttft_by_index(arm, root)
    finally:
        TH.A.LETTER = keep_l; TH.PINNED = keep_p
    if by is not None:
        serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        w = TH.writer(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        bad += [f"{b} missing" for b in TM.EST[0] if b not in serve] + [f"{b} present" for b in TM.EST[1] if b in serve]
        n_dec, n_off = TH.counter(serve, "sched_decisions"), TH.counter(serve, "sched_offline_decisions")
        if not n_dec or n_dec != n_off:
            bad.append(f"{n_off} of {n_dec} decisions priced from the constants")
        if est_from:
            c, (ps, rs) = offc(est_from, root), priced_with(serve)
            if c is None:
                bad.append(f"no read constant can be measured from {est_from}'s quiet part")
            elif ps != {P_US} or rs != {c[1]}:
                bad.append(f"priced with p {sorted(ps)} us, R_S {sorted(rs)} MB/s; registered {P_US} us and this drive's {c[1]} MB/s (from {est_from})")
        s["e"] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "bad": bad, "writer": w}
    for k, v in s.items():
        d, sn = tier_of(v["arm"], root)
        if sn is None and serial:
            sn = logged_serial(prefix, root)          # amended 11-15: the stamp has no serial; the runner's log line has it
        if d != drive or (serial and sn != serial):
            v["bad"].append(f"stamped with drive {d} serial {sn}, registered {drive} {serial or ''}".strip())
    return {k: v for k, v in s.items() if k in KINDS}


def reference(prefix, root=REPO):
    """{arm: (write MB/s, read MB/s)} from the runner's K2 REF lines (the last line an arm)."""
    text = TH.A._text(os.path.join(root, "logs", f"t254_second_ssd_{prefix[3:]}llama31_chain.log")) or ""
    return {m.group(1): (int(m.group(2)), int(m.group(3))) for m in _REF.finditer(text)}


def throttling(prefix, root=REPO):
    """{arm: (T1 seconds, T2 seconds, T1 transitions, T2 transitions) during the arm} from the runner's K2 THERMAL lines; an arm
    without both stamps is absent."""
    text = TH.A._text(os.path.join(root, "logs", f"t254_second_ssd_{prefix[3:]}llama31_chain.log")) or ""
    seen = {}
    for m in _THERM.finditer(text):
        seen.setdefault(m.group(1), {})[m.group(2)] = tuple(int(x) for x in m.groups()[2:])      # the last stamp of each kind (a retry)
    return {a: tuple(v["after"][i] - v["before"][i] for i in range(4)) for a, v in seen.items() if "before" in v and "after" in v}


def throttle_unread(th, s):
    """{pair: why} for the registered pairs of one session whose two arms were not throttled alike (or carry no stamp)."""
    out = {}
    for x, y in PAIRS:
        if x not in s or y not in s:
            continue
        a, b = th.get(s[x]["arm"]), th.get(s[y]["arm"])
        if a is None or b is None:
            out[x + y] = "a throttling stamp is missing"
        elif abs((a[0] + a[1]) - (b[0] + b[1])) > THROTTLE_S or abs(a[1] - b[1]) > THROTTLE_T2_S:
            out[x + y] = f"throttled {a[0] + a[1]} s (T2 {a[1]}) against {b[0] + b[1]} s (T2 {b[1]})"
    return out


def unstable(ref, s):
    """None if the session is readable; else why: the reference speeds of its read arms differ by more than REF_SPREAD."""
    arms = [v["arm"] for v in s.values()]
    got = [ref[a] for a in arms if a in ref]
    if len(got) < len(arms):
        return f"the reference is missing for {len(arms) - len(got)} of {len(arms)} arm(s)"
    for i, name in ((0, "write"), (1, "read")):
        lo, hi = min(g[i] for g in got), max(g[i] for g in got)
        if lo <= 0 or hi / lo > REF_SPREAD:
            return f"the reference {name} speed ranged {lo}-{hi} MB/s across the arms (more than {REF_SPREAD} x)"
    return None


def pool(v):
    """(mean, se) of per-session (difference, se) pairs, each session one weight; None without any."""
    return (sum(d for d, _ in v) / len(v), sum(e ** 2 for _, e in v) ** 0.5 / len(v)) if v else None


def differences(sessions, skip=None):
    """{pair: {"per": {prefix: (mean, se)}, "pool": ...}}; skip = {prefix: {pair: why}} are the pairs not read for throttling."""
    out = {}
    for x, y in PAIRS:
        per = {}
        for p, s in sessions.items():
            if x in s and y in s and not s[x]["bad"] and not s[y]["bad"] and x + y not in (skip or {}).get(p, {}):
                v = TH.paired(s[x]["by"], s[y]["by"])
                if v is not None:
                    per[p] = v
        out[x + y] = {"per": per, "pool": pool(list(per.values()))}
    return out


def _side(v):
    return "AHEAD" if v[0] < -2 * v[1] else "BEHIND" if v[0] > 2 * v[1] else "LEVEL"


def order(means):
    """The policies from the lowest mean to the highest: 'j < x < q ...'."""
    return " < ".join(k for k, _ in sorted(means.items(), key=lambda kv: kv[1]))


def reading(sessions, refs=None, therm=None, want=SESSIONS):
    """The registered reading over {prefix: session()}, {prefix: reference()} and {prefix: throttling()}."""
    refs, therm = refs or {}, therm or {}
    thr = {p: u for p, u in ((p, throttle_unread(therm.get(p, {}), s)) for p, s in sessions.items()) if u}
    d = differences(sessions, thr)
    r = {"diffs": d, "K1": None, "K2": None, "K3": None, "order": None, "throttle_unread": thr,
         "not_read": [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for s in sessions.values() for k in KINDS if k in s and s[k]["bad"]],
         "unstable": {p: u for p, u in ((p, unstable(refs.get(p, {}), s)) for p, s in sessions.items()) if u}}
    full = all(p in sessions and all(k in sessions[p] for k in KINDS) for p in want)
    if not full:
        r["outcome"] = "RUNNING"
        return r
    if any(p in r["unstable"] or any(k in thr.get(p, {}) for k in BAR_PAIRS) for p in want):
        r["outcome"] = "TOO UNSTABLE TO READ"
        return r
    means = {k: [sessions[p][k]["whole"] for p in want if not sessions[p][k]["bad"]] for k in KINDS}
    if all(len(v) == len(want) for v in means.values()):
        r["order"] = order({k: statistics.mean(v) for k, v in means.items()})
    if not all(p in d[k]["per"] for k in d for p in want):
        r["outcome"] = "INCONCLUSIVE"            # an arm was NOT READ: the six cannot be ordered
        return r
    below = lambda k: all(d[k]["per"][p][0] < 0 for p in want) and d[k]["pool"][0] < -2 * d[k]["pool"][1]  # noqa: E731
    above = lambda k: d[k]["pool"][0] > 2 * d[k]["pool"][1]  # noqa: E731
    r["K1"] = "HOLDS" if below("xn") and below("xa") else "FAILS"
    r["K2"] = "HOLDS" if below("xe") else "FAILS"
    r["K3"] = (_side(d["jx"]["pool"]), _side(d["jq"]["pool"]))
    if above("xn") or above("xa"):
        r["outcome"] = "DECISION 1 DOES NOT CARRY"
    elif r["K1"] == r["K2"] == "HOLDS":
        r["outcome"] = "DECISION 1 HOLDS, DECISION 2 DOES NOT" if "BEHIND" in r["K3"] else "ORDER HOLDS"
    else:
        r["outcome"] = "INCONCLUSIVE"
    return r


def crucial_order(root=REPO):
    """The same six policies on the Crucial: the mean of T241's sessions (n a x q j) and T245's (e); None if a file is missing or an
    arm there was not stamped with the Crucial."""
    means = {}
    for p in CRUCIAL[0]:
        s = session(p, root, drive="crucial", serial=None, est_from=None)
        for k in ("n", "a", "x", "q", "j"):
            if k not in s or any("stamped" in b for b in s[k]["bad"]):
                return None
            means.setdefault(k, []).append(s[k]["whole"])
    e = session(CRUCIAL[1], root, drive="crucial", serial=None, est_from=None).get("e")
    if not e or any("stamped" in b for b in e["bad"]):
        return None
    means["e"] = [e["whole"]]
    return {k: statistics.mean(v) for k, v in means.items()}


def report(prefixes=SESSIONS, root=REPO, out=print):
    out("T254 -- K2: the heavy writer on the second SSD (the Kingston). REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    ss = {p: session(p, root) for p in prefixes}; ss = {p: s for p, s in ss.items() if s}
    refs = {p: reference(p, root) for p in ss}
    therm = {p: throttling(p, root) for p in ss}
    r = reading(ss, refs, therm, want=tuple(prefixes))
    pm = lambda v: "     --     " if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("")
    out("whole-run TTFT per request, s (the Kingston):")
    for p, s in ss.items():
        out(f"  {p}: " + "  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ)" if s[k]["bad"] else "") for k in KINDS if k in s))
        ref = refs.get(p, {})
        out("    the drive alone before each arm, write / read MB/s: "
            + ("  ".join(f"{k} {ref[s[k]['arm']][0]} / {ref[s[k]['arm']][1]}" for k in KINDS if k in s and s[k]["arm"] in ref) or "--"))
        th = therm.get(p, {})
        out("    throttled seconds during the arm, T1 + T2 (T2; transitions T1 / T2): "
            + ("  ".join(f"{k} {th[s[k]['arm']][0] + th[s[k]['arm']][1]} ({th[s[k]['arm']][1]}; {th[s[k]['arm']][2]} / {th[s[k]['arm']][3]})"
                         for k in KINDS if k in s and s[k]["arm"] in th) or "--"))
        out("    the writer's seconds a start: " + "  ".join(f"{k} {s[k]['writer']['secs']}" for k in KINDS if k in s))
    out("  pair      " + "  ".join(f"{p:>13}" for p in prefixes) + "         pooled")
    for x, y in PAIRS:
        e = r["diffs"][x + y]
        out(f"  {x} - {y}     " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    first = f"{ALL_SESSIONS[0]}{LETTER}x_s16b4"
    c = offc(first, root)
    out(f"  the estimate's constants: p {P_US} us (the model's), R_S " + (f"{c[1]} MB/s measured on the quiet Kingston (the first 250 requests of "
        f"{first}; its measured p there: {c[0]} us)" if c else f"not measured yet (from {first})") + "; the Crucial's 2,198 MB/s is not used")
    co = crucial_order(root)
    out("  the order on this drive : " + (r["order"] or "--"))
    out("  the order on the Crucial: " + (order(co) + "   (" + "  ".join(f"{k} {co[k]:.2f}" for k in KINDS) + ")" if co else "-- (its files are not all here)"))
    if r["not_read"]:
        out("NOT READ -- an arm did not run as registered:")
        for b in r["not_read"]:
            out("  " + b)
    for p, u in r["unstable"].items():
        out(f"UNSTABLE {p}: {u}")
    for p, u in r["throttle_unread"].items():
        for k, why in u.items():
            out(f"NOT READ FOR THROTTLING {p} {k[0]} - {k[1]}: {why}")
    out(f"K1: {r['K1'] or 'not readable yet'}   K2: {r['K2'] or 'not readable yet'}   "
        f"K3: {'j - x ' + r['K3'][0] + ', j - q ' + r['K3'][1] if r['K3'] else 'not readable yet'}")
    out("OUTCOME: " + r["outcome"] + ("   (ONE SESSION: a first reading; sessions two and three are the user's call)" if len(prefixes) == 1 and r["outcome"] != "RUNNING" else ""))
    return r


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    if argv[:1] == ["--offc"]:
        if len(argv) != 2:
            print("usage: analyze_heavy_writer_second_ssd.py --offc ARM"); return 2
        env = offc_env(argv[1])
        print(env)
        return 0 if env != "NONE" else 1
    report(tuple(argv) or SESSIONS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
