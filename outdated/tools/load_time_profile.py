#!/usr/bin/env python3
"""T112 (2026-09-22): WHAT A BANKED ARM ALREADY KNOWS ABOUT THE LOAD TIME -- its tail, the rule's prediction error, and whether
the level that served each load can be recovered at all.

    tools/load_time_profile.py lm_f2l_fin lm_f2l_minret --c-us 300
    tools/load_time_profile.py lm_f2q_fin lm_f2q_disk --c-us 240 --align

The professors asked on 09-21 whether the load time in `h* = Q / (R p - k)` is "the worst one or the average one", and asked for
the time from GPU / CPU memory / SSD / recompute / the decision itself, each against load, with no term called small. Three of
those questions can be put to the arms that are already banked; this tool asks them and, where a banked log cannot answer, says so
instead of guessing. It is a SIBLING of tools/wait_arm_trace.py, not an extension of it, for two reasons: (a) half the arms here
are plain LMCache controls that print no stats line of ours at all, so the FROZEN / SPLIT / MEASURING question wait_arm_trace
exists to answer does not apply to them, and the T108 rule "read the wait arm before its TTFT" must keep its short, single-purpose
tool; (b) the two analyses below are about the JOIN between two independent logs, which wait_arm_trace has no notion of. Every
parser it does share -- the `Retrieved` line, the stats line, the quantiles -- is imported from it, never rewritten.

The three sections:

1. THE TAIL. Per arm and hit length: n, mean, P50, P90, P95, P99 of LMCache's own whole-load time, beside that length's recompute
   time at the constant the rule uses (`wait_c_us`: 300 us/token on Llama-2, 240 on Qwen2.5). This is a measurement.

2. THE PREDICTION ERROR. The hook prices a wait before every decision and snapshots the last one into the periodic stats line
   (`wait_last_wait_ms` / `wait_last_recompute_ms`); LMCache logs what each load really cost. NEITHER SIDE CARRIES A REQUEST ID,
   so this is NOT a per-request join, and this tool never pretends otherwise: it reports the two DISTRIBUTIONS, says what fraction
   of decisions the snapshot sampled, and splits the sampled decisions into the ones taken in a window where the rule only
   fetched, only declined, or both -- because the priced waits that led to a fetch and the loads that then happened are the only
   two populations that are even about the same events. `--align` prints the evidence that the tighter per-decision join CANNOT be
   validated (see `alignment_evidence`).

3. THE LEVEL. LMCache's `Retrieved` line names no backend. The hook's `reads` / `read_bytes` count the DISK backend only, and
   `wait_fin_no_disk` (T110, `rlkv_lmcache_gate.py:410`) counts whole loads that finished with zero disk bytes attributed to them
   -- served from DRAM, or nothing loaded. That counter is an INSTRUMENT, not an inference, but it is a COUNT: it carries no time.
   This tool therefore does two separate things and labels them separately:
     * the count split, straight from the counters, with the identity check that makes it trustworthy: in every window between two
       stats lines the counter deltas must sum to exactly the number of `Retrieved` lines in that window (`join_is_tight`);
     * a per-load typing, but ONLY for loads that fall in a window where exactly one of the three buckets moved. A window that
       mixes buckets leaves its loads UNTYPED and they are reported as untyped. The timing is never used to type a load -- it is
       printed beside the typing as an independent cross-check (a DRAM load should run at DRAM speed; if it does not, the typing
       is wrong).
   A load typed "disk" TOUCHED the disk; it is not necessarily all disk, because one retrieve can take some chunks from DRAM and
   some from the drive and the counter only sees that at least one disk byte moved.
"""
import argparse
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wait_arm_trace as w  # noqa: E402  -- every shared parser comes from the shipped tool

RANK_RE = re.compile(r"\((Worker_TP\d+|EngineCore) pid=\d+\)")
STATS_KV_RE = re.compile(r"gate stats: (.*?)(?:\x1b|$)")
FIN_KEYS = ("wait_fin_samples", "wait_fin_no_disk", "wait_fin_overlap")
LEVELS = ("disk", "dram", "overlap")            # in the order of FIN_KEYS


