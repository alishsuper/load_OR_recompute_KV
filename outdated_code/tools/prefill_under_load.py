#!/usr/bin/env python3
"""p AS A FUNCTION OF LOAD -- the recompute term the rule holds constant (T113, 2026-09-22).

The professors asked on 09-21 whether the recompute time accounts for the load on the GPU. It does not: the rule prices a hit
against `PREFILL_US_PER_TOKEN`, a constant measured offline (300 µs/token on Llama-2, 240 on Qwen2.5). T112 showed the constant is
already wrong 34 % of the time on Llama and 61 % on Qwen at ONE offered load, with a 4.1x range inside a single arm.

This derives the same quantity per ARM, so a sweep of arms at different load gives p(load) directly -- and it needs no new hook on
the serving path, because both halves are already recorded:

  * vLLM's own `vllm:request_prefill_time_seconds` histogram, scraped to logs/metrics_<arm>.prom before each teardown (T123);
  * the tokens each request actually had to prefill, from the client's banked rows and LMCache's own per-request hit line.

WHAT THE NUMBER IS, said precisely. vLLM's prefill timer measures a request's prefill from its first scheduled step to its last,
so under chunked prefill it INCLUDES the time its chunks waited while other requests used the step budget. That is not "GPU time
per token" -- and it is the right quantity for this rule, which must predict how long recomputing will actually take for THIS
request under the load it will meet, not how long the arithmetic would take alone. Both readings are printed: seconds per token
as experienced (`p_exp`), and the share of the arm's requests whose experienced rate exceeds the constant the rule used.

    tools/prefill_under_load.py lm_p1lm4_c1 lm_p1lm4_c4 ...   [--c-us 300]
"""
import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
from t123_analysis import hist_quantile, parse_prom_histograms  # noqa: E402

# The engine's own per-request line carries all three quantities: the prompt, what vLLM's prefix cache already had, and what
# LMCache found. Tokens the GPU must prefill = total - max(computed, hit): LMCache only adds what the GPU did not already have
# (that is exactly its `need_to_load = hit - computed`, floored at zero).
# 0.5.4 prints, per request, what the GPU already had (computed), what LMCache MATCHED (hit) and -- after the decision -- what it
# will LOAD ("need to load: N"; a declined hit prints "but need to load: 0 < min_retrieve K"). Group 4 is optional so that older
# logs without it still parse.
REQ_RE = re.compile(r"Total tokens (\d+), Inference Engine computed tokens: (\d+), LMCache hit tokens: (\d+)(?:, (?:but )?need to load: (\d+))?")
DEFAULT_C_US = {"llama": 300.0, "qwen": 240.0}


def prefilled_per_request(m):
    """Tokens the GPU had to prefill for ONE request line. With the loaded count on the line (0.5.4), it is total - computed -
    loaded: a hit that LMCache matched but DECLINED (K, the rule) is prefilled, not subtracted -- the 09-23 T115 read had every
    declined hit's tokens missing from the prefill, so p read as ~1 us/token on the K arms. Without it (older logs): total -
    max(computed, hit), because LMCache only supplies what the GPU did not already have (adding the two double-counts)."""
    total, computed, hit = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if m.group(4) is not None:
        return max(total - computed - int(m.group(4)), 1)
    return max(total - max(computed, hit), 1)


def prefilled_from_text(text):
    """(mean tokens prefilled per request, mean hit, n) over every per-request line in `text`; (None, None, 0) if there is none."""
    pre, hits = [], []
    for m in REQ_RE.finditer(text):
        pre.append(prefilled_per_request(m))
        hits.append(int(m.group(3)))
    if not pre:
        return None, None, 0
    return sum(pre) / len(pre), sum(hits) / len(hits), len(pre)


def prefilled_tokens(arm):
    """(mean tokens the GPU had to prefill, mean hit, n, why) -- parsed per request from the engine's own log, not a mean of means."""
    sl = os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(sl):
        return None, None, 0, "no serve log"
    with open(sl, errors="replace") as fh:
        toks, hit, n = prefilled_from_text(fh.read())
    if not n:
        return None, None, 0, "the engine logged no per-request line"
    return toks, hit, n, None


def row(arm, c_us):
    out = {"arm": arm}
    pm = os.path.join(REPO, "logs", f"metrics_{arm}.prom")
    if not os.path.exists(pm):
        out["note"] = "no /metrics snapshot (only arms run since T123 carry one)"
        return out
    with open(pm, errors="replace") as fh:
        h = parse_prom_histograms(fh.read())
    pre = h.get("prefill")
    if not pre:
        out["note"] = "the prefill histogram is empty"
        return out
    out["prefill_mean_s"] = pre["sum"] / pre["count"]
    out["prefill_p95_s"] = hist_quantile(pre, 0.95)
    out["n"] = int(pre["count"])
    q = h.get("queue")
    if q:
        out["queue_mean_s"] = q["sum"] / q["count"]
    toks, hit, n_req, why = prefilled_tokens(arm)
    out["hit_mean_tokens"] = round(hit) if hit is not None else None
    out["n_requests"] = n_req
    if toks is None:
        out["note"] = why
        return out
    out["prefilled_tokens"] = round(toks)
    out["p_exp_us"] = 1e6 * out["prefill_mean_s"] / toks
    out["p_exp_p95_us"] = 1e6 * out["prefill_p95_s"] / toks
    out["over_constant"] = out["p_exp_us"] / c_us
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("arms", nargs="+")
    ap.add_argument("--c-us", type=float, default=None, help="the constant the rule used; default by model name in the arm")
    a = ap.parse_args(argv)
    print(__doc__.split("\n\n")[0])
    print("\n  p_exp = the prefill a request EXPERIENCED per token it had to prefill (includes waiting for the step budget --")
    print("  see the header). The rule's constant is what it priced recompute with.\n")
    print(f"  {'arm':22s} {'n':>5} {'hit tok':>8} {'prefilled':>10} {'prefill mean':>13} {'p_exp':>9} {'p_exp p95':>10} {'vs const':>9}")
    for arm in a.arms:
        c_us = a.c_us or (DEFAULT_C_US["qwen"] if "q" in arm.split("_")[1][:3] else DEFAULT_C_US["llama"])
        r = row(arm, c_us)
        if "p_exp_us" not in r:
            print(f"  {arm:22s} -- {r.get('note', 'no data')}")
            continue
        print(f"  {arm:22s} {r['n']:>5} {r['hit_mean_tokens']:>8} {r['prefilled_tokens']:>10} "
              f"{r['prefill_mean_s']*1000:>11,.0f}ms {r['p_exp_us']:>7.0f}us {r['p_exp_p95_us']:>8.0f}us "
              f"{r['over_constant']:>8.2f}x  (const {c_us:.0f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
