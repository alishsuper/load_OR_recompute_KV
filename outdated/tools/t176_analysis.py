#!/usr/bin/env python3
"""T176 -- Llama-3's five terms at every column (slide 4.2): recompute, the SSD load, the CPU load, the GPU hit, the decision.

    tools/t176_analysis.py lm_e9 lm_f9          (T175's lm_u9 / lm_v9 give the busy SSD column)

REGISTERED 2026-10-18, before any arm ran (docs/notes/t176_llama3_five_terms_2026-10-18.md).

  Columns: idle s0b4, light s1b4, busy s8b4, overloaded s32b4 (B = 4), a batch of 8 s32b8. Each term as slide 4 reads it on Llama-2:
  * SSD load, recompute, decision -- the coin arms <prefix>t_<state> (T176 part A; busy from T175's lm_u9t / lm_v9t_s8b4):
    LMCache's per-request Retrieved cost on loaded hits with no CPU part, us per token; the recompute price the rule measured at each
    decision, us per token; the round trip and the rule's arithmetic, ms. VALID per arm: T173's checks (tools/t173_analysis.arm_cell).
  * CPU load -- <prefix>tc_<state> (part B): LMCache's per-request load of a CPU-only hit on our copy, us per token. VALID per arm:
    the fix's banner, >= 15 CPU-only loads, the median above the link's raw floor (65,536 B per rank at 15.75 GB/s, 4.16 us).
  * GPU hit -- <prefix>tg_<state> (part C): the twins' saving after each request's wait (T158's reading, hiloc4800T3Gh50), us per
    cached token, 95 % interval; the cell is the state's recompute price minus the saving. VALID per arm: T158's checks (never-load,
    the prefix cache on and hitting, a known wait for >= 95 % of the twins, >= 15 twins a side).
  Every cell pooled over the two sessions: mean / P90 / max (the GPU hit: mean [95 %]). A measurement, no verdict.
"""
import argparse
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import five_terms as F         # noqa: E402  (read: p, tdec, cpu, ssd per request)
import t149_analysis as X      # noqa: E402  (arm_name, twins_of, saving_g, _serve_text, T, N, C)
import t158_analysis as G      # noqa: E402  (sides_after, admits)
import t160_analysis as S      # noqa: E402  (summary)
import t173_analysis as V      # noqa: E402  (arm_cell: T173's SSD validity)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATES = (("s0b4", "idle"), ("s1b4", "light"), ("s8b4", "busy"), ("s32b4", "overloaded"), ("s32b8", "batch of 8"))
BUSY_FROM_T175 = ("lm_u9", "lm_v9")
GPU_WORKLOAD = "hiloc4800T3Gh50"
LINK_RAW, BYTES_PER_TOKEN_RANK, MIN_LOADS = 15.75e9, 65536, 15


def cpu_floor_us():
    return BYTES_PER_TOKEN_RANK / LINK_RAW * 1e6


def ssd_cell(prefix, state, root=None):
    """(arm, ssd values, recompute p values, decision ms values, problems) for one coin arm."""
    arm, v, _share, bad = V.arm_cell(prefix, "t", state, root)
    if bad:
        return arm, [], [], [], bad
    r = F.read(arm, root)
    return arm, v, list(r["p"]), list(r["tdec"]), []


def cpu_cell(prefix, state, root=None, letter="t"):
    arm = f"{prefix}{letter}c_{state}"
    if not os.path.exists(os.path.join(root or REPO, "results", "prefetch_ceiling", f"{arm}.json")):
        return arm, [], ["not banked"]
    r = F.read(arm, root)
    v = r["cpu"] if r else []
    bad = []
    if "RLKV FUSED COPY FIX ACTIVE" not in X._serve_text(arm, root):
        bad.append("the fused-copy fix's banner is not in the serve log")
    if len(v) < MIN_LOADS:
        bad.append(f"{len(v)} CPU-only loads (need {MIN_LOADS})")
    elif st.median(v) < cpu_floor_us() and letter == "t":
        bad.append(f"median {st.median(v):.2f} us per token is below the link's raw floor {cpu_floor_us():.2f}: not a whole copy")
    return arm, v, bad


