#!/usr/bin/env python3
"""The five terms of the TTFT model, estimated from banked arms: per model and state, the per-request distribution of each term.

    tools/five_terms.py              (every group below; prints median / P90 / max per term)

Written 2026-10-07 for the 10-09 meeting (the user: the professors want "the estimation of each of those five values");
the reading is results/notes/five_terms_estimates_2026-10-07.md.

  T_rec  the recompute price per token the engine read for each request (RLKV-DEC p_us: rlkv_sched_rule._p_observe, T114's
         definition, an EMA of per-request samples)
  T_SSD  LMCache's own retrieve cost per token on loaded hits with no CPU part (the slower rank's line), joined by request id
  T_CPU  the same on loaded hits with no SSD part -- REPORTED, NOT VALID: LMCache's clock stops before the async copy ends, and the
         values read below the link's floor (the note says so)
  T_GPU  not timed: the share of lookups with GPU-resident tokens
  t_dec  the rule's lookup round trip + arithmetic per request (RLKV-DEC rtt_us + rule_us), and LMCache's own lookup timer
         (term_lookup_us / term_lookup_calls, the largest over processes) in arms without the rule
"""
from __future__ import annotations

import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t143_analysis as D  # noqa: E402  (LMCache's Retrieved lines, joined by request id; T143's cells)
import effect_gate as E    # noqa: E402  (_max_counter)

DEC = re.compile(r"RLKV-DEC req=\S*?(rlkv\d{6})\S* L=(\d+) gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) .*?class=(\w+) tie=[01] "
                 r".*?rtt_us=(\d+) rule_us=(\d+)")
LOADED = {"coin_load", "all", "cpu"}


