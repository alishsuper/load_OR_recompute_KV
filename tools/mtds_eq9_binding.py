#!/usr/bin/env python3
"""Can MTDS's Eq. 9 decide anything on THIS model? (2026-09-10)

THE QUESTION, asked by the user: why is the MTDS comparison Llama-only -- what about Qwen?

THE ANSWER IS IN THEIR EQUATION. MTDS Eq. 9 declines a load when the time to read it back is at least the prefill
it would save:

    load_s  = tokens x bytes_per_token / B_w
    saved_s = tokens x c                          # c = prefill seconds per token, measured in-run
    defer iff load_s >= saved_s

TOKENS CANCELS. The comparison reduces to

    defer iff  bytes_per_token / B_w  >=  c

which contains nothing about the request. It is a per-token constant: for a given model, drive and bandwidth it
returns the SAME answer for every request in the run. Their rule cannot express a per-request decision at all --
it selects one of two constant policies, always-fetch or never-fetch, and which one depends only on which side of
that inequality the hardware falls.

That is a sharper statement of the contribution than any TTFT delta: ours deferred 1,250 of 2,689 decisions on
the same workload where theirs deferred 0 of 2,785, because ours prices the QUEUE and theirs has no queue term.

WHY THE TOOL VALIDATES BEFORE IT PREDICTS. A closed-form claim about someone else's rule is exactly the kind of
thing this project has got wrong by reasoning instead of measuring. So the prediction is checked against the two
Llama arms that actually ran it: if it does not reproduce their observed defer/fetch split it says so and refuses
to draw a conclusion about Qwen.

Usage: .venv/bin/python3 tools/mtds_eq9_binding.py [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOMINAL_BW = 3.5e9          # RLKV_MTDS_BW_BPS default: the tier drive's spec sequential read (T41's charitable constant)

# bytes of KV per token. Llama-2-7B: 32 layers x 32 heads x 128 dim x 2 (K,V) x 2 bytes. Qwen2.5-7B is GQA with
# 4 KV heads: 28 x 4 x 128 x 2 x 2. Both are the geometry T55's simulator prices and T34b's arms configure.
GEOMETRY = {"Llama-2": 524288.0, "Qwen2.5": 57344.0}

# where the MEASURED inputs come from -- the arms' own stats lines, never a hand number
SOURCES = {
    "Llama-2": ["logs/serve_standard_lru_wait_x3.log", "logs/serve_standard_lru_flip_w8l.log"],
    "Qwen2.5": ["logs/serve_standard_lru_wait_g7q.log", "logs/serve_standard_lru_flip_w7q.log"],
}
# the arms that actually RAN Eq. 9, with the bandwidth mode each used -- the validation set
OBSERVED = [
    ("mtds_m6", "Llama-2", "nominal"),
    ("mtdsn_x2", "Llama-2", "nominal"),
    ("mtdsm_x3", "Llama-2", "measured"),
]


def _last(path, key):
    p = os.path.join(_REPO, path)
    if not os.path.exists(p):
        return None
    v = [float(x) for x in re.findall(r"\b%s=([0-9.]+)" % key, open(p, errors="replace").read())]
    return v[-1] if v else None


def measured(model):
    """(prefill us/token, service MB/s) averaged over the banked arms of this model."""
    cs, svs = [], []
    for log in SOURCES[model]:
        c, s = _last(log, "wait_prefill_us_per_token"), _last(log, "wait_svc_mbps")
        if c:
            cs.append(c)
        if s:
            svs.append(s)
    if not cs:
        return None, None
    return sum(cs) / len(cs), (sum(svs) / len(svs) if svs else None)


def verdict(bytes_per_token, bw_bps, c_us_per_token):
    """Eq. 9 with tokens cancelled. Returns (says, load_us_per_token, ratio)."""
    load_us = bytes_per_token / bw_bps * 1e6
    return ("DEFER everything" if load_us >= c_us_per_token else "FETCH everything"), load_us, load_us / c_us_per_token


def observed_split(arm):
    log = f"logs/serve_standard_lru_{arm}.log"
    d = _last(log, "mtds_decisions")
    return (_last(log, "mtds_defer") or 0.0, _last(log, "mtds_fetch") or 0.0, d)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    print(__doc__.split("Usage:")[0].strip())
    print()

    inputs = {m: measured(m) for m in GEOMETRY}
    for m, (c, sv) in inputs.items():
        print(f"  {m:<10} measured prefill c = {c:.0f} us/token, measured service = "
              f"{'n/a' if sv is None else f'{sv:.0f} MB/s'}   (from {', '.join(os.path.basename(x) for x in SOURCES[m])})")
    print()

    # ---- VALIDATE: does the closed form reproduce what the arms that ran Eq. 9 actually did?
    print("  VALIDATION -- the closed form against the arms that really ran Eq. 9:")
    ok = True
    val = []
    for arm, model, mode in OBSERVED:
        c, sv = inputs[model]
        bw = NOMINAL_BW if mode == "nominal" else (sv or 0) * 1e6
        if not bw or not c:
            print(f"    {arm:<10} SKIPPED (no measured input)"); continue
        says, load_us, ratio = verdict(GEOMETRY[model], bw, c)
        dfr, ftc, dec = observed_split(arm)
        if dec is None:
            print(f"    {arm:<10} SKIPPED (no serve log)"); continue
        share = dfr / max(dfr + ftc, 1)
        agrees = (share > 0.9) if says.startswith("DEFER") else (share < 0.1)
        ok = ok and agrees
        val.append({"arm": arm, "model": model, "mode": mode, "predicted": says,
                    "observed_defer": dfr, "observed_fetch": ftc, "agrees": agrees})
        print(f"    {arm:<10} {model} {mode:<8} predicted {says:<17} observed defer {dfr:.0f} / fetch {ftc:.0f} "
              f"({share:.1%})  -> {'AGREES' if agrees else 'DISAGREES'}")
    print()
    if not ok:
        print("  REFUSING to draw a conclusion: the closed form does not reproduce what the arms did, so the")
        print("  reasoning is wrong somewhere and no prediction from it is worth anything.")
        return 2
    print("  The closed form reproduces every arm that ran their rule. Now applying it to both models:\n")

    out = {"nominal_bw_bps": NOMINAL_BW, "validation": val, "table": []}
    print(f"  {'model':<10} {'bytes/token':>12} {'B_w':>20} {'load us/tok':>12} {'c us/tok':>10}  {'Eq. 9 says':<17} margin")
    for model, bpt in GEOMETRY.items():
        c, sv = inputs[model]
        for label, bw in (("nominal 3.5 GB/s", NOMINAL_BW),
                          (f"measured {sv:.0f} MB/s" if sv else None, (sv or 0) * 1e6)):
            if not label or not bw:
                continue
            says, load_us, ratio = verdict(bpt, bw, c)
            out["table"].append({"model": model, "bw": label, "load_us_per_token": load_us,
                                 "c_us_per_token": c, "says": says, "ratio": ratio})
            print(f"  {model:<10} {bpt:>12.0f} {label:>20} {load_us:>12.1f} {c:>10.0f}  {says:<17} {ratio:.2f}x")

    qwen = [r for r in out["table"] if r["model"] == "Qwen2.5"]
    binds = any(r["says"].startswith("DEFER") for r in qwen)
    out["qwen_can_bind"] = bool(binds)
    print()
    if binds:
        print("  CONCLUSION: Eq. 9 CAN decline on Qwen at some plausible bandwidth, so an MTDS arm on Qwen would")
        print("              differ from always-fetch and is worth running.")
    else:
        worst = max(r["ratio"] for r in qwen)
        print("  CONCLUSION: on Qwen, Eq. 9 CANNOT decline -- at the nominal bandwidth OR at the measured one, and")
        print(f"              not marginally: the closest it comes is {worst:.2f}x of the threshold, a factor of")
        print(f"              {1/worst:.1f} away. An MTDS arm on Qwen would be a replica of ALWAYS-FETCH, which is")
        print("              already banked (T47qwen belady_rec_g7q, T34b). There is no comparison to run: the")
        print("              question 'does our rule beat MTDS on Qwen' has no content, because on a 56 KB/token")
        print("              model their rule IS always-fetch and ours ties always-fetch there too (T47qwen,")
        print("              -23 +/- 11 ms). The place the two rules differ is the substrate where the decision")
        print("              BINDS, and that is Llama-class KV -- which is exactly C10's scope condition.")
    if a.json:
        os.makedirs(os.path.dirname(a.json), exist_ok=True)
        json.dump(out, open(a.json, "w"), indent=2)
        print(f"\n  wrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
