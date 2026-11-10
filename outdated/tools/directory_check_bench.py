#!/usr/bin/env python3
"""What does "checking the directory" cost? -- the professors' board of 09-14 ("how do efficiently check? ... checking time ...
where is the directory?").

LMCache's SSD level keeps its directory in DRAM: `LocalDiskBackend.dict`, chunk key -> file metadata. A lookup walks the prompt's
256-token chunks from the first one and stops at the first miss, one `contains()` per chunk (a dictionary probe under the backend's
lock, plus a pin). This times exactly that, on LMCache's OWN class (object.__new__: no engine, no disk I/O, no GPU), over an index
of `--entries` chunks.

    .venv_lmcache/bin/python tools/directory_check_bench.py [--entries 200000] [--repeat 2000]

What it does NOT include: the inter-process round trip between vLLM's scheduler and each worker's lookup server. So the number is
the directory's own cost, a lower bound on a lookup's.
"""
import argparse
import json
import logging
import statistics as st
import sys
import threading
import time

HITS = ((13, "one document, 3,328 tokens"), (26, "two documents, 6,656 tokens"), (32, "a full 8,192-token prompt"))


class _Meta:
    pinned = 0

    def pin(self):
        self.pinned += 1

    def unpin(self):
        self.pinned -= 1


def bench(entries, repeat):
    logging.disable(logging.CRITICAL)
    from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
    b = object.__new__(LocalDiskBackend)
    b.disk_lock = threading.Lock(); b.keys_in_request = []
    b.dict = {("chunk", i): _Meta() for i in range(entries)}
    out = []
    for chunks, label in HITS:
        keys = [("chunk", 1000 + i) for i in range(chunks)]
        ts = []
        for _ in range(repeat):
            t = time.perf_counter()
            for k in keys:                       # the prefix walk: stop at the first miss
                if not b.contains(k, pin=True):
                    break
            ts.append(time.perf_counter() - t)
            b.keys_in_request.clear()
        ts.sort()
        out.append({"chunks": chunks, "label": label, "median_us": 1e6 * st.median(ts), "p99_us": 1e6 * ts[int(0.99 * (len(ts) - 1))]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--entries", type=int, default=200_000); ap.add_argument("--repeat", type=int, default=2000)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = bench(a.entries, a.repeat)
    if a.json:
        print(json.dumps({"entries": a.entries, "repeat": a.repeat, "rows": rows}))
    else:
        print(f"directory check on LMCache's LocalDiskBackend, index of {a.entries:,} chunks, {a.repeat:,} lookups each:")
        for r in rows:
            print(f"  {r['label']:<32} {r['chunks']:>2} probes   median {r['median_us']:6.1f} us   p99 {r['p99_us']:6.1f} us")
    return 0


if __name__ == "__main__":
    sys.exit(main())
