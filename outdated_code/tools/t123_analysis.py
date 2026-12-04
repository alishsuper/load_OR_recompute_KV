#!/usr/bin/env python3
"""T123 (2026-09-22): the GPU-load pilot's table -- four of the five terms against offered load, from what the arms already log.

    tools/t123_analysis.py lm_p1lm4 --concs "1 4 8 16" --mns 4 --phase llama

Per level (one arm = one client concurrency, LMCache CPU tier only, no SSD, no rule of ours):
  * TTFT from the client's banked result (mean / P50 / P95 / P99) -- the professors' "worst or average" needs both;
  * the CPU-memory level's whole-load time from LMCache's own "Retrieved ... cost ... ms" lines, per hit length (mean / P50 / P90
    / P99) beside that length's recompute time at the CONSTANT prefill cost the rule uses today (the constant is exactly what Q3
    questions, so it is printed as "recompute at c_us", never as "the recompute time");
  * vLLM's own request_queue_time_seconds (the wait for a slot, W), request_prefill_time_seconds (T_rec as the engine spent it)
    and time_to_first_token_seconds histograms from the /metrics page the runner scrapes before teardown (logs/metrics_<arm>.prom):
    mean = sum / count, quantiles interpolated inside Prometheus buckets (an upper bound within the bucket, said so).

Printed BEFORE any number: the registration (data/task_queue.json T123) and the three predictions, then their verdicts. Known
limit stated before the run: on Llama-2 the banked 16 GB CPU tier holds ~32K tokens (under ten documents), so it serves no
loads (lm_k1l_cpuonly: 0 "Retrieved" lines) -- the CPU-level term is measured on Qwen (228-230 loads per 1,000 requests at
16 GB) and reported as NOT MEASURABLE on Llama at this tier size, which is itself a finding for the five-term model.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
from wait_arm_trace import load_times  # noqa: E402

PREFILL_US = {"llama": 300.0, "qwen": 240.0}           # the runner's constants (scripts/t108_length_threshold.sh), by phase
ANCHOR = {"llama": "lm_k1l_cpuonly", "qwen": "lm_qn1_cpuonly"}   # the latest banked cpu-only arm at conc 8 / max-num-seqs 4
ANCHOR_BAND_MS = 300.0                                   # T88's reconcile band between sessions of one configuration
HISTS = (("queue", "vllm:request_queue_time_seconds"), ("prefill", "vllm:request_prefill_time_seconds"),
         ("ttft", "vllm:time_to_first_token_seconds"))
REGISTRATION = """(T123) PILOT OF THE GPU-LOAD SWEEP: LMCache CPU tier only (no SSD in the path), one model, one max-num-seqs, client
  concurrency levels in ONE session; nothing of ours decides anything. VALID if every arm banks PASS with hit tokens > 0 and, at
  max-num-seqs 4, the concurrency-8 arm lands within +/- %d ms of the banked cpu-only anchor; INVALID otherwise.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) mean TTFT rises MORE than linearly with concurrency: the slope from 8 to 16 exceeds the slope from 4 to 8;
    (b) the CPU-memory load time of a one-document hit at least DOUBLES from concurrency 1 to 16 (Qwen; on Llama-2 the 16 GB
        tier serves no loads, stated before the run);
    (c) that load time stays UNDER the recompute time at the constant prefill cost, at every level.""" % ANCHOR_BAND_MS


def quantile(xs, q):
    xs = sorted(xs); i = max(0, min(len(xs) - 1, int(round(q * (len(xs) - 1)))))
    return xs[i]


def parse_prom_histograms(text):
    """{name: {"buckets": [(le, cumulative count)], "sum": s, "count": n}} for the histograms in HISTS, summed over label sets."""
    out = {}
    for key, name in HISTS:
        buckets = {}; tot_sum = 0.0; tot_n = 0.0
        for line in text.splitlines():
            if not line.startswith(name):
                continue
            metric, _, value = line.rpartition(" ")
            try:
                v = float(value)
            except ValueError:
                continue
            if metric.startswith(name + "_bucket"):
                m = re.search(r'le="([^"]+)"', metric)
                if m:
                    le = float("inf") if m.group(1) == "+Inf" else float(m.group(1))
                    buckets[le] = buckets.get(le, 0.0) + v
            elif metric.startswith(name + "_sum"):
                tot_sum += v
            elif metric.startswith(name + "_count"):
                tot_n += v
        if tot_n > 0:
            out[key] = {"buckets": sorted(buckets.items()), "sum": tot_sum, "count": tot_n}
    return out


def hist_quantile(h, q):
    """The upper edge of the bucket in which the q-quantile falls, linearly interpolated inside it (an upper bound at +Inf)."""
    target = q * h["count"]; prev_le, prev_n = 0.0, 0.0
    for le, n in h["buckets"]:
        if n >= target:
            if le == float("inf"):
                return prev_le
            frac = (target - prev_n) / (n - prev_n) if n > prev_n else 1.0
            return prev_le + frac * (le - prev_le)
        prev_le, prev_n = le, n
    return prev_le


def read_arm(arm):
    """Everything one arm logged: the client's summary, LMCache's load times, vLLM's histograms. Missing pieces are None."""
    r = {"arm": arm, "summary": None, "loads": None, "hists": None}
    p = os.path.join(REPO, "results", "prefetch_ceiling", arm + ".json")
    if os.path.exists(p):
        r["summary"] = json.load(open(p))["summary"]
    sl = os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")
    if os.path.exists(sl):
        r["loads"] = load_times(open(sl, errors="replace").read())
    pm = os.path.join(REPO, "logs", f"metrics_{arm}.prom")
    if os.path.exists(pm):
        r["hists"] = parse_prom_histograms(open(pm, errors="replace").read())
    return r