def gpu_cell(prefix, state, root=None, letter="t", workload=GPU_WORKLOAD):
    """(arm, problems, (hit afters, miss afters, shared tokens)) -- T158's cell on Llama-3's twins (letter / workload: a check on
    Llama-2's banked arms reproduces T158's values)."""
    arm = X.arm_name(prefix, letter, "gpu", state)
    r = X.T.read_arm(arm)
    if not r["banked"]:
        return arm, ["not banked"], None
    text = X._serve_text(arm, root)
    bad = []
    if r["min_retrieve"] != X.N.NEVER_K:
        bad.append(f"min_retrieve_tokens={r['min_retrieve']} (want {X.N.NEVER_K})")
    _, loaded = X.N.never_load_counts(text)
    if loaded:
        bad.append(f"LOADED {loaded} hit(s): not never-load")
    pc, hit_rate = X.C.prefix_cache(text)
    if pc is not True or not hit_rate:
        bad.append(f"prefix cache {pc} with hit rate {hit_rate}: the gpu arm needs it on and hitting")
    tw = X.twins_of(workload, root)
    hit, miss, shared, unknown = G.sides_after(r["feed"], tw, G.admits(text))
    n = len(hit) + len(miss) + unknown
    if unknown > 0.05 * max(n, 1):
        bad.append(f"{unknown} of {n} twins carry no admit_ms >= 0: nothing to subtract")
    if X.saving_g(hit, miss, shared) is None:
        bad.append(f"fewer than {X.MIN_SIDE} twins with a known wait on a side ({len(hit)} hit / {len(miss)} miss)")
    return arm, bad, (hit, miss, shared)


def table(prefixes, root=None, out=print):
    """{state: {"rec", "ssd", "dec", "cpu": summaries; "gpu": (cost, lo, hi, saving lo, saving hi)}} pooled over the sessions."""
    out(f"T176 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    cells = {}
    for state, name in STATES:
        ssd_p = BUSY_FROM_T175 if state == "s8b4" else prefixes
        ssd, rec, dec, cpu, hit, miss, shared, notes = [], [], [], [], [], [], [], []
        for p in ssd_p:
            arm, v, pv, dv, bad = ssd_cell(p, state, root)
            if bad:
                notes.append(f"{arm}: {'; '.join(bad)}")
            ssd += v; rec += pv; dec += dv
        for p in prefixes:
            arm, v, bad = cpu_cell(p, state, root)
            if bad:
                notes.append(f"{arm}: {'; '.join(bad)}")
            else:
                cpu += v
            arm, bad, sides = gpu_cell(p, state, root)
            if bad:
                notes.append(f"{arm}: {'; '.join(bad)}")
            else:
                hit += sides[0]; miss += sides[1]; shared.append(sides[2])
        g = X.saving_g(hit, miss, st.mean(shared)) if shared else None
        price = st.mean(rec) if rec else None
        gpu = (price - g[0], price - g[2], price - g[1], g[1], g[2]) if (g and price) else None
        cells[state] = {"rec": S.summary(rec), "ssd": S.summary(ssd), "dec": S.summary(dec), "cpu": S.summary(cpu), "gpu": gpu}
        f = lambda s, d=1: "n/a" if not s else f"{s[0]:.{d}f} / {s[1]:.{d}f}, max {s[2]:.{d}f} (n = {s[3]})"   # noqa: E731
        out(f"== {name} ({state})")
        out(f"   recompute {f(cells[state]['rec'])} us/token; SSD load {f(cells[state]['ssd'])} us/token; CPU load "
            f"{f(cells[state]['cpu'], 2)} us/token; decision {f(cells[state]['dec'], 2)} ms")
        out("   GPU hit " + ("n/a" if not gpu else f"{gpu[0]:.0f} [{gpu[1]:.0f}, {gpu[2]:.0f}] us per cached token (saves "
                                                    f"{gpu[3]:.0f}-{gpu[4]:.0f} against the price {price:.0f})"))
        for n_ in notes:
            out(f"   - {n_}")
    return cells


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    table(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
