#!/usr/bin/env python3
"""The SEARCHING time per request, read offline from the banked arms (Prof. Du's 10-09 question: "how do we count the
searching time?"). Two pieces, both measured in the scheduler process at admission:
  * the lookup: the scheduler asks LMCache's index which chunks are cached and where -- a socket round trip to the worker's
    lookup server. In the rule/coin arms the RLKV-DEC line carries it per request as rtt_us; in never-load arms (no rule) the
    term timers carry it as term_lookup_calls / term_lookup_us (sum) / term_lookup_us_max.
  * the pricing: our rule's arithmetic over the three cuts, rule_us per request on the RLKV-DEC line.
vLLM's own GPU prefix match (a hash lookup per 16-token block) is not timed by us; it is microseconds per request.

    tools/search_time_reading.py ARM [ARM ...]
"""
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(REPO, "logs")
DEC_RE = re.compile(r"RLKV-DEC req=\S+ .*?rtt_us=(\d+) rule_us=(\d+)")


def _pct(v, q):
    v = sorted(v); i = max(0, min(len(v) - 1, int(round(q * (len(v) - 1)))))
    return v[i]


def read_arm(arm, root=None):
    p = os.path.join(root or LOGS, f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    text = open(p, errors="replace").read()
    rtt = [int(a) / 1000.0 for a, _ in DEC_RE.findall(text)]; rule = [int(b) / 1000.0 for _, b in DEC_RE.findall(text)]
    out = {"arm": arm, "n_dec": len(rtt)}
    if rtt:
        out.update(rtt_mean=st.mean(rtt), rtt_p50=_pct(rtt, 0.5), rtt_p90=_pct(rtt, 0.9), rtt_max=max(rtt),
                   rule_mean=st.mean(rule), rule_p90=_pct(rule, 0.9), rule_max=max(rule))
    calls = [int(x) for x in re.findall(r"term_lookup_calls=(\d+)", text)]
    us = [int(x) for x in re.findall(r"term_lookup_us=(\d+)", text)]
    mx = [int(x) for x in re.findall(r"term_lookup_us_max=(\d+)", text)]
    if calls and us and max(calls) > 0:
        out.update(lk_calls=max(calls), lk_mean=max(us) / max(calls) / 1000.0, lk_max=(max(mx) if mx else 0) / 1000.0)
    return out


def row(r):
    if r is None:
        return "  (no serve log)"
    s = f"  {r['arm']:<16}"
    if r["n_dec"]:
        s += (f" lookup rtt: n {r['n_dec']:>4} mean {r['rtt_mean']:5.2f} P50 {r['rtt_p50']:5.2f} P90 {r['rtt_p90']:5.2f} max {r['rtt_max']:6.2f} ms"
              f" | pricing: mean {r['rule_mean']:5.2f} P90 {r['rule_p90']:5.2f} max {r['rule_max']:5.2f} ms"
              f" | both, mean {r['rtt_mean'] + r['rule_mean']:5.2f} ms")
    elif "lk_calls" in r:
        s += f" LMCache's lookup alone (never-load arm): n {r['lk_calls']:>4} mean {r['lk_mean']:5.2f} max {r['lk_max']:6.2f} ms"
    else:
        s += " no searching-time record"
    return s


def main(argv=None):
    arms = (argv if argv is not None else sys.argv[1:])
    print("searching time per request (ms), measured in the scheduler at admission:")
    for a in arms:
        print(row(read_arm(a)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
