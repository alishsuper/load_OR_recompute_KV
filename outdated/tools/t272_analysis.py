#!/usr/bin/env python3
"""T272 (registered 2026-11-25, docs/notes/t272_kingston_sweep_2026-11-25.md): step 10 on the Kingston -- a load sweep at TWO
levels, Llama-3.1-8B, the current implementation. scripts/t272_kingston_sweep_llama31.sh (T257's Kingston runner with T258's writers
and T262's switches): hiloc4800T3L, 1,000 requests an arm, up to 16 clients, B = 4, CPU tier 4 GB a rank, LMCache's disk 100 GB a
rank on the Kingston (the system disk), LEVEL L = 0 or 4 other writers (T241's writer: 430 GB a start, not paced, at completions 250
and 750; a 75 GB footprint each). Five arms a level: n always recompute, a always load (LMCache as shipped), e the offline estimate
(after Mooncake; p 243 us, 2,800 MB/s), x decision 1, s decision 1 + decision 2's rate variant -- x and s with the CURRENT
implementation (fast split, quiet-drive pricing on nvme0n1 at 2.5 ms and 2,800 MB/s, no probe on a busy drive; s also the quiet-drive
pay test). Two sessions in opposite orders: kz1 forward (level 0 then 4: lm_kz10, lm_kz14), kz2 reverse (level 4 then 0: lm_kz24,
lm_kz20).

Why (the user, 11-25; the pilot ~/rlkv_ops/kpilot1125): on the Kingston reads fell from 4,990 MB/s with no writer to 1,936 / 985 /
251 MB/s with 1 / 2 / 3 writers -- only 3 reach the break-even (Llama-3.1-8B: 64 KiB / 243 us = 270 MB/s). Level 0 puts the drive
far above the break-even, level 4 at or below it: one level on each side, so the better FIXED policy should change between them,
and the question is whether decision 1 (and the full system) follows the better one at both.

REGISTERED before any arm (two sessions; every difference is pooled over both sessions' joined requests, +- the block-bootstrap
standard error over both sessions' 25-request blocks):
  CHECKS per arm: the result is stamped with the Kingston (the drive; the serial the runner logged); the banners of its kind (n:
  min_retrieve_tokens 8192, no rule; a: no rule, no probe, no preload, min_retrieve_tokens 0; e: the rule, the offline estimate, the
  fast split, no quiet-drive pricing, no preload; x: the rule, the current rate, the fast split, quiet-drive pricing, no probe on a
  busy drive, no preload; s: as x plus the rate rule and the quiet-drive pay, neither the drive gate nor the outcome gate, pinned
  bytes above 0 and at most 2 GB); at level 4 EVERY one of the four writers ran T241's check (2 starts, each 430 GB +-2 %, no
  overlap); at level 0 no writer log exists. An arm failing a check is NOT READ.
  PER LEVEL, pooled over the two sessions: the whole-run mean of each arm; the better fixed policy (the one of n and a with the lower
  pooled mean); the best other policy (the one of n, a, e and x with the lower pooled mean).
    Q1 DECISION 1 FOLLOWS THE BETTER FIXED POLICY at a level if x - better is not more than two standard errors above zero; BEHIND
       otherwise.
    Q2 THE FULL SYSTEM FOLLOWS THE BEST OTHER at a level if s - best is not more than two standard errors above zero; BEHIND otherwise.
    CROSSOVER: the better fixed policy at level 0 and at level 4 (named; "a then n" is the expected change).
  TWO SESSIONS (the 11-17 rule): a third runs only on a TECHNICAL trigger -- an arm NOT READ, or a level whose two sessions differ by
  more than their own noise on x - better or s - best (|d1 - d2| > 2 sqrt(se1^2 + se2^2)) -- reported to the user, never on who won.
  THROTTLING (this drive throttles; T254 was unreadable for it): every arm's T1 / T2 seconds are reported; a level where two arms of
  one session differ by more than 120 s in total or 60 s of T2 carries a THROTTLE NOTE beside its verdicts (described, not a trigger).
  AMENDED 11-25 21:50 (K6), before any level-4 number was read: four writers share ~1 GB/s of sustained Kingston writes (lm_kz14vn:
  429 GB a writer in ~1,690 s), so with 430 GB a start no writer could start twice and every level-4 arm failed the writer check by
  construction. Level 4 is re-run as lm_kz15 (forward) and lm_kz25 (reverse) with 120 GB a writer a start (480 GB together, ~8 min);
  the writer check reads 2 x 120 GB +-2 % there. lm_kz14 is VOID (vn failed the check; va was stopped by hand at request 82, before its
  writers started). Level 0 (lm_kz10 banked, lm_kz20 to come) is unchanged.
  Expected by the author before the run: level 0 -- a the better fixed policy (about 95 %), Q1 FOLLOWS (about 85 %: x loads nearly
  everything), Q2 FOLLOWS (about 80 %); level 4 -- n the better fixed policy (about 70 %: the pilot's 3 writers sat at the
  break-even), Q1 FOLLOWS (about 70 %), Q2 FOLLOWS (about 75 %). CROSSOVER "a then n" about 70 %.

usage: tools/t272_analysis.py [--json PATH]          every session and level
       tools/t272_analysis.py --session PREFIX LEVEL  one block (the runner's end line)
"""
import json
import os
import random
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import analyze_heavy_writer_second_ssd as TK  # noqa: E402