def events(text):
    """{rank: [("load", tokens, bytes, ms) | ("stats", {k: v})]} in log order, per process.

    A rank is a Worker_TPn under tensor parallelism or the EngineCore at TP=1, the same definition wait_arm_trace uses; the API
    server imports the module too and prints an all-zero stats line that belongs to no engine, so it is dropped."""
    per = {}
    for line in text.splitlines():
        r = RANK_RE.search(line)
        if not r:
            continue
        m = w.LOAD_RE.search(line)
        if m:
            tok = int(m.group(1))
            per.setdefault(r.group(1), []).append(("load", tok, float(m.group(2)) * w.GIB, float(m.group(3))))
            continue
        if "gate stats:" in line:
            kv = STATS_KV_RE.search(line)
            if not kv:
                continue
            d = dict(x.split("=", 1) for x in kv.group(1).split() if "=" in x)
            per.setdefault(r.group(1), []).append(("stats", d))
    return per


def windows(seq):
    """[(before, after, [loads between them])] over consecutive stats lines of ONE rank. The loads before the first stats line
    and after the last belong to no window and are dropped -- they cannot be typed, and they are counted as untyped by caller."""
    out, prev, pend = [], None, []
    for e in seq:
        if e[0] == "load":
            pend.append(e)
            continue
        if prev is not None:
            out.append((prev, e[1], pend))
        prev, pend = e[1], []
    return out


def _i(d, k):
    try:
        return int(d.get(k, 0))
    except (TypeError, ValueError):
        return 0


def has_level_counters(seq):
    """True if this rank's build carries T110's finished-load counters at all. lm_k1l_* (T108) predates them; a plain LMCache
    control arm prints no stats line whatsoever, so it cannot even get this far."""
    return any(e[0] == "stats" and all(k in e[1] for k in FIN_KEYS) for e in seq)


def level_counts(seq):
    """{"disk": n, "dram": n, "overlap": n} from the LAST stats line of the rank, or None if the build has no counters.

    disk = wait_fin_samples (the load had disk bytes attributed to it and was timed); dram = wait_fin_no_disk (it finished with
    zero disk bytes: served from CPU memory, or nothing was loaded); overlap = two loads ran at once on this rank, so neither is
    a clean sample. These are the hook's own counters -- nothing here is inferred from a duration."""
    last = None
    for e in seq:
        if e[0] == "stats" and all(k in e[1] for k in FIN_KEYS):
            last = e[1]
    if last is None:
        return None
    return dict(zip(LEVELS, (_i(last, k) for k in FIN_KEYS)))


def join_is_tight(wins):
    """(windows checked, windows where the counter deltas sum to the number of loads in the window).

    This is the whole warrant for typing anything. A load's `Retrieved` line is printed inside LMCacheEngine.retrieve and the
    counter moves in the `finally` right after it, so a load can in principle straddle a stats line and be counted in the next
    window. If that ever happened the two would disagree in some window. Equality in EVERY window is what makes the window a
    usable unit; anything less and the caller must report the split as unrecoverable."""
    ok = 0
    for before, after, loads in wins:
        d = sum(_i(after, k) - _i(before, k) for k in FIN_KEYS)
        ok += d == len(loads)
    return len(wins), ok


def typed_loads(wins):
    """({"disk": [loads], "dram": [...], "overlap": [...]}, [untyped loads]).

    A window types its loads only when its counter deltas sum to the number of loads in it AND exactly one bucket moved: then
    every load in that window is that bucket, with no ambiguity left. Mixed windows are reported untyped, never apportioned."""
    typed, untyped = {k: [] for k in LEVELS}, []
    for before, after, loads in wins:
        if not loads:
            continue
        d = [_i(after, k) - _i(before, k) for k in FIN_KEYS]
        moved = [i for i, x in enumerate(d) if x > 0]
        if sum(d) == len(loads) and len(moved) == 1:
            typed[LEVELS[moved[0]]].extend(loads)
        else:
            untyped.extend(loads)
    return typed, untyped


def priced_samples(wins):
    """[(priced wait ms, priced recompute ms, "fetch" | "decline" | "mixed")] -- one per window in which the rule decided.

    The snapshot is the LAST decision before the stats line, so it samples roughly one decision in N, not all of them. The label
    is the window's own decision counters: a window in which only wait_fetch moved can only have sampled a fetch. A window that
    moved both is "mixed" and the sample cannot be attributed to either."""
    out = []
    for before, after, _loads in wins:
        if _i(after, "wait_decisions") == _i(before, "wait_decisions"):
            continue
        df, dd = _i(after, "wait_fetch") - _i(before, "wait_fetch"), _i(after, "wait_defer") - _i(before, "wait_defer")
        kind = "fetch" if (df and not dd) else "decline" if (dd and not df) else "mixed"
        out.append((_i(after, "wait_last_wait_ms"), _i(after, "wait_last_recompute_ms"), kind))
    return out


