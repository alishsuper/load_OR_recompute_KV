#!/usr/bin/env python3
"""T180 -- Llama-2 with few loads sharing the drive: at the busy load with the coin at 0.1, does loading beat recomputing?

    tools/t180_analysis.py lm_n9 lm_o9

REGISTERED 2026-10-19, before any arm ran (docs/notes/t180_few_loads_2026-10-19.md).

  Arms <prefix>l_s8b4: Llama-2-7B TP=2, the busy load (up to 8 offered, B = 4), hiloc4800L, 1,000 requests, the coin at P(load) = 0.1,
    disk on, the page cache evicted, RLKV_FUSED_COPY_FIX=1 (scripts/t180_few_loads.sh). VALID per arm: T173's checks (banked, the
    evictor evicted, the device served >= 0.80 of the loaded SSD bytes, >= 15 loaded SSD hits, no Errno 28, the fix's banner) and
    T142's (>= 15 hits with SSD chunks on each coin side).
  THE MEASURE (T142's, as T175): on hits with SSD chunks, d = mean TTFT(loaded) - mean TTFT(recomputed), ms, 95 % interval; g = d per
    hit token. CONFIRMS "with few loads sharing the drive, loading beats recomputing on Llama-2 at the busy load" if d's interval
    lies wholly below zero in both sessions; REFUTES if wholly above zero in both; INCONCLUSIVE otherwise.
  Reported, not judged: the SSD load per token (mean / P90 / max) and the loads in flight beside each load, against T166's same cell
    with the coin at 0.5 (688 / 1,510 us per token; d +1,029 [+294, +1,764] and +1,785 [+1,039, +2,531]) and slide 4's idle cell (231).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t160_analysis as S    # noqa: E402  (summary)
import t173_analysis as V    # noqa: E402  (arm_cell: T173's validity)
import t175_analysis as T    # noqa: E402  (measure: T142's d on an arm; word: the verdict words)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
T166 = (("lm_c5l_s8b4", "hiloc4800L"), ("lm_d5l_s8b4", "hiloc4800L"))
WORKLOAD = "hiloc4800L"


def fmt(d):
    return T.fmt(d)


def report(prefixes, root=None, out=print):
    out(f"T180 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    ds, ssd = [], []
    for pre in prefixes:
        arm, v, share, bad = V.arm_cell(pre, "l", "s8b4", root)
        d = T.measure(arm, WORKLOAD, root) if "not banked" not in bad else None
        if d is None and "not banked" not in bad:
            bad.append(f"fewer than {T.T.MIN_SSD} hits with SSD chunks on a coin side")
        if bad:
            out(f"  {arm}: {'not banked' if bad == ['not banked'] else 'INVALID -- ' + '; '.join(bad)}")
            ds.append(None)
            continue
        s = S.summary(v)
        out(f"  {arm}: {fmt(d)}; SSD load {s[0]:.1f} / {s[1]:.1f}, max {s[2]:.1f} us/token (n = {s[3]}), the device served {share:.2f}")
        ds.append(d); ssd += v
    wd = T.word(ds)
    out(f"T180 VERDICT (few loads sharing the drive: loading faster on Llama-2 at the busy load): {wd}")
    s = S.summary(ssd)
    if s:
        out(f"  the SSD load, pooled, the coin at 0.1: {s[0]:.1f} / {s[1]:.1f}, max {s[2]:.1f} us per token (n = {s[3]}); at 0.5 (T166) 688 / 1,510; "
            f"at one in flight (slide 4) 231 / 404")
    for arm, wl in T166:
        out(f"  beside it, the coin at 0.5 (T166) {arm}: {fmt(T.measure(arm, wl, root))}")
    return wd, ds


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
