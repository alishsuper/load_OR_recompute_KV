#!/usr/bin/env python3
"""T155 step b -- the rule against both fixed policies on a drive whose state changes (Qwen2.5, a co-tenant writer on the tier's
SSD switched on and off inside every arm).

    tools/t155_analysis.py lm_c1            (one session)
    tools/t155_analysis.py lm_c1 lm_c2      (the registered verdict)

REGISTERED 2026-10-12, before any arm ran (docs/notes/t155b_cotenant_phases_2026-10-12.md).

  Per session, three arms (scripts/t155_cotenant_phases.sh), Qwen2.5 at the busy load, 1,000 requests, the page cache evicted, and
    the co-tenant writer at full speed on completions 250-499 and 750-999 (tools/cotenant_phases.sh): never-load (qn), LMCache
    as shipped, which always loads (qa), and the rule with its one-chunk probe (qz).
  d = mean TTFT(the rule) - min(mean TTFT(never-load), mean TTFT(always-load)), ms, per session.
  CONFIRMS "the rule beats both fixed policies when the drive's state changes" if d < -300 ms in EVERY valid session (two at
    least); REFUTES if d >= -300 ms in every valid session; INCONCLUSIVE otherwise.
  Reported beside it, not judged: the per-request differences joined by id (rule - never-load, rule - always-load) with naive
    intervals; each arm's mean in the writer's phases and in the quiet ones (by completion order); the rule's decisions per phase
    (load, CPU part, recompute, probe); the writer's bytes; the device's reads.
  VALID per session: all three arms banked, none VOID or stopped by its effect gate; in every arm the writer ran in both of its
    phases (two COTENANT ON lines) and wrote at least 50 GB; the never-load arm read min_retrieve_tokens 8192; the as-shipped arm
    carries no rule banner; the rule arm carries the rule and the probe banners.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHASE_REQS = 250
BAR_MS = -300.0
MIN_SESSIONS = 2
ARMS = (("qn", "never-load"), ("qa", "always-load (as shipped)"), ("qz", "the rule + probe"))
DEC_RE = re.compile(r"RLKV-DEC req=\S*?(rlkv\d{6})\S* .*?class=(\w+)")
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def _p(root, *parts):
    return os.path.join(root or REPO, *parts)


def feed(arm, root=None):
    """[(rid, ttft_ms)] in completion order."""
    out = []
    try:
        with open(_p(root, "logs", f"ttft_feed_{arm}.jsonl")) as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                    out.append((d["rid"], float(d["ttft"]) * 1e3))
                except (ValueError, KeyError):
                    continue
    except OSError:
        pass
    return out


def writer_on(index, phase_reqs=PHASE_REQS):
    """The co-tenant's phase for the request that completed index-th (0-based): on in [P, 2P), [3P, 4P), ..."""
    return (index // phase_reqs) % 2 == 1


def _text(path):
    try:
        with open(path, errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _counter(text, key):
    v = re.findall(r"\b%s=(\d+)" % re.escape(key), text)
    return max(int(x) for x in v) if v else 0


def cotenant(arm, root=None):
    t = _text(_p(root, "logs", f"cotenant_{arm}.log"))
    gb = sum(int(m) for m in re.findall(r"^DONE (\d+)", t, re.M)) / 1e9
    return t.count("COTENANT ON"), gb, t.count("STOPPED BY ITSELF")


def read_arm(arm, root=None):
    r = {"arm": arm, "banked": False}
    try:
        with open(_p(root, "results", "prefetch_ceiling", arm + ".json")) as fh:
            s = json.load(fh).get("summary", {})
        r["banked"] = bool(s.get("n_ok")); r["mean"] = (s.get("ttft_mean") or 0) * 1e3   # the summary is in seconds
    except (OSError, ValueError):
        pass
    r["feed"] = feed(arm, root)
    text = _text(_p(root, "logs", f"serve_lmcache_{arm}.log"))
    r["rule"] = "SCHED RULE ACTIVE" in text; r["probe_on"] = "SCHED PROBE ACTIVE" in text
    r["fix"] = "RLKV FUSED COPY FIX ACTIVE" in text                  # T168 (10-16): T163's copy, required by tools/t168_analysis.py
    k = re.findall(r"'min_retrieve_tokens': (\d+)", text)
    r["k"] = max(int(x) for x in k) if k else None
    r["probes"] = _counter(text, "sched_probe")
    dec = {}
    for m in DEC_RE.finditer(text):
        dec[m.group(1)] = m.group(2)                       # the LAST decision line per request (its admission)
    r["dec"] = dec
    try:
        with open(_p(root, "logs", f"device_reads_{arm}.json")) as fh:
            r["dev_gb"] = json.load(fh).get("bytes_read", 0) / 1e9
    except (OSError, ValueError):
        r["dev_gb"] = None
    r["ct_on"], r["ct_gb"], r["ct_capped"] = cotenant(arm, root)
    r["effect_fail"] = os.path.exists(_p(root, "logs", f".effect_fail_{arm}"))
    r["void"] = os.path.exists(_p(root, "logs", f".substrate_void_{arm}"))
    return r


def problems(kind, r, require_fix=False):
    bad = []
    if not r["banked"]:
        return ["not banked"]
    if r["void"] or r["effect_fail"]:
        bad.append("VOID or stopped by its effect gate")
    if r["ct_on"] < 2 or r["ct_gb"] < 50:
        bad.append(f"the co-tenant ran {r['ct_on']} phase(s) and wrote {r['ct_gb']:.0f} GB (need 2 and >= 50)")
    if kind == "qn" and r["k"] != 8192:
        bad.append(f"never-load read min_retrieve_tokens={r['k']}, not 8192")
    if kind == "qa" and r["rule"]:
        bad.append("the as-shipped arm carries the rule's banner")
    if kind == "qz" and not (r["rule"] and r["probe_on"]):
        bad.append("the rule arm lacks the rule or the probe banner")
    if require_fix and not r.get("fix"):
        bad.append("the fused-copy fix's banner is not in the serve log")
    return bad


def phase_means(r):
    on = [t for i, (_, t) in enumerate(r["feed"]) if writer_on(i)]
    off = [t for i, (_, t) in enumerate(r["feed"]) if not writer_on(i)]
    return (st.mean(on) if on else None), (st.mean(off) if off else None), len(on), len(off)


def paired(a, b):
    """mean (a - b) per request joined by id, ms, with a naive 95 % interval; None under 30 pairs."""
    tb = dict(b["feed"])
    d = [t - tb[rid] for rid, t in a["feed"] if rid in tb]
    if len(d) < 30:
        return None
    m = st.mean(d); se = st.stdev(d) / len(d) ** 0.5
    return m, m - 1.96 * se, m + 1.96 * se, len(d)


def decisions_by_phase(r):
    idx = {rid: i for i, (rid, _) in enumerate(r["feed"])}
    out = {"on": {}, "off": {}}
    for rid, cls in r["dec"].items():
        if rid in idx:
            ph = "on" if writer_on(idx[rid]) else "off"
            out[ph][cls] = out[ph].get(cls, 0) + 1
    return out


def session(prefix, root=None, out=print, require_fix=False):
    rs = {k: read_arm(f"{prefix}{k}_s8b4", root) for k, _ in ARMS}
    bad = {k: problems(k, rs[k], require_fix) for k, _ in ARMS}
    valid = not any(bad.values())
    out(f"\n== {prefix}: {'VALID' if valid else 'INVALID'}")
    for k, name in ARMS:
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_s8b4  {name}: not banked"); continue
        on, off, n_on, n_off = phase_means(r)
        out(f"  {prefix}{k}_s8b4  {name:26s} mean {r['mean']:>9,.0f} ms | writer on {on or 0:>9,.0f} (n {n_on}) | quiet {off or 0:>9,.0f} "
            f"(n {n_off}) | device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB"
            + (f" | probes {r['probes']}" if k == "qz" else "") + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
    if not all(rs[k]["banked"] for k, _ in ARMS):
        return None
    z, n, a = rs["qz"], rs["qn"], rs["qa"]
    best = min(n["mean"], a["mean"]); d = z["mean"] - best
    out(f"  d = the rule - the better fixed policy ({'never-load' if n['mean'] <= a['mean'] else 'always-load'}): {d:+,.0f} ms (bar {BAR_MS:+,.0f})")
    for other, name in ((n, "never-load"), (a, "always-load")):
        p = paired(z, other)
        if p:
            out(f"  the rule - {name}, per request joined by id: {p[0]:+,.0f} [{p[1]:+,.0f}, {p[2]:+,.0f}] over {p[3]}")
    dp = decisions_by_phase(z)
    out(f"  the rule's decisions, writer on: {dp['on']} | quiet: {dp['off']}")
    return d if valid else None


def verdict(ds):
    v = [d for d in ds if d is not None]
    if len(v) < MIN_SESSIONS:
        return f"PENDING ({len(v)} valid session(s), {MIN_SESSIONS} needed)"
    if all(d < BAR_MS for d in v):
        return "CONFIRMS"
    if all(d >= BAR_MS for d in v):
        return "REFUTES"
    return "INCONCLUSIVE"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("(T155b) REGISTERED " + REGISTRATION)
    ds = [session(p, a.root) for p in a.prefixes]
    print(f"\nVERDICT: {verdict(ds)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
