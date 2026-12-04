#!/usr/bin/env python3
"""T198 -- the preload under the Mooncake conversation trace, Llama-3: the rule alone, + the plain preload, + the gated timing choice.

    tools/analysis/analyze_preload_conversation_trace.py lm_k4 lm_m4

REGISTERED 2026-10-26, before any arm ran (docs/notes/t198_trace_preload_2026-10-26.md).

  Per session, three arms (scripts/t198_trace_preload.sh = T190's runner but the named lines) on Llama-3-8B TP=2 under the trace
  re-tokenized for it (data/workload/mcconv1500t, 1,500 requests, open loop at 0.9 requests/s), B = 4, disk on, our copy: z the rule
  alone, p + the plain preload at arrival (T185's), o + the gated timing choice (T193's). Sessions k4 (forward) and m4 (reverse). Per
  request joined by id, ms.
  (1) "The timing choice never hurts under the trace": CONFIRMS if (o - z) <= +300 ms in both sessions; REFUTES if > +300 in both;
      INCONCLUSIVE otherwise.
  (2) "The wait hides a load under the trace's arrivals": CONFIRMS if (p - z) < -300 ms in both sessions; REFUTES if >= -300 in both;
      INCONCLUSIVE otherwise.
  Reported beside, never judged: (o - z) against (p - z), the mean queue wait per arm (vLLM's queue-time histogram, the arm's metrics
  snapshot), the preload's counters, the timing choice's share preloaded and its gate; T190's Llama-3 rule arms (2,367 / 2,387 ms,
  a mean queue wait of 1.2 s). VALID per arm: T167's checks (the answers, the fix's banner) and the arm's banners.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as EG  # noqa: E402  (_max_counter)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm; paired; verdict)
import analyze_timing_choice_full_rate as T87  # noqa: E402  (the fit's counters)
import analyze_outcome_gate as T93  # noqa: E402  (the gate's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, STATE = "t", "mc"
KINDS = (("z", "the rule alone"), ("p", "+ the plain preload"), ("o", "+ the gated timing choice"))
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE",), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "o": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
T190_RULE = {"lm_r0": 2367, "lm_v0": 2387}
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")


def queue_wait_s(arm, root=None):
    """The arm's mean queue wait, seconds, from its metrics snapshot (vLLM's request_queue_time histogram); None when absent."""
    p = os.path.join(root or os.getcwd(), "logs", f"metrics_{arm}.prom")
    if not os.path.exists(p):
        return None
    t = open(p, errors="replace").read()
    s = sum(float(x) for x in re.findall(r"^vllm:request_queue_time_seconds_sum\{[^}]*\} ([0-9.e+-]+)", t, re.M))
    c = sum(float(x) for x in re.findall(r"^vllm:request_queue_time_seconds_count\{[^}]*\} ([0-9.e+-]+)", t, re.M))
    return s / c if c else None


def load_session(prefix, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER) for k, _ in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k in ("p", "o"):
            a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
        if k == "o":
            a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t)
        a["wait_s"] = queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    dp, do = T7.K.paired(arms["p"], arms["z"]), T7.K.paired(arms["o"], arms["z"])
    if dp is None or do is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    means = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS}
    return dict(bad=[], arms=arms, means=means, dp=dp, do=do)


def report(prefixes, root=None, out=print):
    out(f"T198 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    v1, v2 = [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); v1.append(None); v2.append(None)
            continue
        m, a = s["means"], s["arms"]
        waits = ", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k, _ in KINDS if a[k]["wait_s"] is not None) or "no snapshot"
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | p {m['p']:,.0f} | o {m['o']:,.0f} ms; the mean queue wait {waits}")
        out(f"    p - z {s['dp'][0]:+,.0f} [{s['dp'][1]:+,.0f}, {s['dp'][2]:+,.0f}]; o - z {s['do'][0]:+,.0f} [{s['do'][1]:+,.0f}, {s['do'][2]:+,.0f}] (n {s['do'][3]})")
        c, g = a["o"]["counters"], a["o"]["gate"]
        out(f"    preload: p {a['p']['pf']}, o {a['o']['pf']}; the timing choice: share preloaded {c['share'] if c['share'] is None else round(c['share'], 2)} of "
            f"{c['pf_fit_checked']} weighed, the gate refused {g['pf_skip_outcome']}")
        v1.append(s["do"][0]); v2.append(s["dp"][0])
    out(f"VERDICT (1) the timing choice never hurts under the trace (o - z <= +{BAND:.0f} in both): {T7.verdict(v1, lambda d: d <= BAND, lambda d: d > BAND)}")
    out(f"VERDICT (2) the wait hides a load under the trace's arrivals (p - z < -{BAND:.0f} in both): {T7.verdict(v2, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out("T190's Llama-3 rule arms under the same trace: " + ", ".join(f"{k} {v:,} ms" for k, v in T190_RULE.items()) + "; mean queue wait 1.2 s")
    return v1, v2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)


if __name__ == "__main__":
    main()