def one_doc_loads(loads):
    """The load times (ms) of the shortest hit length that has at least 20 loads -- the one-document hit on both workloads."""
    if not loads:
        return None, None
    for tok in sorted(loads):
        if len(loads[tok]["ms"]) >= 20:
            return tok, loads[tok]["ms"]
    return None, None


def predictions(rows, phase):
    """[(letter, verdict, detail)] over the per-level rows; a prediction that cannot be judged says NOT MEASURABLE."""
    by = {r["conc"]: r for r in rows}
    out = []
    mean = {c: by[c]["summary"]["ttft_mean"] * 1000 for c in by if by[c]["summary"]}
    if all(c in mean for c in (4, 8, 16)):
        s_hi = (mean[16] - mean[8]) / 8; s_lo = (mean[8] - mean[4]) / 4
        out.append(("a", "MET" if s_hi > s_lo else "NOT MET",
                    f"mean TTFT slope 8->16 {s_hi:+.0f} ms per unit of concurrency vs 4->8 {s_lo:+.0f}"))
    else:
        out.append(("a", "NOT MEASURABLE", "levels 4, 8 and 16 are not all banked"))
    lo, hi = by.get(1), by.get(16)
    t1, m1 = one_doc_loads(lo["loads"]) if lo else (None, None)
    t16, m16 = one_doc_loads(hi["loads"]) if hi else (None, None)
    if m1 and m16:
        r = st.median(m16) / st.median(m1) if st.median(m1) > 0 else float("inf")
        out.append(("b", "MET" if r >= 2.0 else "NOT MET", f"median one-document load {st.median(m1):.1f} -> {st.median(m16):.1f} ms ({r:.2f}x)"))
    else:
        out.append(("b", "NOT MEASURABLE", "the CPU tier served fewer than 20 one-document loads at concurrency 1 or 16"
                    + (" -- on Llama-2 the 16 GB tier holds ~32K tokens and serves none, as stated before the run" if phase == "llama" else "")))
    worst = None; measured = 0
    for r in rows:
        tok, ms = one_doc_loads(r["loads"])
        if ms:
            measured += 1; rec = tok * PREFILL_US[phase] / 1000.0; ratio = st.mean(ms) / rec
            worst = ratio if worst is None or ratio > worst else worst
    if measured:
        out.append(("c", "MET" if worst < 1.0 else "NOT MET", f"worst level: mean one-document load = {worst:.2f}x its recompute at {PREFILL_US[phase]:.0f} us/token, over {measured} level(s)"))
    else:
        out.append(("c", "NOT MEASURABLE", "no level served 20 one-document loads"))
    return out


