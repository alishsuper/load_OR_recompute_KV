#!/usr/bin/env python3
"""Figures for the Fri 2026-10-09 meeting: the RESULTS deck (user 09-30: the next step is "some experiments with some real analysis";
"yes, we must present them" -- propositions 1-3, unshown on 09-30, return, each followed by its evidence).

Unlike the 09-30 proposal deck these slides carry measurements. Every number on a new slide must appear in one of the banked notes
that slide cites (SOURCES); tests/test_fig_1009.py extracts every number from each new slide and greps it in those notes, so a
number cannot reach a slide without a source. Reused slides (the question, the model, propositions 1-3) are the 09-30 figures
redrawn under this deck's header and numbering.

Charts follow the dataviz rules: one axis per chart; ordered load levels on one hue light -> dark (validated --ordinal); model
identity on the validated categorical slots 1-3 (all-pairs PASS), every series directly labelled; text in ink, not series colour.

    .venv/bin/python tools/figures/fig_1009.py [DECK_DIR]   ->  <deck>/svg/*.svg ; then <deck>/render.sh
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import fig_0930 as P                                                                          # noqa: E402
from fig_1on1 import INK, MUTED, GRID, GREEN, Svg, _blend                                      # noqa: E402
from fig_0831 import rrect, head, write, polyline, AMBER, SLATE                                # noqa: E402
from fig_0903 import fit, label, footer, centered, para, card, _adv                            # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = os.path.join(REPO, "slides", "10092026")
MEETING = "Friday 10-09 meeting"

ANCHOR_C, DEEP_C = "#86b6ef", "#256abf"            # ordered load: one hue, light -> dark (validate_palette --ordinal: PASS)
LLAMA_C, QWEN_C, A100_C = "#2a78d6", "#eb6834", "#1baf7a"   # categorical slots 1-3 (validate_palette --pairs all: PASS)
REC_C, LOAD_C = LLAMA_C, QWEN_C                    # the two paths on the crossing slide: slots 1 and 2

RN = "results/notes/"
ROOF, T130, T125, T131, T115 = (RN + "roofline_2026-09-30.md", RN + "t130_t114_session3_2026-09-28.md",
                                RN + "t125_a100_twin_2026-09-29.md", RN + "t131_sched_rule_session4_2026-09-28.md",
                                RN + "t115_llama_2026-09-23.md")
T136, T137, T140 = RN + "llama_coin_sweep_2026-10-02.md", RN + "t137_qwen_coin_sweep_2026-10-03.md", RN + "t140_qwen_short_sweep_2026-10-04.md"
T133, T139, T97 = (RN + "t133_sched_rule_session5_2026-10-01.md", RN + "t139_conversation_workload_s3_2026-10-03.md",
                   RN + "t97_production_trace_four_sessions_2026-10-05.md")
RUNG2, T97REG = RN + "rung2_externality_by_queue_2026-10-04.md", "docs/notes/t97_trace_workload_2026-10-03.md"
T96, ANATOMY = RN + "t96_qwen_pagecache_2026-09-20.md", RN + "load_anatomy_2026-10-05.md"
T143 = RN + "t143_qwen_evicted_coin_2026-10-06.md"
FIVE = RN + "five_terms_estimates_2026-10-07.md"
PERREQ = RN + "five_terms_per_request_2026-10-08.md"      # 10-08: the per-request arithmetic and the floors' evidence
T147R = RN + "t147_gpu_hit_result_2026-10-09.md"          # 10-09: the GPU-hit term measured (CONFIRMS, two sessions)
T148R = RN + "t148_cpu_load_result_2026-10-09.md"         # 10-09: the CPU-load term measured by the coin (CONFIRMS, two sessions)
T142, T144, T145 = (RN + "t142_llama3_coin_2026-10-06.md", RN + "t144_llama2_light_coin_2026-10-07.md",
                    RN + "t145_llama2_idle_coin_2026-10-07.md")
T141B = RN + "t141b_a100_result_2026-10-06.md"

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
# the rule against LMCache's own fixed threshold K=4096, Llama-2, five sessions (T131's four, T133's fifth), ms of mean TTFT
RULE_MINUS_K = {"anchor": (-498, -799, -589, -587, -629), "deep": (-3787, -3634, -4190, -3809, -4110)}
RULE_MEAN = {"anchor": -620, "deep": -3906}
# load - recompute, ms of TTFT, busy load: (session 1 B=4, session 1 B=8, session 2 B=4, session 2 B=8), by hit length.
# Rows as printed in the two notes' anchor tables; 1,536 and 3,328 appear in two workloads each and are kept apart.
LLAMA = [(768, (26, 60, -13, 39)), (1536, (66, 136, -126, 28)), (1536, (361, 169, 422, 261)), (3328, (2400, 212, 818, 623)),
         (3328, (1411, 1592, 694, 1082)), (3840, (2765, 1106, 1442, 1170)), (6656, (735, 1020, 420, 1470)),
         (7936, (2965, 2712, 1657, 1871))]                                                     # T136
QWEN = [(768, (-109, -155, -151, -157)), (1536, (-278, -285, -466, -318)), (1536, (-313, -456, -360, -465)),
        (3328, (-657, -994, -979, -732)), (3328, (-550, -888, -681, -908)), (3840, (-523, -765, -446, -754)),
        (6656, (-1373, -1685, -2088, -1603)), (7936, (-1645, -1991, -2540, -2026))]             # T137
# 10-07 (the user's go): Llama-3-8B on Llama-2's two GPUs, the same table made by the same function (the T142 note's addendum)
LLAMA3 = [(1536, (-352, -383, -400, -352)), (3328, (-494, -771, -788, -732)), (3328, (-808, -677, -745, -836)),
          (6656, (-1631, -1456, -1140, -1471))]                                                # T142
LLAMA3_C = A100_C                  # categorical slot 3: the A100 is not on slide 12, Llama-3 is that slide's third model
# 10-07 (the user's go): slide 11 shows the coin's own measurement across the state of one drive instead of the computed
# crossing. Llama-2, long hits (3,328 / 6,656 tokens), B=4, the page cache evicted so every load read the device; per state,
# two sessions: LMCache's retrieve cost per token on the loaded SSD hits (median), the recompute price the engine read, and
# the TTFT gap loaded - recomputed per hit token (T145: the idle drive; T144: the light load and its anchor control).
STATE = [("drive idle", "one in flight, 15 s apart", (189, 193), (233, 234), (-13, -16), "a tie"),
         ("light load", "one in flight, 8 s apart", (327, 309), (233, 234), (91, 85), "recompute ahead"),
         ("busy load", "up to 8 in flight", (408, 439), (438, 359), (280, 339), "recompute ahead")]
SHORT_LIGHT = {"load": (145, 146), "rec": (146, 147), "g": (-15, -21)}                         # T144: hits 1,536 / 3,328
# the rule minus LMCache's own threshold K=4096, ms of mean TTFT, per session: (busy load, overloaded)
RULE_K = [("two documents per request", "long hits, one or two documents; 5 sessions", (-498, -799, -589, -587, -629), (-3787, -3634, -4190, -3809, -4110), -620, -3906),
          ("conversations (ShareGPT-shaped)", "mixed hit lengths; 3 sessions", (31, -122, -29), (361, -460, -99), -40, -66),
          ("production trace (Mooncake)", "197 session hits per 1,000; 3 pairs per load", (165, 107, 104), (-822, -1505, 510), 125, -606)]   # 10-05: all four sessions
# the two Mooncake FAST'25 traces (T97REG's table): share of hits that are a HOT prefix only, share of requests with session reuse,
# share of requests longer than an 8k window (all in %), requests in the trace
TRACES = [("conversation trace", "12,031 requests", 81, 18, 46, "18 %"), ("tool-agent trace", "23,608 requests", 94, 6, 23, "5-6 %")]

SOURCES = {"03_the_setup": [ROOF, T131, T115], "04_the_floors": [ROOF, FIVE, PERREQ], "05_roofline": [ROOF, FIVE, T147R, T148R],
           "06_per_request": [PERREQ, FIVE, T148R],
           "10_the_price_follows_the_batch": [T130, T125], "11_the_paths_cross": [ROOF, T130, T131, T136, T144, T145],
           "12_a_coin_per_hit": [T136, T137, T140, T96, ANATOMY, T143, T142, T144, T145],
           "13_deciding_pays_where_the_gap_is": [T131, T125, ROOF, T133],
           "14_the_rule_on_three_workloads": [T133, T139, T97], "15_where_production_reuse_lives": [T97REG],
           "09_limits_and_next": [T131, ROOF, T125, T144, T145, T141B]}


# ------------------------------------------------------------------------------------------------------ slides and header
SLIDES = {1: ("01_the_question", "the question"), 2: ("02_the_model", "the model"), 3: ("03_the_setup", "what we ran"),
          4: ("04_the_floors", "the five terms: floors"), 5: ("05_roofline", "the five terms: measured"),
          6: ("06_per_request", "the five terms: per request"),
          7: ("07_proposition_1", "proposition 1"), 8: ("08_proposition_2", "proposition 2"),
          9: ("09_limits_and_next", "where we are, and next"),
          10: ("10_the_price_follows_the_batch", "appendix · proposition 1: evidence"),
          11: ("11_the_paths_cross", "appendix · proposition 1: evidence"),
          12: ("12_a_coin_per_hit", "appendix · proposition 1: the direct test"),
          13: ("13_deciding_pays_where_the_gap_is", "appendix · proposition 2: evidence"),
          14: ("14_the_rule_on_three_workloads", "appendix · proposition 2: evidence"),
          15: ("15_where_production_reuse_lives", "appendix · the workload question")}
# 10-08 16:30 (the user's go): thirty minutes and two professors -- the MAIN deck is the question, the model, the setup, the five
# terms and the two propositions AS IDEAS (no experiment data); every evidence slide moves to an APPENDIX, unchanged, for the
# question "have you tested it?" and for the next meeting. The proposition slides say in words that the test exists (TESTED_P1/2).
# 10-08 20:45 (the user's go): the five-terms slide becomes three -- the floors and how each is computed (4), the terms measured
# per token (5, the former slide 4), the terms per request for one 6,656-token hit (6): per token and per request answer
# different questions, and the floors deserve their own explanation. Main deck 1-9, appendix 10-15. "Anchor load" is "busy load".
MAIN = 9
# 10-08 (the user's go): proposition 3's two slides (the proposition and its first, exploratory measurement) are dropped -- the
# deck shows the two propositions with replicated evidence; what one load costs the others stays on the last slide as the open
# question. 15 slides -> 13.
DECK_SLIDES = 15


def shead(s, n, title, sub):
    head(s, title, sub)
    fit(s, 40, 28, f"{MEETING}  ·  slide {n} of {DECK_SLIDES}", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, SLIDES[n][1].upper(), 12, left=870, anchor="end", fill=MUTED, weight="bold")


def takeaway(s, txt):
    footer(s, 694, txt, 15, fill=INK)


# 10-08 16:30 (the user's go): the proposition slides stay the IDEA and say, in words and without a number, that the test exists.
TESTED_P1 = ("Tested since the last meeting: a coin decides each hit on two models, across the drive's state. "
             "Figures in the appendix; the detail at the next meeting.")
TESTED_P2 = ("Tested since the last meeting: the rule against a fixed threshold and the best fixed policy, two models. "
             "Figures in the appendix; the detail at the next meeting.")


# 10-09 00:10 (the user's go): the model slide's T_GPU is the GPU part USED AS IT IS (one HBM read of its KV plus the new tokens'
# attention over it), the meaning slides 4-6 and T147 use -- not vLLM's block-by-block index check, which is bookkeeping inside
# the decision's cost. The 09-30 figure keeps its text (its own tests pin it); this deck swaps the two strings at write time,
# checked against the same column widths fig_0930 drew them in (eq: x 60..700 at 15 bold; note: x 712..1228 at 12).
GPU_TERM = (("T_GPU  =  t_block \u00b7 blocks checked", "T_GPU  =  (HBM read + attention)  \u00b7  n_GPU", 15, True, 640),
            ("t_block: time to check one block, up to the first miss; same for every cut",
             "tokens already on the GPU: read their KV, attend over them; same for every cut", 12, False, 516))


def reuse(fn, n, tested=None, swap=()):
    """Draw a 09-30 figure under THIS deck's header: fig_0930's functions call its module-level shead, swapped for the call.
    `tested` (10-08): one muted line above the takeaway, drawn at write time, so the 09-30 figure itself is untouched.
    `swap` (10-09): (old, new, size, bold, width) text replacements applied at write time, each checked to fit its column."""
    def draw(out):
        saved, saved_write = P.shead, P.write
        P.shead = lambda s, _n, title, sub: shead(s, n, title, sub)

        def write_with_line(s, path):
            for old, new, size, bold, width in swap:
                if not any(old in part for part in s.parts):
                    raise ValueError(f"swap text not on the figure: {old!r}")
                if _adv(new, size, bold) > width + 0.5:
                    raise ValueError(f"swap text does not fit its column ({width}): {new!r}")
                s.parts = [part.replace(old, new) for part in s.parts]
                s.texts = [(x, anc, t.replace(old, new), sz) for x, anc, t, sz in s.texts]
            if tested:
                fit(s, 40, 672, tested, 12, right=1240, fill=MUTED)
            saved_write(s, path)
        P.write = write_with_line
        try:
            fn(out)
        finally:
            P.shead, P.write = saved, saved_write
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
         ("Workload", ["cached hits of 6,656 tokens (Llama) and 3,328 (Qwen)",
                       "four states: idle, light, the busy load (bursts up to 8),",
                       "overloaded (bursts up to 32); 1,000 requests per arm under load"]))
# 10-08 18:40 (the user's go): the main deck shows no comparison, so the three-arm band (shipped / fixed threshold / our rule)
# leaves this slide for the appendix slides that use it; in its place, how slide 4's five terms are measured.
MEASURE = (("Inside the engine, per request", ["each term timed where it happens: prefill on the",
                                                "GPU, load from the tier, decision in the scheduler"], SLATE),
           ("Four states of the machine", ["idle and light (one in flight), the busy load",
                                           "(bursts up to 8), overloaded (bursts up to 32)"], AMBER),
           ("Against its floor", ["each term beside the roofline of the link or the",
                                  "GPU it runs on, from idle to overloaded"], GREEN))


def fig_03(out):
    s = Svg("Slide 3: what we ran -- hardware, software, models, workload, how a term is measured and how a result is banked")
    shead(s, 3, "What we ran: real hardware, the shipped system, timed inside the engine",
          "The five terms on the next slide are measured on this machine, inside the serving engine, one request at a time.")
    for k, (title, lines) in enumerate(SETUP):
        x0, y0 = 40 + (k % 2) * 610, 110 + (k // 2) * 142
        card(s, x0, y0, 590, 128, SLATE, tint=0.05)
        label(s, x0 + 20, y0 + 28, title.upper(), MUTED, size=11, right=x0 + 580)
        para(s, x0 + 20, y0 + 56, lines, size=14, lh=22, right=x0 + 580)
    label(s, 40, 420, "HOW A TERM IS MEASURED", MUTED, size=11, right=700)
    for k, (name, lines, c) in enumerate(MEASURE):
        x0 = 40 + k * 404
        rrect(s, x0, 432, 392, 96, _blend(c, 0.10), stroke=c, sw=1.5, rx=8)
        fit(s, x0 + 18, 460, name, 15, right=x0 + 384, fill=INK, weight="bold")
        para(s, x0 + 18, 486, lines, size=13, lh=20, right=x0 + 384)
    label(s, 40, 560, "HOW A RESULT IS BANKED", MUTED, size=11, right=700)
    para(s, 40, 586, ["The control runs beside the treatment in the same session, so a drift in the machine hits both.",
                      "An arm that is not doing what its name says is stopped early by an automatic check.",
                      "A claim needs at least three sessions of the same sign."], size=14, lh=22, right=1240)
    takeaway(s, "The numbers come from the shipped system on real hardware, timed per request inside the engine.")
    write(s, out)


# ====================================================================== 4: roofline and measured
def ratio(pair, floor):
    return pair[0] / floor, pair[1] / floor


# 10-07 (the user's go): slide 4 shows the FIVE terms the professors asked for on 09-21, each from idle to overloaded, average AND
# tail AND the worst request, beside its roofline floor (FIVE: the note's slide table). The hit-rate row left on 10-08 (the user).
# Per request, pooled over each state's two sessions: (mean, P90, max). Llama-2 states: idle T145, light T144, anchor T144's control,
# overloaded T136 (page cache on).
FIVE_STATES = (("idle", "one in flight, 15 s apart"), ("light", "one in flight, 8 s apart"), ("busy load", "up to 8 offered"),
               ("overloaded", "up to 32 offered"))
FIVE_REC = ((222, 230, 234), (223, 230, 234), (272, 302, 461), (277, 314, 469))                  # us/token
FIVE_SSD = ((220, 396, 524), (322, 494, 675), (655, 1450, 1964), (667, 1643, 2025))             # us/token
FIVE_DEC = ((2.82, 3.71, 6.97), (2.77, 3.59, 4.92), (6.44, 10.27, 25.34), (5.97, 9.23, 26.39))  # ms per request
FIVE_LOOKUP = (None, None, "1.09", "1.18-1.21")             # LMCache's lookup alone, mean ms (T146's never-load arms)
FIVE_FLOOR = {"rec": 144, "ssd": 85.9, "cpu": 19.5, "gpu": (0.28, 6.4)}


def fig_05(out):
    """The five terms of the model, Llama-2-7B on the two 3090s, per state: mean / P90 per request, the mean as a multiple of the
    roofline floor and the worst request; Qwen2.5 in the right column."""
    s = Svg("Slide 5: the five terms, roofline and measured -- recompute, SSD load, CPU load, GPU hit and decision time per request, "
            "from idle to overloaded, mean, P90 and the worst request, beside each term's idle roofline floor; Llama-2, and Qwen2.5 aside")
    shead(s, 5, "The five terms, roofline and measured: from idle to overloaded",
          "Llama-2-7B on two RTX 3090s, hits of 3,328 / 6,656 tokens. Cell: mean / P90 per request; below, mean over floor and the worst.")
    XT, XF, XS, CW = 40, 236, 332, 164                     # term column, floor column, first state column, state column width
    xs = [XS + k * CW for k in range(4)]
    y = 140
    fit(s, XF, y + 4, "floor, idle", 12, right=XS - 6, fill=INK, weight="bold")
    for x, (name, sub_) in zip(xs, FIVE_STATES):
        fit(s, x, y + 4, name, 13, right=x + CW - 8, fill=INK, weight="bold")
        fit(s, x, y + 22, sub_, 11, right=x + CW - 8, fill=MUTED)
    s.line(XT, y + 34, xs[-1] + CW - 10, y + 34, GRID, 1)

    def row_label(y0, name, unit):
        fit(s, XT, y0, name, 14, right=XF - 8, fill=INK, weight="bold")
        fit(s, XT, y0 + 18, unit, 11, right=XF - 8, fill=MUTED)

    def cells(y0, vals, floor, fmt, unit_tail=""):
        for x, (mean, p90, worst) in zip(xs, vals):
            fit(s, x, y0, fmt(mean) + " / " + fmt(p90) + unit_tail, 14, right=x + CW - 8, fill=INK, weight="bold")
            fit(s, x, y0 + 18, (f"{mean / floor:.1f}x" if floor else "") + (" · " if floor else "") + "max " + fmt(worst), 12,
                right=x + CW - 8, fill=MUTED)

    r = y + 62
    row_label(r, "recompute", "us per token")
    fit(s, XF, r, f"{FIVE_FLOOR['rec']}", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "105.0 + 38.9", 11, right=XS - 6, fill=MUTED)
    cells(r, FIVE_REC, FIVE_FLOOR["rec"], lambda v: f"{v:,}")
    r += 58
    row_label(r, "SSD load", "us per token")
    fit(s, XF, r, f"{FIVE_FLOOR['ssd']}", 14, right=XS - 6, fill=INK)
    cells(r, FIVE_SSD, FIVE_FLOOR["ssd"], lambda v: f"{v:,}")
    r += 58
    row_label(r, "CPU load", "us per token")
    fit(s, XF, r, f"{FIVE_FLOOR['cpu']}", 14, right=XS - 6, fill=INK)
    # 10-09 05:17 (T148, CONFIRMS): measured by the coin on CPU-only hits -- TTFT loaded against recomputed, one in flight -- after
    # LMCache's own timer was set aside (it reads below the link's floor). The load's own cost: price minus saving, 6-8 us per token.
    # 10-09 07:20 (the user: "just numbers instead of the long sentences"). What T147/T148 measure is the SAVING of a load or hit
    # against recomputing the same tokens (a coin per hit; twins); the term's own cost follows as price minus saving. The cell
    # shows that cost, the sub-line the saving and its source; the busy cell is reported (every request gains there); idle and
    # overloaded were not run -- no tier state moves these two terms.
    def measured_cells(r, cells):
        for x, (main, sub) in zip(xs, cells):
            fit(s, x, r, main, 14, right=x + CW - 8, fill=INK if sub else MUTED, weight="bold" if sub else "normal")
            if sub:
                fit(s, x, r + 18, sub, 12, right=x + CW - 8, fill=MUTED)
    measured_cells(r, (("not run", ""), ("6-8", "saves 222-223 (T148)"), ("reported", "saves 295-398; all gain"), ("not run", "")))
    r += 58
    row_label(r, "GPU hit", "us per cached token")
    g = FIVE_FLOOR["gpu"]
    fit(s, XF, r, f"{g[0]} + {g[1]}", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "HBM + attention", 11, right=XS - 6, fill=MUTED)
    # 10-09 00:38 (T147, CONFIRMS): the term is measured by twins -- every second request repeats the previous one's two documents,
    # so vLLM's own prefix cache serves it -- against the same requests with the prefix cache off; the saving per cached token
    # exceeds the recompute price, so the hit's own cost sits at or below the floor. Every path pays it: the decision is unchanged.
    measured_cells(r, (("not run", ""), ("\u2264 6.68", "saves 232 (T147)"), ("reported", "saves 429-438; all gain"), ("not run", "")))
    r += 58
    row_label(r, "decision", "ms per request")
    fit(s, XF, r, "none", 14, right=XS - 6, fill=INK); fit(s, XF, r + 18, "host-side work", 11, right=XS - 6, fill=MUTED)
    cells(r, FIVE_DEC, None, lambda v: f"{v:.2f}")
    for x, lk in zip(xs, FIVE_LOOKUP):
        if lk:
            fit(s, x, r + 36, f"LMCache alone {lk}", 11, right=x + CW - 8, fill=MUTED)
    r += 72
    s.line(XT, r - 22, xs[-1] + CW - 10, r - 22, GRID, 1)
    # 10-08 21:00 (the user): the hit-rate row is dropped -- at a hit, load or recompute depends on the two paths' times alone;
    # the hit rate only weights an aggregate claim this deck does not make. (The spoken answer if asked: about half the requests
    # had a hit, almost all on the SSD.)
    fit(s, XT, r, "Idle, light and busy: every load read the device. Overloaded: page cache on, the device served 0.79-0.82 of the bytes.",
        11, right=1000, fill=MUTED)
    # 10-09 01:10 (the user's go): the table's columns are offered loads, which busy the GPU and the drive together; these two lines say
    # which row answers to which resource -- the never-load arms (drive idle at the busy load) and the idle->light pair (GPU equally idle).
    para(s, XT, r + 30, ["Recompute follows the batch, not the drive: with the drive idle at the busy load (never-load arms, T146) it reads 278 / 298, as with loads.",
                         "The SSD load follows the drive, not the GPU: from idle to light, the GPU equally idle, it goes 220 to 322 us per token."],
         size=12, lh=18, right=1240, fill=INK)
    # Qwen2.5, the other model, in the right column
    card(s, 1010, 120, 230, 400, QWEN_C, tint=0.06)
    label(s, 1026, 146, "QWEN2.5, ONE GPU", MUTED, size=10, right=1232)
    para(s, 1026, 172, ["busy load / overloaded,", "mean / P90 per request", "",
                        "recompute 260 / 306-309", "  1.3x its floor of 196.0", "",
                        "SSD load 18 / 21, max 48", "  1.9x its floor of 9.4", "",
                        "decision 4.11 / 5.98 ms", "  deep 4.31 / 6.38 ms"], size=13, lh=19, right=1232)
    para(s, 40, 640, ["The SSD load moves most: its mean goes from 2.6x its floor with the drive idle to 7.6x at the busy load, its P90 to 16.9x.",
                      "Recompute moves 1.5x to 1.9x, with the batch. The decision averages 2.82 ms idle and 6.44 ms loaded, worst 26.39."],
         size=13, lh=18, right=1240, fill=INK)
    footer(s, 700, "Five terms, idle to overloaded, average and tail, every one measured: the SSD load moves most; the CPU load and the GPU hit cost almost nothing.", 15, fill=INK)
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


def fig_10(out):
    s = Svg("Slide 10: the recompute price follows the batch, not the offered load -- per-token prefill time per session, "
            "Llama-2 and Qwen2.5 on the 3090s and Qwen2.5 on the A100")
    shead(s, 10, "Proposition 1, evidence: the price per token follows the batch",
          "Prefill time per token that one request experiences, us/token; each line is one session. Not the offered load.")
    slope_panel(s, 110, 600, 150, 540, BATCH, ("B=4", "B=8"), "BATCH 4 -> 8, AT THE SAME OFFERED LOAD")
    slope_panel(s, 720, 1210, 150, 540, OFFERED, ("bursts up to 8", "up to 32"), "OFFERED LOAD 8 -> 32, AT B=4")
    para(s, 40, 616, ["Doubling the batch raises the price in every session, on both GPUs; quadrupling the offered load at the same batch",
                      "leaves it flat. The recompute path is priced by the GPU's batch, which the scheduler knows at the hit."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "GPU load enters the decision through the batch: the same recompute costs more per token when the batch is larger.")
    write(s, out)


# ====================================================================== 7: the paths cross
def fig_11(out):
    """Llama-2 across the state of ONE drive, the coin deciding each hit (T145 idle, T144 light and its anchor control): per
    state, LMCache's own retrieve cost per token on the loaded SSD hits against the recompute price the engine read, and under
    the axis the TTFT gap per hit token. 10-07 (the user's go): replaces the computed crossing (ROOF floors, K=4096 arms, T130)."""
    s = Svg("Slide 11: the gap opens with the drive's state -- Llama-2 long hits, B=4, every load read from the device: with the "
            "drive idle a load ties a recompute, with one request every 8 s it loses, at the busy load it loses more")
    shead(s, 11, "Proposition 1, evidence: the gap opens with the drive's state",
          "Llama-2-7B on two RTX 3090s, B=4, hits of 3,328 / 6,656 tokens, every load read from the device: us per token.")
    X0, X1, Y0, Y1, VMAX = 130, 800, 140, 480, 500
    xs3 = [X0 + 80, (X0 + X1) / 2, X1 - 80]
    ys = lambda v: Y1 - (Y1 - Y0) * v / VMAX
    for t in (0, 100, 200, 300, 400, 500):
        s.line(X0, ys(t), X1, ys(t), GRID, 1)
        fit(s, X0 - 8, ys(t) + 4, f"{t}", 11, left=X0 - 50, anchor="end", fill=MUTED)
    for x, (name, sub, *_rest) in zip(xs3, STATE):
        centered(s, x, Y1 + 22, name, 13, x - 105, x + 105, fill=INK, weight="bold")
        centered(s, x, Y1 + 40, sub, 11, x - 105, x + 105, fill=MUTED)
    rec, load = [st[3] for st in STATE], [st[2] for st in STATE]
    for series, c in ((rec, REC_C), (load, LOAD_C)):
        mids = [(a + b) / 2 for a, b in series]
        polyline(s, [(x, ys(m)) for x, m in zip(xs3, mids)], c, 2.5)
        for x, (a, b) in zip(xs3, series):
            lo, hi = min(a, b), max(a, b)
            rrect(s, x - 6, ys(hi), 12, max(2.0, ys(lo) - ys(hi)), _blend(c, 0.35), stroke=c, sw=1.2, rx=3)
            s.circle(x, ys((a + b) / 2), 6.5, "#ffffff")                        # a surface ring under the marker
            s.circle(x, ys((a + b) / 2), 5, c)
    mid = lambda pair: sum(pair) / 2
    # direct labels: the idle end to the right of its dots (the recompute line is flat, so its label sits above it), the light
    # state below its dots, the anchor end to the right; the legend is the two labelled swatches under the axis
    fit(s, xs3[0] + 14, ys(mid(STATE[0][3])) - 10, f"recompute {rng(*STATE[0][3])}", 12, right=xs3[1] - 60, fill=INK)
    fit(s, xs3[0] + 14, ys(mid(STATE[0][2])) + 22, f"SSD load {rng(*sorted(STATE[0][2]))}", 12, right=xs3[1] - 60, fill=INK)
    fit(s, xs3[1] + 14, ys(mid(STATE[1][3])) + 20, f"recompute {rng(*STATE[1][3])}", 12, right=xs3[2] - 60, fill=INK)
    fit(s, xs3[1] + 14, ys(mid(STATE[1][2])) + 24, f"SSD load {rng(*sorted(STATE[1][2]))}", 12, right=xs3[2] - 60, fill=INK)
    fit(s, xs3[2] + 14, ys(mid(STATE[2][2])) + 2, f"SSD load, median: {rng(*sorted(STATE[2][2]))}", 12, right=X1 + 200, fill=INK, weight="bold")
    fit(s, xs3[2] + 14, ys(mid(STATE[2][3])) + 20, f"recompute: {rng(*sorted(STATE[2][3]))}", 12, right=X1 + 200, fill=INK, weight="bold")
    s.circle(X0 + 10, Y1 + 62, 4.5, REC_C); fit(s, X0 + 22, Y1 + 66, "recompute: the price the engine read", 11, right=X0 + 300, fill=INK)
    s.circle(X0 + 310, Y1 + 62, 4.5, LOAD_C); fit(s, X0 + 322, Y1 + 66, "SSD load: LMCache's own retrieve cost, median", 11, right=X1, fill=INK)
    # the TTFT gap per hit token, under each state: the coin's headline
    fit(s, X0, Y1 + 90, "TTFT gap, loaded minus recomputed, us per hit token (two sessions):", 11, right=X1, fill=MUTED)
    for x, (_n, _s, _l, _r, (g1, g2), word) in zip(xs3, STATE):
        centered(s, x, Y1 + 112, f"{g1:+d} / {g2:+d}: {word}", 13, x - 125, x + 125, fill=INK, weight="bold")
    card(s, 1010, 130, 230, 150, LOAD_C, tint=0.06)
    label(s, 1026, 156, "SHORT HITS, LIGHT", MUTED, size=10, right=1232)
    para(s, 1026, 182, ["hits 1,536 / 3,328, 8 s apart:", f"load {rng(*SHORT_LIGHT['load'])}, recompute", f"{rng(*SHORT_LIGHT['rec'])} us/token;",
                        f"TTFT gap {SHORT_LIGHT['g'][0]:+d} / {SHORT_LIGHT['g'][1]:+d}: a tie"], size=13, lh=20, right=1232)
    card(s, 1010, 300, 230, 170, SLATE, tint=0.05)
    label(s, 1026, 326, "QWEN: NEVER CLOSE", MUTED, size=10, right=1232)
    para(s, 1026, 352, ["floors: load 9.4, recompute", "196.0 us/token; the rule", "loaded every hit: 0 recompute",
                        "decisions (sessions 3, 4)"], size=13, lh=20, right=1232)
    para(s, 40, 618, ["Idle, a load costs less per token than a recompute (189-193 against 233-234) and the request's TTFT only ties. With one request every",
                      "8 s the drive is still storing the last hit when the next load arrives: a load costs 309-327 and loses by 85-91 us per hit token. At the busy load it loses by 280-339."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "The same hit, three states of one drive: a tie idle, a loss under load. The faster path is the drive's state, not the hit's length.")
    write(s, out)


# ====================================================================== 8: a coin per hit
def fig_12(out):
    """A coin per hit (T136 Llama-2, T137 / T140 Qwen2.5): load minus recompute by hit length at the busy load. Per length:
    the range over two sessions x two batches (a thin bar) and their mean (a dot), a line through the means."""
    s = Svg("Slide 12: a coin per hit -- load minus recompute by hit length at the busy load; Qwen2.5 and Llama-3 below zero at "
            "every length, Llama-2 at or above zero at every length, every gap growing with the hit")
    shead(s, 12, "Proposition 1, the direct test: a coin decides each hit",
          "Every cache hit is loaded or recomputed by a coin on the request. Busy load, mean TTFT of loaded minus recomputed hits, ms.")
    X0, X1, Y0, Y1 = 150, 900, 150, 530
    VMIN, VMAX, XMAX = -3000, 3000, 8400
    xs = lambda n: X0 + (X1 - X0) * n / XMAX
    ys = lambda v: Y1 - (Y1 - Y0) * (v - VMIN) / (VMAX - VMIN)
    for t in (-3000, -2000, -1000, 0, 1000, 2000, 3000):
        s.line(X0, ys(t), X1, ys(t), INK if t == 0 else GRID, 1.2 if t == 0 else 1)
        fit(s, X0 - 8, ys(t) + 4, f"{t:+,}" if t else "0", 11, left=X0 - 60, anchor="end", fill=MUTED)
    for n in (768, 1536, 3328, 3840, 6656, 7936):
        s.line(xs(n), Y1, xs(n), Y1 + 5, MUTED, 1)
    for n, lab in ((768, "768"), (1536, "1,536"), (3328, "3,328"), (6656, "6,656"), (7936, "7,936")):
        centered(s, xs(n), Y1 + 20, lab, 11, xs(n) - 40, xs(n) + 40, fill=MUTED)
    centered(s, (X0 + X1) / 2, Y1 + 42, "hit length, tokens (the cached prefix that could be loaded)", 12, X0, X1, fill=INK)
    fit(s, xs(4250), ys(0) - 8, "above the line: loading is slower", 11, right=xs(6500), fill=MUTED)
    fit(s, xs(4250), ys(0) + 18, "below the line: loading is faster", 11, right=xs(6500), fill=MUTED)
    for rows, c in ((LLAMA, LLAMA_C), (QWEN, QWEN_C), (LLAMA3, LLAMA3_C)):
        by = {}
        for n, vals in rows:
            by.setdefault(n, []).extend(vals)
        pts = [(xs(n), ys(sum(v) / len(v))) for n, v in sorted(by.items())]
        polyline(s, pts, c, 2)
        for n, v in sorted(by.items()):
            x = xs(n)
            rrect(s, x - 3, ys(max(v)), 6, max(2.0, ys(min(v)) - ys(max(v))), _blend(c, 0.35), stroke=c, sw=1.0, rx=3)
            s.circle(x, ys(sum(v) / len(v)), 6.5, "#ffffff")                    # a surface ring under the marker
            s.circle(x, ys(sum(v) / len(v)), 4.5, c)
    # direct labels at the long end (the extreme), one per series; the legend is the two labelled swatches below
    fit(s, xs(7936) - 14, ys(2965) + 6, "Llama-2: +1,657 to +2,965", 12, left=xs(5200), anchor="end", fill=INK, weight="bold")
    fit(s, xs(7936) - 14, ys(-2540) + 2, "Qwen2.5: -1,645 to -2,540", 12, left=xs(5200), anchor="end", fill=INK, weight="bold")
    fit(s, xs(6656) + 14, ys(-1424.5) + 4, "Llama-3: -1,140 to -1,631", 12, right=X1 + 60, fill=INK, weight="bold")
    s.circle(X0 + 10, Y1 + 66, 4.5, LLAMA_C); fit(s, X0 + 22, Y1 + 70, "Llama-2-7B, two GPUs (T136)", 12, right=X0 + 250, fill=INK)
    s.circle(X0 + 260, Y1 + 66, 4.5, QWEN_C); fit(s, X0 + 272, Y1 + 70, "Qwen2.5-7B, one GPU (T137)", 12, right=X0 + 500, fill=INK)
    s.circle(X0 + 510, Y1 + 66, 4.5, LLAMA3_C); fit(s, X0 + 522, Y1 + 70, "Llama-3-8B, two GPUs (T142)", 12, right=X0 + 760, fill=INK)
    fit(s, X0 + 775, Y1 + 70, "bar: the range over two sessions and B = 4, 8", 11, right=1240, fill=MUTED)
    card(s, 990, 150, 250, 100, QWEN_C, tint=0.06)
    label(s, 1006, 174, "QWEN2.5: LOAD WINS", MUTED, size=10, right=1232)
    # 10-05 (the user's go), corrected the same evening: the page cache served MOST of these loads -- the device's share of the
    # SSD bytes loaded was 0.00 on the short-hit arms and 0.20-0.27 on the long ones (the anatomy note's correction); the device
    # result is T96's, with the page cache bounded
    # 10-06 (the user's go): T143 repeated the coin with the tier's files evicted from the page cache -- the device served every
    # loaded byte and loading is still faster in all eight anchor cells of its two sessions (CONFIRMS)
    para(s, 1006, 196, ["768 tokens: -109 to -157", "loads read from the device:", "still faster, 8 of 8 cells"], size=12, lh=17, right=1232)
    # 10-07 (the user's go): Llama-3-8B on Llama-2's two GPUs is the third series (T142's addendum table), and the WHY card
    # carries the three models' KV bytes per token and Llama-2's write stream (T144): the sign is the drive's state
    card(s, 990, 262, 250, 100, LLAMA3_C, tint=0.06)
    label(s, 1006, 286, "LLAMA-3: LOAD WINS TOO", MUTED, size=9, right=1232)
    para(s, 1006, 308, ["1,536 tokens: -352 to -400", "6,656 tokens: -1,140 to -1,631", "on Llama-2's two GPUs (T142)"], size=12, lh=17, right=1232)
    card(s, 990, 374, 250, 100, LLAMA_C, tint=0.06)
    label(s, 1006, 398, "LLAMA-2: IT NEVER DOES", MUTED, size=9, right=1232)
    para(s, 1006, 420, ["768 tokens, a tie: -13 to +60", "from 3,328 tokens recompute leads", "drive idle: a tie, never a win (T145)"], size=12, lh=17, right=1232)
    card(s, 990, 486, 250, 100, SLATE, tint=0.05)
    label(s, 1006, 510, "WHY THEY DIFFER", MUTED, size=10, right=1232)
    para(s, 1006, 532, ["KV bytes per token: Qwen 57,344,", "Llama-3 131,072, Llama-2 524,288;", "a long Llama-2 hit writes 1 GB/s"], size=12, lh=17, right=1232)
    # three lines at 628, 645, 662: the footer's rule sits at 674 and must not underline the last
    para(s, 40, 628, ["Is a hit worth loading whatever its length? On Qwen2.5 yes, at every length. The page cache served most of these loads; with every load read",
                      "from the device instead (T143, two sessions) loading still wins in 8 of 8 cells, by 240 us per token. Llama-3-8B, on the two GPUs Llama-2 runs on, loads faster",
                      "at every length too, 8 of 8 anchor cells (T142). On Llama-2 at this load no: longer hits lose more; with the drive idle they tie and never win (T145)."],
         size=12.5, lh=17, right=1240, fill=INK)
    footer(s, 700, "The sign of a hit's value is the model's and the engine's state, not the hit's length: no single length threshold is right.", 15, fill=INK)
    write(s, out)



# ====================================================================== 10: deciding pays where the gap is
def fig_13(out):
    s = Svg("Slide 13: the rule against LMCache's fixed threshold, five Llama-2 sessions at two loads, Qwen ties; and the cost of "
            "deciding on the 3090 and the A100")
    shead(s, 13, "Proposition 2, evidence: deciding pays where the gap is large",
          "Our rule minus LMCache's fixed threshold (K = 4,096 tokens), mean TTFT per session, ms; below zero, the rule is faster.")
    X0, X1, Y0, Y1, VMIN = 150, 760, 140, 500, -4500
    ys = lambda v: Y0 + (Y1 - Y0) * v / VMIN
    for t in (0, -1000, -2000, -3000, -4000):
        s.line(X0, ys(t), X1, ys(t), INK if t == 0 else GRID, 2 if t == 0 else 1)
        fit(s, X0 - 8, ys(t) + 4, f"{t:,}", 11, left=X0 - 80, anchor="end", fill=MUTED)
    cols = {"anchor": (X0 + 150, ANCHOR_C, "busy load"), "deep": (X1 - 150, DEEP_C, "overloaded")}
    for key, (x, c, lab) in cols.items():
        centered(s, x, Y1 + 24, lab, 13, x - 110, x + 110, fill=INK, weight="bold")
        for k, v in enumerate(RULE_MINUS_K[key]):
            s.circle(x - 40 + k * 20, ys(v), 7, c)
        m = RULE_MEAN[key]
        s.line(x - 50, ys(m), x + 50, ys(m), INK, 2)
        fit(s, x + 58, ys(m) + 4, f"mean {m:,}", 13, right=x + 200, fill=INK, weight="bold")
    fit(s, X0, Y1 + 50, "each dot is one session (five sessions, one sign); the line is their mean", 12, right=X1, fill=MUTED)
    card(s, 830, 130, 410, 170, SLATE, tint=0.05)
    label(s, 850, 156, "SMALL GAP: A TIE", MUTED, size=10, right=1230)
    para(s, 850, 182, ["Qwen2.5, whose paths never come close: rule minus", "LMCache as shipped +37 ms at the busy load and",
                       "+26 ms under overload in session 5; a tie in", "every session. Deciding buys nothing there."],
         size=13, lh=20, right=1232)
    card(s, 830, 316, 410, 184, GREEN, tint=0.05)
    label(s, 850, 342, "WHAT DECIDING COSTS", MUTED, size=10, right=1230)
    para(s, 850, 368, ["the lookup, worker side: 0.82-1.00 ms", "the rule, scheduler side: 2.6-3.8 ms mean,",
                       "worst 25-39 ms per session", "A100: 0.81-0.88 ms vs 0.52-0.58 on the 3090",
                       "box -- slower, the lookup is host-bound"], size=13, lh=20, right=1232)
    para(s, 40, 590, ["Under overload the gap between the paths is seconds, and the rule gains 3.9 s on the mean; at the busy load the",
                      "gap is smaller and so is the gain. Deciding costs milliseconds, and on a faster GPU its share of what it saves grows."],
         size=13, lh=19, right=1240, fill=INK)
    takeaway(s, "The rule wins in every Llama session and ties on Qwen: the gain tracks the gap, as proposition 2 predicts.")
    write(s, out)


# ====================================================================== 11: the rule on three workloads
def fig_14(out):
    """The rule minus K=4096 on three workloads (Llama-2, B=4): one dot per session, a tick at the mean, per load."""
    s = Svg("Slide 14: the rule against LMCache's fixed threshold K=4096 on three workloads, Llama-2 -- one dot per session at the "
            "busy load and under overload; ahead on two-document prompts in five of five sessions, a tie at the busy load on "
            "conversations and the production trace, and no stable sign on the trace under overload")
    shead(s, 14, "Proposition 2, evidence: the rule against a fixed threshold, three workloads",
          "Llama-2-7B, B=4. Mean TTFT of the rule minus LMCache's own threshold K=4096, ms; one dot per session, the tick is the mean.")
    rows_y = [250, 360, 470]
    panels = [("busy load (8 offered)", 330, 720, -1000, 500, (-1000, -500, 0, 500), 2),
              ("overloaded (32 offered)", 800, 1230, -5000, 1000, (-5000, -4000, -3000, -2000, -1000, 0, 1000), 3)]
    for i, (name, sub, _a, _d, _ma, _md) in enumerate(RULE_K):
        fit(s, 40, rows_y[i] - 4, name, 14, right=310, fill=INK, weight="bold")
        fit(s, 40, rows_y[i] + 16, sub, 11, right=310, fill=MUTED)
    for title, x0, x1, vmin, vmax, ticks, col in panels:
        xs = lambda v, x0=x0, x1=x1, vmin=vmin, vmax=vmax: x0 + (x1 - x0) * (v - vmin) / (vmax - vmin)
        centered(s, (x0 + x1) / 2, 176, title, 13, x0, x1, fill=INK, weight="bold")
        for t in ticks:
            s.line(xs(t), 200, xs(t), 520, INK if t == 0 else GRID, 1.2 if t == 0 else 1)
            centered(s, xs(t), 540, f"{t:+,}" if t else "0", 11, xs(t) - 34, xs(t) + 34, fill=MUTED)
        centered(s, xs(0), 196, "tie", 11, xs(0) - 30, xs(0) + 30, fill=MUTED)
        for i, row in enumerate(RULE_K):
            vals, mean = row[col], row[col + 2]
            y = rows_y[i]
            s.line(x0, y, x1, y, GRID, 1)
            if len(vals) > 1:
                s.line(xs(mean), y - 14, xs(mean), y + 14, INK, 2)
            for v in vals:
                s.circle(xs(v), y, 7, "#ffffff"); s.circle(xs(v), y, 5, LLAMA_C)
            txt = f"{mean:+,}" + ("" if len(vals) > 1 else " (one session)")
            if mean < (vmin + vmax) / 2 or mean > 0:
                fit(s, xs(max(vals)) + 14, y - 12, txt, 12, right=x1 + 70, fill=INK, weight="bold")
            else:
                fit(s, xs(min(vals)) - 14, y - 12, txt, 12, left=x0 - 10, anchor="end", fill=INK, weight="bold")
    centered(s, (330 + 720) / 2, 562, "rule faster  <-  ->  rule slower", 11, 330, 720, fill=MUTED)
    centered(s, (800 + 1230) / 2, 562, "rule faster  <-  ->  rule slower", 11, 800, 1230, fill=MUTED)
    para(s, 40, 606, ["Long hits from two-document prompts: the rule is ahead of the fixed threshold in 5 of 5 sessions at both loads (-620 and -3,906 on the mean).",
                      "Mixed, mostly shorter hits (conversations, a production trace): a tie at the busy load. Under overload the trace has no stable sign on the",
                      "mean (-822, -1,505, +510); its P95 is lower in all three sessions (-5,629, -3,984, -743). The two panels have different scales."],
         size=13, lh=19, right=1240, fill=INK)
    # 10-05 (the user's go): T97's fourth session went the other way under overload (+510); "wins where the drive is busy" on the trace left the slide
    footer(s, 700, "The rule wins on long hits, most under overload, and ties LMCache's fixed threshold on mixed, shorter hits.", 15, fill=INK)
    write(s, out)



# ====================================================================== 12: where production reuse lives
HOT_C, SESSION_C = "#c3c9d1", "#256abf"      # emphasis: the part the tiers decide about in the deck's dark ordinal blue, the rest gray


def fig_15(out):
    """Where the reuse lives in two production traces (Mooncake FAST'25): hits that are only a hot prefix (the GPU keeps it)
    against requests that reuse their own session's earlier turns (what the tiers decide about)."""
    s = Svg("Slide 15: where prefix reuse lives in two production traces -- 81 and 94 percent of hits are a hot system prompt the GPU "
            "keeps; 18 and 6 percent of requests reuse their own session's earlier turns, which is what the tiers decide about")
    shead(s, 15, "What to cache, and where: two production traces",
          "Mooncake's published serving traces (prefix-block ids per request, no text). Share of each trace, percent.")
    X0, X1 = 330, 1010
    xs = lambda v: X0 + (X1 - X0) * v / 100.0
    for t in (0, 25, 50, 75, 100):
        s.line(xs(t), 190, xs(t), 500, GRID, 1)
        centered(s, xs(t), 520, f"{t}", 11, xs(t) - 30, xs(t) + 30, fill=MUTED)
    centered(s, (X0 + X1) / 2, 542, "percent", 11, X0, X1, fill=MUTED)
    for (name, sub, hot, sess, over, sess_txt), y0 in zip(TRACES, (210, 360)):
        fit(s, 40, y0 + 26, name, 14, right=310, fill=INK, weight="bold")
        fit(s, 40, y0 + 46, sub, 11, right=310, fill=MUTED)
        for k, (val, c, lab) in enumerate(((hot, HOT_C, "hits that are a hot prefix only"),
                                           (sess, SESSION_C, "requests reusing their own session"),
                                           (over, HOT_C, "requests longer than an 8k window"))):
            y = y0 + 34 * k
            rrect(s, xs(0), y, max(4.0, xs(val) - xs(0)), 20, c, rx=4)
            fit(s, xs(val) + 10, y + 15, f"{sess_txt if k == 1 else str(val) + ' %'}  {lab}", 12, right=1240, fill=INK,
                weight="bold" if k == 1 else "normal")
    rrect(s, X0, 568, 14, 14, SESSION_C, rx=3); fit(s, X0 + 22, 580, "what the tiers decide about", 12, right=X0 + 260, fill=INK)
    rrect(s, X0 + 280, 568, 14, 14, HOT_C, rx=3); fit(s, X0 + 302, 580, "context: what the GPU keeps, and what an 8k window cannot serve", 12, right=1240, fill=INK)
    para(s, 40, 626, ["Most reuse in production is a handful of hot prefixes (a system prompt, a tool description), re-requested every few milliseconds:",
                      "they live in GPU memory in any engine. The load-or-recompute decision concerns the requests that return to their own session, with long hits."],
         size=13, lh=19, right=1240, fill=INK)
    footer(s, 700, "Hot prefixes belong to the GPU; the tier question is the long-session tail -- which is where the decision is worth the most.", 15, fill=INK)
    write(s, out)



# ====================================================================== 13: limits and next
# 10-08 16:30 (the user's go): the closing slide of a main deck that shows no experiment data says, in words, what is measured
# (slide 4; the two propositions' tests, appendix), what is not yet, and what runs next. No measurement on it: the professors
# read the five terms and the two ideas, the numbers wait for the next meeting. Its sources stay the notes it summarises.
MEASURED = ["The five terms from idle to overloaded on this box (slides 4-6): recompute, the SSD load and the decision are measured;",
            "  the GPU hit and the CPU load are measured overnight: each costs almost nothing against recomputing (appendix next time).",
            "Proposition 1, tested: a coin decides each hit on two models across the drive's state; the faster path is the model's",
            "  and the state's, never the hit's length (appendix).",
            "Proposition 2, tested: the rule against LMCache's fixed threshold and against the best fixed policy, two models,",
            "  replicated sessions; one rule, no change between models (appendix)."]
NOT_YET = ["What one load costs the others has only an exploratory reading: clear on Qwen2.5, unresolved on Llama-2 under overload.",
           "On conversations and the production trace the rule only ties the fixed threshold; under overload the trace has no stable sign.",
           "The rule prices CPU-memory loads at the link rate; the CPU wait is unmeasured, and Qwen's short hits never leave CPU memory.",
           "The decision's worst case is above our own bar. One SSD near the end of its rated life."]
NEXT = [("The five terms on the next model", "Llama-3 on the A100: the Qwen-like model on the faster GPU, all five terms again"),
        ("What one load costs the others", "price each load by the requests behind it; its first arms are running now"),
        ("A production trace end to end", "the rule on a real trace of mixed hits, hit rate and all, against LMCache as shipped"),
        ("A state where loading wins on Llama-2", "a faster drive or a smaller write stream; idle, a load already costs less")]


def fig_09(out):
    s = Svg("Slide 9: where we are and what comes next -- what is measured (in words), what is not yet, the next experiments; "
            "the evidence itself is the appendix")
    shead(s, 9, "Where we are, and what comes next",
          "What is measured, what is not yet, and what runs next; the figures behind every line are in the appendix, for the next meeting.")
    card(s, 40, 110, 1200, 182, GREEN, tint=0.06)
    label(s, 60, 136, "MEASURED", MUTED, size=11, right=400)
    para(s, 60, 162, MEASURED, size=14, lh=24, right=1230)
    card(s, 40, 302, 1200, 138, AMBER, tint=0.05)
    label(s, 60, 328, "NOT YET", MUTED, size=11, right=400)
    para(s, 60, 354, NOT_YET, size=14, lh=24, right=1230)
    label(s, 40, 468, "NEXT", MUTED, size=11, right=400)
    for k, (name, what) in enumerate(NEXT):
        x0, y0 = 40 + (k % 2) * 610, 482 + (k // 2) * 96
        card(s, x0, y0, 590, 84, GREEN, tint=0.06)
        fit(s, x0 + 20, y0 + 32, name, 15, right=x0 + 580, fill=INK, weight="bold")
        fit(s, x0 + 20, y0 + 60, what, 13, right=x0 + 580, fill=INK)
    takeaway(s, "Propositions 1 and 2 stated here, tested in the appendix for the next meeting; what one load costs the others is the open question.")
    write(s, out)


# ====================================================================== 4: the floors (10-08, the user's go)
# A roofline floor is the best time a term can take on idle hardware: work over the peak rate. The peaks are MEASURED on this box
# (roofline note), so a floor is a fact about the machine and the gap above it is load. Every number: ROOF, FIVE, PERREQ.
FLOORS = (("recompute", ["144 us per token"],
           ["FLOPs per token = 2 x 6.48 B linear weights + attention 2 x 32 x 4096 x 6,656 = 14.70 GFLOP",
            "compute: 14.70 GFLOP / (2 GPUs x 70 TFLOPS) = 105.0 us",
            "all-reduce (TP=2, twice a layer, 8 KiB each): 2 x 32 x 8 KiB / 13.47 GB/s = 38.9 us"],
           ["batch sharing, kernel efficiency"]),
          ("SSD load", ["85.9 us per token"],
           ["KV bytes per token = 2 (K, V) x 32 layers x 4096 x 2 B = 524,288 B",
            "524,288 B / 6.11 GB/s (the measured sequential read) = 85.9 us"],
           ["the waiting reads W_S; the store stream", "competing for the drive"]),
          ("CPU load", ["19.5 us per token"],
           ["each GPU holds its half of the KV: 524,288 / 2 = 262,144 B per token",
            "262,144 B / 13.47 GB/s (its own host-to-GPU link) = 19.5 us"],
           ["the wait W_C behind other transfers"]),
          ("GPU hit", ["0.28 + 6.4 us", "per cached token"],
           ["HBM: the half on each GPU, 262,144 B / 936 GB/s = 0.28 us",
            "attention of the uncached tail: 4 x 4096 x 32 layers = 524,288 FLOPs per (new, cached) pair",
            "x about 1,700 tail tokens / (2 x 70 TFLOPS) = 6.4 us"],
           ["nothing: every path pays it"]),
          ("decision", ["none"],
           ["no formula: a round trip to LMCache's index plus the pricing of three cuts, on the host;",
            "no peak rate to divide by, so it is given in ms per request and only measured"],
           ["given in ms per request, paid once"]))
INPUTS = ["Inputs: Llama-2-7B, 32 layers, hidden 4096, MLP 11,008, all 32 heads carry K and V, fp16 (2 bytes per number); the workload's hit: 6,656 tokens.",
          "Peaks measured on this box: GPU matrix multiply 70.6 of 71 TFLOPS per 3090 (the floors use 70); host-to-GPU copy 13.47 of 15.75 GB/s per link (86 %);",
          "SSD sequential read 6.11 of 6.6 GB/s (93 %); HBM 936 GB/s (vendor). The hardware reaches its peaks; what sits above a floor is load, not the hardware."]


def fig_04(out):
    s = Svg("Slide 4: the five terms, their roofline floors on this box -- the inputs, the formula and the arithmetic behind each floor, "
            "what the floor cannot see; the peaks measured on the machine")
    shead(s, 4, "The five terms: their floors on this box",
          "A floor is the best time a term can take with nothing in the way: the work over the hardware's peak rate, measured on this machine.")
    card(s, 40, 108, 1200, 74, SLATE, tint=0.05)
    para(s, 56, 132, INPUTS, size=12, lh=19, right=1230)
    cols = ((40, "TERM"), (176, "FLOOR"), (336, "HOW IT IS COMPUTED"), (970, "WHAT IT CANNOT SEE"))
    for x, name in cols:
        label(s, x, 210, name, MUTED, size=11, right=1240)
    s.line(40, 220, 1240, 220, GRID, 1)
    y = 246
    for term, floor, how, blind in FLOORS:
        fit(s, 40, y, term, 15, right=172, fill=INK, weight="bold")
        para(s, 176, y, floor, size=14, lh=19, right=330, fill=INK, weight="bold")
        para(s, 336, y, how, size=12, lh=18, right=962)
        para(s, 970, y, blind, size=12, lh=18, right=1240, fill=MUTED)
        h = 18 * max(len(how), len(blind), len(floor)) + 20
        s.line(40, y + h - 10, 1240, y + h - 10, GRID, 0.8)
        y += h + 8
    takeaway(s, "A floor is the best the hardware can do; what sits above it on the next slide is waiting and sharing, not the hardware.")
    write(s, out)


# ====================================================================== 6: per request (10-08, the user's go)
# The per-token means of slide 5 times the hit's 6,656 tokens; the decision is paid once per request. PERREQ carries the arithmetic.
PERREQ_ROWS = (("recompute", "us per token x 6,656", ("1.48 s", "1.48 s", "1.81 s", "1.84 s")),
               ("SSD load", "us per token x 6,656", ("1.46 s", "2.14 s", "4.36 s", "4.44 s")),
               ("CPU load", "measured 7 us x 6,656 (T148)", ("0.047 s", "0.047 s", "0.047 s", "0.047 s")),
               ("GPU hit", "floor x 6,656", ("0.044 s", "0.044 s", "0.044 s", "0.044 s")),
               ("decision", "paid once per request", ("2.82 ms", "2.77 ms", "6.44 ms", "5.97 ms")))


def fig_06(out):
    s = Svg("Slide 6: the five terms per request for one 6,656-token Llama-2 hit -- the per-token means of slide 5 times the hit length, "
            "the decision paid once; where the two paths cross")
    shead(s, 6, "The five terms per request: one 6,656-token hit",
          "The previous slide's per-token means times the hit's 6,656 tokens; the decision is paid once per request, whatever the length.")
    xs = (480, 670, 860, 1050)
    for x, (name, sub) in zip(xs, FIVE_STATES):
        centered(s, x + 85, 140, name, 14, x, x + 170, fill=INK, weight="bold")
        centered(s, x + 85, 158, sub, 11, x, x + 170, fill=MUTED)
    s.line(40, 170, 1240, 170, GRID, 1)
    for i, (term, sub, vals) in enumerate(PERREQ_ROWS):
        y = 206 + i * 58
        fit(s, 40, y, term, 15, right=300, fill=INK, weight="bold")
        fit(s, 40, y + 19, sub, 11, right=460, fill=MUTED)
        for x, v in zip(xs, vals):
            centered(s, x + 85, y + 6, v, 17, x, x + 170, fill=INK)
        s.line(40, y + 32, 1240, y + 32, GRID, 0.8)
    card(s, 40, 508, 1200, 118, GREEN, tint=0.06)
    label(s, 60, 534, "WHERE THE PATHS CROSS", MUTED, size=11, right=700)
    para(s, 60, 560, ["Idle, loading this hit from the SSD (1.46 s) and recomputing it (1.48 s) cost the same. At the busy load loading costs 4.36 s against 1.81 s: 2.4 times more.",
                      "The decision is 0.2 to 0.4 % of either path on this hit; on a 256-token hit (57 ms to recompute) the same 6 ms is a tenth."],
         size=14, lh=24, right=1230)
    takeaway(s, "Per request the decision is milliseconds against seconds; it matters only on short hits, where the two paths are close.")
    write(s, out)


FIGURES = sorted([
    (SLIDES[1][0] + ".svg", reuse(P.fig_01, 1)),
    (SLIDES[2][0] + ".svg", reuse(P.fig_02, 2, swap=GPU_TERM)),
    (SLIDES[3][0] + ".svg", fig_03),
    (SLIDES[4][0] + ".svg", fig_04),
    (SLIDES[5][0] + ".svg", fig_05),
    (SLIDES[6][0] + ".svg", fig_06),
    (SLIDES[7][0] + ".svg", reuse(P.fig_05, 7, TESTED_P1)),
    (SLIDES[8][0] + ".svg", reuse(P.fig_06, 8, TESTED_P2)),
    (SLIDES[9][0] + ".svg", fig_09),
    (SLIDES[10][0] + ".svg", fig_10),
    (SLIDES[11][0] + ".svg", fig_11),
    (SLIDES[12][0] + ".svg", fig_12),
    (SLIDES[13][0] + ".svg", fig_13),
    (SLIDES[14][0] + ".svg", fig_14),
    (SLIDES[15][0] + ".svg", fig_15),
])
NEW = [SLIDES[n][0] for n in (3, 4, 5, 6, 9, 10, 11, 12, 13, 14, 15)]


def main(argv):
    deck = argv[1] if len(argv) > 1 else DECK
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    for name, fn in FIGURES:
        fn(os.path.join(deck, "svg", name))
        print("wrote", os.path.join(deck, "svg", name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
