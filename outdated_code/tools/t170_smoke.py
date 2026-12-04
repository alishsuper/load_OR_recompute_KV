#!/usr/bin/env python3
"""T170's smoke -- does the measured defer work on the real engine? A functional check, NO VERDICT on the treatment.

    tools/t170_smoke.py lm_s0          (reads the arm lm_s0ld_s8b4)

REGISTERED 2026-10-17, before any arm ran (docs/notes/t170_measured_defer_2026-10-17.md).

  WORKS if every banner is in the serve log (the rule, the preload, the read batches with the stop, the defer in measured mode, the
    fused-copy fix), every request was answered, the defer was consulted and deferred at least one request, every deferral ended
    (no request's line reads defers > 0 with defer_end=none), some preload was stopped at admission, and no defer, promotion or
    traceback error line appears. Reported, not judged: how deferrals ended, their length, the mean TTFT.

AMENDED 2026-10-18, before the re-run (session s1; the user: "yes, fix the log noise and re-run the smoke"): a traceback fails the
    smoke when it passes through our hook code (lmcache_hook/ in its frames up to the next traceback, or raised in one of our
    rlkv-* threads -- interleaved printers split a block); vLLM's own (its usage-stats thread, import warnings, the
    EngineDeadError of the SIGTERM teardown) are counted and reported, not judged. The first smoke (s0) read FAILS under the
    registered check and stays so: 10 tracebacks, 6 from our printers (fixed 10-18), 4 vLLM's own.
"""
import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BANNERS = ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH READ BATCHES ACTIVE k=2 stop_at_admission=1",
           "PREFETCH DEFER ACTIVE mode=measured", "RLKV FUSED COPY FIX ACTIVE")
ERRORS = ("RLKV-DEFER failed", "promote failed", "PREFETCH DEFER INERT")
TB = "Traceback (most recent call last)"


def tracebacks(text):
    """(ours, theirs): tracebacks whose frames, up to the next traceback, pass through lmcache_hook/ -- and the rest (vLLM's own)."""
    at = [i for i in range(len(text)) if text.startswith(TB, i)] if TB in text else []
    ours = theirs = 0
    for k, i in enumerate(at):
        block = text[i:at[k + 1] if k + 1 < len(at) else i + 6000]
        head = text[max(0, i - 200):i].splitlines()[-1:] or [""]           # the line that names the thread (printers interleave)
        if "lmcache_hook/" in block or "Exception in thread rlkv-" in head[0]:
            ours += 1
        else:
            theirs += 1
    return ours, theirs
DEC = re.compile(r"RLKV-DEC .* pf=1.* defer_ms=(\d+) defers=(\d+) defer_end=(\w+) admit_ms=-?\d+$", re.M)


def counter(text, key):
    v = [int(x) for x in re.findall(r"\b%s=(\d+)" % re.escape(key), text)]
    return max(v) if v else 0


def read(prefix, root=None):
    arm = f"{prefix}ld_s8b4"
    root = root or REPO
    p = os.path.join(root, "logs", f"serve_lmcache_{arm}.log")
    text = open(p, errors="replace").read() if os.path.exists(p) else ""
    rp = os.path.join(root, "results", "prefetch_ceiling", arm + ".json")
    res = json.load(open(rp))["results"] if os.path.exists(rp) else []
    return arm, text, res


def check(text, res, n_want=400):
    """(works: bool, problems: [str], report: dict)."""
    bad = [f"banner missing: {b}" for b in BANNERS if b not in text]
    ok = [r for r in res if r.get("error") is None]
    if len(ok) < n_want:
        bad.append(f"{len(ok)} of {n_want} requests answered")
    lines = DEC.findall(text)
    deferred = [(int(ms), int(n), end) for ms, n, end in lines if int(n) > 0]
    if counter(text, "df_checked") == 0:
        bad.append("the defer was never consulted (df_checked=0)")
    if counter(text, "df_deferred_reqs") == 0 or not deferred:
        bad.append("no request was deferred")
    if any(end == "none" for _ms, _n, end in deferred):
        bad.append("a deferred request's decision line has no ending")
    if counter(text, "pf_stopped") == 0:
        bad.append("no preload was stopped at admission (pf_stopped=0)")
    for e in ERRORS:
        if e in text:
            bad.append(f"error line: {e!r} x {text.count(e)}")
    ours, theirs = tracebacks(text)
    if ours:
        bad.append(f"{ours} traceback(s) through our hook code (lmcache_hook/)")
    ends = {}
    for _ms, _n, end in lines:
        ends[end] = ends.get(end, 0) + 1
    rep = dict(answered=len(ok), decisions_pf=len(lines), deferred=len(deferred), ends=ends,
               defer_ms_mean=st.mean(ms for ms, _n, _e in deferred) if deferred else 0,
               defer_ms_max=max((ms for ms, _n, _e in deferred), default=0),
               stopped=counter(text, "pf_stopped"), ttft_ms=1000 * st.mean(r["ttft"] for r in ok) if ok else 0,
               tb_ours=ours, tb_vllm=theirs)
    return not bad, bad, rep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix"); ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T170 SMOKE REGISTERED " + REGISTRATION.splitlines()[0])
    arm, text, res = read(a.prefix, a.root)
    works, bad, rep = check(text, res)
    print(f"{arm}: answered {rep['answered']}; prefetched decisions {rep['decisions_pf']}, deferred {rep['deferred']} "
          f"(mean {rep['defer_ms_mean']:,.0f} ms, longest {rep['defer_ms_max']:,} ms); endings {rep['ends']}; preloads stopped "
          f"{rep['stopped']}; mean TTFT {rep['ttft_ms']:,.0f} ms (reported, not compared); tracebacks: ours {rep['tb_ours']}, "
          f"vLLM's own {rep['tb_vllm']} (reported)")
    print("SMOKE: " + ("WORKS" if works else "FAILS -- " + "; ".join(bad)))
    return 0 if works else 1


if __name__ == "__main__":
    sys.exit(main())
