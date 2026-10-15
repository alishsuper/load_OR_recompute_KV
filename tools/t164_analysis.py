#!/usr/bin/env python3
"""T164 -- slide 4's CPU-load row on the fixed copy: mean / P90 / max per token at every state, and the saving re-read.

    tools/t164_analysis.py lm_s7 lm_t7 --phase llama|qwen

REGISTERED 2026-10-15, before any arm ran (docs/notes/t164_cpu_row_fixed_copy_2026-10-15.md).

  Arms <prefix><p>c_<state>, state s0b4 idle, s1b4 light, s8b4 busy, s32b4 overloaded (B = 4), s32b8 a batch of 8 (B = 8); every
    hit CPU-resident (disk off), the coin at 0.5, RLKV_FUSED_COPY_FIX=1 (T163's copy).
  THE ROW: per request, LMCache's own "Retrieved ... cost" line on loaded hits with no SSD part, us per token, the slower rank
    (five_terms.read's "cpu" list) -- with the fix it spans a correct, synchronous copy. Pooled over the two sessions: mean / P90 /
    max. A cell is VALID only if its median is at or above the link's raw floor (bytes per token per rank / 15.75 GB/s: Qwen2.5
    3.64, Llama-2 16.64 us) -- below it the copy cannot have moved the whole hit -- and the fix's banner is in the serve log.
  THE SAVING (a CPU load against recomputing, us per token): idle and light on raw TTFT (one request in flight, no wait; T149's
    reader), busy, overloaded and the batch of 8 after each request's wait (T156's reader). Per (model, state): CONFIRMS "a CPU load
    still saves time on the correct copy" if the interval lies wholly above 0 in both valid sessions; REFUTES if wholly below 0
    in both; INCONCLUSIVE otherwise.
"""
import argparse
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import five_terms as F       # noqa: E402
import t149_analysis as X    # noqa: E402
import t156_analysis as K    # noqa: E402

STATES = (("s0b4", "idle"), ("s1b4", "light"), ("s8b4", "busy"), ("s32b4", "overloaded"), ("s32b8", "batch of 8"))
AFTER_THE_WAIT = {"s8b4", "s32b4", "s32b8"}
LINK_RAW = 15.75e9
BYTES_PER_TOKEN_RANK = {"llama": 262144, "qwen": 57344}
MIN_LOADS = 15
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def floor_us(phase):
    return BYTES_PER_TOKEN_RANK[phase] / LINK_RAW * 1e6


def arm_of(prefix, phase, state):
    return f"{prefix}{phase[0]}c_{state}"


def copy_cell(prefix, phase, state, root=None):
    """(arm, [us per token per CPU-only load], bad)."""
    arm = arm_of(prefix, phase, state)
    if not os.path.exists(os.path.join(root or REPO, "results", "prefetch_ceiling", f"{arm}.json")):
        return arm, [], ["not banked"]
    r = F.read(arm, root)
    v = r["cpu"] if r else []
    bad = []
    if "RLKV FUSED COPY FIX ACTIVE" not in X._serve_text(arm, root):
        bad.append("the fused-copy fix's banner is not in the serve log")
    if len(v) < MIN_LOADS:
        bad.append(f"{len(v)} CPU-only loads (need {MIN_LOADS})")
    elif st.median(v) < floor_us(phase):
        bad.append(f"median {st.median(v):.2f} us per token is below the link's raw floor {floor_us(phase):.2f}: not a whole copy")
    return arm, v, bad


def saving(prefix, phase, state, root=None):
    """(g tuple (g, lo, hi, ...) or None, bad)."""
    if state in AFTER_THE_WAIT:
        arm, bad, g, _raw, _w = K.cell(prefix, phase, state, root)
        return g, list(bad)
    arm, r, bad, x = X.cpu_cell(prefix, phase, state, root)
    if r is None:
        return None, ["not banked"]
    return (x[0] if x else None), list(bad)


def word(g):
    if g is None:
        return None
    return "above0" if g[1] > 0 else "below0" if g[2] < 0 else "open"


def verdict(words):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    if all(w == "above0" for w in words):
        return "CONFIRMS"
    if all(w == "below0" for w in words):
        return "REFUTES"
    return "INCONCLUSIVE"


def summary(v):
    if not v:
        return None
    s = sorted(v)
    return st.mean(v), F.quantile(s, 0.9), max(v), len(v)


def report(prefixes, phase, root=None, out=print):
    out(f"T164 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n== {phase}: the CPU-load row on the fixed copy (floor: {floor_us(phase):.2f} us per token per rank at the raw link)")
    cells = {}
    for state, name in STATES:
        pooled, words, notes = [], [], []
        for p in prefixes:
            arm, v, bad = copy_cell(p, phase, state, root)
            g, gbad = saving(p, phase, state, root)
            if bad:
                notes.append(f"{arm}: copy INVALID -- {'; '.join(bad)}")
            else:
                pooled += v
            if gbad or g is None:
                words.append(None); notes.append(f"{arm}: saving INVALID -- {'; '.join(gbad) or 'unresolved'}")
            else:
                words.append(word(g)); notes.append(f"{arm}: saves {g[0]:+.0f} [{g[1]:+.0f}, {g[2]:+.0f}] us per token")
        s = summary(pooled)
        cells[state] = s
        out(f"  {name:10s} CPU load " + (f"{s[0]:.2f} / {s[1]:.2f}, max {s[2]:.2f} us per token (n = {s[3]})" if s else "n/a")
            + f"   | saving: {verdict(words)}")
        for n_ in notes:
            out(f"      {n_}")
    return cells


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
