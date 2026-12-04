#!/usr/bin/env python3
"""T115 -- the SSD term under the same loads: read the six arms and print the SSD column of the five-term table.

    tools/t115_analysis.py lm_s1 --phase llama          (the runner calls this at the end of each session)
    tools/t115_analysis.py lm_s1 --phase qwen

WHAT IT READS PER ARM, and from where -- every number traces to a file the arm wrote, none is typed here:
  * results/prefetch_ceiling/<arm>.json         the client's summary: TTFT mean / P50 / P95, n_ok, provenance
  * logs/metrics_<arm>.prom                      vLLM's own histograms: request_queue_time (W) and request_prefill_time (T_rec)
  * logs/serve_lmcache_<arm>.log                 LMCache's own "Retrieved N out of M ... cost X ms" lines: the WHOLE-LOAD time of
                                                 every load, per hit length (tools/wait_arm_trace.load_times, the tool T108/T110
                                                 read their arms with); our term counters (t_dec, the level stamp); the wait
                                                 rule's counters; the config dump's min_retrieve_tokens; Errno 28 lines
  * logs/device_reads_<arm>.json                 block-layer bytes the tier device actually read during the arm
  * logs/ttft_feed_<arm>.jsonl                   the per-request join (T89: without it a join degenerates silently)

WHAT THE SSD TERM IS HERE, stated before any number. The whole-load time of a hit LMCache served with the disk on -- from the
lookup's answer to the last byte in the GPU -- as LMCache itself timed it. On Llama-2 every load is a disk load by construction
(the 16 GB CPU tier holds ~32K tokens and served none in the pilot and in T114: zero Retrieved lines on a hitting CPU-tier arm),
so the Llama column is TYPED. On Qwen the loads are a blend of disk and DRAM hits (T112: 577 disk / 188 no-disk, ~3:1), and only
the arm that carries the gate (the rule arm) can count them by level; the shipped arm's column is a BLEND and is labelled so.

WHAT IT CANNOT MEASURE, said in the output rather than hidden (found 09-23 afternoon, reading the hook before writing this):
  * the wall SPLIT of a load (disk read / queued inside LMCache / copy to GPU) -- the hook keeps an EMA and the LAST wall, not a
    line per load, so no per-load split exists on any arm banked today. It is T117's scope (per-lookup, per-load logging).
  * the CPU column -- T113 wrapped LocalCPUBackend.get_blocking, and 0.5.4 serves reads through batched_get_non_blocking: on
    T114's anchor, 66,560 hit tokens and term_cpu_reads=0. That counter is INERT and is printed as such, never as 0 ms.
  * the level stamp on the K arms and the shipped arms -- it lives in the gate's wrap of the disk backend, so it counts only on
    the rule arms. Their disk share is reported; the others' is "not stamped".

The registration is printed before any number; a prediction that cannot be judged says NOT MEASURABLE and why.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
from prefill_under_load import DEFAULT_C_US, prefilled_from_text   # noqa: E402
from t123_analysis import hist_quantile, parse_prom_histograms  # noqa: E402
from wait_arm_trace import load_times, report as trace_report   # noqa: E402

ROOT = REPO                    # the tests point this at a throwaway tree; the runner never sets it
LOADS = ("s8b4", "s32b4")
LOAD_NAME = {"s8b4": "8 offered / B=4 (the anchor load)", "s32b4": "32 offered / B=4 (deep waiting)"}
FAMILY = {"llama": (("lk", "LMCache's K=4096"), ("lr", "the corrected rule")), "qwen": (("q", "LMCache as shipped"),)}
BAND_MS = 300.0                # the pairing band every T1xx pair is judged in
DEC_BAR_MS = 10.0              # prediction (b): the bar the decision must stay under
TAIL_GROWTH = 0.20             # prediction (a): P90 must grow by more than this share while the median stays within it
MIN_LOADS = 20                 # fewer loads than this and no quantile is quoted (the pilot's rule)

REGISTRATION = """(T115) THE SSD TERM UNDER THE SAME LOADS -- disk on, timers on; Qwen as shipped, and on Llama-2 LMCache's K=4096 beside
  the corrected rule, under the two loads that bracket the banked configuration (stoch_a and stoch_a_w32 at B=4; NOT
  --concurrency, which the pilot showed is not a load axis here). VALID iff every arm banks with hit tokens > 0 and the timers
  active, the ttft feed joins 1:1, no Errno 28 in any serve log and no substrate VOID; INVALID otherwise.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) the SSD term is the term whose TAIL moves with load: the P90 of a whole disk load grows by more than 20 % from the
        anchor load to the deep-waiting load while its median stays within 20 % (T110: median 0.39 s against P90 5.84 s);
    (b) t_dec stays under 10 ms in every arm with the disk on -- the decision must not get slower because the backend is;
    (c) the corrected rule ties or beats K=4096 under BOTH loads (T110: a tie, -90 +/- 91 at the anchor load), and the gap,
        if any, is in the tail (P95), not the median.
  NOT MEASURED HERE, by the instrumentation's own limits: the wall split of a load (disk read / queued / copy to GPU) -- no
  per-load line exists (T117's scope); the CPU column -- T113's wrap target is not 0.5.4's read path (INERT, never 0 ms);
  the level stamp on the K and shipped arms -- it counts only under the gate."""


# ------------------------------------------------------------------------------------------------------- reading one arm
def _counter(text, name):
    v = [int(m.group(1)) for m in re.finditer(rf"\b{re.escape(name)}=(\d+)", text)]
    return max(v) if v else 0


def _prefilled(text):
    """MEAN tokens the engine prefilled per request, as tools/prefill_under_load counts them (declined hits included). 09-23: this
    returned the SUM over requests while p divides a per-request mean by it, so the Llama half's table printed p ~ 1 us/token on
    every arm; the chain log carries that reading, the results note carries the corrected one."""
    mean, _, _ = prefilled_from_text(text)
    return mean


def read_arm(arm, phase):
    r = {"arm": arm, "banked": False}
    p = os.path.join(ROOT, "results", "prefetch_ceiling", arm + ".json")
    if os.path.exists(p):
        with open(p) as fh:
            r["summary"] = json.load(fh)["summary"]
        r["banked"] = bool(r["summary"].get("n_ok"))
    sl = os.path.join(ROOT, "logs", f"serve_lmcache_{arm}.log")
    text = ""
    if os.path.exists(sl):
        with open(sl, errors="replace") as fh:
            text = fh.read()
    r["loads"] = load_times(text) if text else {}
    r["n_loads"] = sum(len(d["ms"]) for d in r["loads"].values())
    r["lookups"] = _counter(text, "term_lookup_calls")
    r["lookup_us"] = _counter(text, "term_lookup_us")
    r["lookup_max_us"] = _counter(text, "term_lookup_us_max")
    r["timed"] = "TERM TIMERS ACTIVE" in text
    r["inert"] = "TERM TIMERS INERT" in text
    r["enospc"] = text.count("Errno 28")
    r["gate_on"] = "LMCACHE WAIT RULE ACTIVE" in text or _counter(text, "wait_decisions") > 0
    r["level"] = {k: _counter(text, "term_load_" + k) for k in ("disk", "cpu_only", "mixed", "empty")}
    r["wait"] = {k: _counter(text, "wait_" + k) for k in ("decisions", "defer", "fetch", "probe", "fin_samples", "fin_priced")}
    m = re.findall(r"'min_retrieve_tokens': (\d+)", text)
    r["min_retrieve"] = max(int(x) for x in m) if m else None
    r["prefilled"] = _prefilled(text)
    pm = os.path.join(ROOT, "logs", f"metrics_{arm}.prom")
    r["hists"] = {}
    if os.path.exists(pm):
        with open(pm, errors="replace") as fh:
            r["hists"] = parse_prom_histograms(fh.read())
    c_us = DEFAULT_C_US[phase]
    pre = r["hists"].get("prefill")
    if pre and pre.get("count") and r["prefilled"]:
        r["p_us"] = 1e6 * (pre["sum"] / pre["count"]) / r["prefilled"]
        r["over_constant"] = r["p_us"] / c_us
    q = r["hists"].get("queue")
    if q and q.get("count"):
        r["w_mean_ms"] = 1e3 * q["sum"] / q["count"]
        r["w_p95_ms"] = 1e3 * hist_quantile(q, 0.95)
    dr = os.path.join(ROOT, "logs", f"device_reads_{arm}.json")
    if os.path.exists(dr):
        with open(dr) as fh:
            r["device_bytes"] = json.load(fh).get("bytes_read")
    feed = os.path.join(ROOT, "logs", f"ttft_feed_{arm}.jsonl")
    # DISTINCT request ids, not rows: a real 1,000-request arm's feed has 1,340 rows because 340 ids are logged twice
    # (T114's anchor, read 09-23); the join degenerates when ids are MISSING, never when one is repeated.
    r["feed_rows"] = 0
    if os.path.exists(feed):
        seen = set()
        with open(feed) as fh:
            for line in fh:
                try:
                    seen.add(json.loads(line)["rid"])
                except (ValueError, KeyError):
                    continue
        r["feed_rows"] = len(seen)
    r["void"] = os.path.exists(os.path.join(ROOT, "logs", f".substrate_void_{arm}"))
    r["trace"] = None
    if r["gate_on"] and text:
        buf = io.StringIO()
        try:
            trace_report(arm, text, out=buf, c_us=c_us)
            r["trace"] = buf.getvalue().splitlines()[0] if buf.getvalue() else None
        except Exception as exc:  # noqa: BLE001 -- a trace that cannot be read is reported, never guessed around
            r["trace"] = f"{arm}: trace failed ({exc!r})"
    return r


def one_doc(loads):
    """(hit tokens, [ms]) of the shortest hit length with at least MIN_LOADS loads -- the one-document hit."""
    for tok in sorted(loads):
        if len(loads[tok]["ms"]) >= MIN_LOADS:
            return tok, loads[tok]["ms"]
    return None, None


def q(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(p * len(s)))]


# ------------------------------------------------------------------------------------------------------ the verdicts
def validity(rows):
    bad = []
    for r in rows.values():
        if not r["banked"]:
            bad.append(f"{r['arm']} not banked")
            continue
        if r["n_loads"] == 0:
            bad.append(f"{r['arm']} served no loads")
        if r["inert"] or not r["timed"]:
            bad.append(f"{r['arm']} timers {'INERT' if r['inert'] else 'absent'}")
        if r["enospc"]:
            bad.append(f"{r['arm']} has {r['enospc']} Errno 28 line(s): the tier filled (09-06)")
        if r["void"]:
            bad.append(f"{r['arm']} VOIDED by substrate")
        n_ok = r["summary"].get("n_ok") or 0
        if r["feed_rows"] and abs(r["feed_rows"] - n_ok) > 0.05 * max(n_ok, 1):
            bad.append(f"{r['arm']} feed has {r['feed_rows']} distinct ids vs n_ok {n_ok}: the join degenerated (T89)")
    return ("VALID", "every arm banked with loads, timers active, feed joined, no Errno 28, no VOID") if not bad \
        else ("INVALID", "; ".join(bad))


def predictions(rows, phase):
    out = []
    # (a) the tail moves, the median does not -- on the arms whose loads are typed disk by construction (llama) or by the gate
    fams = [f for f, _ in FAMILY[phase]]
    judged = []
    for fam in fams:
        lo, hi = rows.get(f"{fam}_s8b4"), rows.get(f"{fam}_s32b4")
        if not (lo and hi and lo["banked"] and hi["banked"]):
            continue
        tl, ml = one_doc(lo["loads"]); th, mh = one_doc(hi["loads"])
        if not (ml and mh) or tl != th:
            continue
        p90_g = q(mh, 0.9) / q(ml, 0.9) - 1 if q(ml, 0.9) else None
        med_g = q(mh, 0.5) / q(ml, 0.5) - 1 if q(ml, 0.5) else None
        if p90_g is None or med_g is None:
            continue
        judged.append((fam, tl, p90_g, med_g, q(ml, 0.5), q(mh, 0.5), q(ml, 0.9), q(mh, 0.9)))
    if not judged:
        out.append(("a", "NOT MEASURABLE", f"no family has >= {MIN_LOADS} loads of the same hit length under both loads"))
    else:
        met = [j for j in judged if j[2] > TAIL_GROWTH and abs(j[3]) <= TAIL_GROWTH]
        detail = "; ".join(f"{f}: {tok} tok, P90 {a90 / 1e3:.2f} -> {b90 / 1e3:.2f} s ({g90:+.0%}), P50 {a50 / 1e3:.2f} -> "
                           f"{b50 / 1e3:.2f} s ({gm:+.0%})" for f, tok, g90, gm, a50, b50, a90, b90 in judged)
        if phase == "qwen":
            detail += "  [Qwen loads are a disk/DRAM blend (T112); read as the blend, not as the SSD alone]"
        out.append(("a", "MET" if met and len(met) == len(judged) else "NOT MET", detail))
    # (b) t_dec under the bar in every arm
    have = [r for r in rows.values() if r["banked"] and r["lookups"]]
    if not have:
        out.append(("b", "NOT MEASURABLE", "no arm carries a timed lookup"))
    else:
        worst = max(r["lookup_max_us"] for r in have) / 1e3
        means = ", ".join(f"{r['arm'].split('_', 1)[1] if '_' in r['arm'] else r['arm']} {r['lookup_us'] / r['lookups'] / 1e3:.2f} ms" for r in have)
        out.append(("b", "MET" if worst < DEC_BAR_MS else "NOT MET", f"means {means}; worst max {worst:.2f} ms against a {DEC_BAR_MS:.0f} ms bar"))
    # (c) the rule against K under both loads, the gap in the tail
    if phase != "llama":
        out.append(("c", "NOT MEASURABLE", "the K-vs-rule pair runs on Llama only; Qwen is LMCache as shipped (T53)"))
    else:
        parts, ok, measurable = [], True, True
        for load in LOADS:
            k, r_ = rows.get(f"lk_{load}"), rows.get(f"lr_{load}")
            if not (k and r_ and k["banked"] and r_["banked"]):
                measurable = False; parts.append(f"{load}: pair not banked"); continue
            if r_["trace"] and ("NEVER-LOAD" in r_["trace"].upper() or "FROZE" in r_["trace"].upper()):
                measurable = False; parts.append(f"{load}: the rule arm's trace says it froze -- not read by its TTFT (T108)"); continue
            dm = (r_["summary"]["ttft_mean"] - k["summary"]["ttft_mean"]) * 1e3
            d50 = (r_["summary"]["ttft_p50"] - k["summary"]["ttft_p50"]) * 1e3
            d95 = (r_["summary"]["ttft_p95"] - k["summary"]["ttft_p95"]) * 1e3
            ok = ok and dm <= BAND_MS
            parts.append(f"{load}: rule - K mean {dm:+,.0f} ms, P50 {d50:+,.0f}, P95 {d95:+,.0f}")
        out.append(("c", "NOT MEASURABLE" if not measurable else ("MET" if ok else "NOT MET"),
                    "; ".join(parts) + (f"  (ties or beats = rule - K <= +{BAND_MS:.0f} ms at both loads)" if measurable else "")))
    return out


# ------------------------------------------------------------------------------------------------------------ the table
def fmt_ms(x):
    return "     --" if x is None else f"{x:7,.0f}"


def table(rows, phase, out):
    print(f"\n{phase}, disk on, timers on; whole-load times are LMCache's own; W and prefill from vLLM's histograms.", file=out)
    print("  arm         family                  load                                n_ok  TTFT mean    P50    P95 |  W mean   P95 | prefill p us/tok  x const |  t_dec mean   max | loads  1-doc tok  n   mean   P50   P90   P99 (s) | disk share | device GB", file=out)
    for fam, fname in FAMILY[phase]:
        for load in LOADS:
            r = rows.get(f"{fam}_{load}")
            tag = f"{fam}_{load}"
            if not r or not r["banked"]:
                print(f"  {tag:11} {fname:23} {LOAD_NAME[load]:35} -- not banked --", file=out); continue
            s = r["summary"]
            tok, ms = one_doc(r["loads"])
            ld = (f"{tok:>9}  {len(ms):>3}  {st.mean(ms) / 1e3:5.2f} {q(ms, .5) / 1e3:5.2f} {q(ms, .9) / 1e3:5.2f} {q(ms, .99) / 1e3:5.2f}"
                  if ms else f"{'(< %d loads of one length)' % MIN_LOADS:>37}")
            lv = r["level"]
            if r["gate_on"] and sum(lv.values()):
                share = f"{lv['disk'] / max(1, lv['disk'] + lv['cpu_only'] + lv['mixed']):.0%} of {lv['disk'] + lv['cpu_only'] + lv['mixed']}"
            elif phase == "llama":
                share = "typed: llama"
            else:
                share = "not stamped"
            dec = f"{r['lookup_us'] / r['lookups'] / 1e3:5.2f} {r['lookup_max_us'] / 1e3:5.2f}" if r["lookups"] else "   --    --"
            dev = f"{r['device_bytes'] / 1e9:6.1f}" if r.get("device_bytes") is not None else "    --"
            p = f"{r['p_us']:7.0f} {r['over_constant']:6.2f}x" if r.get("p_us") else "     --      --"
            print(f"  {tag:11} {fname:23} {LOAD_NAME[load]:35} {s['n_ok']:5} {s['ttft_mean'] * 1e3:9,.0f} {s['ttft_p50'] * 1e3:6,.0f} {s['ttft_p95'] * 1e3:6,.0f} | "
                  f"{fmt_ms(r.get('w_mean_ms'))} {fmt_ms(r.get('w_p95_ms'))} | {p} | {dec} | {r['n_loads']:5}  {ld} | {share:>10} | {dev}", file=out)
            if r["gate_on"]:
                w = r["wait"]
                print(f"    rule counters: decisions {w['decisions']}  defer {w['defer']}  fetch {w['fetch']}  probes {w['probe']}  fin_samples {w['fin_samples']}  fin_priced {w['fin_priced']}"
                      + (f"   trace: {r['trace']}" if r["trace"] else ""), file=out)
            if r["min_retrieve"] is not None and fam == "lk":
                print(f"    K arm: min_retrieve_tokens={r['min_retrieve']} (must be 4096)", file=out)
    print("  CPU column: INERT on every arm (T113 wrapped get_blocking; 0.5.4 reads via batched_get_non_blocking) -- not measured, not zero.", file=out)
    print("  wall split (disk read / queued inside LMCache / copy to GPU): no per-load line exists on these arms -- T117's scope.", file=out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix"); ap.add_argument("--phase", required=True, choices=("llama", "qwen"))
    a = ap.parse_args(argv)
    out = sys.stdout
    print(REGISTRATION, file=out)
    rows = {}
    for fam, _ in FAMILY[a.phase]:
        for load in LOADS:
            rows[f"{fam}_{load}"] = read_arm(f"{a.prefix}{fam}_{load}", a.phase)
    table(rows, a.phase, out)
    v, why = validity(rows)
    print(f"\nvalidity: {v} -- {why}", file=out)
    for letter, verdict, detail in predictions(rows, a.phase):
        print(f"  prediction ({letter}): {verdict} -- {detail}", file=out)
    print(f"\narms banked: {sum(1 for r in rows.values() if r['banked'])} of {len(rows)}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
