#!/usr/bin/env python3
"""The LMCache TTFT table: every valid experiment, with the distribution and not just the mean (2026-09-10).

Asked for by the user, to show the advisor. A mean alone hides what matters on a tiered system -- the disk arms'
damage is in the tail -- so this reports mean, p50, p90, p95, p99 and max per arm, with the paired delta against
that experiment's own control.

WHAT IS EXCLUDED, AND WHY IT MUST BE SAID OUT LOUD. Not every LMCache arm we ran is usable:

  * ZERO HIT TOKENS (risk 14, found 09-04): every LMCache arm before 09-04 served no hits at all, because
    LMCache's chunk hashes differ between processes when PYTHONHASHSEED is unset. Those arms measure an empty
    cache wearing a cache's name. lm2_*, lm3_* and the unsuffixed lm_* set are all void for this reason and no
    number from them may be shown.
  * ENGINE DIED MID-ARM: T49's c9 and c10 disk arms hit LMCache 0.5.4's eviction bug at request ~890.
  * SUPERSEDED: the w8 set ran an earlier build of the wait rule than the one T46 banked (w9); its disk_wait arm
    declined almost nothing (2.9M hit tokens against w9's 0.35M), which is a different policy, not a replicate.

Usage: .venv/bin/python3 tools/lmcache_ttft_table.py [--md OUT]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics as st
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (experiment, model, disk budget, note, [(arm, label)]) -- control FIRST in each set
SETS = [
    ("T44", "the cap gate on LMCache", "Llama-2 TP2", "2 x 400 GB",
     "runner printed FAILED from its own verify bug; analysis by hand (09-05)",
     [("lm_l7_cpuonly", "cpu-only (no disk)"), ("lm_l7_disk", "+ disk tier"),
      ("lm_l7_disk_gated", "+ fixed 256 MB cap gate"), ("lm_l7_disk_adaptive", "+ adaptive cap rule")]),
    ("T46", "THE WAIT RULE on LMCache", "Llama-2 TP2", "2 x 400 GB",
     "banked set is w9; registered FAIL condition met on t3",
     [("lm_w9_cpuonly", "cpu-only (no disk)"), ("lm_w9_disk", "+ disk tier"),
      ("lm_w9_disk_wait", "+ disk + OUR WAIT RULE")]),
    ("T49c11", "capacity-matched to our own tier", "Llama-2 TP2", "2 x 200 GB",
     "the 400 GB footprint question: does the tier cost survive a fair budget",
     [("lm_c11_cpuonly", "cpu-only (no disk)"), ("lm_c11_disk", "+ disk tier"),
      ("lm_c11_disk_wait", "+ disk + OUR WAIT RULE")]),
    ("T54", "STORE ADMISSION inside LMCache", "Llama-2 TP2", "2 x 400 GB",
     "both arms carry the wait rule; the only difference is touch>=2 admission",
     [("lm_s1_rule", "disk + wait rule"), ("lm_s1_rule_admit", "+ OUR STORE ADMISSION")]),
    ("T62", "admission ALONE (no wait rule)", "Llama-2 TP2", "2 x 400 GB",
     "CONTROL HAS 111 of 1,000 REQUESTS WITH NO RECORDED TTFT (no errors); paired on the 889 that have one",
     [("lm_a2_plain", "disk, no admission"), ("lm_a2_admit", "+ OUR STORE ADMISSION")]),
    ("T76", "THE FULL LADDER on Llama-2 (five rungs, one session)", "Llama-2 TP2", "2 x 200 GB",
     "banked 09-11 05:38; every verdict and gate PASS; parity with no disk once both mechanisms run (t4 +20 +/- 63)",
     [("lm_s1_cpuonly", "cpu-only (no disk)"), ("lm_s1_disk", "+ disk tier"),
      ("lm_s1_disk_wait", "+ disk + OUR WAIT RULE"), ("lm_s1_admit", "+ disk + OUR STORE ADMISSION"),
      ("lm_s1_both", "+ disk + BOTH")]),
    ("T53", "THE FULL LADDER on Qwen2.5 (five rungs, one session)", "Qwen2.5-7B TP1", "1 x 400 GB",
     "banked 09-11 13:27; every verdict and gate PASS; the tier HELPS as shipped, the rule is inert, admission hurts",
     [("lm_q1_cpuonly", "cpu-only (no disk)"), ("lm_q1_disk", "+ disk tier"),
      ("lm_q1_disk_wait", "+ disk + OUR WAIT RULE"), ("lm_q1_admit", "+ disk + OUR STORE ADMISSION"),
      ("lm_q1_both", "+ disk + BOTH")]),
]

VOID = [
    ("lm2_*, lm3_*, lm_cpuonly/lm_disk/lm_disk_gated", "0 hit tokens -- PYTHONHASHSEED unset (risk 14, 09-04)"),
    ("lm_c9_disk, lm_c10_disk", "engine died at request ~890 on LMCache 0.5.4's eviction bug (risk 19)"),
    ("lm_w8_*", "superseded: an earlier build of the wait rule than the one T46 banked as w9"),
]


def ttfts(arm):
    p = os.path.join(_REPO, "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return None
    rows = json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in rows if not r.get("error") and r.get("ttft") is not None}


def hits(arm):
    p = os.path.join(_REPO, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    toks = [int(x) for x in re.findall(r"LMCache hit tokens[^0-9]*(\d+)", open(p, errors="replace").read())]
    return sum(toks) if toks else 0



def config(arm):
    """What this arm actually ran, read from its own serve log -- not from the label I gave it.

    The labels in an earlier version of this table said "+ our store admission" without saying what came BEFORE
    it, and the user could not tell that T54 and T62 have DIFFERENT controls: T54 adds admission on top of the
    wait rule, T62 adds it to plain LMCache with no fetch rule at all. Reading the banners means the table cannot
    disagree with the arms.
    """
    p = os.path.join(_REPO, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    txt = open(p, errors="replace").read()
    def mx(k):
        v = [int(x) for x in re.findall(r"\b%s=(\d+)" % k, txt)]
        return max(v) if v else 0
    dfr, ftc = mx("wait_defer"), mx("wait_fetch")
    off, dec = mx("admit_offers"), mx("admit_declined")
    return {
        "fetch_rule": "LMCACHE WAIT RULE ACTIVE" in txt,
        "admission": "LMCACHE STORE ADMISSION ACTIVE" in txt,
        "declined_share": (dfr / (dfr + ftc)) if (dfr + ftc) else None,
        "stores_declined_share": (dec / off) if off else None,
    }


def device(arm):
    p = os.path.join(_REPO, "logs", f"device_reads_{arm}.json")
    if not os.path.exists(p):
        return None, None
    d = json.load(open(p))
    return d["bytes_read"] / 1e9, d["bytes_written"] / 1e9


def q(vals, p):
    v = sorted(vals)
    return v[min(int(p * len(v)), len(v) - 1)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", default=None)
    a = ap.parse_args(argv)
    out = []
    W = out.append
    W("# LMCache on our SSD tier — TTFT by experiment")
    W("")
    W("All arms: LMCache 0.5.4, Crucial, `PYTHONHASHSEED=0`, 1,000 requests per arm, all arms of a set in the")
    W("same session. TTFT in milliseconds. **Δ vs control** is the paired mean difference on the common request")
    W("indices, + meaning the arm is SLOWER than its set's control.")
    W("")
    for exp, title, model, disk, note, arms in SETS:
        ctrl = arms[0][0]
        C = ttfts(ctrl)
        if not C:
            continue
        W(f"## {exp} — {title}")
        W(f"*{model}, LMCache disk {disk}. {note}*")
        W("")
        W("| arm | fetch rule | store admission | n | mean | p50 | p90 | p95 | p99 | "
          "read GB | wrote GB | Δ vs control |")
        W("|---|:--:|:--:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for arm, label in arms:
            T = ttfts(arm)
            if not T:
                W(f"| {label} | | | — | *arm missing* | | | | | | | |")
                continue
            v = [x * 1000 for x in T.values()]
            h = hits(arm)
            if arm == ctrl:
                d = "— **this is the baseline**"
            else:
                common = sorted(set(C) & set(T))
                diff = [(T[i] - C[i]) * 1000 for i in common]
                m = st.mean(diff)
                se = st.stdev(diff) / math.sqrt(len(diff)) if len(diff) > 1 else float("nan")
                d = f"**{m:+,.0f} ± {se:,.0f}**"
            cf = config(arm) or {}
            fr = "no"
            if cf.get("fetch_rule"):
                sh = cf.get("declined_share")
                fr = f"**yes** ({sh:.0%} declined)" if sh is not None else "**yes**"
            ad = "no"
            if cf.get("admission"):
                sh = cf.get("stores_declined_share")
                ad = f"**yes** ({sh:.0%} declined)" if sh is not None else "**yes**"
            rd, wr = device(arm)
            W(f"| {label} | {fr} | {ad} | {len(v):,} | {st.mean(v):,.0f} | {q(v,.50):,.0f} | {q(v,.90):,.0f} | "
              f"{q(v,.95):,.0f} | {q(v,.99):,.0f} | "
              f"{'—' if rd is None else f'{rd:,.0f}'} | {'—' if wr is None else f'{wr:,.0f}'} | {d} |")
        W("")
    W("## Arms deliberately excluded")
    W("")
    W("| arms | why they cannot be shown |")
    W("|---|---|")
    for arms, why in VOID:
        W(f"| `{arms}` | {why} |")
    W("")
    text = "\n".join(out)
    print(text)
    if a.md:
        os.makedirs(os.path.dirname(a.md), exist_ok=True)
        open(a.md, "w").write(text + "\n")
        print(f"\nwrote {a.md}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
