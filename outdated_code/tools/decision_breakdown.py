#!/usr/bin/env python3
"""The per-decision breakdown behind slide 14 (the rule against the fixed policies) -- what Prof. Du asked for on 11-02: for each run,
how many hits the rule loaded and how many it recomputed, why (the two prices at the hit), and what each choice did to that request's
TTFT against the same request under never-load and under LMCache as shipped (paired by request id). Plus the per-request oracle:
min(never-load, as shipped) per request, the bound no per-hit rule can beat.

    tools/decision_breakdown.py                      # every cell of slide 14
    tools/decision_breakdown.py --json out.json      # also the numbers for the figure

Reads logs/serve_lmcache_<arm>.log (RLKV-DEC lines: the rule's decision per lookup, with p_us, rS_mbps, waitS_ms, t_load_ms, t_rec_ms,
hits, hC, hS, cut, class) and results/prefetch_ceiling/<arm>.json (per-request TTFT). No bar: a reading.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
DEC = re.compile(r"RLKV-DEC req=cmpl-(rlkv\d+)-\S+ L=(\d+) gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) rC_mbps=(\d+) rS_mbps=(\d+) "
                 r"waitS_ms=(\d+) cut=(\d+) class=(\w+) tie=\d+ t_load_ms=(\d+) t_rec_ms=(\d+) rtt_us=\d+ rule_us=\d+(.*?) admit_ms=(-?\d+)")
READ = re.compile(r"RLKV-READ tier=S bytes=(\d+) ms=(\d+) keys=(\d+)")
CHUNK = 256
KB_PER_TOKEN_RANK = {"Llama-2-7B": 256, "Llama-3-8B": 64, "Qwen2.5-7B": 57}   # slide 12: 512 / 128 / 57 KB per token, over TP 2 / 2 / 1

# slide 14's cells: (model, load) -> sessions, the arm letters (z the rule, n never-load, a as shipped), the state suffix
CELLS = [
    ("Llama-2-7B", "busy (up to 8)", [("lm_e6", "l", "s8b4"), ("lm_f6", "l", "s8b4")], {"z": "z", "n": "n", "a": "a"}),
    ("Llama-2-7B", "overloaded (up to 32)", [("lm_n0", "l", "s32b4"), ("lm_o0", "l", "s32b4")], {"z": "z", "n": "n", "a": None}),
    ("Qwen2.5-7B", "busy (up to 8)", [("lm_e6", "q", "s8b4"), ("lm_f6", "q", "s8b4")], {"z": "z", "n": "n", "a": "a"}),
    ("Qwen2.5-7B", "overloaded (up to 32)", [("lm_t9", "q", "s32b4"), ("lm_z9", "q", "s32b4")], {"z": "z", "n": "n", "a": "a"}),
    ("Llama-3-8B", "busy (up to 8)", [("lm_g9", "t", "s8b4"), ("lm_h9", "t", "s8b4")], {"z": "z", "n": "n", "a": "a"}),
    ("Llama-3-8B", "overloaded (up to 32)", [("lm_g9", "t", "s32b4"), ("lm_h9", "t", "s32b4")], {"z": "z", "n": "n", "a": "a"}),
]
SHIP_FALLBACK = {("Llama-2-7B", "overloaded (up to 32)"): [("lm_d9", "l", "s32b4"), ("lm_l9", "l", "s32b4")]}   # T183's as-shipped arms beside T189's pairs


def ttft_by_rid(arm, root=REPO):
    p = os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return None
    out = {}
    for r in json.load(open(p))["results"]:
        if r.get("ttft") is not None and not r.get("error"):
            out[f"rlkv{r['index']:06d}"] = r["ttft"] * 1e3
    return out


def decisions(arm, root=REPO):
    p = os.path.join(root, "logs", f"serve_lmcache_{arm}.log")
    dec, reads = {}, []
    if not os.path.exists(p):
        return dec, reads
    for line in open(p, errors="replace"):
        m = DEC.search(line)
        if m:
            g = m.groups()
            dec[g[0]] = dict(L=int(g[1]), gpu=int(g[2]), hits=int(g[3]), hC=int(g[4]), hS=int(g[5]), p=int(g[6]), rC=int(g[7]), rS=int(g[8]),
                             wS=int(g[9]), cut=int(g[10]), cls=g[11], tl=int(g[12]), tr=int(g[13]), admit=int(g[15]))
            continue
        m = READ.search(line)
        if m:
            reads.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    return dec, reads


def q(v, f):
    v = sorted(v)
    return v[min(len(v) - 1, int(f * (len(v) - 1)))] if v else float("nan")


def cell(model, load, sessions, letters, out=print):
    rows = []
    for pfx, mletter, state in sessions:
        z = f"{pfx}{mletter}{letters['z']}_{state}"
        n = f"{pfx}{mletter}{letters['n']}_{state}"
        a = f"{pfx}{mletter}{letters['a']}_{state}" if letters["a"] else None
        tz, tn = ttft_by_rid(z), ttft_by_rid(n)
        ta = ttft_by_rid(a) if a else None
        if ta is None and (model, load) in SHIP_FALLBACK:
            for fp, fl, fs in SHIP_FALLBACK[(model, load)]:
                cand = ttft_by_rid(f"{fp}{fl}a_{fs}")
                if cand:
                    ta, a = cand, f"{fp}{fl}a_{fs}"; break
        dec, reads = decisions(z)
        if not tz or not tn or not dec:
            out(f"  {z}: missing data (ttft {bool(tz)}, never-load {bool(tn)}, decisions {len(dec)})"); continue
        rids = [r for r in tz if r in tn and (ta is None or r in ta)]
        hit = {r: d for r, d in dec.items() if d["hits"] - d["gpu"] > 0}
        cls = {}
        for r, d in hit.items():
            cls.setdefault(d["cls"], []).append(r)
        # KV bytes per token PER RANK (slide 12's KV/token over TP): the price the worker's record carries; the older arms have no per-read lines
        bpt = (sum(b for b, _, _ in reads) / max(sum(k for _, _, k in reads), 1)) / CHUNK if reads else KB_PER_TOKEN_RANK[model] * 1024
        p_us = st.mean(d["p"] for d in hit.values()) if hit else float("nan")
        rS = [d["rS"] for d in hit.values() if d["rS"] > 0]; wS = [d["wS"] for d in hit.values()]
        # both alternatives priced from the terms at the hit, as decide() does: load all = W_S + bytes_S / R_S (+ the CPU part at the link);
        # recompute = p x tokens beyond the GPU. The decision line itself carries only the CHOSEN cut's two parts.
        t_all, t_rec, load_cheaper = [], [], 0
        for d in hit.values():
            tok = d["hits"] - d["gpu"]; rs = d["rS"] * 1e6 if d["rS"] > 0 else None
            la = d["wS"] / 1e3 + (d["hS"] * CHUNK * bpt / rs if rs else float("inf")) + d["hC"] * CHUNK * bpt / 13.47e9
            lr = d["p"] * tok / 1e6
            t_all.append(la); t_rec.append(lr); load_cheaper += la < lr
        hit_tok = [d["hits"] - d["gpu"] for d in hit.values()]
        row = dict(session=pfx, rule=z, never=n, ship=a, n=len(rids), n_hit=len(hit), classes={k: len(v) for k, v in cls.items()},
                   hit_tok_p50=q(hit_tok, .5), bytes_per_token_kb=bpt / 1024 if bpt == bpt else None, p_us=p_us,
                   rS_mbps=st.mean(rS) if rS else None, wS_ms_p50=q(wS, .5), wS_ms_p90=q(wS, .9),
                   t_load_ms=st.mean(x for x in t_all if x != float("inf")) * 1e3 if hit else None, t_rec_ms=st.mean(t_rec) * 1e3 if hit else None,
                   load_cheaper=load_cheaper, mean=dict(rule=st.mean(tz[r] for r in rids), never=st.mean(tn[r] for r in rids),
                                                         ship=st.mean(ta[r] for r in rids) if ta else None),
                   per_class={})
        for k, rr in cls.items():
            rr = [r for r in rr if r in rids]
            if not rr:
                continue
            row["per_class"][k] = dict(n=len(rr), rule=st.mean(tz[r] for r in rr), never=st.mean(tn[r] for r in rr), ship=st.mean(ta[r] for r in rr) if ta else None)
        miss = [r for r in rids if r not in hit]
        row["per_class"]["no hit"] = dict(n=len(miss), rule=st.mean(tz[r] for r in miss), never=st.mean(tn[r] for r in miss), ship=st.mean(ta[r] for r in miss) if ta and miss else None)
        if ta:
            # the oracle: per request, the better of the two fixed policies; and where the rule's choice agreed with it on the hits
            row["oracle"] = st.mean(min(tn[r], ta[r]) for r in rids)
            agree = sum(1 for r in hit if r in rids and ((hit[r]["cls"] in ("all", "cpu", "probe")) == (ta[r] < tn[r])))
            row["agree"] = agree; row["load_better_share"] = sum(1 for r in hit if r in rids and ta[r] < tn[r]) / max(1, sum(1 for r in hit if r in rids))
        rows.append(row)
    return rows


def fmt(x, d=0):
    return "--" if x is None or x != x else f"{x:,.{d}f}"


def report(out=print, json_path=None):
    all_rows = {}
    for model, load, sessions, letters in CELLS:
        out(f"\n######## {model}, {load}")
        rows = cell(model, load, sessions, letters, out)
        all_rows[f"{model} | {load}"] = rows
        for r in rows:
            c = r["classes"]
            out(f"  {r['session']}: {r['n']} requests paired; hits at admission {r['n_hit']} (median {fmt(r['hit_tok_p50'])} tokens); "
                f"loaded whole {c.get('all', 0)}, CPU part {c.get('cpu', 0)}, probe {c.get('probe', 0)}, recomputed {c.get('recompute', 0)}")
            out(f"    the prices at the hit: p {fmt(r['p_us'])} us/token; R_S {fmt(r['rS_mbps'])} MB/s; W_S p50 {fmt(r['wS_ms_p50'])} ms, p90 {fmt(r['wS_ms_p90'])} ms; "
                f"KV {fmt(r['bytes_per_token_kb'])} KB/token per rank; priced at the hit: load all {fmt(r['t_load_ms'])} ms vs recompute {fmt(r['t_rec_ms'])} ms (means); load cheaper on {r['load_cheaper']} of {r['n_hit']}")
            m = r["mean"]
            out(f"    mean TTFT: the rule {fmt(m['rule'])} | never-load {fmt(m['never'])} | as shipped {fmt(m['ship'])} ms"
                + (f" | oracle per request {fmt(r['oracle'])} ms; load was the better path for {r['load_better_share']:.2f} of the hits; the rule agreed with the oracle on {r['agree']} of {r['n_hit']}" if "oracle" in r else ""))
            for k, v in r["per_class"].items():
                out(f"      {k:10s} n={v['n']:4d}: the rule {fmt(v['rule'])} | never-load {fmt(v['never'])} | as shipped {fmt(v['ship'])} ms")
    if json_path:
        json.dump(all_rows, open(json_path, "w"), indent=1)
    return all_rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    report(json_path=a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
