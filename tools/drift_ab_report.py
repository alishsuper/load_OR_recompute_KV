#!/usr/bin/env python3
"""Per-arm numbers for the drift A/B: the SSD-lookup wait per lookup is the discriminator.

The 3,710 ms Era-8a -> 8b drift was confined to this one quantity (14.5 -> 8.6 s per lookup
at identical code, config, bytes and hit count), so a short arm only needs enough lookups for
a stable mean -- ~600 by request 1,000 -- not the full 4,800 requests a TTFT delta needs.
"""
import json
import os
import sys


def arm_stats(path):
    s = json.load(open(path))["summary"]
    k = s.get("kv_offload") or {}

    def v(sub):
        return next((val for key, val in k.items() if sub in key and "bucket" not in key), 0.0)

    n = v("lookup_async_delay_seconds_count")
    loads = v("load_size_count")
    return {
        "n_ok": s.get("n_ok", 0),
        "thr": s["n_ok"] / s["duration_s"] if s.get("duration_s") else 0.0,
        "ttft_mean": s.get("ttft_mean", 0.0),
        "lookups": int(n),
        "wait_per_lookup_s": v("lookup_async_delay_seconds_sum") / n if n else float("nan"),
        "mb_per_load": v("load_bytes_total") / loads / 1e6 if loads else float("nan"),
        "pcie_gbps": (v("load_bytes_total") / 1e9 / v("load_time_total")
                      if v("load_time_total") else float("nan")),
    }


REFERENCE = {"belady_rec_v4 (8a, slow)": 14.3, "belady_rec_v8b (8b, fast)": 8.6}


def verdict(a, b, c, d=None, min_lookups=300):
    """Pre-registered on 08-27 (D added 16:20), before any arm ran. Returns (line, tag)."""
    def ok(x):
        return x is not None and x["lookups"] >= min_lookups
    if not ok(a):
        return "A did not reach %d lookups: no reference, A/B VOID" % min_lookups, "VOID"
    out = []
    if ok(b):
        r = b["wait_per_lookup_s"] / a["wait_per_lookup_s"]
        out.append(("CPU POWER NAMED: power-saver raises the wait %.2fx" % r) if r >= 1.3
                   else "cpu power ELIMINATED: power-saver moved the wait %.2fx (needs >=1.3x)" % r)
    else:
        out.append("B missing/short: cpu power untested")
    if ok(c):
        r = c["wait_per_lookup_s"] / a["wait_per_lookup_s"]
        out.append(("DRIVE STATE NAMED: fstrim lowers the wait to %.2fx" % r) if r <= 0.77
                   else "drive state ELIMINATED: fstrim moved the wait %.2fx (needs <=0.77x)" % r)
    else:
        out.append("C missing/short: drive state untested")
    if ok(d):
        r = d["wait_per_lookup_s"] / a["wait_per_lookup_s"]
        out.append(("DRIVE NAMED: the other drive lowers the wait to %.2fx" % r) if r <= 0.77
                   else "drive ELIMINATED: the other drive moved the wait %.2fx (needs <=0.77x)" % r)
    else:
        out.append("D missing/short: other drive untested")
    tag = "NAMED" if any("NAMED" in o for o in out) else "OPEN"
    return "; ".join(out), tag


def main(paths):
    arms = {}
    for tag, p in zip("ABCD", list(paths) + [None] * 4):
        arms[tag] = arm_stats(p) if p and os.path.exists(p) else None
    print(f"{'arm':<4}{'n_ok':>6}{'thr':>7}{'ttft':>7}{'lookups':>9}{'s/lookup':>10}"
          f"{'MB/load':>9}{'PCIe GB/s':>11}")
    for tag, x in arms.items():
        if x:
            print(f"{tag:<4}{x['n_ok']:>6}{x['thr']:>7.3f}{x['ttft_mean']:>7.2f}{x['lookups']:>9}"
                  f"{x['wait_per_lookup_s']:>10.1f}{x['mb_per_load']:>9.0f}{x['pcie_gbps']:>11.1f}")
        else:
            print(f"{tag:<4} MISSING")
    for k, val in REFERENCE.items():
        print(f"ref {k:<28} s/lookup {val}")
    line, tag = verdict(arms["A"], arms["B"], arms["C"], arms["D"])
    print(f"VERDICT [{tag}]: {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:5]))
