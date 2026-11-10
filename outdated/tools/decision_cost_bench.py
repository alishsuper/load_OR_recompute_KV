#!/usr/bin/env python3
"""What does OUR RULE add to a lookup? -- the second of the three pieces of "the decision time".

The professors asked on 09-21 what it costs to decide; the user sharpened it on 09-22: *the decision must be proved QUICK, because
if deciding is slow you may as well fetch every hit, which is what the other systems do*. "The decision time" is three different
quantities and only the first two are ours:

  1. THE DIRECTORY WALK -- one `contains()` per chunk. Measured by tools/directory_check_bench.py: 5.6 / 11.2 / 13.6 µs median for a
     one-document / two-document / full-prompt hit. It happens in every system that has a cache, with or without a rule.
  2. THE RULE'S OWN ARITHMETIC -- what this file measures: `_wait_declines()` in lmcache_hook/rlkv_lmcache_gate.py, which reads each
     hit chunk's size out of the backend's dict, sums the bytes, prices the wait against the recompute at the measured rate, updates
     the counters, and (when the gate is on) feeds the admission latch -- all under the module lock.
  3. THE INFORMATION COST -- the bounded probe: one possibly-losing load per window, 5-7 s under full writes. Not arithmetic, not
     measured here, and the honest headline cost of deciding well.

Neither 1 nor 2 includes the inter-process round trip from vLLM's scheduler to each worker's lookup server, which is a function of
how busy the worker is and needs the in-engine timers (T113). So this is, like the directory bench, a LOWER BOUND on a decision --
and an upper bound on the part our code is responsible for.

    .venv_lmcache/bin/python tools/decision_cost_bench.py [--entries 200000] [--repeat 5000]

Run it in the LMCache venv: the hook imports nothing from LMCache, but the comparison is only meaningful beside the directory bench.
"""
import argparse
import json
import os
import statistics as st
import sys
import time

HITS = ((13, "one document, 3,328 tokens"), (26, "two documents, 6,656 tokens"), (32, "a full 8,192-token prompt"))
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Meta:
    def __init__(self, size):
        self.size = size


class _Backend:
    """Just enough of LocalDiskBackend for the rule: `.dict` maps key -> metadata with a `.size`."""

    def __init__(self, entries, chunk_bytes):
        self.dict = {("chunk", i): _Meta(chunk_bytes) for i in range(entries)}


def bench(entries, repeat, chunk_bytes=256 * 524288 // 2):      # a 256-token chunk of Llama-2 KV, one rank of TP=2
    os.environ.setdefault("RLKV_LMCACHE_GATE_BYTES", str(256 * 1024 ** 2))
    os.environ.setdefault("RLKV_LMCACHE_GATE_MODE", "wait")
    os.environ.setdefault("RLKV_LMCACHE_WAIT_FINISHED", "1")
    sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
    import rlkv_lmcache_gate as G

    b = _Backend(entries, chunk_bytes)
    G._note_service(64 * 1024 ** 2, 0.064)                       # a measured rate, so the rule takes its real path
    G._fin_begin(); G._note_service(64 * 1024 ** 2, 0.064); G._fin_end(2.0)   # and a finished-load wait to price with
    out = []
    for chunks, label in HITS:
        keys = [("chunk", 1000 + i) for i in range(chunks)]
        ts = []
        for _ in range(repeat):
            t = time.perf_counter()
            G._wait_declines(b, keys)
            ts.append(time.perf_counter() - t)
        ts.sort()
        out.append({"chunks": chunks, "label": label,
                    "median_us": 1e6 * st.median(ts), "p99_us": 1e6 * ts[int(0.99 * (len(ts) - 1))],
                    "max_us": 1e6 * ts[-1]})
    return out, {"decisions": G.stats["wait_decisions"], "declined": G.stats["wait_defer"], "fetched": G.stats["wait_fetch"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--entries", type=int, default=200_000); ap.add_argument("--repeat", type=int, default=5000)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows, stats = bench(a.entries, a.repeat)
    if a.json:
        print(json.dumps({"entries": a.entries, "repeat": a.repeat, "rows": rows, "stats": stats}))
    else:
        print(f"the rule's own arithmetic (_wait_declines), index of {a.entries:,} chunks, {a.repeat:,} decisions each:")
        for r in rows:
            print(f"  {r['label']:<32} {r['chunks']:>2} chunks   median {r['median_us']:6.1f} us   p99 {r['p99_us']:6.1f} us   max {r['max_us']:7.1f} us")
        print(f"  (the rule did decide: {stats['decisions']:,} decisions, {stats['declined']:,} declined, {stats['fetched']:,} fetched)")
        print("  NOT included: the scheduler->worker round trip (T113), and the bounded probe's 5-7 s per window.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
