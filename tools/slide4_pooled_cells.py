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
  Pooled: the mean of the four costs; its 95 % interval from the four savings' standard errors, sqrt(sum se^2) / 4 (the price
          is taken as known: an EMA over every request, or the five-terms constant).
"""
import math
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t149_analysis as X   # noqa: E402
import t156_analysis as K   # noqa: E402
import t158_analysis as Z   # noqa: E402

CPU_ARMS = (("lm_k1", "s8b4"), ("lm_k2", "s8b4"), ("lm_k1", "s32b4"), ("lm_k2", "s32b4"))
GPU_ARMS = (("lm_a9", "s8b4"), ("lm_b9", "s8b4"), ("lm_a7", "s32b4"), ("lm_a8", "s32b4"))
STATE_NAME = {"s8b4": "busy", "s32b4": "overloaded"}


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


def cell(rows):
    """('22 [13, 30]', 'saves 240-264') from the rows."""
    m, lo, hi = pooled([(r[4], r[5]) for r in rows])
    sv = [round(r[2]) for r in rows]
    return f"{m:.0f} [{lo:.0f}, {hi:.0f}]", f"saves {min(sv)}-{max(sv)}"


def main():
    for phase in ("llama", "qwen"):
        for term, fn in (("CPU load", cpu_rows), ("GPU hit", gpu_rows)):
            rows = fn(phase)
            print(f"{phase} {term}:")
            for arm, state, g, p, c, se in rows:
                print(f"  {arm:<15} {STATE_NAME[state]:<10} saves {g:+.0f} (se {se:.1f}), price {p:.0f}, cost {c:.0f}")
            main_, sub = cell(rows)
            print(f"  pooled, busy and overloaded: {main_} us per token; {sub}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
