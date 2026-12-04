#!/usr/bin/env python3
"""T247 (registered 2026-11-13, docs/notes/t247_estimate_sessions_2026-11-13.md): the estimate in the heavy-writer setting over
THREE sessions a model -- T245's session (c3 / d3) plus two more (Llama-3.1-8B c4, e4; Qwen3-8B d4, e5), T245's runner, arms and
constants unchanged (Llama-3.1-8B p 243 us, R_S 2,198 MB/s; Qwen3-8B p 267 us, 1,376 MB/s).

Why: T245 read one session a model and TIED as registered (x - e -6.29 +- 3.27 and -6.07 +- 3.91 s: 1.9 and 1.6 standard errors).
The estimate loads every hit, so its loss is a few stalled stretches under the writer and one session's 25-request block error is
3.3-3.9 s -- as it was for always-load, whose difference passed two standard errors only pooled over three sessions
(-6.02 +- 1.92, -6.52 +- 2.30). The bars below are set from that measured noise, before the new sessions run.

Read per model, differences per request joined by id, +- the 25-request block standard error; pooled = the mean of the sessions'
differences, each session one weight, se = sqrt(sum se^2) / sessions:
  E1 decision 1 beats the estimate: pooled x - e more than two standard errors below zero AND x - e below zero in every session.
  E2 each session is the setting: x - n within 1.0 s of the model's earlier sessions (Llama-3.1-8B -2.91, Qwen3-8B -2.88 s).
Outcome per model: BEATS THE ESTIMATE (E1 and E2 hold) / TIES THE ESTIMATE (E2 holds, pooled x - e within two standard errors of
zero or a session above zero) / BEHIND THE ESTIMATE (pooled x - e more than two standard errors above zero) / NOT THE SETTING
(E2 fails in a session: that session is not read) / RUNNING (fewer than three sessions readable).

    tools/t247_analysis.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_offline_estimate_heavy_writer as E  # noqa: E402

TH = E.TH
REPO = E.REPO
SESSIONS = (("Llama-3.1-8B", ("lm_c3", "lm_c4", "lm_e4"), "v", -2.91), ("Qwen3-8B", ("lm_d3", "lm_d4", "lm_e5"), "w", -2.88))
E2_S = 1.0


def pool(v):
    """(mean, se, sessions below zero, sessions) of per-session (difference, se) pairs, each session one weight."""
    return (sum(d for d, _ in v) / len(v), sum(s ** 2 for _, s in v) ** 0.5 / len(v), sum(1 for d, _ in v if d < 0), len(v)) if v else None


def reading(sessions, earlier_xn):
    """sessions: {prefix: T245's session dict}. The registered reading of one model."""
    ok = lambda s, k: k in s and not s[k]["bad"]  # noqa: E731
    per = {}
    for p, s in sessions.items():
        if all(ok(s, k) for k in "nex"):
            per[p] = {a + b: TH.paired(s[a]["by"], s[b]["by"]) for a, b in (("x", "e"), ("x", "n"), ("e", "n"))}
    off = sorted(p for p, d in per.items() if abs(d["xn"][0] - earlier_xn) > E2_S)
    xe = pool([d["xe"] for d in per.values()]); xn = pool([d["xn"] for d in per.values()])
    if off:
        return {"per": per, "xe": xe, "xn": xn, "E1": None, "E2": "FAILS", "outcome": "NOT THE SETTING", "off": off}
    if len(per) < len(sessions) or len(per) < 3:
        return {"per": per, "xe": xe, "xn": xn, "E1": None, "E2": None, "outcome": "RUNNING", "off": off}
    e1 = xe[0] < -2 * xe[1] and xe[2] == xe[3]
    out = "BEATS THE ESTIMATE" if e1 else "BEHIND THE ESTIMATE" if xe[0] > 2 * xe[1] else "TIES THE ESTIMATE"
    return {"per": per, "xe": xe, "xn": xn, "E1": "HOLDS" if e1 else "FAILS", "E2": "HOLDS", "outcome": out, "off": off}


def report(root=REPO, out=print):
    res = {}
    out("T247: the estimate in the heavy-writer setting, three sessions a model (registered 11-13; whole-run TTFT per request, s)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    for model, prefixes, letter, xn0 in SESSIONS:
        ss = {p: E.session(p, letter, root) for p in prefixes}; r = reading(ss, xn0); res[model] = (ss, r)
        out(f"  {model}")
        for p, s in ss.items():
            out(f"    {p}: " + ("  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ: " + "; ".join(s[k]["bad"]) + ")" if s[k]["bad"] else "") for k in E.KINDS if k in s) or "no arm yet")
                + (f"   x - e {pm(r['per'][p]['xe'])}   x - n {pm(r['per'][p]['xn'])}" if p in r["per"] else ""))
        means = {k: [s[k]["whole"] for s in ss.values() if k in s and not s[k]["bad"]] for k in E.KINDS}
        out("    means: " + "  ".join(f"{k} {sum(v) / len(v):.2f} ({len(v)})" for k, v in means.items() if v))
        out(f"    pooled x - e {pm(r['xe'])}" + (f" (below zero in {r['xe'][2]} of {r['xe'][3]})" if r["xe"] else "") + f"   pooled x - n {pm(r['xn'])} (earlier sessions {xn0:+.2f})")
        out(f"    E1: {r['E1'] or 'not readable yet'}   E2: {r['E2'] or 'not readable yet'}   OUTCOME: {r['outcome']}" + (f" ({', '.join(r['off'])})" if r["off"] else ""))
    return res


if __name__ == "__main__":
    report()
