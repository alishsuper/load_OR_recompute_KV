#!/usr/bin/env python3
"""T114's table: the five terms against load, and the four registered predictions (2026-09-22).

Reads only what the arms themselves recorded -- the client's banked rows, vLLM's `/metrics` snapshot, LMCache's per-request line,
and the hook's stats lines -- and prints the registration before any number.

    tools/t114_analysis.py lm_g1l --phase llama

The 2x2 is (schedule, B): s8b4 is the anchor (8 offered, 4 running -- every banked LMCache arm's configuration since T44), s8b8
holds the offered load and lets everything run, s32b4 raises the offered load at the same B, s32b8 raises both. Comparing along
one axis at a time is what separates the wait for a slot from the sharing of a step; varying only one, as the T123 pilot did,
cannot.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
from prefill_under_load import DEFAULT_C_US, prefilled_tokens  # noqa: E402
from t123_analysis import hist_quantile, parse_prom_histograms  # noqa: E402

CELLS = ("s8b4", "s8b8", "s32b4", "s32b8")
OFFERED = {"s8b4": "8 offered / B=4", "s8b8": "8 offered / B=8", "s32b4": "32 offered / B=4", "s32b8": "32 offered / B=8"}
ANCHOR = {"llama": "lm_k1l_cpuonly", "qwen": "lm_qn1_cpuonly"}
BAND_MS = 300.0
DEC_BAR_MS = 10.0
REGISTRATION = """(T114) THE GPU-LOAD SWEEP -- five terms against load, no SSD in the path, nothing of ours deciding anything.
  VALID iff every arm banks PASS with hit tokens > 0, the timer counters move on every timed arm, the ttft feed joins 1:1 to the
  client's rows, and the anchor (s8b4) lands within +/- %.0f ms of the banked cpu-only arm.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) p rises with B at fixed offered load: p(s8b8) > p(s8b4).
    (b) p does NOT rise further when only the offered load rises: p(s32b4) ~ p(s8b4); the extra load becomes W, not prefill.
    (c) t_dec (the scheduler's lookup round trip) grows with load AND stays under %.0f ms everywhere -- the bar the method needs.
    (d) the timers cost less than the pairing band: |s8b4 - s8b4_notimers| <= %.0f ms.""" % (BAND_MS, DEC_BAR_MS, BAND_MS)


def counter(text, name):
    v = [int(m.group(1)) for m in re.finditer(rf"\b{name}=(\d+)", text)]
    return max(v) if v else 0


def read(arm, c_us):
    r = {"arm": arm}
    p = os.path.join(REPO, "results", "prefetch_ceiling", arm + ".json")
    if os.path.exists(p):
        with open(p) as fh:
            r["summary"] = json.load(fh)["summary"]
    pm = os.path.join(REPO, "logs", f"metrics_{arm}.prom")
    if os.path.exists(pm):
        with open(pm, errors="replace") as fh:
            r["hists"] = parse_prom_histograms(fh.read())
    sl = os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")
    if os.path.exists(sl):
        with open(sl, errors="replace") as fh:
            t = fh.read()
        r["lookups"] = counter(t, "term_lookup_calls")
        r["lookup_us"] = counter(t, "term_lookup_us")
        r["lookup_max_us"] = counter(t, "term_lookup_us_max")
        r["cpu_s"] = counter(t, "proc_cpu_s")
        r["load_disk"] = counter(t, "term_load_disk")
        r["load_cpu"] = counter(t, "term_load_cpu_only")
        r["timed"] = "TERM TIMERS ACTIVE" in t
        r["inert"] = "TERM TIMERS INERT" in t
    toks, hit, n, why = prefilled_tokens(arm)
    r["prefilled"] = toks
    if r.get("hists", {}).get("prefill") and toks:
        pre = r["hists"]["prefill"]
        r["p_exp_us"] = 1e6 * (pre["sum"] / pre["count"]) / toks
        r["p_exp_p95_us"] = 1e6 * hist_quantile(pre, 0.95) / toks
        r["over_constant"] = r["p_exp_us"] / c_us
    feed = os.path.join(REPO, "logs", f"ttft_feed_{arm}.jsonl")
    r["feed_rows"] = sum(1 for _ in open(feed)) if os.path.exists(feed) else 0
    return r


def judge(rows, notimers, phase):
    out = []
    p = {c: rows[c].get("p_exp_us") for c in CELLS}
    if p["s8b4"] and p["s8b8"]:
        d = p["s8b8"] - p["s8b4"]
        out.append(("a", "MET" if d > 0 else "NOT MET", f"p {p['s8b4']:.0f} -> {p['s8b8']:.0f} us when B goes 4 -> 8 at the same offered load ({d:+.0f})"))
    else:
        out.append(("a", "NOT MEASURABLE", "s8b4 or s8b8 has no prefill histogram"))
    if p["s8b4"] and p["s32b4"]:
        d = p["s32b4"] - p["s8b4"]
        out.append(("b", "MET" if abs(d) <= 0.1 * p["s8b4"] else "NOT MET",
                    f"p {p['s8b4']:.0f} -> {p['s32b4']:.0f} us when the offered load goes 8 -> 32 at B=4 ({d:+.0f}, bar +/-10 %)"))
    else:
        out.append(("b", "NOT MEASURABLE", "s8b4 or s32b4 has no prefill histogram"))
    dec = {c: (rows[c]["lookup_us"] / rows[c]["lookups"] / 1000.0) for c in CELLS
           if rows[c].get("lookups") and rows[c].get("lookup_us")}
    if len(dec) >= 2:
        worst = max(dec.values())
        grows = dec.get("s32b8", 0) > dec.get("s8b4", 0)
        out.append(("c", "MET" if (worst < DEC_BAR_MS and grows) else ("PARTLY" if worst < DEC_BAR_MS else "NOT MET"),
                    "t_dec " + ", ".join(f"{c} {dec[c]:.2f} ms" for c in CELLS if c in dec)
                    + f"; worst {worst:.2f} ms against a {DEC_BAR_MS:.0f} ms bar"
                    + ("" if grows else " -- and it did NOT grow with load, which is itself a finding")))
    else:
        out.append(("c", "NOT MEASURABLE", "fewer than two arms timed their lookups"))
    if notimers and notimers.get("summary") and rows["s8b4"].get("summary"):
        d = (rows["s8b4"]["summary"]["ttft_mean"] - notimers["summary"]["ttft_mean"]) * 1000
        out.append(("d", "MET" if abs(d) <= BAND_MS else "NOT MET",
                    f"timers on minus off = {d:+.0f} ms against a +/-{BAND_MS:.0f} ms band"))
    else:
        out.append(("d", "NOT MEASURABLE", "the timers-off repeat of the anchor is not banked (llama only, by design)"))
    return out


def anchor_line(rows, phase):
    a = rows["s8b4"].get("summary")
    if not a:
        return "anchor: INVALID -- s8b4 is not banked"
    p = os.path.join(REPO, "results", "prefetch_ceiling", ANCHOR[phase] + ".json")
    if not os.path.exists(p):
        return f"anchor: not checked -- {ANCHOR[phase]} is absent"
    with open(p) as fh:
        b = json.load(fh)["summary"]["ttft_mean"] * 1000
    m = a["ttft_mean"] * 1000
    return (f"anchor: {'VALID' if abs(m - b) <= BAND_MS else 'INVALID'} -- s8b4 {m:,.0f} ms vs {ANCHOR[phase]} {b:,.0f} "
            f"({m - b:+,.0f}; band +/-{BAND_MS:.0f})")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix"); ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    a = ap.parse_args(argv)
    c_us = DEFAULT_C_US[a.phase]
    print(REGISTRATION)
    rows = {c: read(f"{a.prefix}_{c}", c_us) for c in CELLS}
    notimers = read(f"{a.prefix}_s8b4_notimers", c_us) if a.phase == "llama" else None

    print(f"\n{a.phase}: five terms against load (CPU tier only; the constant the rule prices with is {c_us:.0f} us/token)\n")
    print(f"  {'cell':9s} {'what':17s} {'n':>5} {'TTFT':>7} {'P95':>7} {'queue':>7} {'prefill':>8} {'p_exp':>8} {'vs const':>9} {'t_dec':>8} {'CPU s':>7}")
    for c in CELLS:
        r = rows[c]
        s = r.get("summary")
        if not s:
            print(f"  {c:9s} {OFFERED[c]:17s} -- not banked --"); continue
        h = r.get("hists", {})
        q = (h["queue"]["sum"] / h["queue"]["count"] * 1000) if h.get("queue") else float("nan")
        pf = (h["prefill"]["sum"] / h["prefill"]["count"] * 1000) if h.get("prefill") else float("nan")
        dec = (r["lookup_us"] / r["lookups"] / 1000.0) if r.get("lookups") else float("nan")
        print(f"  {c:9s} {OFFERED[c]:17s} {s['n_ok']:>5} {s['ttft_mean']*1000:>7,.0f} {s['ttft_p95']*1000:>7,.0f} "
              f"{q:>7,.0f} {pf:>8,.0f} {r.get('p_exp_us', float('nan')):>7.0f}us {r.get('over_constant', float('nan')):>8.2f}x "
              f"{dec:>7.2f}ms {r.get('cpu_s', 0):>7}")
    if notimers and notimers.get("summary"):
        s = notimers["summary"]
        print(f"  {'(off)':9s} {'timers off, anchor':17s} {s['n_ok']:>5} {s['ttft_mean']*1000:>7,.0f} {s['ttft_p95']*1000:>7,.0f}")

    print("\n" + anchor_line(rows, a.phase))
    for c in CELLS:
        r = rows[c]
        if r.get("summary") and not r.get("timed"):
            print(f"  INVALID: {r['arm']} carries no TERM TIMERS banner")
        if r.get("inert"):
            print(f"  INVALID: {r['arm']} says TERM TIMERS INERT")
        if r.get("summary") and r.get("feed_rows", 0) < 0.95 * r["summary"]["n_ok"]:
            print(f"  WARN: {r['arm']} fed back {r['feed_rows']} ids for {r['summary']['n_ok']} rows -- the per-request join is degenerate (T89)")
    for letter, verdict, detail in judge(rows, notimers, a.phase):
        print(f"  prediction ({letter}): {verdict} -- {detail}")
    print(f"\ncells banked: {sum(1 for c in CELLS if rows[c].get('summary'))} of {len(CELLS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
