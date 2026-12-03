#!/usr/bin/env python3
"""The per-decision breakdown behind the shared-drive slide (slide 16 of the 11-09 folder, the presented deck's "Another job on the SSD"):
per model and per phase of the writer (quiet / writing / the whole run), how many hits the rule loaded, recomputed or probed, the terms
it read (p, R_S, W_S), the two prices at the hit, and the rule's mean TTFT against never-load, LMCache as shipped and the per-request
oracle, paired by request id -- the user, 11-03: "add one more slide 16_1 that could explain the experiment the way we did for slide 14
and slide 20".

    tools/shared_breakdown.py                     # the reading
    tools/shared_breakdown.py --json out.json     # the numbers for the figure

The writer's schedule (tools/cotenant_phases.sh): requests 0-249 quiet, 250-499 another job writing to the SSD, 500-749 quiet, 750-999
writing -- the same index ranges in every arm. Arms: Qwen2.5 T168 (o5 / o6), Llama-3 T195 (c3 / d3), Llama-2 T192 (a2 / b2; as shipped
from T184's a0 / b0, not re-run). No bar: a reading.
"""
import argparse
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decision_breakdown as DB  # noqa: E402

REPO = DB.REPO
PHASES = ((0, 250, "quiet"), (250, 500, "writing"), (500, 750, "quiet"), (750, 1000, "writing"))
CELLS = [
    ("Qwen2.5-7B", [("lm_o5", "q"), ("lm_o6", "q")], {"z": "z", "n": "n", "a": "a"}, "s8b4", "T168", None),
    ("Llama-3-8B", [("lm_c3", "t"), ("lm_d3", "t")], {"z": "z", "n": "n", "a": "a"}, "s8b4", "T195", None),
    ("Llama-2-7B", [("lm_a2", "l"), ("lm_b2", "l")], {"z": "z", "n": "n", "a": None}, "s8b4", "T192", [("lm_a0", "l"), ("lm_b0", "l")]),
]


def phase_of(rid):
    i = int(rid[4:])
    for lo, hi, name in PHASES:
        if lo <= i < hi:
            return name
    return "beyond"


def session(model, pfx, mletter, letters, state, ship_fallback, k, root=REPO):
    z = f"{pfx}{mletter}{letters['z']}_{state}"; n = f"{pfx}{mletter}{letters['n']}_{state}"
    a = f"{pfx}{mletter}{letters['a']}_{state}" if letters["a"] else (f"{ship_fallback[k][0]}{ship_fallback[k][1]}a_{state}" if ship_fallback else None)
    tz, tn = DB.ttft_by_rid(z, root), DB.ttft_by_rid(n, root)
    ta = DB.ttft_by_rid(a, root) if a else None
    dec, reads = DB.decisions(z, root)
    if not tz or not tn or not dec:
        return None
    rids = [r for r in tz if r in tn and (ta is None or r in ta)]
    hit = {r: d for r, d in dec.items() if d["hits"] - d["gpu"] > 0}
    bpt = DB.KB_PER_TOKEN_RANK[model] * 1024
    out = {"session": pfx, "rule": z, "never": n, "ship": a, "phases": {}}
    for name in ("quiet", "writing", "whole"):
        rr = [r for r in rids if name == "whole" or phase_of(r) == name]
        hh = {r: d for r, d in hit.items() if r in rids and (name == "whole" or phase_of(r) == name)}
        cls = {}
        for r, d in hh.items():
            cls[d["cls"]] = cls.get(d["cls"], 0) + 1
        rS = [d["rS"] for d in hh.values() if d["rS"] > 0]; wS = [d["wS"] for d in hh.values()]
        t_all, t_rec, load_cheaper = [], [], 0
        for d in hh.values():
            tok = d["hits"] - d["gpu"]; rs = d["rS"] * 1e6 if d["rS"] > 0 else None
            la = d["wS"] / 1e3 + (d["hS"] * DB.CHUNK * bpt / rs if rs else float("inf")) + d["hC"] * DB.CHUNK * bpt / 13.47e9
            lr = d["p"] * tok / 1e6
            t_all.append(la); t_rec.append(lr); load_cheaper += la < lr
        fin = [x for x in t_all if x != float("inf")]
        out["phases"][name] = dict(
            n=len(rr), n_hit=len(hh), classes=cls, p_us=st.mean(d["p"] for d in hh.values()) if hh else None,
            rS_mbps=st.mean(rS) if rS else None, wS_ms_p50=DB.q(wS, .5) if wS else None, wS_ms_p90=DB.q(wS, .9) if wS else None,
            t_load_ms=st.mean(fin) * 1e3 if fin else None, t_rec_ms=st.mean(t_rec) * 1e3 if t_rec else None, load_cheaper=load_cheaper,
            mean=dict(rule=st.mean(tz[r] for r in rr), never=st.mean(tn[r] for r in rr), ship=st.mean(ta[r] for r in rr) if ta else None),
            oracle=st.mean(min(tn[r], ta[r]) for r in rr) if ta else None,
            load_better_share=(sum(1 for r in hh if ta[r] < tn[r]) / len(hh)) if (ta and hh) else None)
    return out