def alignment_evidence(wins, c_us):
    """(windows with exactly one load, matches when the load is attributed to the PRECEDING snapshot, matches to the FOLLOWING).

    The only handle on a per-decision join is that the snapshot's recompute term is the decision's tokens x c, and the load line
    prints its tokens too. If the tighter join were real, ONE of the two attributions would match nearly always. Both landing
    near the same value is the evidence that it does not: on this workload ~85 % of loads are the same length, so a match at that
    rate is what chance gives. The caller prints all three numbers and draws no conclusion beyond 'not validated'."""
    n1 = prev_ok = next_ok = 0
    for before, after, loads in wins:
        if len(loads) != 1:
            continue
        n1 += 1
        want = round(loads[0][1] * c_us * 1e-3)
        prev_ok += abs(_i(before, "wait_last_recompute_ms") - want) <= 1
        next_ok += abs(_i(after, "wait_last_recompute_ms") - want) <= 1
    return n1, prev_ok, next_ok


def zero_token_loads(seq):
    """How many `Retrieved 0 out of N` lines the rank printed. They land in the dram bucket (nothing was loaded, so no disk bytes
    were attributed), and they are not DRAM hits -- subtract them before calling the rest CPU-memory service."""
    return sum(1 for e in seq if e[0] == "load" and e[1] == 0)


def split_verdict(per_rank):
    """One sentence for the arm. NO COUNTERS: the level cannot be recovered from this log at all. COUNTS ONLY / COUNTS + TIMES:
    the count split stands on the hook's counters; the per-load times stand on the window typing, and only for the share typed."""
    if not any(per_rank.values()):
        return "NO COUNTERS", "the level cannot be recovered from this arm: no build of the hook with T110's finished-load counters ran in it"
    checked = sum(v["checked"] for v in per_rank.values() if v)
    tight = sum(v["tight"] for v in per_rank.values() if v)
    n_typed = sum(sum(len(x) for x in v["typed"].values()) for v in per_rank.values() if v)
    n_all = n_typed + sum(len(v["untyped"]) for v in per_rank.values() if v)
    if checked != tight:
        return "COUNTS ONLY", (f"the count split stands, but the window join does not: {tight} of {checked} windows disagree with "
                               "their counter deltas, so no individual load may be typed")
    share = n_typed / n_all if n_all else 0.0
    return ("COUNTS + TIMES" if share >= 0.5 else "COUNTS ONLY",
            f"the window join is tight in all {checked} windows and types {n_typed} of {n_all} loads ({share:.0%})")


def profile(arm, text, c_us=None):
    """Everything the tool knows about one arm, as a dict; report() prints it and the markdown writer reuses it."""
    ev = events(text)
    trace = w.rate_trace(text)
    c_us = c_us or next((d["c_us"] for d in trace.values() if d["c_us"]), None)
    lengths = {}
    for tok, d in w.load_times(text).items():
        v = d["ms"]
        p50, p90, p95, p99 = w.quantiles(v)
        lengths[tok] = {"n": len(v), "mean": st.mean(v), "p50": p50, "p90": p90, "p95": p95, "p99": p99,
                        "recompute_ms": (tok * c_us * 1e-3) if c_us else None, "bytes": d["bytes"]}
    per_rank, priced, align = {}, [], (0, 0, 0)
    for rank, seq in ev.items():
        if not has_level_counters(seq):
            per_rank[rank] = None
            continue
        wins = windows(seq)
        checked, tight = join_is_tight(wins)
        typed, untyped = typed_loads(wins)
        per_rank[rank] = {"counts": level_counts(seq), "checked": checked, "tight": tight, "typed": typed,
                          "untyped": untyped, "zero_token": zero_token_loads(seq)}
        priced += priced_samples(wins)
        a = alignment_evidence(wins, c_us or 300)
        align = tuple(x + y for x, y in zip(align, a))
    if not priced:                                  # a build without the finished-load counters still prices (T108's arm)
        for rank, seq in ev.items():
            wins = windows(seq)
            priced += priced_samples(wins)
            align = tuple(x + y for x, y in zip(align, alignment_evidence(wins, c_us or 300)))
    decisions = sum(d["priced"] for d in trace.values())
    verdict, why = split_verdict(per_rank)
    return {"arm": arm, "c_us": c_us, "lengths": lengths, "per_rank": per_rank, "priced": priced,
            "decisions": decisions, "align": align, "verdict": verdict, "why": why}


