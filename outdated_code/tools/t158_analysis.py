#!/usr/bin/env python3
"""T158 -- THE GPU-HIT TERM UNDER OVERLOAD, READ AFTER THE WAIT: T149's overloaded GPU-hit cell (Llama-2 and Qwen2.5), the twins'
hit share 0.5, every arm carrying the accounting-only admit log (each admission attempt prints the request's wait in line).

    tools/t158_analysis.py lm_y1 --phase llama            (one session)
    tools/t158_analysis.py lm_y1 lm_y2 --phase llama|qwen (the registered verdict)

REGISTERED 2026-10-13, before any arm ran (docs/notes/t158_gpu_hit_after_the_wait_2026-10-13.md).

  Why: T149 left the GPU-hit term INCONCLUSIVE overloaded on both models (Llama-2 -433 / -387 us per cached token at the point,
    intervals of hundreds): every overloaded TTFT was ~40-50 s of waiting in line, the same draw for hit and miss twins. T156
    removed that noise for the CPU term with the request's own wait; this does the same for the GPU hit.
  Per arm (<prefix><p>g_s32b4): never-load (min_retrieve_tokens 8192), vLLM's prefix cache ON; a coin IN THE PROMPT -- a hit twin
    repeats its original's prefix (vLLM's GPU cache serves it), a miss twin carries a preface (no block matches). after = TTFT -
    admit_ms of the request's LAST admit line. g_after = (mean after(miss) - mean after(hit)) / mean shared prefix tokens of the hit
    twins, us per cached token: what the GPU hit SAVED; 95 % interval from the two sides' variances. T149's raw g printed beside it.
  Per model, the PRIMARY verdict: CONFIRMS "a GPU hit saves time under overload" if g_after's interval lies wholly above 0 in every
    valid session (two at least); REFUTES if wholly below 0 in every valid session; INCONCLUSIVE otherwise.
  SECONDARY (T149's bar): wholly above 150 / wholly below 100 in every valid session.
  VALID: T149's gpu-cell validity (banked; never-load, nothing loaded; enable_prefix_caching=True with a hit rate above 0; at
    least MIN_SIDE twins per side) AND at least 95 % of the joined twins carry admit_ms >= 0.
"""
import argparse
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t149_analysis as X   # noqa: E402  (twins_of, saving_g, the gpu-cell checks)

STATE = "s32b4"                      # T158's cell; T159 (10-14) reads the busy cell with --state s8b4
STATE_NAMES = {"s32b4": "overloaded", "s8b4": "busy", "s32b8": "batch of 8"}   # s32b8: T160 (10-14), B = 8, up to 32 offered
MIN_SESSIONS = 2
G_CONFIRM, G_REFUTE = 150.0, 100.0
ADMIT_RE = re.compile(r"RLKV-ADMIT req=\S*?(rlkv\d{6})\S* admit_ms=(-?\d+)")
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def workload(phase):
    return "hiloc4800LGh50" if phase == "llama" else "hiloc4800QGh50"


def admits(text):
    """{rid: admit_ms of the request's LAST admit line} -- its admission."""
    return {m.group(1): int(m.group(2)) for m in ADMIT_RE.finditer(text)}


def sides_after(feed, twins, adm):
    """(hit afters ms, miss afters ms, mean shared tokens of the hit twins, unknown waits) over the twins in the feed."""
    hit, miss, shared, unknown = [], [], [], 0
    for r, (s, h) in twins.items():
        if r not in feed:
            continue
        a = adm.get(r, -1)
        if a < 0:
            unknown += 1
            continue
        (hit if h else miss).append(feed[r] * 1e3 - a)
        if h:
            shared.append(s)
    return hit, miss, (st.mean(shared) if shared else 0.0), unknown


def cell(prefix, phase, root=None, state=STATE):
    arm = X.arm_name(prefix, phase, "gpu", state)
    r = X.T.read_arm(arm)
    bad = []
    if not r["banked"]:
        return arm, ["not banked"], None, None
    text = X._serve_text(arm, root)
    if r["min_retrieve"] != X.N.NEVER_K:
        bad.append(f"min_retrieve_tokens={r['min_retrieve']} (want {X.N.NEVER_K})")
    _, loaded = X.N.never_load_counts(text)
    if loaded:
        bad.append(f"LOADED {loaded} hit(s): not never-load")
    pc, hit_rate = X.C.prefix_cache(text)
    if pc is not True or not hit_rate:
        bad.append(f"prefix cache {pc} with hit rate {hit_rate}: the gpu arm needs it on and hitting")
    tw = X.twins_of(workload(phase), root)
    hit, miss, shared, unknown = sides_after(r["feed"], tw, admits(text))
    n = len(hit) + len(miss) + unknown
    if unknown > 0.05 * max(n, 1):
        bad.append(f"{unknown} of {n} twins carry no admit_ms >= 0: nothing to subtract")
    g = X.saving_g(hit, miss, shared)
    if g is None:
        bad.append(f"fewer than {X.MIN_SIDE} twins with a known wait on a side ({len(hit)} hit / {len(miss)} miss)")
    rh, rm, rs = X.twin_sides(r["feed"], tw)
    return arm, bad, g, X.saving_g(rh, rm, rs)


def sign_word(g):
    return None if g is None else ("above0" if g[1] > 0 else "below0" if g[2] < 0 else "open")


def bar_word(g):
    return None if g is None else ("confirms" if g[1] > G_CONFIRM else "refutes" if g[2] < G_REFUTE else "open")


def verdict(words, up, down):
    w = [x for x in words if x is not None]
    if len(w) < MIN_SESSIONS:
        return f"PENDING ({len(w)} valid session(s), {MIN_SESSIONS} needed)"
    if all(x == up for x in w):
        return "CONFIRMS"
    if all(x == down for x in w):
        return "REFUTES"
    return "INCONCLUSIVE"


def session(prefix, phase, root=None, out=print, state=STATE):
    arm, bad, g, raw = cell(prefix, phase, root, state)
    name = STATE_NAMES.get(state, state)
    if bad:
        out(f"  {name} {arm}: INVALID -- {'; '.join(bad)}")
        return None, None
    out(f"  {name} {arm}: g_after {g[0]:+.0f} [{g[1]:+.0f}, {g[2]:+.0f}] us/cached token on {g[6]} hit / {g[7]} miss twins; "
        f"T149's raw g " + (f"{raw[0]:+.0f} [{raw[1]:+.0f}, {raw[2]:+.0f}]" if raw else "n/a"))
    return sign_word(g), bar_word(g)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    ap.add_argument("--root", default=None)
    ap.add_argument("--state", choices=sorted(STATE_NAMES), default=STATE, help="s32b4 overloaded (T158), s8b4 busy (T159), s32b8 a batch of 8 (T160)")
    a = ap.parse_args(argv)
    print("T158 REGISTRATION: " + REGISTRATION.split("\n")[0])
    per = []
    for p in a.prefixes:
        print(f"\n== {p} ({a.phase}, the GPU-hit term after the wait)")
        per.append(session(p, a.phase, a.root, state=a.state))
    if len(a.prefixes) < MIN_SESSIONS:
        print(f"\nPENDING: one session read; the verdict needs {MIN_SESSIONS}")
        return 0
    print(f"\nVERDICT ({a.phase}): {STATE_NAMES[a.state]}, the GPU hit saves time: {verdict([w[0] for w in per], 'above0', 'below0')}"
          f"   |   T149's bar (150 / 100): {verdict([w[1] for w in per], 'confirms', 'refutes')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
