"""The anatomy of one load (2026-10-05, off-GPU, banked coin arms): where does a loaded hit's time go?

Answers the reviewer's objection "you measured LMCache's implementation". For every coin-LOADED hit in the banked coin arms
(T136 Llama-2, T137 Qwen2.5) the serve log holds LMCache's own line -- "Retrieved N tokens ... size S gb, cost C ms" per rank --
and the rule's decision line; the TTFT feed holds what the request paid. Per hit token, by model, load and batch:

  1. the drive's floor            KV bytes per token / the drive's measured ceiling (roofline note: 6.11 GB/s)
  2. the device read in-run       KV bytes per token per rank / the workers' measured per-read rate (sched_r_s_mbps)
  3. LMCache's retrieve           its own "cost" (the slower rank), mean and median -- device read + deserialise + copy + its waiting
  4. what the request paid        the coin's d = TTFT(loaded) - TTFT(recomputed), plus the recompute price p it avoided
  =>  software path  = 3 - 2      inside LMCache, beyond the device
      engine's share = 4 - 3      beyond LMCache's own retrieve: the engine held while the load runs, and what follows from it
"""
import glob
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;]*m")
RET = re.compile(r"req_id=cmpl-(rlkv\d+)-\S*\] Retrieved (\d+) out of (\d+) required tokens .*?size: ([0-9.]+) gb, cost ([0-9.]+) ms")
SSD_CEIL_BPS = 6.11e9          # roofline note: the drive's measured read ceiling
KV = {"llama": 524288, "qwen": 57344}
RANKS = {"llama": 2, "qwen": 1}


def retrieves(arm):
    """{rid: (tokens, bytes over all ranks, cost_ms of the slower rank)} from LMCache's own lines."""
    out = {}
    for line in open(f"{REPO}/logs/serve_lmcache_{arm}.log", errors="replace"):
        if "Retrieved" not in line:
            continue
        m = RET.search(ANSI.sub("", line))
        if not m:
            continue
        rid, tok, size_gb, cost = m.group(1), int(m.group(2)), float(m.group(4)), float(m.group(5))
        t, b, c = out.get(rid, (0, 0.0, 0.0))
        out[rid] = (max(t, tok), b + size_gb * 2 ** 30, max(c, cost))
    return out


def arm_row(cell, model):
    r = A.read_arm(cell, None)
    if not r["banked"]:
        return None
    ret = retrieves(r["arm"])
    loaded, rec, per_tok, hit_tok = [], [], [], []
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is None or d["beyond"] <= 0:
            continue
        if d["heads"]:
            loaded.append(t * 1e3)
            if rid in ret and ret[rid][0] > 0:
                tok, nbytes, cost = ret[rid]
                per_tok.append(1000.0 * cost / tok); hit_tok.append(tok)
        else:
            rec.append(t * 1e3)
    if len(loaded) < 20 or len(rec) < 20 or len(per_tok) < 20:
        return None
    s = r["sched"]
    text = open(f"{REPO}/logs/serve_lmcache_{r['arm']}.log", errors="replace").read()
    rs = [int(x) for x in re.findall(r"sched_r_s_mbps=(\d+)", text) if int(x) > 0]
    hit_mean = st.mean(d["beyond"] for rid, d in r["dec"].items() if d["beyond"] > 0 and r["feed"].get(rid) is not None)
    d_ms = st.mean(loaded) - st.mean(rec)
    return {"arm": r["arm"], "load": r["load"], "B": r["B"], "len": r["len"], "p": s["p_us"], "n_ret": len(per_tok),
            "ret_mean": st.mean(per_tok), "ret_p50": st.median(per_tok), "ret_p90": sorted(per_tok)[int(0.9 * (len(per_tok) - 1))],
            "r_s": st.median(rs) if rs else None, "g": 1000.0 * d_ms / hit_mean, "hit": hit_mean}


def main():
    for model, phase, prefixes, lens in (("llama", "llama", ("lm_c1", "lm_c2"), ("l", "l8")), ("qwen", "qwengrid", ("lm_d1", "lm_d2"), ("l", "l8"))):
        kv = KV[model]
        floor = kv / SSD_CEIL_BPS * 1e6
        print(f"\n== {model}: KV {kv:,} B per token; the drive's floor {floor:.1f} us/token (at {SSD_CEIL_BPS / 1e9:.2f} GB/s); long hits only ({', '.join(lens)})")
        print("   load  B   p    r_s MB/s | 2 device read | 3 LMCache retrieve: mean (p50 / p90) | 4 the request paid (p + g) | software 3-2 | engine 4-3 | n")
        for load in ("s8", "s32"):
            for b in A.BATCHES:
                rows = []
                for p in prefixes:
                    for cell in A.cells(p, phase):
                        if cell[3] == load and cell[4] == b and cell[1] in lens:
                            try:
                                row = arm_row(cell, model)
                            except FileNotFoundError:
                                row = None
                            if row:
                                rows.append(row)
                if not rows:
                    continue
                m = lambda k: st.mean(r[k] for r in rows)   # noqa: E731
                r_s = st.mean(r["r_s"] for r in rows if r["r_s"])
                dev = (kv / RANKS[model]) / (r_s * 1e6) * 1e6
                paid = m("p") + m("g")
                print(f"   {load:<4} {b}  {m('p'):4.0f}  {r_s:7.0f}  | {dev:9.0f}     | {m('ret_mean'):6.0f} ({m('ret_p50'):4.0f} / {m('ret_p90'):5.0f})                 |"
                      f" {paid:6.0f}  (g {m('g'):+5.0f})        | {m('ret_mean') - dev:8.0f}     | {paid - m('ret_mean'):7.0f}    | {sum(r['n_ret'] for r in rows)}")


if __name__ == "__main__":
    main()
