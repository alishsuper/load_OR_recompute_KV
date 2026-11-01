"""
analyze_paired.py -- paired TTFT comparison between two arms.

WHY PAIRED. Every arm replays the SAME request file, in the same order, with
the same arrival schedule (bench_client seeds its Poisson gaps from --seed).
Request `index` therefore identifies the same prompt in every run, and the
per-request TTFTs can be differenced instead of pooled. Almost all of the
variance in these runs is between requests -- prompt length and how much of it
the cache already held -- not between policies, so differencing removes it.

Measured on this project's existing runs, pairing shrank the standard error by
4x to 68x. At n=100 the unpaired instrument resolves about 130ms; the paired
one resolves about 10-30ms. That is the difference between "no significant
effect" and a usable measurement, and it costs nothing but arithmetic. Every
policy comparison in this project should be read this way.

The t statistic is Student's on n-1 df; |t| >= 2 is called significant, which
is ~95% for n=100. No multiple-comparison correction is applied, so treat a
borderline result in a sweep of many arms with suspicion.

Usage:
    analyze_paired.py a.json b.json [c.json ...]     # all pairs
    analyze_paired.py --summary results/**/*.json    # per-arm means only
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os


def load(path: str) -> tuple[str, dict[int, float]]:
    with open(path) as f:
        doc = json.load(f)
    rows = doc["results"] if isinstance(doc, dict) else doc
    ttft = {r["index"]: r["ttft"] for r in rows
            if r.get("error") is None and r.get("ttft") is not None}
    label = os.path.splitext(os.path.basename(path))[0]
    return label, ttft


def describe(ttft: dict[int, float]) -> tuple[float, float, float, float, int]:
    xs = sorted(ttft.values())
    n = len(xs)
    if n == 0:
        return 0.0, 0.0, 0.0, 0.0, 0
    mean = sum(xs) / n
    p50 = xs[n // 2]
    sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    return mean, p50, sd, sd / math.sqrt(n) if n else 0.0, n


def compare(a_label, a, b_label, b) -> str:
    shared = sorted(set(a) & set(b))
    n = len(shared)
    if n < 2:
        return f"{a_label} vs {b_label}: only {n} shared requests, skipped"

    diffs = [a[i] - b[i] for i in shared]
    mean = sum(diffs) / n
    sd = math.sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1))
    se = sd / math.sqrt(n)
    t = mean / se if se else 0.0

    # What the same data would have said WITHOUT pairing -- included because
    # the whole point is that this choice changes the conclusion, and a reader
    # should be able to see by how much rather than take it on faith.
    _, _, sd_a, se_a, _ = describe({i: a[i] for i in shared})
    _, _, sd_b, se_b, _ = describe({i: b[i] for i in shared})
    se_unpaired = math.sqrt(se_a ** 2 + se_b ** 2)
    gain = se_unpaired / se if se else float("inf")

    verdict = "SIGNIF" if abs(t) >= 2 else "ns"
    faster = b_label if mean > 0 else a_label
    return (f"{a_label:>28} - {b_label:<28} n={n:<4} diff={mean:+.4f}s  "
            f"SE={se:.4f}  t={t:+.2f}  {verdict:<6}  "
            f"(pairing gain {gain:.1f}x; faster: {faster})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--summary", action="store_true",
                    help="per-arm stats only, no pairwise tests")
    args = ap.parse_args()

    arms = [load(p) for p in args.results]

    print(f"{'arm':>34} {'mean':>8} {'p50':>8} {'sd':>7} "
          f"{'SE':>7} {'n':>5}")
    print("-" * 74)
    for label, ttft in arms:
        mean, p50, sd, se, n = describe(ttft)
        print(f"{label:>34} {mean:>8.3f} {p50:>8.3f} {sd:>7.3f} "
              f"{se:>7.4f} {n:>5}")

    if args.summary or len(arms) < 2:
        return

    print(f"\n{'paired comparisons':>34}")
    print("-" * 74)
    for (la, a), (lb, b) in itertools.combinations(arms, 2):
        print(compare(la, a, lb, b))
    print("\n|t| >= 2 ~ p < 0.05 at n=100. Diff is (first - second): "
          "positive means the FIRST arm was slower.")


if __name__ == "__main__":
    main()
