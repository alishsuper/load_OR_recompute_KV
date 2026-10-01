#!/usr/bin/env python3
"""Figures for the Fri 2026-10-09 meeting: the RESULTS deck (user 09-30: the next step is "some experiments with some real analysis";
"yes, we must present them" -- propositions 1-3, unshown on 09-30, return, each followed by its evidence).

Unlike the 09-30 proposal deck these slides carry measurements. Every number on a new slide must appear in one of the banked notes
that slide cites (SOURCES); tests/test_fig_1009.py extracts every number from each new slide and greps it in those notes, so a
number cannot reach a slide without a source. Reused slides (the question, the model, propositions 1-3) are the 09-30 figures
redrawn under this deck's header and numbering.

Charts follow the dataviz rules: one axis per chart; ordered load levels on one hue light -> dark (validated --ordinal); model
identity on the validated categorical slots 1-3 (all-pairs PASS), every series directly labelled; text in ink, not series colour.

    .venv/bin/python tools/fig_1009.py [DECK_DIR]   ->  <deck>/svg/*.svg ; then <deck>/render.sh
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fig_0930 as P                                                                          # noqa: E402
from fig_1on1 import INK, MUTED, GRID, GREEN, Svg, _blend                                      # noqa: E402
from fig_0831 import rrect, head, write, polyline, AMBER, SLATE                                # noqa: E402
from fig_0903 import fit, label, footer, centered, para, card                                  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "10092026")
MEETING = "Friday 10-09 meeting"

ANCHOR_C, DEEP_C = "#86b6ef", "#256abf"            # ordered load: one hue, light -> dark (validate_palette --ordinal: PASS)
LLAMA_C, QWEN_C, A100_C = "#2a78d6", "#eb6834", "#1baf7a"   # categorical slots 1-3 (validate_palette --pairs all: PASS)
REC_C, LOAD_C = LLAMA_C, QWEN_C                    # the two paths on the crossing slide: slots 1 and 2

RN = "results/notes/"
ROOF, T130, T125, T131, T115 = (RN + "roofline_2026-09-30.md", RN + "t130_t114_session3_2026-09-28.md",
                                RN + "t125_a100_twin_2026-09-29.md", RN + "t131_sched_rule_session4_2026-09-28.md",
                                RN + "t115_llama_2026-09-23.md")

# ------------------------------------------------------------------------------------------------ the numbers, with sources
FLOOR = {"rec": 105.0, "comm": 38.9, "ssd": 85.9, "cpu": 19.5}           # us/token, measured ceilings (ROOF)
CEIL = {"h2d": 13.47, "ssd": 6.11, "gemm": "70.0-71.2"}                   # ROOF
SSD_LOAD = {"p50_anchor": (245, 327), "p50_deep": (414, 459),            # us/token, K=4096 arms (ROOF)
            "p90_anchor": (1076, 1093), "p90_deep": (1188, 1377)}
REC_P = {"b4": (341, 343), "b8": (407, 427)}                             # Llama p, three sessions (T130 table)
CPU_MEAS = (9.5, 11.6)                                                   # GB/s, earlier native-offload arms (ROOF)
# the GPU term, per session (T130's three-session table; T125 for the A100): (B=4, B=8) at 8 offered; (8, 32) offered at B=4
BATCH = {"Llama-2, 3090 x2": [(341, 427), (343, 407), (343, 409)],
         "Qwen2.5, 3090": [(303, 402), (302, 376), (302, 375)],
         "Qwen2.5, A100": [(115, 142)]}
OFFERED = {"Llama-2, 3090 x2": [(343, 348), (343, 345)],
           "Qwen2.5, 3090": [(302, 301), (302, 302)],
           "Qwen2.5, A100": [(115, 113)]}
SERIES_C = {"Llama-2, 3090 x2": LLAMA_C, "Qwen2.5, 3090": QWEN_C, "Qwen2.5, A100": A100_C}
# the rule against LMCache's own fixed threshold K=4096, Llama-2, four sessions (T131), ms of mean TTFT
RULE_MINUS_K = {"anchor": (-498, -799, -589, -587), "deep": (-3787, -3634, -4190, -3809)}
RULE_MEAN = {"anchor": -618, "deep": -3855}

SOURCES = {"03_the_setup": [ROOF, T131, T115], "04_roofline": [ROOF],
           "06_the_price_follows_the_batch": [T130, T125], "07_the_paths_cross": [ROOF, T130, T131],
           "09_deciding_pays_where_the_gap_is": [T131, T125, ROOF], "11_limits_and_next": [T131, ROOF, T125]}


# ------------------------------------------------------------------------------------------------------ slides and header
SLIDES = {1: ("01_the_question", "the question"), 2: ("02_the_model", "the model"), 3: ("03_the_setup", "what we ran"),
          4: ("04_roofline", "roofline and measured"), 5: ("05_proposition_1", "proposition 1"),
          6: ("06_the_price_follows_the_batch", "proposition 1: evidence"), 7: ("07_the_paths_cross", "proposition 1: evidence"),
          8: ("08_proposition_2", "proposition 2"), 9: ("09_deciding_pays_where_the_gap_is", "proposition 2: evidence"),
          10: ("10_proposition_3", "proposition 3"), 11: ("11_limits_and_next", "limits and next")}
DECK_SLIDES = 11


def shead(s, n, title, sub):
    head(s, title, sub)
    fit(s, 40, 28, f"{MEETING}  ·  slide {n} of {DECK_SLIDES}", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, SLIDES[n][1].upper(), 12, left=870, anchor="end", fill=MUTED, weight="bold")


def takeaway(s, txt):
    footer(s, 694, txt, 15, fill=INK)


def reuse(fn, n):
    """Draw a 09-30 figure under THIS deck's header: fig_0930's functions call its module-level shead, swapped for the call."""
    def draw(out):
        saved = P.shead
        P.shead = lambda s, _n, title, sub: shead(s, n, title, sub)
        try:
            fn(out)
        finally:
            P.shead = saved
    return draw


def rng(a, b, fmt="{:,}"):
    return fmt.format(a) + ("" if a == b else "-" + fmt.format(b))


# ====================================================================== 3: what we ran
SETUP = (("Hardware", ["two RTX 3090 GPUs, PCIe gen4 x8, no NVLink",
                       "the SSD tier: a Crucial P5 Plus 1TB",
                       "an A100 40GB PCIe pod for the faster-GPU check"]),
         ("Software", ["vLLM with LMCache: CPU memory and the SSD as tiers",
                       "our rule on the scheduler side, at LMCache's own",
                       "length threshold, reading the batch and the tiers"]),
         ("Models", ["Llama-2-7B on both GPUs: large KV per token",
                     "Qwen2.5-7B on one GPU: KV nine times smaller",
                     "(grouped-query attention)"]),
         ("Workload", ["1,000 requests per arm, cached hits of",
                       "6,656 tokens (Llama) and 3,328 (Qwen)",
                       "two loads: bursts of up to 8 or up to 32 requests"]))
ARMS = (("LMCache as shipped", "loads every hit", SLATE),
        ("LMCache, fixed threshold", "loads hits of 4,096 tokens or more", AMBER),
        ("our rule", "prices the three cuts at every hit", GREEN))


def fig_03(out):
    s = Svg("Slide 3: what we ran -- hardware, software, models, workload, the three arms and how a session is run")
    shead(s, 3, "What we ran: real hardware, the shipped system as the baseline",
          "Every result on the next slides comes from these arms, run side by side in the same session.")
    for k, (title, lines) in enumerate(SETUP):
        x0, y0 = 40 + (k % 2) * 610, 110 + (k // 2) * 142
        card(s, x0, y0, 590, 128, SLATE, tint=0.05)
        label(s, x0 + 20, y0 + 28, title.upper(), MUTED, size=11, right=x0 + 580)
        para(s, x0 + 20, y0 + 56, lines, size=14, lh=22, right=x0 + 580)
    label(s, 40, 420, "THE THREE ARMS OF EVERY SESSION", MUTED, size=11, right=700)
    for k, (name, what, c) in enumerate(ARMS):
        x0 = 40 + k * 404
        rrect(s, x0, 432, 392, 70, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        fit(s, x0 + 18, 460, name, 15, right=x0 + 384, fill=INK, weight="bold")
        fit(s, x0 + 18, 486, what, 13, right=x0 + 384, fill=INK)
    label(s, 40, 536, "HOW A RESULT IS BANKED", MUTED, size=11, right=700)
    para(s, 40, 562, ["The control runs beside the treatment in the same session, so a drift in the machine hits both.",
                      "An arm that is not doing what its name says is stopped early by an automatic check.",
                      "A claim needs at least three sessions of the same sign."], size=14, lh=22, right=1240)
    takeaway(s, "LMCache as shipped and its own fixed threshold are the baselines; the machine is the one the numbers come from.")
    write(s, out)


# ====================================================================== 4: roofline and measured
def ratio(pair, floor):
    return pair[0] / floor, pair[1] / floor


def fig_04(out):
    """Each term under load as a MULTIPLE of its roofline floor, on one log axis indexed to the floor (1x). Ranges span the banked
    sessions; light blue = the anchor load / B=4, dark blue = deep waiting / B=8. Llama-2 on the two 3090s."""
    s = Svg("Slide 4: roofline and measured -- each term under load as a multiple of its idle floor, Llama-2 on two RTX 3090s; "
            "the ceilings measured on the box; the terms with no roofline")
    shead(s, 4, "Roofline and measured: the hardware reaches its peaks, the load moves the terms",
          "Each term's cost under load as a multiple of its roofline floor on idle hardware (Llama-2-7B, two RTX 3090s).")
    rows = [("recompute, per token", REC_P["b4"], REC_P["b8"], FLOOR["rec"], "B=4", "B=8"),
            ("SSD load, median", SSD_LOAD["p50_anchor"], SSD_LOAD["p50_deep"], FLOOR["ssd"], "anchor", "deep waiting"),
            ("SSD load, P90", SSD_LOAD["p90_anchor"], SSD_LOAD["p90_deep"], FLOOR["ssd"], "anchor", "deep waiting")]
    X0, X1, Y0, RH = 250, 800, 150, 58
    xs = lambda v: X0 + (X1 - X0) * math.log(v) / math.log(20.0)
    for t in (1, 2, 5, 10, 20):
        x = xs(t)
        s.line(x, Y0 - 10, x, Y0 + 5 * RH + 6, INK if t == 1 else GRID, 2 if t == 1 else 1)
        centered(s, x, Y0 + 5 * RH + 26, f"{t}x", 12, x - 30, x + 30, fill=MUTED)
    fit(s, xs(1) + 6, Y0 - 16, "roofline floor, idle", 12, right=X1, fill=INK, weight="bold")

    def bar(y, a, b, col, lab):
        rrect(s, xs(1) + 2, y, xs(b) - xs(1) - 2, 14, _blend(col, 0.35), rx=3)
        rrect(s, xs(a), y, max(xs(b) - xs(a), 3), 14, col, rx=3)
        fit(s, xs(b) + 8, y + 12, f"{lab}: {a:.1f}-{b:.1f}x", 12, right=X1 + 200, fill=INK)

    y = Y0
    for name, pa, pd, fl, la, ld in rows:
        fit(s, 40, y + 22, name, 13, right=X0 - 10, fill=INK, weight="bold")
        bar(y + 4, *ratio(pa, fl), ANCHOR_C, la)
        bar(y + 26, *ratio(pd, fl), DEEP_C, ld)
        y += RH
    a, b = CEIL["h2d"] / CPU_MEAS[1], CEIL["h2d"] / CPU_MEAS[0]
    fit(s, 40, y + 22, "CPU load", 13, right=X0 - 10, fill=INK, weight="bold")
    bar(y + 8, a, b, ANCHOR_C, "earlier runs")
    y += RH
    fit(s, 40, y + 22, "T_GPU, t_dec", 13, right=X0 - 10, fill=INK, weight="bold")
    fit(s, X0 + 12, y + 22, "no roofline: CPU-side lookups, bound by neither FLOPs nor bytes", 13, right=X1 + 200, fill=MUTED)
    # the right column: floors and measured ceilings
    card(s, 1010, 110, 230, 330, SLATE, tint=0.05)
    label(s, 1026, 136, "FLOORS, US/TOKEN", MUTED, size=10, right=1230)
    para(s, 1026, 160, [f"recompute {FLOOR['rec']:.1f}", f"  + all-reduce {FLOOR['comm']:.1f}", f"SSD load {FLOOR['ssd']:.1f}",
                        f"CPU load {FLOOR['cpu']:.1f}"], size=13, lh=20, right=1232)
    label(s, 1026, 262, "MEASURED CEILINGS", MUTED, size=10, right=1230)
    para(s, 1026, 286, [f"GEMM {CEIL['gemm']} TFLOPS", "per GPU, the spec's peak", f"SSD read {CEIL['ssd']:.2f} GB/s",
                        f"host-to-GPU {CEIL['h2d']:.2f} GB/s"], size=13, lh=20, right=1232)
    fit(s, 1026, 390, "decision: 0.82-1.00 ms", 12, right=1232, fill=INK)
    fit(s, 1026, 408, "rule, scheduler side: 2.6-3.8 ms", 12, right=1232, fill=INK)
    para(s, 40, 560, ["On idle hardware loading a token from the SSD is cheaper than recomputing it. Under load the SSD path moves",
                      "further from its floor than the recompute path does, most of all in its tail: the waiting reads, not the drive."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "The hardware reaches its peaks; what moves the terms is the load, and the SSD's tail moves most.")
    write(s, out)


# ====================================================================== 6: the price follows the batch
def slope_panel(s, x0, x1, y0, y1, data, xlabels, title, vmax=450):
    """Two x positions, one line per session, one colour per model/GPU, every series labelled at its right end."""
    label(s, x0, y0 - 18, title, MUTED, size=11, right=x1)
    ys = lambda v: y1 - (y1 - y0) * v / vmax
    fit(s, x0 - 8, y0 - 2, "us/token", 11, left=x0 - 60, anchor="end", fill=MUTED)
    for t in (0, 100, 200, 300, 400):
        s.line(x0, ys(t), x1, ys(t), GRID, 1)
        fit(s, x0 - 8, ys(t) + 4, f"{t}", 11, left=x0 - 50, anchor="end", fill=MUTED)
    xa, xb = x0 + 60, x1 - 150
    for x, lab in ((xa, xlabels[0]), (xb, xlabels[1])):
        centered(s, x, y1 + 22, lab, 12, x - 70, x + 70, fill=INK)
    for name, sessions in data.items():
        c = SERIES_C[name]
        for a, b in sessions:
            polyline(s, [(xa, ys(a)), (xb, ys(b))], c, 2)
            s.circle(xa, ys(a), 4, c); s.circle(xb, ys(b), 4, c)
        ends = [b for _, b in sessions]
        fit(s, xb + 12, ys(sum(ends) / len(ends)) + 4, f"{name}: {rng(min(ends), max(ends))}", 12, right=x1 + 40, fill=INK)


def fig_06(out):
    s = Svg("Slide 6: the recompute price follows the batch, not the offered load -- per-token prefill time per session, "
            "Llama-2 and Qwen2.5 on the 3090s and Qwen2.5 on the A100")
    shead(s, 6, "Proposition 1, evidence: the price per token follows the batch",
          "Prefill time per token that one request experiences, us/token; each line is one session. Not the offered load.")
    slope_panel(s, 110, 600, 150, 540, BATCH, ("B=4", "B=8"), "BATCH 4 -> 8, AT THE SAME OFFERED LOAD")
    slope_panel(s, 720, 1210, 150, 540, OFFERED, ("bursts up to 8", "up to 32"), "OFFERED LOAD 8 -> 32, AT B=4")
    para(s, 40, 616, ["Doubling the batch raises the price in every session, on both GPUs; quadrupling the offered load at the same batch",
                      "leaves it flat. The recompute path is priced by the GPU's batch, which the scheduler knows at the hit."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "GPU load enters the decision through the batch: the same recompute costs more per token when the batch is larger.")
    write(s, out)


# ====================================================================== 7: the paths cross
def fig_07(out):
    """Llama-2 per token: the recompute price and the SSD load cost at the idle floor, at the anchor load and under deep waiting.
    At B=4 the recompute price does not follow the offered load (T130), so it is flat across the two loads."""
    s = Svg("Slide 7: the two paths cross under load -- Llama-2 recompute price and SSD load cost per token at the idle floor, "
            "the anchor load and deep waiting; Qwen's paths never come close")
    shead(s, 7, "Proposition 1, evidence: under load, the two paths cross",
          "Llama-2-7B on two RTX 3090s, B=4: what one token costs on each path, us/token.")
    X0, X1, Y0, Y1, VMAX = 130, 800, 140, 520, 500
    xs3 = [X0 + 80, (X0 + X1) / 2, X1 - 80]
    ys = lambda v: Y1 - (Y1 - Y0) * v / VMAX
    for t in (0, 100, 200, 300, 400, 500):
        s.line(X0, ys(t), X1, ys(t), GRID, 1)
        fit(s, X0 - 8, ys(t) + 4, f"{t}", 11, left=X0 - 50, anchor="end", fill=MUTED)
    for x, lab in zip(xs3, ("idle floor", "anchor load", "deep waiting")):
        centered(s, x, Y1 + 22, lab, 13, x - 90, x + 90, fill=INK, weight="bold")
    rec = [(FLOOR["rec"], round(FLOOR["rec"] + FLOOR["comm"], 1)), REC_P["b4"], (343, 348)]
    load = [(FLOOR["ssd"], FLOOR["ssd"]), SSD_LOAD["p50_anchor"], SSD_LOAD["p50_deep"]]
    for series, c, name in ((rec, REC_C, "recompute"), (load, LOAD_C, "SSD load, median")):
        mids = [(a + b) / 2 for a, b in series]
        polyline(s, [(x, ys(m)) for x, m in zip(xs3, mids)], c, 2.5)
        for x, (a, b) in zip(xs3, series):
            if b > a:
                rrect(s, x - 6, ys(b), 12, ys(a) - ys(b), _blend(c, 0.35), stroke=c, sw=1.2, rx=3)
            s.circle(x, ys((a + b) / 2), 5, c)
    fit(s, xs3[2] + 14, ys(sum(SSD_LOAD["p50_deep"]) / 2) + 4, f"SSD load, median: {rng(*SSD_LOAD['p50_deep'])}", 12,
        right=X1 + 260, fill=INK, weight="bold")
    fit(s, xs3[2] + 14, ys(345.5) + 18, "recompute: 343-348", 12, right=X1 + 260, fill=INK, weight="bold")
    centered(s, xs3[0], Y1 + 40, f"recompute {FLOOR['rec']:.0f}-{FLOOR['rec'] + FLOOR['comm']:.0f}, SSD {FLOOR['ssd']:.1f}", 11,
             X0 - 40, xs3[1] - 90, fill=INK)
    fit(s, xs3[1] + 14, ys(sum(SSD_LOAD["p50_anchor"]) / 2) + 16, f"SSD {rng(*SSD_LOAD['p50_anchor'])}", 12,
        right=xs3[2] - 20, fill=INK)
    fit(s, xs3[1] + 14, ys(342) - 10, f"recompute {rng(*REC_P['b4'])}", 12, right=xs3[2] - 20, fill=INK)
    # the tail, off the chart
    card(s, 1010, 130, 230, 150, LOAD_C, tint=0.06)
    label(s, 1026, 156, "THE TAIL (P90)", MUTED, size=10, right=1232)
    para(s, 1026, 182, [f"anchor: {rng(*SSD_LOAD['p90_anchor'])}", f"deep: {rng(*SSD_LOAD['p90_deep'])} us/token",
                        "one load in ten costs over", "three times the recompute"], size=13, lh=20, right=1232)
    card(s, 1010, 300, 230, 170, SLATE, tint=0.05)
    label(s, 1026, 326, "QWEN: NEVER CLOSE", MUTED, size=10, right=1232)
    para(s, 1026, 352, ["floors: load 9.4, recompute", "196.0 us/token; the rule", "loaded every hit: 0 recompute",
                        "decisions (sessions 3, 4)"], size=13, lh=20, right=1232)
    fit(s, X0, Y1 + 62, "load: the fixed-threshold arms, which load every hit; recompute: the GPU-term sessions; idle recompute "
        "includes the all-reduce", 11, right=1240, fill=MUTED)
    para(s, 40, 604, ["Idle, loading a token is cheaper than recomputing it. At the anchor load the median load nears the recompute price",
                      "and the tail passes it; under deep waiting even the median load costs more. The same hit, a different faster path."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "The break-even moves with the state: which path is faster flips between the two loads, at the same prompt length.")
    write(s, out)


# ====================================================================== 9: deciding pays where the gap is
def fig_09(out):
    s = Svg("Slide 9: the rule against LMCache's fixed threshold, four Llama-2 sessions at two loads, Qwen ties; and the cost of "
            "deciding on the 3090 and the A100")
    shead(s, 9, "Proposition 2, evidence: deciding pays where the gap is large",
          "Our rule minus LMCache's fixed threshold (K = 4,096 tokens), mean TTFT per session, ms; below zero, the rule is faster.")
    X0, X1, Y0, Y1, VMIN = 150, 760, 140, 500, -4500
    ys = lambda v: Y0 + (Y1 - Y0) * v / VMIN
    for t in (0, -1000, -2000, -3000, -4000):
        s.line(X0, ys(t), X1, ys(t), INK if t == 0 else GRID, 2 if t == 0 else 1)
        fit(s, X0 - 8, ys(t) + 4, f"{t:,}", 11, left=X0 - 80, anchor="end", fill=MUTED)
    cols = {"anchor": (X0 + 150, ANCHOR_C, "anchor load"), "deep": (X1 - 150, DEEP_C, "deep waiting")}
    for key, (x, c, lab) in cols.items():
        centered(s, x, Y1 + 24, lab, 13, x - 110, x + 110, fill=INK, weight="bold")
        for k, v in enumerate(RULE_MINUS_K[key]):
            s.circle(x - 30 + k * 20, ys(v), 7, c)
        m = RULE_MEAN[key]
        s.line(x - 50, ys(m), x + 50, ys(m), INK, 2)
        fit(s, x + 58, ys(m) + 4, f"mean {m:,}", 13, right=x + 200, fill=INK, weight="bold")
    fit(s, X0, Y1 + 50, "each dot is one session (four sessions, one sign); the line is their mean", 12, right=X1, fill=MUTED)
    card(s, 830, 130, 410, 170, SLATE, tint=0.05)
    label(s, 850, 156, "SMALL GAP: A TIE", MUTED, size=10, right=1230)
    para(s, 850, 182, ["Qwen2.5, whose paths never come close: rule minus", "LMCache as shipped +16 ms at the anchor load and",
                       "+22 ms under deep waiting in session 4; ties in", "sessions 1-3 as well. Deciding buys nothing there."],
         size=13, lh=20, right=1232)
    card(s, 830, 316, 410, 184, GREEN, tint=0.05)
    label(s, 850, 342, "WHAT DECIDING COSTS", MUTED, size=10, right=1230)
    para(s, 850, 368, ["the lookup, worker side: 0.82-1.00 ms", "the rule, scheduler side: 2.6-3.8 ms mean,",
                       "worst 25-39 ms per session", "A100: 0.81-0.88 ms vs 0.52-0.58 on the 3090",
                       "box -- slower, the lookup is host-bound"], size=13, lh=20, right=1232)
    para(s, 40, 590, ["Under deep waiting the gap between the paths is seconds, and the rule gains 3.9 s on the mean; at the anchor load the",
                      "gap is smaller and so is the gain. Deciding costs milliseconds, and on a faster GPU its share of what it saves grows."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "The rule wins in every Llama session and ties on Qwen: the gain tracks the gap, as proposition 2 predicts.")
    write(s, out)


# ====================================================================== 11: limits and next
LIMITS = ["Qwen2.5 session 4 is INVALID by the letter: one tiny request moved the price-per-token estimate almost tenfold;",
          "  the decisions did not change. The fix (a floor on the requests priced) is built, not yet run.",
          "Until this week the rule priced the CPU tier as free; it now uses the link rate. The CPU wait (W_C) is unmeasured.",
          "The decision's worst case is 25-39 ms per session, above our own 10 ms bar.",
          "Proposition 1's direct test -- a sweep over cached length and batch -- has not been run.",
          "One machine, one SSD; LMCache's own timer undercounts CPU-memory loads, so the CPU term is from earlier runs."]
NEXT = [("The length x batch sweep", "proposition 1's direct test, on the two variables you raised"),
        ("The estimator fix and the CPU wait", "then more sessions of the rule on both models"),
        ("An SSD beside the A100", "the load path on a second machine (contact in progress)"),
        ("The engine's rule", "proposition 3: price the delay a choice adds to the others")]


def fig_11(out):
    s = Svg("Slide 11: limits of the evidence and the next experiments")
    shead(s, 11, "What the evidence does not show yet, and what comes next",
          "The limits are stated with the results; each one has a next step.")
    card(s, 40, 110, 1200, 250, AMBER, tint=0.05)
    label(s, 60, 138, "LIMITS", MUTED, size=11, right=400)
    para(s, 60, 166, LIMITS, size=14, lh=29, right=1230)
    label(s, 40, 400, "NEXT", MUTED, size=11, right=400)
    for k, (name, what) in enumerate(NEXT):
        x0, y0 = 40 + (k % 2) * 610, 414 + (k // 2) * 118
        card(s, x0, y0, 590, 104, GREEN, tint=0.06)
        fit(s, x0 + 20, y0 + 36, name, 16, right=x0 + 580, fill=INK, weight="bold")
        fit(s, x0 + 20, y0 + 66, what, 14, right=x0 + 580, fill=INK)
    takeaway(s, "Propositions 1 and 2 have evidence on real hardware; proposition 3 and the direct sweep for the first are next.")
    write(s, out)


FIGURES = sorted([
    (SLIDES[1][0] + ".svg", reuse(P.fig_01, 1)),
    (SLIDES[2][0] + ".svg", reuse(P.fig_02, 2)),
    (SLIDES[3][0] + ".svg", fig_03),
    (SLIDES[4][0] + ".svg", fig_04),
    (SLIDES[5][0] + ".svg", reuse(P.fig_05, 5)),
    (SLIDES[6][0] + ".svg", fig_06),
    (SLIDES[7][0] + ".svg", fig_07),
    (SLIDES[8][0] + ".svg", reuse(P.fig_06, 8)),
    (SLIDES[9][0] + ".svg", fig_09),
    (SLIDES[10][0] + ".svg", reuse(P.fig_09, 10)),
    (SLIDES[11][0] + ".svg", fig_11),
])
NEW = [SLIDES[n][0] for n in (3, 4, 6, 7, 9, 11)]


def main(argv):
    deck = argv[1] if len(argv) > 1 else DECK
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    for name, fn in FIGURES:
        fn(os.path.join(deck, "svg", name))
        print("wrote", os.path.join(deck, "svg", name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
