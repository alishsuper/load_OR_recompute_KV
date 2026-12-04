#!/usr/bin/env python3
"""The WAITING-QUEUE time per request, read offline from vLLM's own histogram in each banked arm's metrics snapshot.

Prof. Du, 10-09: a request that waits in vLLM's waiting queue before it is admitted could have its cache checked and its load
started DURING the wait, so the load's cost is paid while the request would otherwise sit idle; "whether you want to preload, by
how much time, then you shorten the loading" before comparing it with recompute. The first question is how much wait there is,
per state of the machine, against how long a hit's load takes there. Every arm's metrics snapshot (logs/metrics_<arm>.prom)
carries vLLM's `request_queue_time_seconds` histogram -- the time each request spent in the WAITING phase, arrival to
scheduling -- and `time_to_first_token_seconds`. This tool reads them; nothing runs.

    tools/wait_time_reading.py ARM [ARM ...] [--load-s SECONDS] [--hop-s SECONDS]

Per arm: n, mean / P50 / P90 of the wait (quantiles interpolated inside the histogram's buckets, so they are approximate to the
bucket's width), the mean TTFT, the wait's share of TTFT, and the share of requests whose wait exceeds --load-s (the time the hit's
SSD load takes at that state: the share a preload started at arrival could hide entirely) and --hop-s (the CPU-to-GPU hop: the
share a prefetch into CPU memory during the wait could leave as the only visible cost).
"""
import argparse
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(REPO, "logs")


def parse_histogram(text, name):
    """(edges, cumulative counts, total, sum) of a Prometheus histogram `vllm:<name>`; edges exclude +Inf."""
    buckets = {}
    for m in re.finditer(rf'^vllm:{re.escape(name)}_bucket\{{[^}}]*le="([^"]+)"[^}}]*\}} ([0-9.e+]+)', text, re.M):
        le, v = m.group(1), float(m.group(2))
        if le == "+Inf":
            continue
        buckets[float(le)] = v
    cnt = re.search(rf'^vllm:{re.escape(name)}_count\{{[^}}]*\}} ([0-9.e+]+)', text, re.M)
    tot = re.search(rf'^vllm:{re.escape(name)}_sum\{{[^}}]*\}} ([0-9.e+]+)', text, re.M)
    if not buckets or not cnt:
        return None
    edges = sorted(buckets)
    return edges, [buckets[e] for e in edges], float(cnt.group(1)), float(tot.group(1)) if tot else 0.0


def cdf(h, t):
    """Share of observations <= t, linear inside the bucket that holds t. None when t falls inside the FIRST bucket: the
    histogram cannot resolve waits below its first edge (0.3 s on this stack), and a linear guess there would invent a
    distribution -- the idle arms' waits are all in that bucket with a mean of 0.00 s."""
    edges, cum, total, _ = h
    if total <= 0:
        return 0.0
    if t < edges[0]:
        return None
    lo, clo = 0.0, 0.0
    for e, c in zip(edges, cum):
        if t <= e:
            frac = (t - lo) / (e - lo) if e > lo else 1.0
            return (clo + (c - clo) * frac) / total
        lo, clo = e, c
    return 1.0


def quantile(h, q):
    """The q-quantile, linear inside its bucket; None when it falls inside the first bucket (unresolved below the first edge)."""
    edges, cum, total, _ = h
    target = q * total
    lo, clo = 0.0, 0.0
    for e, c in zip(edges, cum):
        if c >= target:
            if lo == 0.0:
                return None
            return lo + (e - lo) * ((target - clo) / (c - clo) if c > clo else 0.0)
        lo, clo = e, c
    return edges[-1]


def fmt_s(v, first_edge):
    return f"{v:7.2f}" if v is not None else f"  <{first_edge:.1f} "


def fmt_share(c):
    return f"{100 * (1 - c):5.1f} %" if c is not None else "  n/a  "


def read_arm(arm, root=None):
    p = os.path.join(root or LOGS, f"metrics_{arm}.prom")
    if not os.path.exists(p):
        return None
    text = open(p, errors="replace").read()
    q = parse_histogram(text, "request_queue_time_seconds")
    t = parse_histogram(text, "time_to_first_token_seconds")
    return {"arm": arm, "queue": q, "ttft": t}


def row(r, load_s, hop_s):
    q, t = r["queue"], r["ttft"]
    if not q:
        return f"  {r['arm']:<16} no queue-time histogram"
    n, mean = q[2], q[3] / q[2] if q[2] else 0.0
    tt = (t[3] / t[2]) if t and t[2] else None
    share = (mean / tt) if tt else None
    e0 = q[0][0]
    return (f"  {r['arm']:<16} n {int(n):>5}  wait mean {mean:7.2f} s  P50 {fmt_s(quantile(q, 0.5), e0)}  P90 {fmt_s(quantile(q, 0.9), e0)}"
            + (f"  | TTFT mean {tt:7.2f} s, wait {100 * share:5.1f} % of it" if tt else "")
            + f"  | wait > load ({load_s:.2f} s): {fmt_share(cdf(q, load_s))}"
            + (f"  > hop ({hop_s:.3f} s): {fmt_share(cdf(q, hop_s))}" if cdf(q, hop_s) is not None
               else f"  > {e0:.1f} s (the first edge; the hop {hop_s:.3f} s is below it): {fmt_share(cdf(q, e0))}")
            + ("  (load below the first edge: n/a)" if cdf(q, load_s) is None else ""))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("arms", nargs="+")
    ap.add_argument("--load-s", type=float, default=4.36, help="the hit's SSD load at this state, s (Llama-2 busy: 655 us x 6,656)")
    ap.add_argument("--hop-s", type=float, default=0.047, help="the CPU-to-GPU hop for the hit, s (Llama-2: 7 us x 6,656)")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print(f"waiting-queue time per request (vLLM request_queue_time_seconds), load {a.load_s} s, hop {a.hop_s} s:")
    for arm in a.arms:
        r = read_arm(arm, a.root)
        print(row(r, a.load_s, a.hop_s) if r else f"  {arm:<16} no metrics snapshot")
    return 0


if __name__ == "__main__":
    sys.exit(main())
