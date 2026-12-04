#!/usr/bin/env python3
"""T181 -- the measured defer's pilot: never-load, the preload, + stop at admission, + SGLang's fixed timeout, + our measured defer.

    tools/analysis/analyze_measured_defer_pilot.py lm_p9 lm_q9

REGISTERED 2026-10-19, before any arm ran (docs/notes/t181_defer_pilot_2026-10-19.md).

  Per session, five arms (scripts/t181_defer_pilot.sh), Llama-2 at the busy load, the rule deciding, disk on, the page cache evicted,
  our copy, 1,000 requests: n never-load; p the rule + T150's preload (read 2 chunks at a time); b the same + stop at admission;
  t the same + SGLang's fixed timeout; d the same + the measured defer. Per request joined by id, ms, 95 % interval.
  (1) "Deferral makes the preload pay": CONFIRMS if TTFT(d) - TTFT(n) < -300 ms in both sessions; REFUTES if >= -300 in both;
      INCONCLUSIVE otherwise.
  (2) "The measured bound beats the fixed one": CONFIRMS if TTFT(d) - TTFT(t) < -300 ms in both sessions; REFUTES if >= -300 in
      both; INCONCLUSIVE otherwise.
  Reported: every arm's mean and P95; the ladder p - n, b - p, t - b, d - b; the deferrals (requests deferred, mean and longest,
  how they ended) in t and d; the share of prefetched hits CPU-resident at admission per arm. VALID per arm: >= 900 answers, the
  fix's banner, the arm's own banners (never-load at 8,192 without the rule; the preload under the rule; the stop where named; the
  defer's mode where named) and the effect gate's verdicts (an arm it stopped is void).
"""
import argparse
import json
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_rule_on_fixed_copy as K   # noqa: E402  (paired, _text, BAND)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = K.BAND
KINDS = (("n", "never-load"), ("p", "the preload"), ("b", "+ stop at admission"), ("t", "+ the fixed timeout"), ("d", "+ the measured defer"))
DEC = re.compile(r"RLKV-DEC .* defer_ms=(\d+) defers=(\d+) defer_end=(\w+)")


def _counter(text, key):
    v = [int(x) for x in re.findall(r"\b%s=(\d+)" % re.escape(key), text)]
    return max(v) if v else 0


def arm(prefix, kind, root=None):
    """dict(arm, summary, feed, bad, text) for one arm, with the kind's own checks."""
    name = f"{prefix}l{kind}_s8b4"
    p = os.path.join(root or REPO, "results", "prefetch_ceiling", f"{name}.json")
    if not os.path.exists(p):
        return dict(arm=name, summary=None, feed={}, bad=["not banked"], text="")
    with open(p) as fh:
        s = json.load(fh)["summary"]
    feed = {}
    fp = os.path.join(root or REPO, "logs", f"ttft_feed_{name}.jsonl")
    if os.path.exists(fp):
        with open(fp) as fh:
            for line in fh:
                r = json.loads(line)
                feed[r["rid"]] = r["ttft"]
    t = K._text(name, root)
    bad = []
    if s.get("n_ok", 0) < 900:
        bad.append(f"{s.get('n_ok')} answers (need 900)")
    if "RLKV FUSED COPY FIX ACTIVE" not in t:
        bad.append("the fused-copy fix's banner is not in the serve log")
    if os.path.exists(os.path.join(root or REPO, "logs", f".effect_fail_{name}")):
        bad.append("stopped by its effect gate")
    rule, pf = "SCHED RULE ACTIVE" in t, "PREFETCH AT ARRIVAL ACTIVE" in t
    if kind == "n":
        k = re.findall(r"'min_retrieve_tokens': (\d+)", t)
        if not k or max(int(x) for x in k) != 8192:
            bad.append("never-load did not read min_retrieve_tokens 8192")
        if rule or pf:
            bad.append("never-load carries the rule's or the preload's banner")
    else:
        if not (rule and pf):
            bad.append("the preload arm lacks the rule's or the preload's banner")
        if kind in "btd" and "stop_at_admission=1" not in t:
            bad.append("no stop-at-admission banner")
        if kind == "p" and "stop_at_admission=1" in t:
            bad.append("the preload-alone arm carries the stop")
        mode = re.findall(r"PREFETCH DEFER ACTIVE mode=(\w+)", t)
        want = {"t": "timeout", "d": "measured"}.get(kind)
        if want and want not in mode:
            bad.append(f"the defer's banner is not mode={want}")
        if not want and mode:
            bad.append(f"a defer banner ({mode[0]}) in an arm without one")
    return dict(arm=name, summary=s, feed=feed, bad=bad, text=t)