def anchor_check(rows, phase, mns):
    if mns != 4:
        return "anchor: n/a (max-num-seqs %d is not the banked configuration; the anchor is judged at 4 only)" % mns
    r = next((x for x in rows if x["conc"] == 8), None)
    if not r or not r["summary"]:
        return "anchor: INVALID -- the concurrency-8 arm is not banked"
    p = os.path.join(REPO, "results", "prefetch_ceiling", ANCHOR[phase] + ".json")
    if not os.path.exists(p):
        return f"anchor: not checked -- {ANCHOR[phase]} is not in results/"
    a = json.load(open(p))["summary"]["ttft_mean"] * 1000; m = r["summary"]["ttft_mean"] * 1000
    ok = abs(m - a) <= ANCHOR_BAND_MS
    return f"anchor: {'VALID' if ok else 'INVALID'} -- conc 8 here {m:,.0f} ms vs {ANCHOR[phase]} {a:,.0f} ms ({m - a:+,.0f}; band +/- {ANCHOR_BAND_MS:.0f})"


def table(rows, phase):
    lines = ["  conc  n_ok   TTFT mean    P50    P95    P99 |  W queue mean  P50  P95 | prefill mean  P50  P95 | CPU-level one-doc loads: n  mean  P50  P90  P99 (ms)  recompute@c"]
    for r in rows:
        s = r["summary"]
        if not s:
            lines.append(f"  {r['conc']:>4}  -- not banked --"); continue
        t = f"  {r['conc']:>4}  {s['n_ok']:>4}  {s['ttft_mean']*1000:>9,.0f}  {s['ttft_p50']*1000:>6,.0f} {s['ttft_p95']*1000:>6,.0f} {s['ttft_p99']*1000:>6,.0f} |"
        h = r["hists"] or {}
        for key in ("queue", "prefill"):
            if key in h:
                hh = h[key]; t += f"  {hh['sum']/hh['count']*1000:>7,.0f} {hist_quantile(hh, .5)*1000:>6,.0f} {hist_quantile(hh, .95)*1000:>6,.0f} |"
            else:
                t += "       (no /metrics)   |"
        tok, ms = one_doc_loads(r["loads"])
        if ms:
            t += f"  {tok} tok: {len(ms):>4} {st.mean(ms):>6,.0f} {st.median(ms):>6,.0f} {quantile(ms,.9):>6,.0f} {quantile(ms,.99):>6,.0f}  {tok*PREFILL_US[phase]/1000:,.0f}"
        else:
            t += "  no one-document loads served from CPU memory"
        lines.append(t)
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix"); ap.add_argument("--concs", default="1 4 8 16"); ap.add_argument("--mns", type=int, default=4)
    ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    a = ap.parse_args(argv)
    concs = [int(c) for c in a.concs.split()]
    print(REGISTRATION)
    rows = []
    for c in concs:
        r = read_arm(f"{a.prefix}_c{c}"); r["conc"] = c; rows.append(r)
    print(f"\n{a.phase}, max-num-seqs {a.mns}, LMCache CPU tier only; quantiles from vLLM's histograms are interpolated bucket upper bounds.")
    print(table(rows, a.phase))
    print("\n" + anchor_check(rows, a.phase, a.mns))
    for letter, verdict, detail in predictions(rows, a.phase):
        print(f"  prediction ({letter}): {verdict} -- {detail}")
    banked = sum(1 for r in rows if r["summary"])
    print(f"\nlevels banked: {banked} of {len(concs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
