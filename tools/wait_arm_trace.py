#!/usr/bin/env python3
"""T108 (2026-09-21): READ A WAIT ARM BEFORE READING ITS TTFT -- did the rule keep measuring, or did it freeze?

    tools/wait_arm_trace.py lm_k1l_wait lm_s1_disk_wait ...        (reads logs/serve_lmcache_<arm>.log)

The wait rule prices a hit with an average of the throughput of the reads it ALLOWS, so decline is an absorbing state: once the
average slips under the break-even rate the rule declines every hit, has no reads left to learn from, and the rate never moves
again. Six banked Llama sessions did exactly that (final rate 831-871 MB/s against a break-even of 873) and were read as "the rule
recovers 2,859 of 3,373 ms"; they measured never-load. T108's arm stayed above the line (lowest 1,032 MB/s), loaded 561 of 569
priced hits and recovered 311 ms. This tool prints, per arm:

  * per rank, from the hook's last stats line: priced, declined, reads, the lowest and the final measured rate;
  * the break-even rate for a one-document hit, from the arm's own numbers (LMCache's load size / the hook's prefill cost);
  * a state per arm: FROZEN (a rank declined at least half of its priced hits and ended under the break-even), SPLIT (the ranks ended
    on different sides of it -- the engine follows the declining rank, the lookup takes the minimum), MEASURING otherwise;
  * LMCache's own whole-load times by hit length (`Retrieved ... cost ... ms`), beside the recompute time, and the wait and the
    transfer rate fitted to the means of the two hit lengths. That wait is the term the rule under-measures: it prices bytes in
    flight, and the wait a load suffers behind writes and behind the other rank is not in bytes in flight.

T112 (2026-09-22): the professors asked whether the load time we use is "the worst one or the average one", so the per-length line
now carries the TAIL (P50 / P90 / P95 / P99), not the mean and p90 alone, and `--c-us` sets the recompute constant for an arm that
prints no stats line of ours (a plain LMCache control arm: the hook is not installed, so its `wait_c_us` cannot be read and the
default 300 would price a Qwen arm at Llama's constant). The other three T112 questions -- the rule's priced wait against the actual
load, and the split by the level that served the load -- are `tools/load_time_profile.py`, which imports this module.

Units: the hook's rate is MB/s (1e6); LMCache prints sizes in GiB (1024**3) and calls them GB. Everything here is converted to MB.
Loads are POOLED OVER RANKS: under tensor parallelism every rank loads its own shard of the same hit, so n is ranks x hits.
"""
import argparse
import re
import statistics as st
import sys

# a rank is a Worker_TPn process under tensor parallelism and the EngineCore process itself at TP=1 (Qwen); the API server is neither
STATS_RE = re.compile(r"\((Worker[^ )]*|EngineCore)[^)]*\).*gate stats:.*?\breads=(\d+).*?gate_mode=wait.*?wait_decisions=(\d+) wait_defer=(\d+)"
                      r" wait_fetch=(\d+).*?wait_svc_mbps=(\d+)(?:.*?wait_c_us=(\d+))?")
LOAD_RE = re.compile(r"Retrieved (\d+) out of \d+ required tokens.*?size: ([\d.]+) gb, cost ([\d.]+) ms", re.I)
GIB = 1024 ** 3
FROZEN_SHARE = 0.5                     # a rank that declined at least half of what it priced ...
MIN_LOADS = 20                         # a hit length with fewer loads than this is not summarised


def quantiles(values, qs=(0.5, 0.9, 0.95, 0.99)):
    """Order-statistic quantiles of an UNSORTED sequence, as a tuple in the order of qs. Empty in -> empty tuple.

    Estimator: v[min(n-1, int(q x n))] on the sorted sample -- the one this tool already printed for its median and p90 before
    T112 widened the row, so every number banked from it (T108, T110, T122) keeps its value and only the P95 / P99 columns are
    new. It is not interpolating on purpose: every number returned is a load that really happened, which is what a tail
    statement about the drive has to be. With n even it takes the upper of the two middle samples (172 loads: 3.24 s, not the
    2.90 s below it) -- worth knowing before comparing against a tool that interpolates, such as the client's own TTFT
    percentiles. n < 100 makes P99 the largest sample; that is said by printing n beside it, never by hiding the column."""
    v = sorted(values)
    n = len(v)
    if n == 0:
        return ()
    return tuple(v[min(n - 1, max(0, int(q * n)))] for q in qs)


def rate_trace(text):
    """{rank: {priced, declined, reads, min_mbps, last_mbps, c_us}} from every wait-mode stats line; zeros (no sample yet) are not a rate."""
    per = {}
    for line in text.splitlines():
        if "gate_mode=wait" not in line:
            continue
        m = STATS_RE.search(line)
        if not m:
            continue
        rank = m.group(1)
        reads, priced, declined, _fetch, mbps = (int(x) for x in m.groups()[1:6])
        d = per.setdefault(rank, {"priced": 0, "declined": 0, "reads": 0, "min_mbps": None, "last_mbps": None, "c_us": None})
        d["priced"], d["declined"], d["reads"] = priced, declined, reads
        if m.group(7):
            d["c_us"] = int(m.group(7))
        if mbps > 0:
            d["min_mbps"] = mbps if d["min_mbps"] is None else min(d["min_mbps"], mbps)
            d["last_mbps"] = mbps
    return per