def _mean(rows, f):
    v = [f(r) for r in rows]; v = [x for x in v if x is not None]
    return st.mean(v) if v else None


def cells(root=REPO):
    out = {}
    for model, sessions, letters, state, task, fb in CELLS:
        rows = [session(model, pfx, ml, letters, state, fb, k, root) for k, (pfx, ml) in enumerate(sessions)]
        done = [r for r in rows if r]
        phases = {}
        for name in ("quiet", "writing", "whole"):
            ph = [r["phases"][name] for r in done]
            if not ph:
                phases[name] = None; continue
            classes = {}
            for p in ph:
                for c, v in p["classes"].items():
                    classes[c] = classes.get(c, 0) + v / len(ph)
            phases[name] = dict(n_hit=_mean(ph, lambda p: p["n_hit"]), classes=classes, p_us=_mean(ph, lambda p: p["p_us"]), rS_mbps=_mean(ph, lambda p: p["rS_mbps"]),
                                wS_ms_p50=_mean(ph, lambda p: p["wS_ms_p50"]), t_load_ms=_mean(ph, lambda p: p["t_load_ms"]), t_rec_ms=_mean(ph, lambda p: p["t_rec_ms"]),
                                rule=_mean(ph, lambda p: p["mean"]["rule"]), never=_mean(ph, lambda p: p["mean"]["never"]), ship=_mean(ph, lambda p: p["mean"]["ship"]),
                                oracle=_mean(ph, lambda p: p["oracle"]), load_better_share=_mean(ph, lambda p: p["load_better_share"]))
        out[model] = {"task": task, "sessions": rows, "n_runs": len(done), "phases": phases}
    return out


def report(out=print, json_path=None, root=REPO):
    d = cells(root)
    for model, c in d.items():
        out(f"\n######## {model} ({c['task']}; {c['n_runs']} session(s))")
        for r in c["sessions"]:
            if not r:
                out("  a session is missing data"); continue
            for name in ("quiet", "writing", "whole"):
                p = r["phases"][name]; m = p["mean"]
                out(f"  {r['session']} {name:8s}: hits {p['n_hit']:3d} {p['classes']}; p {DB.fmt(p['p_us'])} us/tok, R_S {DB.fmt(p['rS_mbps'])} MB/s, W_S p50 {DB.fmt(p['wS_ms_p50'])} ms; "
                    f"priced load {DB.fmt(p['t_load_ms'])} vs recompute {DB.fmt(p['t_rec_ms'])} ms; TTFT rule {m['rule']:,.0f} | never {m['never']:,.0f} | ship {DB.fmt(m['ship'])} | oracle {DB.fmt(p['oracle'])}")
        for name in ("quiet", "writing", "whole"):
            p = c["phases"][name]
            if p:
                out(f"  mean {name:8s}: rule {p['rule']:,.0f} | never {p['never']:,.0f} | ship {DB.fmt(p['ship'])} | oracle {DB.fmt(p['oracle'])} ms; loaded "
                    f"{p['classes'].get('all', 0) + p['classes'].get('cpu', 0):.0f}, probes {p['classes'].get('probe', 0):.0f}, recomputed {p['classes'].get('recompute', 0):.0f} of {p['n_hit']:.0f}")
    if json_path:
        with open(json_path, "w") as fh:
            json.dump(d, fh, indent=1)
        out(f"wrote {json_path}")
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    report(json_path=a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
