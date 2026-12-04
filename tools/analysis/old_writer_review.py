#!/usr/bin/env python3
"""The ten sessions run under the old (unpaced, arm-coupled) writer, re-read on 11-11 with the goals' own comparisons (the user: "dive deep
and understand the problem"). Per request joined by id; the standard error of a session's mean difference is the standard deviation of
its 25-request block means over the square root of their number; a pool weighs every session equally (SE = sqrt(sum se^2) / n).
READ-ONLY: results/prefetch_ceiling/*.json and logs/serve_lmcache_*.log.

  tools/analysis/old_writer_review.py            # the pooled comparisons and the per-phase table, as text

Caveat carried on the slides: under that writer slower arms got more writes, so the SIZES are inflated; the signs are the evidence."""
import json
import math
import os
import re
import statistics as st

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SESSIONS = (("Llama-3-8B", "lm_a4t"), ("Llama-3-8B", "lm_b4t"), ("Llama-3.1-8B", "lm_g6v"), ("Llama-3.1-8B", "lm_h6v"), ("Llama-3.1-8B", "lm_q7v"),
            ("Llama-3.1-8B", "lm_q8v"), ("Qwen3-14B", "lm_p6y"), ("Qwen3-14B", "lm_q6y"), ("Qwen3-8B", "lm_f5w"), ("Qwen3-8B", "lm_j5w"))
PHASES = (("Q1", 0, 250), ("W1", 250, 500), ("Q2", 500, 750), ("W2", 750, 1000))
COMPARISONS = (("z", "n", "ALL"), ("z", "a", "ALL"), ("z", "e", "ALL"), ("d", "p", "ALL"), ("d", "p", "Llama"), ("d", "p", "Qwen3"), ("d", "z", "Llama"), ("d", "z", "Qwen3"))
NAMES = {"n": "always-recompute", "a": "always-load", "e": "the estimate", "z": "decision 1", "p": "the plain preload", "d": "decision 1 + drive gate"}
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*? class=(\w+)")


def writer(i):
    return 250 <= i < 500 or i >= 750


def ttft(prefix, k, root=REPO):
    try:
        res = json.load(open(os.path.join(root, "results", "prefetch_ceiling", f"{prefix}{k}_s16b4.json")))["results"]
    except (FileNotFoundError, KeyError, ValueError):
        return None
    by = {r["index"]: r["ttft"] for r in res if r.get("ttft") is not None and not r.get("error")}
    return by if len(by) >= 900 else None


def diff(a, b, sel=lambda i: True, blk=25):
    """(mean of a - b over the requests both served and sel keeps, its standard error from 25-request block means); None under 50 requests."""
    d = {i: a[i] - b[i] for i in a if i in b and sel(i)}
    if len(d) < 50:
        return None
    blocks = [[d[i] for i in range(s, s + blk) if i in d] for s in range(0, max(d) + 1, blk)]
    means = [st.mean(x) for x in blocks if x]
    return st.mean(d.values()), (st.stdev(means) / math.sqrt(len(means)) if len(means) > 1 else 0.0)


def pool(v):
    return st.mean(m for m, _ in v), math.sqrt(sum(s * s for _, s in v)) / len(v)


def family(model):
    return "Llama" if model.startswith("Llama") else "Qwen3"


def pooled(root=REPO):
    """[{x, y, group, n, faster_in, whole, writer, quiet}] for COMPARISONS; a comparison with no session is left out."""
    arms = {p: {k: ttft(p, k, root) for k in "naezpd"} for _, p in SESSIONS}
    out = []
    for x, y, g in COMPARISONS:
        rows = []
        for model, p in SESSIONS:
            a, b = arms[p][x], arms[p][y]
            if a and b and (g == "ALL" or family(model) == g):
                rows.append((diff(a, b), diff(a, b, writer), diff(a, b, lambda i: not writer(i))))
        if rows:
            out.append({"x": x, "y": y, "group": g, "n": len(rows), "faster_in": sum(1 for r in rows if r[0][0] < 0),
                        "whole": pool([r[0] for r in rows]), "writer": pool([r[1] for r in rows]), "quiet": pool([r[2] for r in rows])})
    return out


def classes(prefix, k, root=REPO):
    try:
        text = open(os.path.join(root, "logs", f"serve_lmcache_{prefix}{k}_s16b4.log"), errors="ignore").read()
    except FileNotFoundError:
        return {}
    return {int(m.group(1)): m.group(2) for m in _DEC.finditer(text)}


def by_phase(root=REPO, models=("Llama-3.1-8B", "Qwen3-14B", "Qwen3-8B")):
    """Per session: drive gate - decision 1 by phase, and the share of hit requests recomputed right after the writer in each arm."""
    out = []
    for model, p in SESSIONS:
        if model not in models:
            continue
        z, d = ttft(p, "z", root), ttft(p, "d", root)
        if not z or not d:
            continue
        row = {"model": model, "session": p[3:5], "whole": diff(d, z)[0]}
        for nm, lo, hi in PHASES:
            row[nm] = diff(d, z, lambda i, lo=lo, hi=hi: lo <= i < hi)[0]
        for k, key in (("z", "rec_z"), ("d", "rec_d")):
            c = [v for i, v in classes(p, k, root).items() if 500 <= i < 750]
            row[key] = (sum(1 for v in c if v == "recompute") / len(c)) if c else None
        out.append(row)
    return out


def main():
    for r in pooled():
        print(f"{NAMES[r['x']]} - {NAMES[r['y']]} [{r['group']}, {r['n']} sessions, faster in {r['faster_in']}]: whole {r['whole'][0]:+.2f} +- {r['whole'][1]:.2f} s; "
              f"writer phases {r['writer'][0]:+.2f} +- {r['writer'][1]:.2f}; quiet phases {r['quiet'][0]:+.2f} +- {r['quiet'][1]:.2f}")
    print()
    for r in by_phase():
        f = lambda v: "--" if v is None else f"{v:.0%}"  # noqa: E731
        print(f"{r['model']:13} {r['session']}: drive gate - decision 1  before {r['Q1']:+.2f}  writer 1 {r['W1']:+.2f}  after {r['Q2']:+.2f}  writer 2 {r['W2']:+.2f}  whole {r['whole']:+.2f}"
              f" | recomputed after the writer: decision 1 {f(r['rec_z'])}, gate arm {f(r['rec_d'])}")


if __name__ == "__main__":
    main()
