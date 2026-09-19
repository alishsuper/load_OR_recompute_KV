#!/usr/bin/env python3
"""T96 analysis -- Qwen beyond the page cache: is the tier's help on Qwen the model's KV size, or the host's RAM?

Registered in data/task_queue.json (T96) and printed before any number:
  VALID iff the disk arm's DEVICE reads are >= 50 % of the bytes it loaded from the disk tier. The disk-attributable
        load is (tokens the disk arm loaded from LMCache) minus (tokens the cpu-only arm loaded): the 16 GB CPU tier
        serves the same recent chunks in both arms, and what it serves never touches the device by design. Below 50 %
        the page cache still held the hot set and the run says nothing new.
  t1 = cpuonly -> disk   < 0: the tier still helps with its reads on the device -- the sign is the model's KV bytes per
        token and the two-model figure stands. > 0: the tier's help on Qwen was the page cache -- a working-set story.
  t2 = disk -> disk_wait reported with the rule's decline share (0 % with t1 < 0 is correct: every hit pays).

Usage: t96_analysis.py LMP [--bpt 57344] [--mem-high 44G]      (LMP = the arm prefix, e.g. lm_pc1)
"""
import argparse
import json
import math
import re
import statistics as st
import sys

LOAD = re.compile(r"LMCache hit tokens: (\d+), need to load: (\d+)")
VALID_SHARE = 0.50


def loaded_tokens(text):
    """(hit tokens, tokens LOADED from LMCache) summed over a serve log's request lines."""
    hits = load = 0
    for h, n in LOAD.findall(text):
        hits += int(h); load += int(n)
    return hits, load


def disk_attributable_bytes(load_disk_arm, load_cpu_arm, bpt):
    return max(0, load_disk_arm - load_cpu_arm) * bpt


def validity(device_read_bytes, attributable_bytes):
    """(valid, share). No attributable load at all is INVALID: there is nothing the device could have served."""
    if attributable_bytes <= 0:
        return False, 0.0
    share = device_read_bytes / attributable_bytes
    return share >= VALID_SHARE, share


def verdict(valid, share, t1_ms, z1):
    if not valid:
        return (f"INVALID -- the device served {share:.0%} of the disk-attributable load (< {VALID_SHARE:.0%}): the page cache "
                "still held the hot set, so this ladder repeats T53 and says nothing about the device. Lower the ceiling.")
    if t1_ms < 0 and z1 < -2:
        return (f"VALID ({share:.0%} of the disk-attributable load came off the device) and t1 < 0: the tier STILL HELPS on "
                "Qwen with its reads on the device. The sign is the model's KV bytes per token; the two-model figure stands.")
    if t1_ms > 0 and z1 > 2:
        return (f"VALID ({share:.0%} off the device) and t1 > 0: once reads hit the device the tier COSTS on Qwen too. The "
                "tier's help in T53/T84/T87 was the page cache -- a working-set story, and the paper must say so.")
    return (f"VALID ({share:.0%} off the device) and t1 within noise of zero: with reads on the device the tier neither "
            "helps nor costs on Qwen. Report the direction and the interval; the two-model figure needs the caveat.")


def _rows(arm):
    d = json.load(open(f"results/prefetch_ceiling/{arm}.json"))
    return {r["index"]: r["ttft"] for r in d["results"] if not r.get("error") and r.get("ttft") is not None}


def _pair(a, b):
    A, B = _rows(a), _rows(b)
    c = sorted(set(A) & set(B)); d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c))
    return m * 1000, se * 1000, (m / se if se else 0.0), len(c)


def _dev(arm):
    try:
        d = json.load(open(f"logs/device_reads_{arm}.json"))
        return d["bytes_read"], d["bytes_written"]
    except Exception:
        return None, None


def _declines(arm):
    try:
        txt = open(f"logs/serve_lmcache_{arm}.log", errors="replace").read()
    except OSError:
        return None
    d = max([int(x) for x in re.findall(r"wait_defer=(\d+)", txt)] or [0])
    f = max([int(x) for x in re.findall(r"wait_fetch=(\d+)", txt)] or [0])
    return (d, f)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("lmp"); ap.add_argument("--bpt", type=int, default=57344); ap.add_argument("--mem-high", default="?")
    a = ap.parse_args(argv)
    C, D, W = f"{a.lmp}_cpuonly", f"{a.lmp}_disk", f"{a.lmp}_disk_wait"
    print(f"(T96) QWEN BEYOND THE PAGE CACHE (Crucial, LMCache 0.5.4, 1,000 requests each, same session, engine scope MemoryHigh {a.mem_high}).")
    print("  second minus first; NEGATIVE = second faster. Registered: VALID iff device reads >= 50% of the disk-attributable load;")
    print("  t1 < 0 -> the tier's sign is KV size (the two-model figure stands); t1 > 0 -> it was the page cache (a working-set story).")
    print("  Reference, cross-session, cache unbounded (T53): cpu-only 6,068 / disk 3,677 / disk+rule 3,657 ms; device reads ~0 GB.")
    loads = {}
    for arm, lab in ((C, "cpu-only"), (D, "+disk"), (W, "+disk +RULE")):
        rb, wb = _dev(arm)
        try:
            hits, load = loaded_tokens(open(f"logs/serve_lmcache_{arm}.log", errors="replace").read())
        except OSError:
            hits = load = 0
        loads[arm] = load
        devs = "device n/a" if rb is None else f"device read {rb / 1e9:6.1f} GB / wrote {wb / 1e9:6.1f} GB"
        print(f"  {arm:<22}({lab:<12}) mean ttft {st.mean(_rows(arm).values()) * 1000:6.0f} ms  {devs}  hit {hits / 1e6:.2f} M tokens, loaded {load / 1e6:.2f} M")
    t1, s1, z1, n1 = _pair(C, D); t2, s2, z2, n2 = _pair(D, W); t3, s3, z3, n3 = _pair(C, W)
    print(f"  t1 cpu-only -> +disk            {t1:+7.0f} +/- {s1:<4.0f} t={z1:+5.1f} n={n1}")
    print(f"  t2 disk -> +WAIT RULE           {t2:+7.0f} +/- {s2:<4.0f} t={z2:+5.1f} n={n2}")
    print(f"  t3 cpu-only -> disk + RULE      {t3:+7.0f} +/- {s3:<4.0f} t={z3:+5.1f} n={n3}")
    rb, _ = _dev(D)
    attributable = disk_attributable_bytes(loads[D], loads[C], a.bpt)
    valid, share = validity(rb or 0, attributable)
    print(f"  VALIDITY: the disk arm loaded {loads[D] / 1e6:.2f} M tokens vs {loads[C] / 1e6:.2f} M in cpu-only -> {attributable / 1e9:.1f} GB "
          f"attributable to the disk tier; the device read {(rb or 0) / 1e9:.1f} GB = {share:.0%}")
    dw = _declines(W)
    if dw and sum(dw):
        print(f"  the wait rule declined {dw[0]:,} of {sum(dw):,} disk hits ({100.0 * dw[0] / sum(dw):.0f}%) with reads on the device (T53, cache unbounded: 0%)")
    print(f"  VERDICT: {verdict(valid, share, t1, z1)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
