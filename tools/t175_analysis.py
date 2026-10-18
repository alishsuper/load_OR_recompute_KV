#!/usr/bin/env python3
"""T175 -- the Llama-3 control, clean: on the same two GPUs as Llama-2, does loading still beat recomputing?

    tools/t175_analysis.py lm_u9 lm_v9

REGISTERED 2026-10-18, before any arm ran (docs/notes/t175_llama3_control_2026-10-18.md).

  0. THE ANSWER CHECK FIRST: scripts/t162_output_check.sh llama3 fix -- T162's verdict on Llama-3 with our copy (CORRECT if the loaded
     answers' median leading match is >= 16 of 32 tokens and their exact share >= the GPU-cache control's - 0.25). Not CORRECT: no
     timing arm is read, and the launcher runs none.
  1. Arms <prefix>t_s8b4: Llama-3-8B TP=2, the busy load, B = 4, hiloc4800T3L, 1,000 requests, the coin at 0.5, disk on, the page
     cache evicted, RLKV_FUSED_COPY_FIX=1. VALID per arm: T173's checks (banked, the evictor ran, the device served >= 0.80 of the
     loaded SSD bytes, >= 15 loaded SSD hits, no Errno 28, the fix's banner) and T142's (>= 15 hits with SSD chunks on each coin side).
  2. THE MEASURE (T142's): on hits with SSD chunks, d = mean TTFT(loaded) - mean TTFT(recomputed), ms, 95 % interval; g = d per hit
     token, us. CONFIRMS "loading is faster on Llama-3 on the same two GPUs" if d's interval lies wholly below zero in both sessions;
     REFUTES if wholly above zero in both; INCONCLUSIVE otherwise.
  Reported, not judged: the same d and g on Llama-2 in the same set-up (T166's lm_c5l_s8b4, lm_d5l_s8b4: computed at registration,
  +1,029 [+294, +1,764] and +1,785 [+1,039, +2,531] ms -- recompute faster); the SSD load per token (mean / P90 / max) and the rule's
  recompute price; T142's per-token gap on its page-cache-on arms (-211 to -261 us).
"""
import argparse
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t136_analysis as A    # noqa: E402  (read_arm: decisions joined to the TTFT feed)
import t142_analysis as T    # noqa: E402  (split, diff: T142's measure)
import t160_analysis as S    # noqa: E402  (summary)
import t173_analysis as V    # noqa: E402  (arm_cell: T173's validity)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
CHECK_LOG = "logs/t162_llama3_fix.log"
LLAMA2 = (("lm_c5l_s8b4", "hiloc4800L"), ("lm_d5l_s8b4", "hiloc4800L"))


def answer_check(root=None, log=CHECK_LOG):
    """(word, line): T162's verdict on Llama-3 with our copy, from the check's log -- CORRECT, BROKEN, UNCLEAR, MISSING or INVALID
    (engine A, the LMCache engine, carried no fix banner: the check would have tested LMCache's own copy)."""
    p = os.path.join(root or REPO, log)
    if not os.path.exists(p):
        return "MISSING", "no answer-check log"
    text = open(p, errors="replace").read()
    banners = [int(x) for x in re.findall(r"sends \(lmcache\) exit \d+;.*fused-copy fix banners: (\d+)", text)]
    if not banners or banners[-1] < 1:
        return "INVALID", "the fix's banner is not in engine A's serve log"
    m = re.findall(r"((?:CORRECT|BROKEN|UNCLEAR) -- [^\n]*)", text)
    return (m[-1].split(" -- ")[0], m[-1]) if m else ("MISSING", "no verdict line")


def measure(arm, wl, root=None):
    """T142's d / g on the arm's hits with SSD chunks, or None."""
    r = A.read_arm((arm, "t", wl, "s8", 4), root)
    if not r["banked"]:
        return None
    ssd, _cpu = T.split(r)
    return T.diff(ssd)


def word(ds):
    if len(ds) < 2 or any(d is None for d in ds):
        return "PENDING"
    if all(d["hi"] < 0 for d in ds):
        return "CONFIRMS"
    if all(d["lo"] > 0 for d in ds):
        return "REFUTES"
    return "INCONCLUSIVE"


def fmt(d):
    return "-" if d is None else f"d {d['d']:+,.0f} ms [{d['lo']:+,.0f}, {d['hi']:+,.0f}], g {d['g']:+.0f} us/token (hit {d['hit']:,.0f}; {d['nh']} loaded / {d['nt']} recomputed)"


def report(prefixes, root=None, out=print):
    out(f"T175 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    w, line = answer_check(root)
    out(f"0. the answer check on Llama-3 with our copy: {w} ({line})")
    if w != "CORRECT":
        out("T175 VERDICT: NOT READ -- the answer check is not CORRECT; no timing arm counts")
        return "NOT READ", []
    ds, ssd, p = [], [], []
    for pre in prefixes:
        arm, v, share, bad = V.arm_cell(pre, "t", "s8b4", root)
        d = measure(arm, "hiloc4800T3L", root) if "not banked" not in bad else None
        if d is None and "not banked" not in bad:
            bad.append(f"fewer than {T.MIN_SSD} hits with SSD chunks on a coin side")
        if bad:
            out(f"  {arm}: {'not banked' if bad == ['not banked'] else 'INVALID -- ' + '; '.join(bad)}")
            ds.append(None)
            continue
        r = A.read_arm((arm, "t", "hiloc4800T3L", "s8", 4), root)
        out(f"  {arm}: {fmt(d)}; SSD load {S.summary(v)[0]:.1f} us/token (n = {len(v)}), the device served {share:.2f}; "
            f"the rule's recompute price p {r['sched']['p_us']} us/token")
        ds.append(d); ssd += v
    wd = word(ds)
    out(f"T175 VERDICT (loading faster on Llama-3 on the same two GPUs, the page cache evicted, our copy): {wd}")
    s = S.summary(ssd)
    if s:
        out(f"  the SSD load, pooled: {s[0]:.1f} / {s[1]:.1f}, max {s[2]:.1f} us per token (n = {s[3]})")
    for arm, wl in LLAMA2:
        out(f"  beside it, Llama-2 in the same set-up (T166) {arm}: {fmt(measure(arm, wl, root))}")
    out("  T142 (page cache on, LMCache's copy): the per-token gap on SSD hits -211 to -261 us")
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