A = TH.A
REPO = TH.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].split("usage:", 1)[0].strip()
LEVELS = (0, 4)
SESSIONS = {0: ("lm_kz10", "lm_kz20"), 4: ("lm_kz15", "lm_kz25")}   # K6: level 4 re-run as kz15 / kz25; lm_kz14 is VOID (430 GB a start could not start twice)
ORDERS = {"lm_kz10": "forward", "lm_kz15": "forward", "lm_kz25": "reverse", "lm_kz20": "reverse"}
VOID = ("lm_kz14",)
CAP_GB = {0: None, 4: 120}                           # K6: a writer's bytes a start at level 4 (T241's 430 elsewhere)
KINDS = ("n", "a", "e", "x", "s")
NAMES = {"n": "always recompute", "a": "always load (LMCache)", "e": "offline estimate (Mooncake-style)", "x": "decision 1",
         "s": "decision 1 + decision 2"}
LETTER, STATE = "v", "s16b4"
DRIVE, SERIAL = "kingston", "50026B7686498AE0"
PIN_CAP = 2 << 30
FAST, DEVQ, NOPROBE = "SCHED FAST SPLIT ACTIVE", "SCHED DEVICE QUIET PRICING ACTIVE dev=nvme0n1 lat_ms=2.5 ", "SCHED NO PROBE ON A BUSY DRIVE ACTIVE dev=nvme0n1"
RATE_RULE, QUIET_PAY, OFFLINE = "PREFETCH RATE RULE ACTIVE", "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"
BANNERS = {"n": TH.BANNERS["n"], "a": TH.BANNERS["a"],
           "e": (("SCHED RULE ACTIVE", OFFLINE, FAST), ("SCHED DEVICE QUIET PRICING ACTIVE", "PREFETCH AT ARRIVAL ACTIVE")),
           "x": (TH.RULE + (FAST, DEVQ, NOPROBE), ("PREFETCH AT ARRIVAL ACTIVE", OFFLINE)),
           "s": (TH.RULE + (FAST, DEVQ, NOPROBE, RATE_RULE, QUIET_PAY), ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE", OFFLINE))}
MIN_RETRIEVE = dict(TH.MIN_RETRIEVE)
THROTTLE_TOTAL_S, THROTTLE_T2_S = 120, 60
_REF = re.compile(r"K2 REF (\S+): write_mbps=(\d+) read_mbps=(\d+)")
_THERM = re.compile(r"K2 THERMAL (\S+) (before|after): t1_s=(\d+) t2_s=(\d+) t1_n=(\d+) t2_n=(\d+)")
_SERIAL = re.compile(r"substrate PRE-REGISTERED \(Kingston[^\n]*?; serial (\S+);")
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) .*?class=(\w+)")


def arm_name(prefix, k):
    return f"{prefix}{LETTER}{k}_{STATE}"


def chain_text(prefix, root=REPO):
    return A._text(os.path.join(root, "logs", f"t272_kingston_sweep_{prefix[3:]}llama31_chain.log")) or ""


def logged_serial(prefix, root=REPO):
    m = _SERIAL.search(chain_text(prefix, root))
    return m.group(1) if m else None


def writer_logs(arm, level, root=REPO):
    """The level's writer logs: writer 1 keeps T241's name, writers 2-4 carry their number (T258's)."""
    return [os.path.join(root, "logs", f"cotenant_{arm}.log" if k == 1 else f"cotenant_{arm}_{k}.log") for k in range(1, level + 1)]


def reference(prefix, root=REPO):
    return {m.group(1): (int(m.group(2)), int(m.group(3))) for m in _REF.finditer(chain_text(prefix, root))}


def throttling(prefix, root=REPO):
    """{arm: (T1 s, T2 s, T1 transitions, T2 transitions) during the arm} from the K2 THERMAL stamps (T254's form)."""
    seen = {}
    for m in _THERM.finditer(chain_text(prefix, root)):
        seen.setdefault(m.group(1), {})[m.group(2)] = tuple(int(x) for x in m.groups()[2:])
    return {a: tuple(v["after"][i] - v["before"][i] for i in range(4)) for a, v in seen.items() if "before" in v and "after" in v}


def writer_ok(log, cap):
    """T241's writer check at this level's cap (K6: 120 GB a start at level 4): 2 starts, each cap +-2 %, no overlap."""
    import analyze_fixed_writer_pilot as TP
    w = TP.writer_check(log)
    why = []
    if w["starts"] != 2:
        why.append(f"{w['starts']} writer starts (want 2)")
    if len(w["gb"]) != 2 or any(abs(g - cap) > TH.CAP_TOL * cap for g in w["gb"]):
        why.append(f"bytes per start {[round(g, 1) for g in w['gb']]} GB (want 2 x {cap} +-2 %)")
    if w["overlap"]:
        why.append("writer 2 had to wait for writer 1 (OVERLAP)")
    return {"ok": not why, "why": "; ".join(why), "gb": w["gb"], "secs": w["secs"]}


def check_banners(kind, serve):
    want, never = BANNERS[kind]
    return [f"{b.strip()} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]


def one_block(prefix, level, root=REPO):
    """{kind: {...}} for the arms of one level block that have a result file."""
    out = {}
    for k in KINDS:
        arm = arm_name(prefix, k)
        by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        bad = check_banners(k, serve)
        d, sn = TK.tier_of(arm, root)
        sn = sn or logged_serial(prefix, root)
        if d != DRIVE or sn != SERIAL:
            bad.append(f"stamped with drive {d} serial {sn}, registered {DRIVE} {SERIAL}")
        secs = []
        for n_, p in enumerate(writer_logs(arm, level, root), 1):
            w = writer_ok(p, CAP_GB[level])
            secs.append(w["secs"])
            if not w["ok"]:
                bad.append(f"writer {n_}: {w['why']}")
        if level == 0 and os.path.exists(os.path.join(root, "logs", f"cotenant_{arm}.log")):
            bad.append("a writer log exists at level 0")
        if k == "s":
            pb = TK.pinned_bad(TH.counter(serve, "pf_pinned_bytes"), PIN_CAP)
            if pb:
                bad.append(pb)
        if k in MIN_RETRIEVE:
            mr = sorted({int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", serve)})
            if mr != [MIN_RETRIEVE[k]]:
                bad.append(f"min_retrieve_tokens {mr}, registered {MIN_RETRIEVE[k]}")
        rows = [(int(i), int(h), c) for i, h, c in _DEC.findall(serve) if int(h) > 0]
        out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "bad": bad, "secs": secs,
                  "loaded": (sum(1 for r in rows if r[2] != "recompute"), len(rows)) if k in "xs" else None}
    return out


def pooled(blocks, a, b, blk=25, n=400, seed=272):
    """(mean of a - b over the blocks' joined requests, block-bootstrap SE over every block's 25-request blocks); None if < 30."""
    groups, alld = [], []
    for s in blocks:
        if a not in s or b not in s:
            continue
        d = {i: s[a]["by"][i] - s[b]["by"][i] for i in s[a]["by"] if i in s[b]["by"]}
        alld += list(d.values())
        groups += [x for x in ([d[i] for i in range(st, st + blk) if i in d] for st in range(0, 1000, blk)) if x]
    if len(alld) < 30:
        return None
    rng = random.Random(seed)
    bs = [statistics.mean(v for g in rng.choices(groups, k=len(groups)) for v in g) for _ in range(n)]
    return statistics.mean(alld), statistics.stdev(bs)


def throttle_note(block, th):
    """A level block whose arms were throttled unlike each other (T254's bar), or carry no stamp."""
    v = [th.get(block[k]["arm"]) for k in block]
    if any(x is None for x in v):
        return "a throttling stamp is missing"
    tot = [x[0] + x[1] for x in v]; t2 = [x[1] for x in v]
    if max(tot) - min(tot) > THROTTLE_TOTAL_S or max(t2) - min(t2) > THROTTLE_T2_S:
        return f"throttled {min(tot)}-{max(tot)} s (T2 {min(t2)}-{max(t2)} s) across the arms"
    return None


def level_reading(level, blocks, ths):
    r = {"level": level, "q1": "RUNNING", "q2": "RUNNING", "means": {}, "pairs": {}, "why": [], "throttle": [],
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in blocks for v in s.values() if v["bad"]]}
    for k in KINDS:
        v = [s[k]["whole"] for s in blocks if k in s]
        if v:
            r["means"][k] = (statistics.mean(v), v)
    for a in ("x", "s"):
        for b in KINDS:
            if a != b:
                r["pairs"][a + b] = pooled(blocks, a, b)
    full = len(blocks) == 2 and all(all(k in s for k in KINDS) for s in blocks)
    for s, th in zip(blocks, ths):
        if s and all(k in s for k in KINDS):
            note = throttle_note(s, th)
            if note:
                r["throttle"].append(note)
    if not full:
        return r
    if r["not_read"]:
        r["q1"] = r["q2"] = "NOT READ"
        return r
    m = lambda k: r["means"][k][0]  # noqa: E731
    better = min(("n", "a"), key=m); best = min(("n", "a", "e", "x"), key=m)
    r["better"], r["best"] = better, best
    d1, d2 = r["pairs"]["x" + better], r["pairs"]["s" + best]
    r["q1"] = "NOT READ" if d1 is None else ("BEHIND" if d1[0] > 2 * d1[1] else "FOLLOWS")
    r["q2"] = "NOT READ" if d2 is None else ("BEHIND" if d2[0] > 2 * d2[1] else "FOLLOWS")
    for a, b in (("x", better), ("s", best)):
        d = [TH.paired(s[a]["by"], s[b]["by"]) for s in blocks]
        if None not in d and abs(d[0][0] - d[1][0]) > 2 * (d[0][1] ** 2 + d[1][1] ** 2) ** 0.5:
            r["why"].append(f"level {level}: {a} - {b} differs between the sessions by more than their noise "
                            f"({d[0][0]:+.2f} +- {d[0][1]:.2f} against {d[1][0]:+.2f} +- {d[1][1]:.2f})")
    return r


def reading(root=REPO):
    levels, blocks_all = {}, {}
    for lv in LEVELS:
        blocks = [one_block(p, lv, root) for p in SESSIONS[lv]]
        blocks_all[lv] = blocks
        levels[lv] = level_reading(lv, [b for b in blocks if b], [throttling(p, root) for p, b in zip(SESSIONS[lv], blocks) if b])
    r = {"levels": levels, "crossover": None, "sound": None}
    if all("better" in levels[lv] for lv in LEVELS):
        r["crossover"] = f"{levels[0]['better']} then {levels[4]['better']}"
    if all(levels[lv]["q1"] not in ("RUNNING",) for lv in LEVELS):
        why = [x for lv in LEVELS for x in levels[lv]["not_read"] + levels[lv]["why"]]
        r["sound"] = (not why, why)
    return blocks_all, r


def report(root=REPO, out=print):
    out("T272: step 10 on the Kingston, two levels, Llama-3.1-8B, the current implementation (registered 11-25; TTFT per request, s)")
    out("  " + REGISTRATION.replace("\n", "\n  "))
    blocks_all, r = reading(root)
    fmt = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    pfmt = lambda d: "--" if not d else f"{d[0]:+.2f} +- {d[1]:.2f}"  # noqa: E731
    for lv in LEVELS:
        lr = r["levels"][lv]
        out(f"  LEVEL {lv} ({' + '.join(SESSIONS[lv])}):")
        for p, blk in zip(SESSIONS[lv], blocks_all[lv]):
            ref, th = reference(p, root), throttling(p, root)
            if not blk:
                out(f"    {p} ({ORDERS[p]}): no arm yet"); continue
            for k in KINDS:
                if k in blk:
                    v = blk[k]
                    out(f"    {p} {k} {NAMES[k]}: {fmt(v['whole'])}  reference {ref.get(v['arm'], '--')}  throttled (T1, T2) "
                        f"{th.get(v['arm'], ('--',))[:2]}" + (f"  writers' s a start {v['secs']}" if v["secs"] else "")
                        + (f"  loaded {v['loaded'][0]} of {v['loaded'][1]} hits" if v["loaded"] else ""))
        out("    pooled means: " + "  ".join(f"{k} {fmt(lr['means'][k][0])}" for k in KINDS if k in lr["means"]))
        out("    " + "  ".join(f"{a} - {b}: {pfmt(lr['pairs'].get(a + b))}" for a, b in (("x", "n"), ("x", "a"), ("x", "e"), ("s", "x"), ("s", "n"), ("s", "a"))))
        out(f"    Q1 DECISION 1 AGAINST THE BETTER FIXED POLICY ({lr.get('better', '--')}): {lr['q1']}   "
            f"Q2 THE FULL SYSTEM AGAINST THE BEST OTHER ({lr.get('best', '--')}): {lr['q2']}"
            + (f"   THROTTLE NOTE: {'; '.join(lr['throttle'])}" if lr["throttle"] else ""))
        for nr in lr["not_read"]:
            out("    NOT READ " + nr)
    if r["crossover"]:
        out(f"  CROSSOVER (the better fixed policy at level 0, then at level 4): {r['crossover']}")
    if r["sound"] is not None:
        out("  TWO SESSIONS " + ("STAND" if r["sound"][0] else "-- A TECHNICAL TRIGGER (a third session is the user's call): " + "; ".join(r["sound"][1])))
    return blocks_all, r


def report_block(prefix, level, root=REPO, out=print):
    blk = one_block(prefix, level, root)
    out(f"T272 {prefix} level {level}: " + "  ".join(f"{k} {blk[k]['whole']:.2f}" + (" NOT READ" if blk[k]["bad"] else "") for k in KINDS if k in blk))
    return blk


def to_json(blocks_all, r):
    strip = lambda b: {k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in b.items()}  # noqa: E731
    return {"blocks": {str(lv): {p: strip(b) for p, b in zip(SESSIONS[lv], blocks_all[lv])} for lv in LEVELS},
            "reading": {"levels": {str(lv): v for lv, v in r["levels"].items()}, "crossover": r["crossover"],
                        "sound": r["sound"]}, "names": NAMES, "sessions": {str(k): v for k, v in SESSIONS.items()}}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--session" in argv:
        i = argv.index("--session")
        report_block(argv[i + 1], int(argv[i + 2]))
        return 0
    blocks_all, r = report()
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(to_json(blocks_all, r), fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
