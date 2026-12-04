#!/usr/bin/env python3
"""Slide 4's merged CPU-load and GPU-hit cells: one value for busy and overloaded together, mean [95 % interval] over four sessions.

    tools/slide4_pooled_cells.py

Why one cell (the user, 10-14): busy and overloaded both run the engine at B = 4 (vLLM: 3.5-3.8 requests running, max 4) --
overloaded only lengthens the line outside the engine -- and the two loads' readings differ by less than a cell's own interval
(results/notes/decision_time_same_sessions_2026-10-14.md). Why no P90: neither term has a per-request timer. The cost is the
recompute price minus the saving, and the saving is a gap between two groups of requests (loaded against recomputed, hit twins
against miss twins), read after each request's wait.

  CPU load: T156's four arms per model (lm_k1, lm_k2 x busy s8b4, overloaded s32b4); cost = the arm's mean price (the rule's
            p_us over its decision lines) minus g_after.
  GPU hit:  T159's two busy arms (lm_a9, lm_b9, s8b4) and T158's two overloaded arms (lm_a7, lm_a8, s32b4); cost = the state's
            price (Llama-2 272 busy / 277 overloaded, Qwen2.5 260; T149's P_US, the five-terms note) minus g_after.
  Idle and light (10-14, the user: "mean [95 %] everywhere"): T149's two sessions per state (lm_z1, lm_z2 x s0b4, s1b4), the
            same cost and pooling over two arms; the CPU price is the arm's own, the GPU price the state's (222 idle / 223 light
            Llama-2, 258 Qwen2.5). The GPU hit at idle and light reads NEGATIVE on Llama-2 (about -31: the price is an average over
            all requests, the twins' prefixes are the long ones), so slide 4 keeps "<= 6.68" (at or below its floor) there.
  Pooled: the mean of the costs; its 95 % interval from the four savings' standard errors, sqrt(sum se^2) / 4 (the price
          is taken as known: an EMA over every request, or the five-terms constant).
"""
import math
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t149_analysis as X   # noqa: E402
import t156_analysis as K   # noqa: E402
import t158_analysis as Z   # noqa: E402

CPU_ARMS = (("lm_k1", "s8b4"), ("lm_k2", "s8b4"), ("lm_k1", "s32b4"), ("lm_k2", "s32b4"))
GPU_ARMS = (("lm_a9", "s8b4"), ("lm_b9", "s8b4"), ("lm_a7", "s32b4"), ("lm_a8", "s32b4"))
STATE_NAME = {"s8b4": "busy", "s32b4": "overloaded", "s0b4": "idle", "s1b4": "light"}
ONE_IN_FLIGHT = ("s0b4", "s1b4")


def _se(g):
    return (g[2] - g[1]) / (2 * 1.96)


def pooled(costs_ses):
    """(mean, lo, hi) of the mean of n costs whose standard errors are known."""
    costs = [c for c, _ in costs_ses]
    m = st.mean(costs)
    se = math.sqrt(sum(s * s for _, s in costs_ses)) / len(costs_ses)
    return m, m - 1.96 * se, m + 1.96 * se


def cpu_rows(phase, root=None):
    """[(arm, state, saving, price, cost, se)] for T156's four arms."""
    out = []
    for prefix, state in CPU_ARMS:
        arm, bad, g, _raw, _w = K.cell(prefix, phase, state, root)
        if bad or g is None:
            raise ValueError(f"{arm}: {bad}")
        price = X.mean_price(X._serve_text(arm, root))
        out.append((arm, state, g[0], price, price - g[0], _se(g)))
    return out


def gpu_rows(phase, root=None):
    """[(arm, state, saving, price, cost, se)] for T159's and T158's four arms."""
    out = []
    for prefix, state in GPU_ARMS:
        arm, bad, g, _raw = Z.cell(prefix, phase, root, state=state)
        if bad or g is None:
            raise ValueError(f"{arm}: {bad}")
        price = X.P_US[phase][STATE_NAME[state]]
        out.append((arm, state, g[0], price, price - g[0], _se(g)))
    return out


def one_in_flight_rows(phase, term, state, root=None):
    """[(arm, state, saving, price, cost, se)] for T149's two sessions at idle (s0b4) or light (s1b4)."""
    out = []
    for prefix in ("lm_z1", "lm_z2"):
        if term == "cpu":
            arm, r, bad, x = X.cpu_cell(prefix, phase, state, root)
            price = x[1] if x else None
            g = x[0] if x else None
        else:
            arm, r, bad, x = X.gpu_cell(prefix, phase, state, root)
            price = X.P_US[phase][STATE_NAME[state]]
            g = x[0] if x else None
        if r is None or bad or g is None:
            raise ValueError(f"{arm}: {bad}")
        out.append((arm, state, g[0], price, price - g[0], _se(g)))
    return out


def _n(v):
    s = f"{v:.0f}"
    return "0" if s == "-0" else s


def cell(rows):
    """('22 [13, 30]', 'saves 240-264') from the rows."""
    m, lo, hi = pooled([(r[4], r[5]) for r in rows])
    sv = [round(r[2]) for r in rows]
    return f"{_n(m)} [{_n(lo)}, {_n(hi)}]", f"saves {min(sv)}-{max(sv)}"


def main():
    for phase in ("llama", "qwen"):
        for term, fn in (("CPU load", cpu_rows), ("GPU hit", gpu_rows)):
            rows = fn(phase)
            print(f"{phase} {term}:")
            for arm, state, g, p, c, se in rows:
                print(f"  {arm:<15} {STATE_NAME[state]:<10} saves {g:+.0f} (se {se:.1f}), price {p:.0f}, cost {c:.0f}")
            main_, sub = cell(rows)
            print(f"  pooled, busy and overloaded: {main_} us per token; {sub}")
            for state in ONE_IN_FLIGHT:
                rows1 = one_in_flight_rows(phase, "cpu" if term == "CPU load" else "gpu", state)
                for arm, _st, g, p, c, se in rows1:
                    print(f"  {arm:<15} {STATE_NAME[state]:<10} saves {g:+.0f} (se {se:.1f}), price {p:.0f}, cost {c:.0f}")
                m1, s1 = cell(rows1)
                print(f"  pooled, {STATE_NAME[state]}: {m1} us per token; {s1}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