def deferrals(text):
    """(requests deferred, mean defer_ms, max defer_ms, {ending: n}) from the decision lines."""
    rows = [(int(ms), int(n), end) for ms, n, end in DEC.findall(text) if int(n) > 0]
    ends = {}
    for _ms, _n, end in DEC.findall(text):
        ends[end] = ends.get(end, 0) + 1
    return len(rows), (st.mean(r[0] for r in rows) if rows else 0.0), max((r[0] for r in rows), default=0), ends


def resident_share(text):
    c, m, d = (_counter(text, k) for k in ("pf_admit_cpu_only", "pf_admit_mixed", "pf_admit_disk_only"))
    return (c / (c + m + d)) if (c + m + d) else None


def verdict(ds):
    if len(ds) < 2 or any(d is None for d in ds):
        return "PENDING"
    if all(d < -BAND for d in ds):
        return "CONFIRMS"
    if all(d >= -BAND for d in ds):
        return "REFUTES"
    return "INCONCLUSIVE"


def session(prefix, root=None, out=print):
    arms = {k: arm(prefix, k, root) for k, _ in KINDS}
    out(f"\n== {prefix}")
    for k, name in KINDS:
        a = arms[k]
        if a["bad"] == ["not banked"]:
            out(f"  {a['arm']}  {name:22s} not banked"); continue
        s = a["summary"]
        line = f"  {a['arm']}  {name:22s} mean {s['ttft_mean'] * 1e3:>8,.0f} ms  P95 {s['ttft_p95'] * 1e3:>8,.0f}"
        if k in "ptbd":
            r = resident_share(a["text"])
            line += f"  CPU-resident at admission {r:.0%}" if r is not None else ""
        if k in "td":
            n, mean, mx, ends = deferrals(a["text"])
            line += f"  deferred {n} (mean {mean:,.0f} ms, longest {mx:,}); ended {ends}"
        if a["bad"]:
            line += f"  INVALID: {'; '.join(a['bad'])}"
        out(line)
    if any(a["bad"] for a in arms.values()):
        return None, None
    pairs = (("p", "n"), ("b", "p"), ("t", "b"), ("d", "b"), ("d", "n"), ("d", "t"))
    res = {}
    for x, y in pairs:
        p = K.paired(arms[x], arms[y])
        res[(x, y)] = p
        out(f"  {x} - {y}: " + ("-" if p is None else f"{p[0]:+,.0f} [{p[1]:+,.0f}, {p[2]:+,.0f}] ms over {p[3]}"))
    dn, dt = res[("d", "n")], res[("d", "t")]
    return (dn[0] if dn else None), (dt[0] if dt else None)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T181 REGISTERED " + REGISTRATION.splitlines()[0])
    d1, d2 = [], []
    for p in a.prefixes:
        x, y = session(p, a.root)
        d1.append(x); d2.append(y)
    print(f"\nVERDICT (1) deferral makes the preload pay (d - never-load < -300 in both): {verdict(d1)}")
    print(f"VERDICT (2) the measured bound beats the fixed one (d - the timeout < -300 in both): {verdict(d2)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
