#!/usr/bin/env python3
"""T156 -- THE CPU-LOAD TERM UNDER LOAD, READ AFTER THE WAIT: T149's busy and overloaded CPU cells (Llama-2 and Qwen2.5) with the
coin at 0.5, each request's decision line carrying its wait in line up to the admitting decision (admit_ms, the rule's last field).

    tools/t156_analysis.py lm_k1 --phase llama            (one session)
    tools/t156_analysis.py lm_k1 lm_k2 --phase llama|qwen (the registered verdict, per state)

REGISTERED 2026-10-12, before any arm ran (docs/notes/t156_cpu_term_after_the_wait_2026-10-12.md).

  Why: T149 left the CPU-load term INCONCLUSIVE under load on both models. Every overloaded TTFT was ~40-50 s of waiting in line,
    and the wait is the same draw for both coin sides, so it added only noise: intervals of +/- 500-800 us per token on 54-75
    loaded hits. Subtracting each request's own wait removes that noise without touching the comparison (the coin is drawn at the
    decision, after the wait).
  Per arm (<prefix><p>c_<state>, state s8b4 busy or s32b4 overloaded): the CPU-only hits of T148/T149's reader, each joined to the
    LAST decision line of its request; after = TTFT - admit_ms. g_after = -(mean after(loaded) - mean after(recomputed)) / mean hit
    tokens, us per token, positive when loading is faster; its 95 % interval from the two sides' variances. T149's raw g (TTFT, no
    subtraction) is printed beside it.
  Per (model, state), the PRIMARY verdict (the rule's decision -- load a CPU-resident hit -- under load):
    CONFIRMS if g_after's interval lies wholly above 0 in every valid session (two at least);
    REFUTES  if wholly below 0 in every valid session -- the rule then needs the CPU part priced from its realized cost;
    INCONCLUSIVE otherwise.
  SECONDARY (T149's bar, for the five-terms slide): g_after wholly above 150 / wholly below 100 in every valid session.
  VALID: T149's cpu-cell validity (banked, the coin valid, every hit CPU-only, prefix caching off, MIN_SIDE hits per side) AND
    at least 95 % of the joined hits carry admit_ms >= 0.
"""
import argparse
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t149_analysis as X   # noqa: E402  (cpu_cell: T149's reader and validity, verbatim)
import t148_analysis as C   # noqa: E402  (MIN_SIDE)

STATES = (("s8b4", "busy"), ("s32b4", "overloaded"))
KNOWN = dict(STATES, s32b8="batch of 8")   # T160 (10-14): the same cell at B = 8, up to 32 offered (--states s32b8)
MIN_SESSIONS = 2
G_CONFIRM, G_REFUTE = 150.0, 100.0
ADMIT_RE = re.compile(r"RLKV-DEC req=\S*?(rlkv\d{6})\S* .* admit_ms=(-?\d+)$", re.M)
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def admits(text):
    """{rid: admit_ms of the request's LAST decision line} (a request re-examined while it waited is admitted at its last)."""
    return {m.group(1): int(m.group(2)) for m in ADMIT_RE.finditer(text)}


def rows_after(r, adm):
    """[(heads, after_ms, hit tokens)] over T148's CPU-only rows whose request carries a known wait; and the count without one."""
    out, unknown = [], 0
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is None or not (d["beyond"] > 0 and d["hC"] > 0 and d["hS"] == 0):
            continue
        a = adm.get(rid, -1)
        if a < 0:
            unknown += 1
            continue
        out.append((d["heads"], t * 1e3 - a, d["beyond"]))
    return out, unknown


def g_after(rows):
    """(g, lo, hi, n_loaded, n_recomputed) in us per token, positive when loading is faster; None under MIN_SIDE a side."""
    x = C.saving(rows)
    return None if x is None else (x[0], x[1], x[2], x[6], x[7])


def sign_word(g):
    if g is None:
        return None
    return "above0" if g[1] > 0 else "below0" if g[2] < 0 else "open"


def bar_word(g):
    if g is None:
        return None
    return "confirms" if g[1] > G_CONFIRM else "refutes" if g[2] < G_REFUTE else "open"


def verdict(words, up, down):
    w = [x for x in words if x is not None]
    if len(w) < MIN_SESSIONS:
        return f"PENDING ({len(w)} valid session(s), {MIN_SESSIONS} needed)"
    if all(x == up for x in w):
        return "CONFIRMS"
    if all(x == down for x in w):
        return "REFUTES"
    return "INCONCLUSIVE"


def cell(prefix, phase, state, root=None):
    arm, r, bad, x = X.cpu_cell(prefix, phase, state, root)
    if r is None:
        return arm, bad, None, None, None
    adm = admits(X._serve_text(arm, root))
    rows, unknown = rows_after(r, adm)
    if unknown > 0.05 * (len(rows) + unknown):
        bad.append(f"{unknown} of {len(rows) + unknown} CPU-only hits carry no admit_ms >= 0: nothing to subtract (T156's field missing)")
    g = g_after(rows)
    if g is None:
        bad.append(f"fewer than {C.MIN_SIDE} CPU-only hits with a known wait on a coin side")
    raw = x[0] if x else None
    waits = [a for a in adm.values() if a >= 0]
    return arm, bad, g, raw, (st.median(waits) if waits else None)


def session_report(prefix, phase, root=None, out=print, states=STATES):
    words = {}
    out(f"\n== {prefix} ({phase}, the CPU-load term after the wait)")
    for state, name in states:
        arm, bad, g, raw, wmed = cell(prefix, phase, state, root)
        if bad:
            out(f"  {name:10s} {arm}: INVALID -- {'; '.join(bad)}")
            words[name] = (None, None)
            continue
        out(f"  {name:10s} {arm}: g_after {g[0]:+.0f} [{g[1]:+.0f}, {g[2]:+.0f}] us/token on {g[3]} loaded / {g[4]} recomputed"
            f" (median wait {wmed / 1000.0:.1f} s); T149's raw g "
            + (f"{raw[0]:+.0f} [{raw[1]:+.0f}, {raw[2]:+.0f}]" if raw else "n/a"))
        words[name] = (sign_word(g), bar_word(g))
    return words


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    ap.add_argument("--root", default=None)
    ap.add_argument("--states", nargs="+", choices=sorted(KNOWN), default=[s for s, _ in STATES],
                    help="s8b4 busy, s32b4 overloaded (T156's two, the default); s32b8 a batch of 8 (T160)")
    a = ap.parse_args(argv)
    states = tuple((st_, KNOWN[st_]) for st_ in a.states)
    print("T156 REGISTRATION: " + REGISTRATION.split("\n")[0])
    per = [session_report(p, a.phase, a.root, states=states) for p in a.prefixes]
    if len(a.prefixes) < MIN_SESSIONS:
        print(f"\nPENDING: one session read; the verdict needs {MIN_SESSIONS}")
        return 0
    print(f"\nVERDICT ({a.phase}):")
    for _, name in states:
        s = verdict([w[name][0] for w in per], "above0", "below0")
        b = verdict([w[name][1] for w in per], "confirms", "refutes")
        print(f"  {name:10s} the rule's CPU decision under load: {s}   |   T149's bar (150 / 100): {b}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
