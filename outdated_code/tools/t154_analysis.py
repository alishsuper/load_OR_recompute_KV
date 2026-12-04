#!/usr/bin/env python3
"""T154 -- prefetch during the wait, pilot 3 (the realized drive rate): does the prefetch, fitted to the wait at the rate the promotions
realize and with half the pinned share, beat the best fixed policy on Llama-2 at the busy load?

    tools/t154_analysis.py lm_i1                 (one session: its table, PENDING)
    tools/t154_analysis.py lm_i1 lm_i2           (two or more: the registered verdict)

T150's reader with the treatment family lw and the busy load only (tools/t150_analysis.py), T152's lever counters, and two lines of
its own per treatment arm: the realized rate the fits were priced at, and the prefetched requests the rule LOADED against those it
RECOMPUTED, compared on their time AFTER the wait in line (TTFT minus the wait_ms the decision line carries) -- the comparison T150 and
T152 could only make on whole TTFTs, where the requests whose promotion finished are the ones that waited longest.

REGISTERED 2026-10-12, before any arm ran (docs/notes/t154_prefetch_v3_2026-10-12.md).

  Per session, three arms (scripts/t154_prefetch_v3.sh): never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192), the rule (T118's arm) and the
  rule + prefetch v3, at the busy load (stoch_a); B=4, 1,000 requests, hiloc4800L, the CPU tier 24 GB per rank in every arm, every load
  read from the device.
  d = mean TTFT(rule + prefetch v3) - mean TTFT(never-load), ms, per session.
  CONFIRMS "prefetch during the wait, priced at the drive's realized rate, beats the best fixed policy on Llama-2 at the busy load" if
    d < -300 ms in EVERY valid session; REFUTES it if d >= -300 ms in every valid session; INCONCLUSIVE otherwise.
  A verdict needs at least two valid sessions. Reported beside it, not judged: the rule + prefetch v3 against the rule alone; P50 and
    P95; the per-request differences joined by id; the levers' counters; the realized rate; the after-the-wait comparison.
  VALID per session: T152's validity with the treatment family lw (T150's, the levers banner, pf_admits_seen > 0, pf_fit_checked > 0)
    AND the realized-rate banner with pf_real_samples > 0.
"""
import argparse
import contextlib
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t150_analysis as B  # noqa: E402
import t152_analysis as L  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
DEC_WAIT = re.compile(r"RLKV-DEC req=(\S+) .*?class=(\w+) .*? pf=1 wait_ms=(\d+)")


@contextlib.contextmanager
def lw():
    old = B.TREAT, B.FAMILY, B.LOADS
    B.TREAT, B.FAMILY, B.LOADS = "lw", ("ln", "lz", "lw"), ("s8b4",)
    try:
        yield
    finally:
        B.TREAT, B.FAMILY, B.LOADS = old


def after_the_wait(arm, text):
    """{loaded|recomputed: (mean of TTFT - wait ms, mean wait ms, n)} over the prefetched requests whose line carries wait_ms."""
    feed = (B.T.read_arm(arm) or {}).get("feed") or {}
    g = {"loaded": [], "recomputed": []}
    for line in text.splitlines():
        if "RLKV-DEC " not in line or " wait_ms=" not in line:
            continue
        m = DEC_WAIT.search(line)
        if not m:
            continue
        rid, cls, wait_ms = m.group(1), m.group(2), int(m.group(3))
        k = re.search(r"rlkv\d{6}", rid)
        t = feed.get(k.group(0) if k else rid)
        if t is None:
            continue
        key = "loaded" if cls in ("all", "cpu") else "recomputed" if cls == "recompute" else None
        if key:
            g[key].append((t * 1e3 - wait_ms, wait_ms))
    return {k: ((st.mean(x for x, _ in v), st.mean(w for _, w in v), len(v)) if v else (None, None, 0)) for k, v in g.items()}


def real_problems(arm, text):
    bad = []
    if "PREFETCH REALIZED RATE ACTIVE" not in text:
        bad.append(f"{arm} carries no realized-rate banner: it is T152's prefetch under T154's name")
    if (B._max(text, "pf_real_samples") or 0) == 0:
        bad.append(f"{arm} no promotion completed: the fit never ran on a realized rate (pf_real_samples=0)")
    return bad


def verdict(ds):
    if len(ds) < B.MIN_SESSIONS or any(B.BUSY not in d for d in ds):
        return f"PENDING (a verdict needs {B.MIN_SESSIONS} valid sessions with the busy load; has {len(ds)})"
    if all(d[B.BUSY] < -B.BAND_MS for d in ds):
        return "CONFIRMS -- prefetch v3 beats the best fixed policy on Llama-2 at the busy load (faster than never-load by more than 300 ms, every session)"
    if all(d[B.BUSY] >= -B.BAND_MS for d in ds):
        return "REFUTES -- at the busy load the rule + prefetch v3 is within 300 ms of never-load (or slower) in every session"
    return "INCONCLUSIVE"


def session(prefix, out=print):
    with lw():
        word, d = B.session_report(prefix, out)
    arm = f"{prefix}lw_s8b4"
    text = B._serve_text(arm)
    extra = []
    if text:
        out(L.lever_line(arm, text))
        out(f"  {arm:<16} realized rate {B._max(text, 'pf_real_mbps') or 0} MB/s over {B._max(text, 'pf_real_samples') or 0} promotions")
        aw = after_the_wait(arm, text)
        out("  %-16s after the wait (TTFT - wait in line), prefetched requests the rule loaded: %s; recomputed: %s" % (arm, *(
            "-" if aw[k][0] is None else f"{aw[k][0]:,.0f} ms (wait {aw[k][1]:,.0f} ms, n {aw[k][2]})" for k in ("loaded", "recomputed"))))
        extra = L.lever_problems(arm, text) + real_problems(arm, text)
    if extra:
        out("   prefetch v3 INVALID: " + "; ".join(extra))
        word = "INVALID"
    return word, d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    a = ap.parse_args(argv)
    print("(T154) REGISTERED " + REGISTRATION)
    valid = []
    for p in a.prefixes:
        word, d = session(p)
        if word == "VALID":
            valid.append(d)
        else:
            print(f"   -> {p} is left out of the verdict")
    print(f"\nVERDICT: {verdict(valid)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