def report(p, out=sys.stdout, show_align=False):
    print(f"\n=== {p['arm']}   (recompute constant {p['c_us'] or 'unknown'} us/token)", file=out)
    for tok in sorted(p["lengths"]):
        d = p["lengths"][tok]
        if d["n"] < w.MIN_LOADS:
            continue
        rec = f"{d['recompute_ms'] / 1e3:5.2f}" if d["recompute_ms"] else "    ?"
        print(f"  loads of {tok:>5} tok  n={d['n']:>4}  mean {d['mean'] / 1e3:6.2f}  P50 {d['p50'] / 1e3:6.2f}  P90 {d['p90'] / 1e3:6.2f}"
              f"  P95 {d['p95'] / 1e3:6.2f}  P99 {d['p99'] / 1e3:6.2f}  s   recompute {rec} s", file=out)
    if p["priced"]:
        n = len(p["priced"])
        print(f"  priced wait, sampled {n} times out of {p['decisions']} decisions ({n / p['decisions']:.0%}; the stats line keeps "
              "the LAST decision only, so this is a systematic sample, and it is NOT joinable to a request):", file=out)
        for kind in ("fetch", "decline", "mixed"):
            v = [x[0] for x in p["priced"] if x[2] == kind]
            if not v:
                continue
            q = w.quantiles(v)
            print(f"    window {kind:8} n={len(v):>4}  mean {st.mean(v) / 1e3:6.2f}  P50 {q[0] / 1e3:6.2f}  P90 {q[1] / 1e3:6.2f}"
                  f"  P95 {q[2] / 1e3:6.2f}  P99 {q[3] / 1e3:6.2f}  s", file=out)
    if show_align:
        n1, prev_ok, next_ok = p["align"]
        print(f"  per-decision join, NOT validated: of {n1} windows holding exactly one load, the snapshot BEFORE it names that "
              f"load's token count {prev_ok} times and the snapshot AFTER it {next_ok} times", file=out)
    print(f"  level split: {p['verdict']} -- {p['why']}", file=out)
    for rank in sorted(k for k in p["per_rank"]):
        d = p["per_rank"][rank]
        if d is None:
            continue
        c = d["counts"]
        print(f"    {rank:11} counters: touched disk {c['disk']}, no disk bytes {c['dram']} (of which {d['zero_token']} loaded "
              f"nothing at all), overlapped {c['overlap']}", file=out)
        for lvl in LEVELS:
            v = [x[3] for x in d["typed"][lvl]]
            if not v:
                continue
            gb = [x[2] / (x[3] / 1e3) / 1e9 for x in d["typed"][lvl] if x[3] > 0 and x[2] > 0]
            q = w.quantiles(v)
            rate = f"   cross-check {st.median(gb):5.2f} GB/s median" if gb else ""
            print(f"    {rank:11} typed {lvl:8} n={len(v):>4}  mean {st.mean(v) / 1e3:6.2f}  P50 {q[0] / 1e3:6.2f}"
                  f"  P90 {q[1] / 1e3:6.2f}  P99 {q[3] / 1e3:6.2f}  s{rate}", file=out)
        if d["untyped"]:
            print(f"    {rank:11} untyped {len(d['untyped'])} loads (their window moved more than one bucket)", file=out)
    return p["verdict"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("arms", nargs="+")
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--c-us", type=float, default=None, dest="c_us",
                    help="recompute us/token (300 Llama-2, 240 Qwen2.5); required for a plain LMCache control arm, which prints "
                         "no stats line of ours to read it from")
    ap.add_argument("--align", action="store_true", help="print the evidence that the per-decision join cannot be validated")
    a = ap.parse_args(argv)
    for arm in a.arms:
        with open(f"{a.logs}/serve_lmcache_{arm}.log", errors="replace") as fh:
            report(profile(arm, fh.read(), c_us=a.c_us), show_align=a.align)
    return 0


if __name__ == "__main__":
    sys.exit(main())