def quantile(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None


def decisions(text):
    """{rid: {L, gpu, hits, hC, hS, p, cls, rtt, rule}} -- the first decision line per request."""
    out = {}
    for m in DEC.finditer(text):
        out.setdefault(m.group(1), dict(L=int(m.group(2)), gpu=int(m.group(3)), hits=int(m.group(4)), hC=int(m.group(5)),
                                        hS=int(m.group(6)), p=int(m.group(7)), cls=m.group(8), rtt=int(m.group(9)), rule=int(m.group(10))))
    return out


def per_token_costs(decs, ret, tier):
    """us per token of LMCache's retrieve on loaded hits served by one tier only ('ssd': no CPU part; 'cpu': no SSD part)."""
    want = (lambda d: d["hC"] == 0 and d["hS"] > 0) if tier == "ssd" else (lambda d: d["hS"] == 0 and d["hC"] > 0)
    return [1000.0 * ret[r][1] / ret[r][2] for r, d in decs.items() if d["cls"] in LOADED and want(d) and r in ret and ret[r][2]]


def read(arm, root=None):
    root = root or REPO
    p = os.path.join(root, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    with open(p, errors="replace") as fh:
        text = fh.read()
    decs = decisions(text)
    ret = D.retrieved(arm, root)
    lc, lu, lx = (E._max_counter(text, k) or 0 for k in ("term_lookup_calls", "term_lookup_us", "term_lookup_us_max"))
    share = None
    try:
        with open(os.path.join(root, "logs", f"device_reads_{arm}.json")) as fh:
            dev = json.load(fh)["bytes_read"]
        ssd = sum(ret[r][0] * d["hS"] / (d["hS"] + d["hC"]) for r, d in decs.items() if d["cls"] in LOADED and d["hS"] > 0 and r in ret)
        share = dev / ssd if ssd else None
    except (OSError, KeyError, ValueError):
        pass
    n_ok = None
    try:
        with open(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")) as fh:
            n_ok = json.load(fh)["summary"]["n_ok"]
    except (OSError, KeyError, ValueError):
        pass
    return dict(arm=arm, decs=decs, n_ok=n_ok, ssd=per_token_costs(decs, ret, "ssd"), cpu=per_token_costs(decs, ret, "cpu"),
                p=[d["p"] for d in decs.values()], tdec=[(d["rtt"] + d["rule"]) / 1000.0 for d in decs.values()],
                gpu=[d["gpu"] for d in decs.values()], lookup=(lc, lu / lc / 1000.0 if lc else None, lx / 1000.0), share=share)


def fmt(v, nd=0):
    """mean / median / P90 / P99 / max: the 09-21 meeting asked "worst or average" -- both are printed."""
    if not v:
        return "-"
    f = "{:,.%df}" % nd
    return (f"mean {f.format(st.mean(v))}  median {f.format(st.median(v))}  P90 {f.format(quantile(v, 0.9))}  "
            f"P99 {f.format(quantile(v, 0.99))}  max {f.format(max(v))} (n={len(v)})")


def hit_rate(decs, n_requests):
    """(share of requests with a cached prefix beyond the GPU, and of those the shares with an SSD / CPU / GPU part) -- the hit
    rate the 09-30 minutes put in the cost analysis. None without requests or decisions."""
    if not n_requests or not decs:
        return None
    d = list(decs.values())
    k = len(d)
    return k / n_requests, sum(1 for x in d if x["hS"] > 0) / k, sum(1 for x in d if x["hC"] > 0) / k, sum(1 for x in d if x["gpu"] > 0) / k


GROUPS = [
    ("Llama-2", "idle: one in flight, 15 s apart, long hits, evicted (T145)", ["lm_n1l_s0b4", "lm_n2l_s0b4"]),
    ("Llama-2", "light: one in flight, 8 s apart, long hits, evicted (T144)", ["lm_m1l_s1b4", "lm_m2l_s1b4"]),
    ("Llama-2", "light: short hits, evicted (T144)", ["lm_m1s_s1b4", "lm_m2s_s1b4"]),
    ("Llama-2", "anchor: up to 8, long hits, evicted (T144 control)", ["lm_m1l_s8b4", "lm_m2l_s8b4"]),
    ("Llama-2", "anchor: the rule (T146, page cache on)", [f"lm_w{k}lz_s8b4" for k in (1, 2, 3, 4)]),
    ("Llama-2", "deep waiting: up to 32, coin (T136, page cache on)", ["lm_c1l_s32b4", "lm_c2l_s32b4"]),
    ("Llama-2", "deep waiting: the rule (T146, page cache on)", [f"lm_w{k}lz_s32b4" for k in (1, 2, 3, 4)]),
    ("Llama-2", "never-load, anchor (T146): LMCache's own lookup only", [f"lm_w{k}ln_s8b4" for k in (1, 2, 3, 4)]),
    ("Llama-2", "never-load, deep (T146): LMCache's own lookup only", [f"lm_w{k}ln_s32b4" for k in (1, 2, 3, 4)]),
    ("Qwen2.5", "anchor: coin, evicted (T143)", [c[0] for p in ("lm_k1", "lm_k2") for c in D.cells(p) if c[3] == "s8"]),
    ("Qwen2.5", "deep waiting: coin, evicted (T143)", [c[0] for p in ("lm_k1", "lm_k2") for c in D.cells(p) if c[3] == "s32"]),
    ("Qwen2.5", "anchor: the rule (T146)", [f"lm_w{k}qz_s8b4" for k in (1, 2, 3, 4)]),
    ("Qwen2.5", "deep waiting: the rule (T146)", [f"lm_w{k}qz_s32b4" for k in (1, 2, 3, 4)]),
    ("Qwen2.5", "never-load, anchor (T146): LMCache's own lookup only", [f"lm_w{k}qn_s8b4" for k in (1, 2, 3, 4)]),
    ("Llama-3", "anchor: coin (T142, page cache on)", [f"lm_j{k}{l}_s8b{b}" for k in (1, 2) for l in ("s", "l") for b in (4, 8)]),
    ("Llama-3", "deep waiting: coin (T142, page cache on)", [f"lm_j{k}{l}_s32b{b}" for k in (1, 2) for l in ("s", "l") for b in (4, 8)]),
]


def main(root=None, out=print):
    for model, state, arms in GROUPS:
        rs = [r for r in (read(a, root) for a in arms) if r]
        if not rs:
            out(f"\n## {model} | {state}: no arm on disk"); continue
        cat = lambda k: [x for r in rs for x in r[k]]   # noqa: E731
        out(f"\n## {model} | {state}  [{', '.join(r['arm'] for r in rs)}]")
        out(f"  T_rec  price per token, us (median / P90 / max):   {fmt(cat('p'))}")
        out(f"  T_SSD  pure-SSD loads, us/token:                   {fmt(cat('ssd'))}   device share "
            + ", ".join("-" if r["share"] is None else f"{r['share']:.2f}" for r in rs))
        out(f"  T_CPU  pure-CPU loads, LMCache's timer (NOT VALID): {fmt(cat('cpu'), 1)}")
        out(f"  t_dec  the rule's round trip + arithmetic, ms:     {fmt(cat('tdec'), 2)}")
        lk = [r["lookup"] for r in rs if r["lookup"][0]]
        out("  t_dec  LMCache's lookup timer, ms:                 " + ("; ".join(f"mean {m:.2f} max {x:.2f} over {c:,}" for c, m, x in lk) if lk else "-"))
        g = cat("gpu")
        out("  T_GPU  lookups with GPU-resident tokens:           " + (f"{sum(1 for x in g if x > 0) / len(g):.0%}" if g else "-"))
        hr = hit_rate({f"{r['arm']}:{k}": v for r in rs for k, v in r["decs"].items()}, sum(r["n_ok"] or 0 for r in rs))
        out("  hit    requests with a cached prefix beyond the GPU: " + ("-" if hr is None else
            f"{hr[0]:.0%}; of those with an SSD part {hr[1]:.0%}, a CPU part {hr[2]:.0%}, a GPU part {hr[3]:.0%}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
