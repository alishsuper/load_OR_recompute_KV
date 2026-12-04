#!/usr/bin/env python3
"""T167 -- the rule against never-load and LMCache as shipped, on the fixed copy (the busy load).

    tools/analysis/analyze_rule_on_fixed_copy.py lm_e6 lm_f6 --phase llama|qwen

REGISTERED 2026-10-15, before any arm ran (docs/notes/t167_rule_fixed_copy_2026-10-15.md).

  Per session <prefix> and model: <prefix><p>n_s8b4 (never-load), <prefix><p>z_s8b4 (the rule), <prefix><p>a_s8b4 (LMCache as
    shipped, every hit loaded); stoch_a, B = 4, 1,000 requests, RLKV_FUSED_COPY_FIX=1 in every arm.
  d_never = mean TTFT(rule) - mean TTFT(never-load); d_shipped = mean TTFT(rule) - mean TTFT(LMCache as shipped); ms.
  VERDICTS (two valid sessions):
    Llama-2, the rule against never-load (T146's bar): CONFIRMS "the rule matches the best fixed policy" if d_never <= +300 in both
      sessions; REFUTES if > +300 in both; INCONCLUSIVE otherwise.
    Qwen2.5, never-load as a policy (T146's bar): CONFIRMS "never-load is the wrong fixed policy" if d_never < -300 in both;
      REFUTES if >= -300 in both; INCONCLUSIVE otherwise.
    Both models, the rule against LMCache as shipped: BEATS if d_shipped < -300 in both sessions; TIES if |d_shipped| <= 300 in
      both; LOSES if d_shipped > +300 in both; INCONCLUSIVE otherwise.
  Reported beside them: P50 / P95 differences, the per-request mean difference joined by request id (a naive interval: requests in
    an arm share their waiting; the sessions are the replication), the rule's decision mix.
  VALID per arm: banked with 900 or more answers; the fix's banner (every arm); never-load read min_retrieve_tokens 8192 and loaded
    nothing; LMCache as shipped ran no rule.
"""
import argparse
import json
import math
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BAND = 300.0
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def _text(arm, root):
    p = os.path.join(root or REPO, "logs", f"serve_lmcache_{arm}.log")
    return open(p, errors="replace").read() if os.path.exists(p) else ""


def arm(prefix, phase, kind, root=None):
    """dict(arm, summary, feed, bad) for one arm."""
    name = f"{prefix}{phase[0]}{kind}_s8b4"
    p = os.path.join(root or REPO, "results", "prefetch_ceiling", f"{name}.json")
    if not os.path.exists(p):
        return dict(arm=name, summary=None, feed={}, bad=["not banked"])
    with open(p) as fh:
        s = json.load(fh)["summary"]
    feed = {}
    fp = os.path.join(root or REPO, "logs", f"ttft_feed_{name}.jsonl")
    if os.path.exists(fp):
        with open(fp) as fh:
            for line in fh:
                r = json.loads(line)
                feed[r["rid"]] = r["ttft"]
    t = _text(name, root)
    bad = []
    if s.get("n_ok", 0) < 900:
        bad.append(f"{s.get('n_ok')} answers (need 900)")
    if "RLKV FUSED COPY FIX ACTIVE" not in t:
        bad.append("the fused-copy fix's banner is not in the serve log")
    if kind == "n":
        k = re.findall(r"'min_retrieve_tokens': (\d+)", t)
        if not k or max(int(x) for x in k) != 8192:
            bad.append("never-load did not read min_retrieve_tokens 8192")
    if kind == "a" and "SCHED RULE ACTIVE" in t:
        bad.append("LMCache as shipped ran the rule")
    return dict(arm=name, summary=s, feed=feed, bad=bad)


def paired(a, b):
    """mean per-request TTFT(a) - TTFT(b) over ids in both feeds, ms, with a naive 95 % interval; None under 30 ids."""
    ids = sorted(set(a["feed"]) & set(b["feed"]))
    if len(ids) < 30:
        return None
    d = [(a["feed"][i] - b["feed"][i]) * 1e3 for i in ids]
    m = st.mean(d)
    hw = 1.96 * st.stdev(d) / math.sqrt(len(d))
    return m, m - hw, m + hw, len(d)


def diff(a, b):
    return tuple((a["summary"][k] - b["summary"][k]) * 1e3 for k in ("ttft_mean", "ttft_p50", "ttft_p95"))


def never_word_llama(d):
    return "tie" if d <= BAND else "slower"


def never_word_qwen(d):
    return "faster" if d < -BAND else "not"


def shipped_word(d):
    return "beats" if d < -BAND else "loses" if d > BAND else "ties"


def verdict(words, yes, no):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    if all(w == yes for w in words):
        return "CONFIRMS"
    if all(w == no for w in words):
        return "REFUTES"
    return "INCONCLUSIVE"


def shipped_verdict(words):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    for w, name in (("beats", "BEATS"), ("ties", "TIES"), ("loses", "LOSES")):
        if all(x == w for x in words):
            return name
    return "INCONCLUSIVE"


def report(prefixes, phase, root=None, out=print):
    out(f"T167 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    wn, ws = [], []
    for p in prefixes:
        n, z, a = (arm(p, phase, k, root) for k in ("n", "z", "a"))
        out(f"\n== {p} ({phase}, the busy load, the fixed copy)")
        for r in (n, z, a):
            if r["summary"]:
                s = r["summary"]
                out(f"  {r['arm']:<16} n_ok {s['n_ok']:>4}  TTFT mean {s['ttft_mean'] * 1e3:>8,.0f}  P50 {s['ttft_p50'] * 1e3:>8,.0f}  "
                    f"P95 {s['ttft_p95'] * 1e3:>8,.0f} ms" + (f"   INVALID: {'; '.join(r['bad'])}" if r["bad"] else ""))
            else:
                out(f"  {r['arm']:<16} -- not banked --")
        if n["bad"] or z["bad"]:
            wn.append(None)
        else:
            dn = diff(z, n); pn = paired(z, n)
            out(f"  the rule - never-load:          {dn[0]:+,.0f} ms (P50 {dn[1]:+,.0f}, P95 {dn[2]:+,.0f})"
                + (f"; per request {pn[0]:+,.0f} [{pn[1]:+,.0f}, {pn[2]:+,.0f}], n {pn[3]}" if pn else ""))
            wn.append(never_word_llama(dn[0]) if phase == "llama" else never_word_qwen(dn[0]))
        if a["bad"] or z["bad"]:
            ws.append(None)
        else:
            ds = diff(z, a); ps = paired(z, a)
            out(f"  the rule - LMCache as shipped:  {ds[0]:+,.0f} ms (P50 {ds[1]:+,.0f}, P95 {ds[2]:+,.0f})"
                + (f"; per request {ps[0]:+,.0f} [{ps[1]:+,.0f}, {ps[2]:+,.0f}], n {ps[3]}" if ps else ""))
            ws.append(shipped_word(ds[0]))
    if phase == "llama":
        out(f"\nVERDICT (llama), the rule matches never-load: {verdict(wn, 'tie', 'slower')}")
    else:
        out(f"\nVERDICT (qwen), never-load is the wrong fixed policy: {verdict(wn, 'faster', 'not')}")
    out(f"VERDICT ({phase}), the rule against LMCache as shipped: {shipped_verdict(ws)}")
    return wn, ws


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.phase, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
