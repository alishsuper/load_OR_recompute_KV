#!/usr/bin/env python3
"""The probe check (10-29, the user: "yes, start the probe check"): why T201's rule, every fix on with the probe, slipped 0.38 s on the
Llama-2 trace row where T194 (no probe) and T204 (every fix but the probe) tie never-load. Off-engine: the rule arms' own logs.

    tools/probe_check_1029.py            # T194 t3 / u3, T201 v5 / w5, T204 t6 / u6

Per rule arm: (1) the decisions by class, the probe's reads (LMCache's Retrieved line joined by request id: time, rate), the whole
loads priced against realized; (2) the workers' read-fix counters at the end of the arm (fits, the fixed cost held, the held disk
rate) and the fixed cost on the decision lines; (3) per request, the rule arm minus the SAME session's never-load arm (same requests,
same arrivals), by what the rule chose for that request -- where the cost lands. Results: results/notes/probe_check_2026-10-29.md.
"""
import collections
import json
import os
import re
import statistics as st
import sys

ARMS = {"T194 t3": "lm_t3lz_mc", "T194 u3": "lm_u3lz_mc", "T201 v5": "lm_v5lz_mc", "T201 w5": "lm_w5lz_mc",
        "T204 t6": "lm_t6lz_mc", "T204 u6": "lm_u6lz_mc"}
DEC = re.compile(r"RLKV-DEC req=(\S+) L=\d+ gpu=(\d+) hits=(\d+) hC=\d+ hS=(\d+) p_us=(\d+) .*?rS_mbps=(\d+) waitS_ms=(\d+) "
                 r"cut=(\d+) class=(\w+) tie=\d+ t_load_ms=(\d+) t_rec_ms=(\d+)(?:.*?t0S_ms=(\d+))?")   # t0S_ms from T195 on
RET = re.compile(r"\[req_id=(\S+)\] Retrieved (\d+) out of (\d+) required tokens .*?size: ([\d.]+) gb, cost ([\d.]+) ms")
SCHED = re.compile(r"\((Worker_TP\d+) pid=\d+\) RLKV-SCHED .*")


def _med(x):
    return st.median(x) if x else float("nan")


def parse(lines):
    """Decision lines (with the request's Retrieved lines joined: total GB over the ranks, the slowest rank's ms) and each worker's
    LAST RLKV-SCHED counters."""
    decs, ret, workers = [], collections.defaultdict(list), {}
    for line in lines:
        m = DEC.search(line)
        if m:
            gpu, hits, p_us = int(m[2]), int(m[3]), int(m[5])
            decs.append(dict(req=m[1], gpu=gpu, hits=hits, hS=int(m[4]), p=p_us, rS=int(m[6]), waitS=int(m[7]), cut=int(m[8]),
                             cls=m[9], tload=int(m[10]), trec=int(m[11]), t0=int(m[12] or 0), alt=p_us * max(0, hits - gpu) / 1e3))
            continue
        m = RET.search(line)
        if m:
            ret[m[1]].append((int(m[2]), float(m[4]), float(m[5])))
            continue
        m = SCHED.search(line)
        if m:
            workers[m[1]] = dict(kv.split("=", 1) for kv in m[0].split() if "=" in kv)
    for d in decs:
        r = ret.get(d["req"])
        if r:
            d["gb"] = sum(x[1] for x in r); d["ms"] = max(x[2] for x in r)
    return decs, workers


def rid(req):
    return re.sub(r"^cmpl-(rlkv\d+).*", r"\1", req)


def where_it_lands(decs, rule_ttft, never_ttft):
    """Per request in both arms: rule - never-load (ms), grouped by the rule's choice for that request ('all', 'rec' = recompute or
    the CPU part, 'probe', 'none' = no decision line, i.e. no hit beyond the GPU)."""
    cls = {rid(d["req"]): d["cls"] for d in decs}
    groups = collections.defaultdict(list)
    for r in rule_ttft.keys() & never_ttft.keys():
        c = cls.get(r, "none"); c = "rec" if c in ("recompute", "cpu") else c
        groups[c].append((rule_ttft[r] - never_ttft[r]) * 1e3)
    return groups


def feed(path):
    out = {}
    for line in open(path):
        d = json.loads(line); out[d["rid"]] = d["ttft"]
    return out


def main(root=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), out=print):
    out("arm      | decisions all / rec / cpu / probe | probe read: ms, GB/s | whole loads: priced / realized ms | fixed cost on lines "
        "(ms, lines > 0) | workers at the end: fits / rejects, t0 ms, held rate MB/s | median rS at whole loads")
    for k, name in ARMS.items():
        p = os.path.join(root, "logs", f"serve_lmcache_{name}.log")
        if not os.path.exists(p):
            out(f"{k:8} | log absent"); continue
        D, W = parse(open(p, errors="replace"))
        c = collections.Counter(d["cls"] for d in D)
        pr = [d for d in D if d["cls"] == "probe" and "ms" in d]
        al = [d for d in D if d["cls"] == "all" and "ms" in d and d["tload"] > 0]
        t0s = [d["t0"] for d in D if d["t0"] > 0]
        w = " ".join(f"{v.get('sched_read_fits')}/{v.get('sched_read_fit_rejects')}, {int(v.get('sched_read_t0_us', 0)) // 1000}, "
                     f"{v.get('sched_r_s_mbps')}" for _, v in sorted(W.items()))
        out(f"{k:8} | {c['all']:3} / {c['recompute']:3} / {c['cpu']} / {c['probe']:2} | {_med([d['ms'] for d in pr]):5.0f} "
            f"{_med([d['gb'] / d['ms'] * 1e3 for d in pr]):4.2f} | {_med([d['tload'] for d in al]):5.0f} / {_med([d['ms'] for d in al]):5.0f} | "
            f"{_med(t0s):4.0f} ({len(t0s):3}) | {w} | {_med([d['rS'] for d in al]):5.0f}")
    out("\nper request, the rule - never-load (same session, same requests), ms, mean by what the rule chose for that request")
    out("arm      | loaded whole      | recomputed / CPU  | probe             | no hit beyond GPU  | every request")
    for k, name in ARMS.items():
        p = os.path.join(root, "logs", f"serve_lmcache_{name}.log")
        fz, fn = (os.path.join(root, "logs", f"ttft_feed_{n}.jsonl") for n in (name, name.replace("lz_mc", "ln_mc")))
        if not all(os.path.exists(x) for x in (p, fz, fn)):
            continue
        D, _ = parse(open(p, errors="replace"))
        g = where_it_lands(D, feed(fz), feed(fn))
        cell = lambda c: f"{st.mean(g[c]):+6.0f} (n {len(g[c]):4})" if g[c] else "    --          "
        allv = [v for x in g.values() for v in x]
        out(f"{k:8} | {cell('all')} | {cell('rec')} | {cell('probe')} | {cell('none')}  | {st.mean(allv):+5.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
