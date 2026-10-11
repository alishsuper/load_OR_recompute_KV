#!/usr/bin/env python3
"""T152 -- prefetch during the wait, pilot 2 (the three levers): does the prefetch, fitted to the predicted wait, budgeted by the
drive's queue and served by deadline, beat the best fixed policy on Llama-2 at the busy load?

    tools/t152_analysis.py lm_r1                 (one session: its table, PENDING)
    tools/t152_analysis.py lm_r1 lm_r2           (two or more: the registered verdict)

The arms, validity and differences are T150's reader's (tools/t150_analysis.py), with the treatment family "lv" in place of "lp";
on top of them this reads the levers' own counters per treatment arm: the admissions that fed the wait predictor, the hits
weighed, the ones that did not fit, were trimmed or came too late, the predictor's error at admission, the backlog.

REGISTERED 2026-10-11, before any arm ran (docs/notes/t152_prefetch_levers_2026-10-11.md).

  Per session, six arms (scripts/t152_prefetch_levers.sh): never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192), the rule (T118's arm)
  and the rule + the levers' prefetch, each at the busy load (stoch_a) and the overloaded load (stoch_a_w32); B=4, 1,000 requests,
  hiloc4800L, the CPU tier 24 GB per rank in every arm, every load read from the device.
  d = mean TTFT(rule + levers) - mean TTFT(never-load), ms, per load and session.
  CONFIRMS "prefetch during the wait, fitted to the wait, beats the best fixed policy on Llama-2 at the busy load" if d < -300 ms
    at the BUSY load in EVERY valid session; REFUTES it if d >= -300 ms there in every valid session; INCONCLUSIVE otherwise.
  A verdict needs at least two valid sessions. Reported beside it, not judged: the overloaded load; the rule + levers against the
    rule alone; P50 and P95; the per-request differences joined by id; the levers' counters and the wait predictor's error.
  VALID per session: T150's validity with the treatment family lv, AND each lv arm carries the levers banner and weighed at least
    one hit (pf_fit_checked > 0) with its admission rate fed (pf_admits_seen > 0).
"""
import argparse
import contextlib
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t150_analysis as B  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LEVER_KEYS = ("pf_admits_seen", "pf_no_rate", "pf_fit_checked", "pf_skip_no_fit", "pf_skip_no_rate", "pf_trimmed", "pf_skip_late",
              "pf_backlog_max_bytes", "pf_pred_n", "pf_pred_ms_sum", "pf_actual_ms_sum", "pf_abs_err_ms_sum", "pf_parallel")


@contextlib.contextmanager
def lv():
    """T150's reader with the treatment family lv, for the length of the block only (importing this module changes nothing)."""
    old = B.TREAT, B.FAMILY
    B.TREAT, B.FAMILY = "lv", ("ln", "lz", "lv")
    try:
        yield
    finally:
        B.TREAT, B.FAMILY = old


def lever_counters(text):
    return {k: B._max(text, k) or 0 for k in LEVER_KEYS}


def lever_problems(arm, text):
    """The levers' own validity for one treatment arm: [] when they acted."""
    bad = []
    if "PREFETCH LEVERS ACTIVE" not in text:
        bad.append(f"{arm} carries no levers banner: it is T150's prefetch under T152's name")
    c = lever_counters(text)
    if c["pf_fit_checked"] == 0:
        bad.append(f"{arm} the levers never weighed a hit (pf_fit_checked=0)")
    if c["pf_admits_seen"] == 0:
        bad.append(f"{arm} the wait predictor saw no admission (pf_admits_seen=0)")
    return bad


def lever_line(arm, text):
    c = lever_counters(text); n = c["pf_pred_n"]
    pred = "" if not n else (f"; wait predicted {c['pf_pred_ms_sum'] / n / 1000:.2f} s vs actual {c['pf_actual_ms_sum'] / n / 1000:.2f} s "
                             f"(mean abs error {c['pf_abs_err_ms_sum'] / n / 1000:.2f} s, {n} admissions)")
    return (f"  {arm:<16} levers: weighed {c['pf_fit_checked']}, nothing fit {c['pf_skip_no_fit']}, trimmed {c['pf_trimmed']}, late "
            f"{c['pf_skip_late']}, no drive rate {c['pf_skip_no_rate']}, no admission rate {c['pf_no_rate']}, backlog max "
            f"{c['pf_backlog_max_bytes'] / 1e9:.1f} GB, promoters {c['pf_parallel']}" + pred)


def loaded_vs_recomputed(arm, text):
    """The prefetched requests the rule LOADED (all / cpu) against those it RECOMPUTED: (mean TTFT ms, n) each, joined to the TTFT
    feed by request id. The registration's named confound: the rule prices the CPU hop at its copy rate, not at T149's cost."""
    feed = (B.T.read_arm(arm) or {}).get("feed") or {}
    groups = {"loaded": [], "recomputed": []}
    for rid, cls in B.prefetched_decisions(text).items():
        m = re.search(r"rlkv\d{6}", rid)
        t = feed.get(m.group(0) if m else rid)
        if t is None:
            continue
        if cls in ("all", "cpu"):
            groups["loaded"].append(t * 1e3)
        elif cls == "recompute":
            groups["recomputed"].append(t * 1e3)
    return {k: ((st.mean(v) if v else None), len(v)) for k, v in groups.items()}


def verdict(ds):
    if len(ds) < B.MIN_SESSIONS or any(B.BUSY not in d for d in ds):
        return f"PENDING (a verdict needs {B.MIN_SESSIONS} valid sessions with the busy load; has {len(ds)})"
    if all(d[B.BUSY] < -B.BAND_MS for d in ds):
        return "CONFIRMS -- the levers' prefetch beats the best fixed policy on Llama-2 at the busy load (faster than never-load by more than 300 ms, every session)"
    if all(d[B.BUSY] >= -B.BAND_MS for d in ds):
        return "REFUTES -- at the busy load the rule + the levers' prefetch is within 300 ms of never-load (or slower) in every session"
    return "INCONCLUSIVE"


def session(prefix, out=print):
    with lv():
        word, d = B.session_report(prefix, out)
    extra = []
    for load in B.LOADS:
        arm = f"{prefix}lv_{load}"
        text = B._serve_text(arm)
        if not text:
            continue
        out(lever_line(arm, text))
        lr = loaded_vs_recomputed(arm, text)
        out("  %-16s prefetched requests the rule loaded: %s; recomputed: %s" % (arm, *(
            "-" if lr[k][0] is None else f"TTFT mean {lr[k][0]:,.0f} ms over {lr[k][1]}" for k in ("loaded", "recomputed"))))
        extra += lever_problems(arm, text)
    if extra:
        out("   levers INVALID: " + "; ".join(extra))
        word = "INVALID"
    return word, d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    a = ap.parse_args(argv)
    print("(T152) REGISTERED " + REGISTRATION)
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