def load_times(text):
    """{hit tokens: {"bytes": per-rank bytes, "ms": [cost of every load of that length]}} from LMCache's own timing lines."""
    by = {}
    for m in LOAD_RE.finditer(text):
        tok, gib, ms = int(m.group(1)), float(m.group(2)), float(m.group(3))
        if tok <= 0:
            continue                   # "Retrieved 0 out of N": a declined hit leaves LMCache nothing to load (T110's arm logs these)
        d = by.setdefault(tok, {"bytes": gib * GIB, "ms": []})
        d["ms"].append(ms)
    return by


def breakeven_mbps(loads, c_us):
    """The rate at which a hit loads exactly as fast as it recomputes, with nothing waiting: bytes per token / prefill s per token."""
    if not loads or not c_us:
        return None
    t = min(loads)                     # bytes per token is a constant of the model: ONE load line is enough (T107's arm has one)
    return loads[t]["bytes"] / t / (c_us * 1e-6) / 1e6


def fit_wait(loads):
    """(transfer MB/s, wait s) from mean cost = wait + bytes / rate at the two most common hit lengths; None if it cannot be fitted."""
    toks = sorted((t for t, d in loads.items() if len(d["ms"]) >= MIN_LOADS), key=lambda t: -len(loads[t]["ms"]))[:2]
    if len(toks) < 2:
        return None
    a, b = sorted(toks)
    ma, mb = st.mean(loads[a]["ms"]) / 1e3, st.mean(loads[b]["ms"]) / 1e3
    if mb <= ma:
        return None
    rate = (loads[b]["bytes"] - loads[a]["bytes"]) / (mb - ma)
    return rate / 1e6, max(0.0, ma - loads[a]["bytes"] / rate)      # an idle tier fits a wait of about zero, sometimes just under it


def implied_threshold(rate_mbps, wait_s, bytes_per_token, c_us):
    """h* = Q / (R p - k) with Q = wait x R; None means R p <= k: no length wins."""
    R, p = rate_mbps * 1e6, c_us * 1e-6
    margin = R * p - bytes_per_token
    return None if margin <= 0 else wait_s * R / margin


def arm_state(trace, be_mbps):
    """FROZEN / SPLIT / MEASURING / NO RULE (no rank priced a hit) -- see the module docstring."""
    ranks = [d for d in trace.values() if d["priced"] > 0 and d["last_mbps"]]
    if not ranks or be_mbps is None:
        return "NO RULE"
    under = [d["last_mbps"] < be_mbps and d["declined"] >= FROZEN_SHARE * d["priced"] for d in ranks]
    if all(under):
        return "FROZEN"
    return "SPLIT" if any(under) else "MEASURING"


def report(arm, text, out=sys.stdout, c_us=None):
    trace, loads = rate_trace(text), load_times(text)
    c_us = c_us or next((d["c_us"] for d in trace.values() if d["c_us"]), 300)
    be = breakeven_mbps(loads, c_us)
    state = arm_state(trace, be)
    print(f"{arm}: {state}" + (f"   (break-even for the shortest hit: {be:,.0f} MB/s at {c_us} us/token)" if be else ""), file=out)
    for rank in sorted(trace):
        d = trace[rank]
        if d["priced"] == 0:
            continue
        print(f"  {rank:11} priced {d['priced']:>4}  declined {d['declined']:>4}  reads {d['reads']:>5}  rate lowest {d['min_mbps']} / final {d['last_mbps']} MB/s", file=out)
    for tok in sorted(loads):
        v = loads[tok]["ms"]
        n = len(v)
        if n < MIN_LOADS:
            continue
        rec = tok * c_us * 1e-3
        p50, p90, p95, p99 = quantiles(v)
        print(f"  loads of {tok:>5} tokens  n={n:>4}  mean {st.mean(v) / 1e3:5.2f} s  P50 {p50 / 1e3:5.2f} s  P90 {p90 / 1e3:5.2f} s"
              f"  P95 {p95 / 1e3:5.2f} s  P99 {p99 / 1e3:5.2f} s   recompute {rec / 1e3:4.2f} s"
              f"   slower than recompute {sum(x > rec for x in v) / n:4.0%}", file=out)
    fit = fit_wait(loads)
    if fit:
        rate, wait = fit
        tok = min(t for t, d in loads.items() if len(d["ms"]) >= MIN_LOADS)
        h = implied_threshold(rate, wait, loads[tok]["bytes"] / tok, c_us)
        print(f"  fitted to the two means: transfer {rate:,.0f} MB/s per rank, wait {wait:.2f} s per load -> "
              + ("no length wins (R p <= k)" if h is None else f"h* = {h:,.0f} tokens"), file=out)
    if state == "FROZEN":
        print("  -> the rule froze under the break-even and declined from then on: read this arm as a NEVER-LOAD arm, not as the rule following the drive", file=out)
    if state == "SPLIT":
        print("  -> the ranks ended either side of the break-even; the engine follows the declining rank (the lookup takes the minimum)", file=out)
    return state


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("arms", nargs="+")
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--c-us", type=float, default=None, dest="c_us",
                    help="recompute us/token; only needed for an arm with no stats line of ours (a plain LMCache control): "
                         "300 on Llama-2, 240 on Qwen2.5. An arm that prints wait_c_us always uses its own value unless this is given.")
    a = ap.parse_args(argv)
    for arm in a.arms:
        with open(f"{a.logs}/serve_lmcache_{arm}.log", errors="replace") as fh:
            report(arm, fh.read(), c_us=a.c_us)
    return 0


if __name__ == "__main__":
    sys.exit(main())
