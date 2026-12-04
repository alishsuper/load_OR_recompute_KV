#!/usr/bin/env python3
"""Figures for the Wed 2026-09-30 meeting (moved from Fri 10-02 on 09-24; the folder follows the date). T116 first: WHERE and WHEN
the fetch-or-recompute decision happens.

    fig_0930.py [meeting_dir]  -> <meeting_dir>/svg/*.svg          (default: slides/09302026)

WHY THIS FIGURE. The professors' fifth question on 09-21 -- "specify where and when exactly this decision happens" -- was the
one question on slide 3 that had no picture. The answer exists in the code and had never been drawn. One request's life is
drawn left to right on TWO lanes (the scheduler's and a worker's), so that WHEN is the horizontal position and WHERE is the
lane, TWICE: the TODAY panel and the PROPOSED panel on one x-grid, so the eye compares the same moment vertically. The
decision is a diamond; the arrows INTO the diamond are what the decision can see -- today one arrow, from the worker's own
drive; proposed three, from the waiting reads, the GPU prefix match (B, the free blocks) and the drive's answer. Today's
diamond is repeated in every TP worker; the proposed one is drawn once, on the scheduler side. A who / sees / priced strip
says the same thing in words, and the five terms of the model are the spans underneath. That contrast is also the answer to
their third question (GPU load in the recompute time): GPU load can only be priced where the GPU's state is visible, and that
is the scheduler.

REDRAWN 09-23 on the user's second look at the first drawing ("not very easy to understand what is the difference between
what is today and what is proposed"): the first drawing put both markers in the same column, one lane apart, and left what
each decision can SEE to two prose boxes. Now the difference is drawn (the arrows, the repeat, the lane) and the prose is gone.

RULES THIS FIGURE KEEPS (registration T116; user 09-20/09-21): schematic, NO measured number on it -- not one millisecond,
byte or percentage; "waiting reads", never "queue" or "backlog"; the word "scheduling" is never used of our rule; the sentence
"reads the scheduler's state, reorders nothing" is printed on the figure. Drawn 09-23 on the user's go ("go ahead and draw
it"), folder chosen by the user ("use that slides folder"). Same SVG dialect as every deck since 08-27: 1280x720, no <tspan>,
no marker-end, no stroke-dasharray, no opacity; every string through fit(), which refuses to ship text that overflows.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
from fig_1on1 import INK, MUTED, GRID, RED, BLUE, GREEN, Svg, _blend                    # noqa: E402
from fig_0831 import rrect, head, write, poly, polyline, AMBER, PURPLE, SLATE                       # noqa: E402
from fig_0903 import fit, label, box, arrow_v, arrow_h, footer, centered, para, card            # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = os.path.join(REPO, "slides", "09302026")

# Where the two decision points live, as the code says on 09-21 (LMCache 0.5.4). These are LOCATIONS, not measurements.
PROPOSED_WHERE = "vllm_v1_adapter.py, the min_retrieve_tokens line"
REQUIRED_SENTENCE = "reads the scheduler's state, reorders nothing"

# The deck is the eight slides of the 09-29 plan (docs/proposal/outline_2026-09-27.md); a figure is numbered by its place in
# that plan, so a slide still to be drawn leaves its number free (01 is the question slide).
DECK_SLIDES = 9
# The work's title (user 09-29), on slide 1's title line; the question it asks moves to the subtitle.
WORK_TITLE = "Load or Recompute? A Per-Hit Rule from Measured Tier State"   # 10-23 (the user): "rule" for "decision" -- one rule, two moments; 10-22: "state-aware" replaced by measured, per hit, the tiers
# Where and when moved to slide 3, right after the model, so the values the model names are shown where they are read
# (user 09-29: "go ahead, move where and when to slide 3"). Order first set 09-29 (user: "go ahead, reorder the slides"): the question, the model, the two propositions, then where and
# when -- the argument runs unbroken, and proposition 2 ends at "decide once per engine, on the scheduler side".
SLIDES = {1: ("01_the_question", "the question"), 2: ("02_the_model", "the model"),
          3: ("03_where_and_when", "where and when"), 4: ("04_the_decision", "the decision"),
          5: ("05_break_even_moves", "proposition 1"), 6: ("06_deciding_has_a_price", "proposition 2"),
          7: ("07_where_it_sits", "where it sits"), 8: ("08_how_we_test_it", "how we will test it"),
          9: ("09_the_engines_optimum", "proposition 3")}

# The scheduler's stages, left to right: WHEN is the column, WHERE is the lane.
SCHED = [(164, 236, "arrival", MUTED),
         (250, 400, "waiting queue", MUTED),
         (414, 512, "next in line", MUTED),
         (526, 656, "GPU prefix match", BLUE),
         (670, 786, "lookup", AMBER),
         (858, 1050, "joins the running queue", MUTED),
         (1132, 1236, "first token", GREEN)]
LOOK0, LOOK1 = 670, 786            # the lookup column: the scheduler asks, the workers answer
DEC_X = 830                        # the decision, right after the lookup
# Slide 3's scheduler-state box: the running queue feeds the decision (user 09-29: "redraw").
RUNNING_QUEUE_BOX = ("the running queue: the batch", "how busy the GPU is; it sets the price per token",
                     "requests join below, and leave when they finish")
# One short definition per block of slide 2 (user 09-29: "i think for slide 2 i need a definition for each block. just shortly").
# Checked against lmcache_hook/rlkv_sched_rule.py: the tier's wait and rates are measured by the workers on the loads that just
# finished and published with their answer (publish / read_split); the price per token comes from the scheduler's own steps.
BLOCK_DEFS_SCHED = (("arrival", "the request reaches the engine"),
                    # vLLM's own name, as on the professors' board (user 09-29: "go ahead, rename it and add the B line")
                    ("waiting queue", "waits until there is GPU memory and step budget for it"),   # reworded 09-29 (user: "batch has a room?")
                    ("next in line", "picked as the next request to admit this step"),
                    ("GPU prefix match", "vLLM finds the part already on the GPU"),
                    ("lookup", "the scheduler asks LMCache what else is cached"),
                    ("decides", "how many cached tokens to load: none, the CPU part or all"),
                    ("joins the running queue", "GPU memory is reserved; it now runs with the batch"),
                    ("first token", "the first output token is sent back"))
BLOCK_DEFS_WORK = (("check the cache", "which chunks sit in CPU memory or on the SSD, and the"),
                   ("", "tier's waiting reads, from the loads that just finished"),
                   ("load the chosen part", "copies the cut's tokens from CPU memory or the SSD"),
                   ("recompute + prefill", "computes KV for every token after the cut"))
# The components inset of slide 2 (user 09-29: "ok, let's try" -- an architecture view as the other papers draw one, beside the lanes).
# The model slide's definitions under the equations, read left to right in pairs (user 09-29: "go ahead, apply it").
MODEL_DEFS = (
              # the board's letters (09-14), in the board's meaning (user 09-29: "go ahead, apply all the fixes")
              # the board's words (user 09-29: "they used B batch size, S number of tokens per step and G total gpu size
              # allocated for inference")
              "N: prompt tokens;  n_GPU: those already on the GPU",
              "B: batch size, the running queue's length (as on your board)",
              "S: number of tokens per step, all requests together",
              "L: one request's prefill tokens per step (zero: no cap)",
              "G: total GPU memory allocated for inference",
              "")
CUT_DEF = ["cut: how many cached tokens", "to load, counted after the GPU", "part (the black line). n_C, n_S:",
           "cached tokens in CPU memory,", "on the SSD. The tokens after", "the cut are recomputed."]
CUT_VALUES = ("zero", "n_C", "n_C + n_S")          # the cut of each row (user 09-29: "which case is cut = 0? can you show it?")
LOAD_CASES = (("T_CPU(cut)  =  W_C + bytes_C(cut) / R_C", "if cut > zero;  zero otherwise", "wait in line + transfer time", AMBER),
              ("T_SSD(cut)  =  W_S + bytes_S(cut) / R_S", "if cut > n_C;  zero otherwise", "wait in line + transfer time", RED))
# Proposition 3's two rules and why the second is open (slide 9, revised 09-29).
P3_RULES = (("TODAY'S RULE: THE BEST CUT FOR ONE REQUEST", ["pick the cut with the earliest first token for this request;",
                                                          "the others do not enter the choice"],
             "the cut with the smallest  TTFT(cut)", BLUE),
            ("THE ENGINE'S RULE: THE BEST CUT FOR EVERYONE", ["pick the cut with the least total: this request's time plus",
                                                            "the delay the cut adds to every request behind it"],
             "the cut with the smallest  TTFT(cut) + D_GPU(cut) + D_tier(cut)", GREEN))
P3_OPEN = ["the delay is not visible at the hit: it depends on how many requests wait behind, and how long each one is",
           "the choice moves the state it is judged in: recomputing now makes the GPU busier for the next decision",
           "so it is proposed as the next step, not claimed: the rule for one request is modelled; the engine's rule is not built"]
# Proposition 2's first level (user 09-29, after the professor's message to the group: "whether a checking be done or not").
CHECK_OR_NOT = ["Before the lookup, take the best case: the whole prefix cached and",
                "loaded as fast as the tier allows. If even that loses to recomputing,",
                "the check cannot pay: skip it and recompute. In proposition 1's terms,",
                "skip when even all N tokens would fall below n_S*; else check."]
# The model slide's three choices (user 09-29): one row per cut; the GPU-resident part is always used as it is.
CUT_ROWS = (("load nothing", ("used as it is", "recompute", "recompute", "recompute")),
            ("load the CPU part", ("used as it is", "load", "recompute", "recompute")),
            ("load all cached", ("used as it is", "load", "load", "recompute")))
ARCH_SCHED = ("vLLM scheduler: CPU, one per engine",
              "each step it picks the batch and gives it GPU memory; the decision runs here",
              # the engine, defined where the word is used (user 09-29: "add the engine definition to the scheduler box")
              "engine: one running copy of vLLM, this scheduler plus its GPU workers")
# General, not our setup (user 09-29: "label them one per GPU ... make it general"): two drawn, then an ellipsis box.
ARCH_WORKER = ("GPU worker: one per GPU", "runs the model and loads KV")   # was "TP worker" (user 09-29)
ARCH_TIERS = "LMCache's two tiers, shared by every worker: CPU memory and the SSD"
LANE_X0, LANE_X1 = 46, 1234


def shead(s, n, title, sub):
    head(s, title, sub)
    fit(s, 40, 28, f"Wednesday 09-30 meeting  ·  slide {n} of {DECK_SLIDES}", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, SLIDES[n][1].upper(), 12, left=870, anchor="end", fill=MUTED, weight="bold")


def takeaway(s, txt, col=INK):
    footer(s, 694, txt, 15, fill=col)


def stage(s, x0, x1, y0, y1, txt, col, size=13, tint=0.10, weight="normal", sw=2.0):
    """One box on a lane with a centred label that must fit inside it."""
    box(s, x0, y0, x1 - x0, y1 - y0, col, tint=tint, sw=sw)
    centered(s, (x0 + x1) / 2, (y0 + y1) / 2 + size * 0.36, txt, size, x0 + 4, x1 - 4, weight=weight)


def span(s, x0, x1, y, txt, col, size=13):
    """A term of the model: a bar under the stages it is spent in, with its name centred on it."""
    rrect(s, x0, y, x1 - x0, 22, _blend(col, 0.18), stroke=col, sw=1.5, rx=5)
    centered(s, (x0 + x1) / 2, y + 16, txt, size, x0 + 3, x1 - 3, fill=col, weight="bold")


def diamond(s, cx, cy, col, r=10):
    """THE decision, as a flowchart diamond. Its lane is WHERE; the arrows into it are what it can see."""
    poly(s, [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], col)


def lane(s, y0, h, name, size=10):
    rrect(s, LANE_X0, y0, LANE_X1 - LANE_X0, h, "#f4f5f7", stroke=None, rx=8)
    label(s, LANE_X0 + 6, y0 + h / 2 + size * 0.36, name, MUTED, size=size, right=LANE_X0 + 6 + len(name) * (size * 0.72 + 3.75) + 2)


# ====================================================================== 1
def fig_01(out):
    """THE QUESTION (09-29, the user: "wait how about slide 1?"). Their starting point first -- LMCache's token-length idea, a
    fixed number of tokens below which a hit is recomputed -- then the two paths a hit can take, each named by what its time
    depends on, and the question: is one fixed length right while the engine's state moves? The answer-shaped sentence is the
    outline's section 0 as corrected 09-27 (length is an input of the decision, not the decision). No number, no result."""
    s = Svg("Slide 1: the question -- a cached prefix can be loaded or recomputed; the two paths and what each one's time "
            "depends on; LMCache's fixed token length as the starting point; schematic, no measured number")
    shead(s, 1, WORK_TITLE,
          "When is it faster to recompute a cached prefix than to load it? Both paths give the same KV; only the time differs.")

    # ---- A. the two paths a hit can take, each named by what its time depends on
    HX0, HX1 = 40, 250                                     # the hit
    stage(s, HX0, HX1, 196, 262, "a cached prefix", SLATE, size=15, weight="bold")
    # N is the whole prompt's length, as on the model slide ("N: prompt tokens"); the cached prefix is its start. L is the
    # professors' letter for one request's prefill tokens per step (user 09-29: "rename it to N and keep their L").
    centered(s, (HX0 + HX1) / 2, 284, "start of an N-token prompt", 12, HX0, HX1, fill=MUTED)
    centered(s, (HX0 + HX1) / 2, 300, "its KV already stored", 12, HX0, HX1, fill=MUTED)
    diamond(s, 300, 229, GREEN, r=16)
    centered(s, 300, 272, "which way?", 12, 256, 350, fill=GREEN, weight="bold")
    arrow_h(s, HX1 + 2, 282, 229, MUTED, width=2, size=6)
    UY, DY, H = 150, 264, 48                               # the load path above, the recompute path below
    s.line(316, 229, 340, 229, GREEN, 2)
    s.line(340, UY + H / 2, 340, DY + H / 2, GREEN, 2)
    arrow_h(s, 340, 366, UY + H / 2, GREEN, width=2, size=6)
    arrow_h(s, 340, 366, DY + H / 2, GREEN, width=2, size=6)
    fit(s, 370, UY - 10, "Load it", 14, right=860, fill=RED, weight="bold")
    stage(s, 370, 860, UY, UY + H, "read it from CPU memory or the SSD, into the GPU", RED, size=14)
    fit(s, 370, UY + H + 20, "its time: the tier's waiting reads, then the bytes at the tier's rate", 12, right=860, fill=MUTED)
    fit(s, 370, DY - 10, "Recompute it", 14, right=860, fill=BLUE, weight="bold")
    stage(s, 370, 860, DY, DY + H, "prefill it on the GPU, as if it were not cached", BLUE, size=14)
    fit(s, 370, DY + H + 20, "its time: the prefix's length, priced under the GPU's current batch", 12, right=860, fill=MUTED)
    stage(s, 940, 1100, UY + 30, DY + H - 30, "first token", GREEN, size=15, weight="bold")
    arrow_h(s, 862, 938, UY + H / 2, MUTED, width=2, size=6)
    arrow_h(s, 862, 938, DY + H / 2, MUTED, width=2, size=6)
    para(s, 1116, 206, ["The same KV", "either way;", "only the time", "differs."], size=13, lh=18, right=1240, fill=MUTED)

    # ---- B. the starting point (their token-length idea) and the question we ask of it
    CY, CH = 380, 250
    card(s, 40, CY, 590, CH, SLATE, tint=0.05)
    label(s, 60, CY + 28, "THE STARTING POINT: TOKEN LENGTH", MUTED, size=11, right=610)
    para(s, 60, CY + 56, ["LMCache's setting: below a fixed number of tokens,", "a hit is recomputed; above it, loaded."],
         size=14, lh=20, right=610)
    # a length axis with the fixed mark; recompute to its left, load to its right -- no values
    AX0, AX1, AY = 70, 590, CY + 160
    KX = 300
    rrect(s, AX0, AY - 34, KX - AX0, 28, _blend(BLUE, 0.14), stroke=BLUE, sw=1.2, rx=4)
    centered(s, (AX0 + KX) / 2, AY - 15, "recompute", 13, AX0 + 4, KX - 4, fill=BLUE, weight="bold")
    rrect(s, KX, AY - 34, AX1 - KX, 28, _blend(RED, 0.14), stroke=RED, sw=1.2, rx=4)
    centered(s, (KX + AX1) / 2, AY - 15, "load", 13, KX + 4, AX1 - 4, fill=RED, weight="bold")
    arrow_h(s, AX0, AX1 + 14, AY + 6, INK, width=1.5, size=6)
    s.line(KX, AY - 44, KX, AY + 14, INK, 3)
    centered(s, KX, AY + 34, "one fixed length", 12, KX - 90, KX + 90, fill=INK, weight="bold")
    fit(s, AX1 + 14, AY + 34, "cached length", 12, left=420, anchor="end", fill=MUTED)
    fit(s, 60, CY + CH - 16, "A function of the cached length alone, set before serving.", 13, right=610, fill=MUTED)

    card(s, 650, CY, 590, CH, GREEN, tint=0.05)
    label(s, 670, CY + 28, "THE QUESTION WE ASK OF IT", MUTED, size=11, right=1220)
    para(s, 670, CY + 56, ["Both paths change while the engine serves:"], size=14, lh=20, right=1220)
    para(s, 690, CY + 90, ["the recompute path, with the GPU's batch;", "the load path, with the tier's waiting reads."],
         size=14, lh=22, right=1220)
    for i in range(2):
        s.circle(680, CY + 85 + i * 22, 3, INK)
    para(s, 670, CY + 150, ["So the same prefix can have a different fastest", "path a moment later."], size=14, lh=20, right=1220)
    fit(s, 670, CY + CH - 16, "Is one fixed length right at every state of the engine?", 15, right=1220, fill=GREEN, weight="bold")

    takeaway(s, "The answer depends on the prefix's length and on the state of the GPU and the tier at the moment of the hit.")
    write(s, out)


# ====================================================================== 2
def fig_03(out):
    """WHERE AND WHEN, the proposed design only (user 09-29: "slide 2 contains too much information. maybe we don't need to make
    a comparison? just focus on the proposed architecture"). One request's stages on the scheduler's lane and the workers'; ONE
    decision, a diamond on the scheduler's lane right after the lookup; its three inputs drawn as the arrows into it and named
    in three cards; where it sits in the code. The today-vs-proposed panels and the five-term strip were removed on that ask."""
    s = Svg("Slide 3: one request's stages on the scheduler's lane and the workers'; the decision is taken once, on the "
            "scheduler side, right after the lookup; the arrows into it are what it sees")
    shead(s, 3, "Where and when the decision is taken",
          "Once per engine, on the scheduler side, at the lookup: before any GPU block is allocated for the hit.")
    diamond(s, 50, 104, GREEN, r=8)
    fit(s, 66, 108, "= the decision.  The arrows into it are what it can see; the lane it sits on is where it is taken.",
        12, right=1000, fill=MUTED)

    SY, SH, AY, AH = 180, 56, 306, 56
    lane(s, SY, SH, "SCHEDULER")
    lane(s, AY, AH, "GPU WORKERS")
    sb0, sb1, ab0, ab1 = SY + 6, SY + SH - 6, AY + 6, AY + AH - 6
    smid, amid = (sb0 + sb1) / 2, (ab0 + ab1) / 2
    for x0, x1, txt, c in SCHED:
        stage(s, x0, x1, sb0, sb1, txt, c, size=13, weight="bold" if txt == "lookup" else "normal")
    for (a0, a1, _, _), (b0, b1, _, _) in zip(SCHED[:-1], SCHED[1:]):
        if b0 - a1 < 40:
            arrow_h(s, a1 + 2, b0 - 2, smid, MUTED, width=2, size=6)
    # the decision between the lookup and the block allocation
    arrow_h(s, LOOK1 + 2, DEC_X - 16, smid, MUTED, width=2, size=6)
    arrow_h(s, DEC_X + 16, 856, smid, MUTED, width=2, size=6)
    diamond(s, DEC_X, smid, GREEN, r=15)
    fit(s, DEC_X + 10, sb1 + 22, "decides", 13, right=930, fill=GREEN, weight="bold")

    # the workers: answer the lookup, then load what the decision chose, then prefill the rest
    stage(s, LOOK0, LOOK1, ab0, ab1, "check the cache", AMBER, size=13)
    # the load takes the part before the cut; the prefill recomputes everything after it (user 09-29: "we don't show any
    # recompute in slide 3"; "go ahead, rename drive to SSD and fix recompute")
    stage(s, 850, 1000, ab0, ab1, "load the chosen part", RED, size=12)
    stage(s, 1012, 1190, ab0, ab1, "recompute + prefill", BLUE, size=13)
    arrow_h(s, 1002, 1010, amid, MUTED, width=2, size=6)
    arrow_v(s, 704, sb1, ab0, AMBER, width=2.5, size=7)                      # the lookup goes down to the workers
    s.line(LOOK1, amid, DEC_X, amid, AMBER, 2.5)                             # their answer comes back up, to the decision
    arrow_v(s, DEC_X, amid, smid + 15, AMBER, width=2.5, size=7)
    arrow_v(s, 938, sb1, ab0, MUTED, width=2, size=6)                        # running -> the chosen load
    fit(s, 946, (sb1 + ab0) / 2 + 14, "the cut", 12, right=1040, fill=GREEN, weight="bold")
    s.line(1100, ab0, 1100, smid, GREEN, 2)                                  # prefill -> first token
    arrow_h(s, 1100, 1130, smid, GREEN, width=2, size=6)

    # two inputs the scheduler holds, routed above its lane into the decision (user 09-29: "go ahead, add the arrow back"):
    # the batch, once the request is taken (it sets the price per token), and the GPU prefix match (the tokens already on the
    # GPU; the rule decides only for the hit beyond them -- hits_beyond = hits - num_computed in rlkv_sched_rule.py)
    # the batch is scheduler STATE, not a step of this request: the running queue of the requests already on the GPU, drawn as
    # its own box above the lane (user 09-29: "why is it in next in line?" -- the arrow used to leave "taken"; "redraw")
    RQX0, RQX1, RQY0, RQY1 = 870, 1200, 100, 156
    box(s, RQX0, RQY0, RQX1 - RQX0, RQY1 - RQY0, SLATE, tint=0.10, sw=1.5)
    fit(s, RQX0 + 12, RQY0 + 17, RUNNING_QUEUE_BOX[0], 13, right=RQX1 - 8, fill=INK, weight="bold")
    fit(s, RQX0 + 12, RQY0 + 33, RUNNING_QUEUE_BOX[1], 12, right=RQX1 - 8, fill=SLATE)
    fit(s, RQX0 + 12, RQY0 + 49, RUNNING_QUEUE_BOX[2], 12, right=RQX1 - 8, fill=SLATE)
    # where the box comes from (user 09-30: "but running queue box is coming from where?"): requests enter it at "joins the
    # running queue", this path, one step earlier in time -- a dashed arrow up from that block
    JX = 1000
    s.dashed(JX, sb0 - 2, JX, RQY1 + 8, MUTED, 1.5, dash=5, gap=4)
    poly(s, [(JX - 5, RQY1 + 9), (JX + 5, RQY1 + 9), (JX, RQY1 + 1)], MUTED)
    s.line(RQX0, (RQY0 + RQY1) / 2, DEC_X + 6, (RQY0 + RQY1) / 2, SLATE, 2.5)
    arrow_v(s, DEC_X + 6, (RQY0 + RQY1) / 2, smid - 9, SLATE, width=2.5, size=7)
    ch2 = SY - 16
    s.line(591, sb0, 591, ch2, BLUE, 2.5); s.line(591, ch2, DEC_X - 6, ch2, BLUE, 2.5)
    arrow_v(s, DEC_X - 6, ch2, smid - 9, BLUE, width=2.5, size=7)
    fit(s, 602, ch2 - 6, "tokens already on the GPU", 12, right=812, fill=BLUE)
    fit(s, DEC_X - 8, (sb1 + ab0) / 2 + 22, "the tier's state", 12, left=720, anchor="end", fill=AMBER)

    # every block, in one short line (user 09-29: "i think for slide 2 i need a definition for each block. just shortly")
    GY, LH = 392, 19
    label(s, 40, GY, "ON THE SCHEDULER'S LANE", MUTED, size=10, right=400)
    for k, (name, what) in enumerate(BLOCK_DEFS_SCHED):
        y = GY + 20 + k * LH
        fit(s, 40, y, name, 13, right=214, fill=GREEN if name == "decides" else INK, weight="bold")
        fit(s, 218, y, what, 13, right=640, fill=INK)
    WY = GY + 20 + len(BLOCK_DEFS_SCHED) * LH + 6
    label(s, 40, WY, "ON THE WORKERS' LANE", MUTED, size=10, right=400)
    for k, (name, what) in enumerate(BLOCK_DEFS_WORK):
        y = WY + 20 + k * LH
        if name:
            fit(s, 40, y, name, 13, right=214, fill=INK, weight="bold")
        fit(s, 218, y, what, 13, right=640, fill=INK)

    # the components, as other papers draw them (user 09-29: "ok, let's try"); the lanes above stay the main view.
    # The scheduler and the workers are defined inside their boxes (user 09-29: "clearly define scheduler").
    # (the "where in the code" box was removed on the user's word, 09-29: "where in the code not needed on the slide 2")
    IX0, IX1, IY, IH = 650, 1240, 378, 270
    rrect(s, IX0, IY, IX1 - IX0, IH, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    label(s, IX0 + 16, IY + 22, "THE COMPONENTS", MUTED, size=10, right=IX0 + 300)
    bx0, bx1 = IX0 + 16, IX1 - 16
    sy0, sh = IY + 34, 72
    box(s, bx0, sy0, bx1 - bx0, sh, SLATE, tint=0.08, sw=1.5)
    fit(s, bx0 + 12, sy0 + 22, ARCH_SCHED[0], 14, right=bx1 - 30, fill=INK, weight="bold")
    fit(s, bx0 + 12, sy0 + 42, ARCH_SCHED[1], 12, right=bx1 - 30, fill=INK)
    fit(s, bx0 + 12, sy0 + 61, ARCH_SCHED[2], 12, right=bx1 - 30, fill=SLATE, weight="bold")
    diamond(s, bx1 - 18, sy0 + sh / 2, GREEN, r=9)
    ELL = 50                                         # the "..." box: as many workers as GPUs
    half = (bx1 - bx0 - ELL - 32) / 2
    wy0, wh = sy0 + sh + 38, 50
    box(s, bx1 - ELL, wy0, ELL, wh, BLUE, tint=0.04, sw=1.2)
    centered(s, bx1 - ELL / 2, wy0 + wh / 2 + 6, "\u2026", 18, bx1 - ELL + 2, bx1 - 2, fill=BLUE, weight="bold")
    for k in range(2):
        x0 = bx0 + k * (half + 16)
        box(s, x0, wy0, half, wh, BLUE, tint=0.08, sw=1.5)
        fit(s, x0 + 12, wy0 + 21, ARCH_WORKER[0], 14, right=x0 + half - 8, fill=INK, weight="bold")
        fit(s, x0 + 12, wy0 + 40, ARCH_WORKER[1], 12, right=x0 + half - 8, fill=INK)
        arrow_v(s, x0 + half / 2 - 14, sy0 + sh + 2, wy0 - 2, MUTED, width=1.5, size=5)   # the plan goes down
        arrow_v(s, x0 + half / 2 + 14, wy0 - 2, sy0 + sh + 2, AMBER, width=1.5, size=5)   # lookup answers come up
    fit(s, bx0 + half / 2 + 26, sy0 + sh + 26, "what is cached", 11, right=bx0 + half, fill=AMBER)
    fit(s, bx0 + half / 2 - 22, sy0 + sh + 26, "the plan", 11, left=bx0, anchor="end", fill=MUTED)
    # one shared box for LMCache's two tiers: every worker loads its own share of the KV from both
    ty0 = wy0 + wh + 34
    box(s, bx0, ty0, bx1 - bx0, 34, RED, tint=0.08, sw=1.5)
    centered(s, (bx0 + bx1) / 2, ty0 + 22, ARCH_TIERS, 13, bx0 + 4, bx1 - 4)
    for k in range(2):
        xm = bx0 + k * (half + 16) + half / 2
        arrow_v(s, xm, ty0 - 1, wy0 + wh + 1, RED, width=1.5, size=5)
    fit(s, bx0 + half / 2 + 10, wy0 + wh + 24, "KV loads", 11, right=bx0 + half, fill=RED)

    takeaway(s, "One decision per engine, on the scheduler side, before any block is allocated; it " + REQUIRED_SENTENCE + ".")
    write(s, out)


# ====================================================================== 3
def fig_02(out):
    """THE MODEL, drawn (09-29, the user's go: "let's create next slide"). One request's prompt as a bar split by where each part
    already sits; the cut says how much is loaded and how much recomputed; the two paths are drawn as the stages they spend time in;
    the equations under them; the four assumptions in plain words. No measured number (proposal rule, user 09-29): the professors'
    two variables -- token length N and GPU load, through the price per token p(B, G) -- sit on the recompute path; the tier's
    state sits on the load path; the decision is a cost on both."""
    s = Svg("Slide 2: the model -- a prompt split by where its parts sit, the cut, the load path and the recompute path, the "
            "equations and the four assumptions; schematic, no measured number")
    shead(s, 2, "The model: two paths to the first token, one choice, and the price of choosing",
          "A cached prefix can be loaded or recomputed; which is faster depends on its length and on the engine's state at that moment.")

    # ---- A. the prompt, split by where each part already sits, drawn once per cut: the three choices side by side (user
    # 09-29: the single example cut read as "cached in CPU memory is always loaded"; "let's try second")
    label(s, 40, 104, "ONE REQUEST'S PROMPT, N TOKENS: THE THREE CHOICES", MUTED, size=11, right=700)
    SEGX = [(300, 450, "already on the GPU"), (450, 630, "cached in CPU memory"), (630, 830, "cached on the SSD"),
            (830, 1000, "not cached")]
    centered(s, 245, 126, "cut =", 12, 196, 294, fill=INK, weight="bold")
    for x0, x1, name in SEGX:
        centered(s, (x0 + x1) / 2, 126, name, 12, x0 + 2, x1 - 2, fill=MUTED, weight="bold")
    RH, RG, RY0 = 24, 6, 134
    for k, (name, cells) in enumerate(CUT_ROWS):
        y0 = RY0 + k * (RH + RG)
        fit(s, 40, y0 + 17, name, 13, right=194, fill=INK, weight="bold")
        centered(s, 245, y0 + 17, CUT_VALUES[k], 13, 196, 294, fill=INK, weight="bold")
        for (x0, x1, _), cell in zip(SEGX, cells):
            col = {"used as it is": SLATE, "load": RED, "recompute": BLUE}[cell]
            stage(s, x0, x1, y0, y0 + RH, cell, col, size=12, tint=0.16 if cell != "used as it is" else 0.08, sw=1.2)
        cut_x = SEGX[k][1]                         # the cut: where loading stops and recomputing starts
        s.line(cut_x, y0 - 3, cut_x, y0 + RH + 3, INK, 3.5)
    # the cut is a NUMBER (user 09-29: "is it number? we should define it on slide 2"; "go")
    para(s, 1016, RY0 + 12, CUT_DEF, size=12, lh=16, right=1240, fill=INK)

    # ---- B. the two paths, as the stages they spend time in
    DY = 240
    diamond(s, 64, DY + 46, GREEN, r=14)
    centered(s, 64, DY + 84, "decide", 12, 30, 100, fill=GREEN, weight="bold")
    centered(s, 64, DY + 100, "costs t_dec", 11, 22, 108, fill=GREEN)
    LY, RY, H = DY + 4, DY + 68, 38
    s.line(78, DY + 46, 118, DY + 46, GREEN, 2)
    s.line(118, LY + H / 2, 118, RY + H / 2, GREEN, 2)
    arrow_h(s, 118, 136, LY + H / 2, GREEN, width=2, size=6)
    arrow_h(s, 118, 136, RY + H / 2, GREEN, width=2, size=6)
    fit(s, 140, LY - 8, "The load path: the tier's state", 13, right=760, fill=RED, weight="bold")
    stage(s, 140, 420, LY, LY + H, "waiting reads on the tier:  W", PURPLE, size=13)
    arrow_h(s, 422, 438, LY + H / 2, MUTED, width=2, size=6)
    stage(s, 440, 760, LY, LY + H, "move the bytes at the tier's rate:  bytes / R", RED, size=13)
    arrow_h(s, 762, 778, LY + H / 2, MUTED, width=2, size=6)
    stage(s, 780, 900, LY, LY + H, "into GPU memory", SLATE, size=12)
    fit(s, 140, RY - 8, "The recompute path: token length and GPU load", 13, right=900, fill=BLUE, weight="bold")
    stage(s, 140, 900, RY, RY + H, "prefill on the GPU:  price per token p(B, G)  times the tokens not loaded", BLUE, size=13)
    # both paths end at the first token
    stage(s, 960, 1120, LY + 24, RY + 18, "first token", GREEN, size=14, weight="bold")
    arrow_h(s, 902, 958, LY + H / 2, MUTED, width=2, size=6)
    arrow_h(s, 902, 958, RY + H / 2, MUTED, width=2, size=6)

    # ---- C. the equations: the five terms named in one sum (user 09-29: "here we only have four terms and what does first token
    # means?" -- T_load is split into T_CPU and T_SSD, "first token" is TTFT and says where it is counted from)
    EY = 356
    rrect(s, 40, EY, 1200, 200, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    # the load terms in the two-case form: a tier the cut loads nothing from costs zero, its wait included (user 09-29: "if cut is
    # zero T_CPU(0) = W_C + bytes_C / R_C = 0, right?" -- not as written; "go ahead, apply the two-case form")
    # one line each (user 09-29: "can you make one line version for t_cpu and t_ssd"): the formula, then its case in words
    for k, (eq, cond, why, c) in enumerate(LOAD_CASES):
        y = EY + 24 + k * 24
        fit(s, 60, y, eq, 15, right=424, fill=c, weight="bold")
        fit(s, 432, y, cond, 13, right=700, fill=c)
        fit(s, 712, y, why, 12, right=1228, fill=MUTED)
    rows = [("T_rec(cut)  =  p(B, G)  \u00b7  (N  \u2212  n_GPU  \u2212  cut)", "prefill time per token, under the current batch B and GPU memory G", BLUE),
            # the five terms only; their sum and the choice are the decision slide's (user 09-29: "in this slide we should just
            # five term definitions, ttft can be shown later")
            # formulas for the last two as well (user 09-29: "please add t_gpu and t_dec formula or definition in slide 2")
            ("T_GPU  =  t_block \u00b7 blocks checked", "t_block: time to check one block, up to the first miss; same for every cut",
             SLATE),   # renamed from c_g (user 09-29: "rename c_g to t_block")
            ("t_dec  =  t_lookup + t_price", "round trip to LMCache's index, plus pricing the three cuts; never zero", GREEN)]
    for i, (eq, why, c) in enumerate(rows):
        ry = EY + 72 + i * 24
        fit(s, 60, ry, eq, 15, right=700, fill=c, weight="bold")
        fit(s, 712, ry, why, 12, right=1228, fill=MUTED)
    s.line(60, EY + 132, 1220, EY + 132, GRID, 1)
    for k, (a, b) in enumerate(zip(MODEL_DEFS[0::2], MODEL_DEFS[1::2])):
        dy = EY + 152 + k * 19
        fit(s, 60, dy, a, 12, right=636, fill=MUTED)
        fit(s, 650, dy, b, 12, right=1228, fill=MUTED)

    # ---- D. the assumptions, in plain words
    AY = 572
    label(s, 40, AY, "WHAT THE MODEL ASSUMES", MUTED, size=11, right=400)
    assumptions = [
        "the tier's wait and rate are known at the hit, from the loads that just finished -- a recent average, not the worst case",
        "the price per token is known from the engine's own steps, read only from requests large enough to price",
        "for one request the load finishes before its prefill starts, so the two paths add rather than overlap",
        "the decision is taken once per engine, on the scheduler side, where the batch and the waiting reads are known",
    ]
    for i, a in enumerate(assumptions):
        ay = AY + 19 + i * 18
        s.circle(52, ay - 5, 3, INK) if hasattr(s, "circle") else fit(s, 44, ay, "\u00b7", 16, right=56, fill=INK)
        fit(s, 64, ay, a, 13, right=1240, fill=INK)

    takeaway(s, "Token length and GPU load sit on the recompute path; the tier's state sits on the load path; deciding costs on both.")
    write(s, out)


# ---------------------------------------------------------------------- schematic plots (no values on either axis)
class Plot:
    """Axes with an origin at (ox, oy); u grows right, v grows up, both in pixels. Nothing on the axes but their names."""

    def __init__(self, s, ox, oy, uw, vh, xname, yname):
        self.s, self.ox, self.oy, self.uw, self.vh = s, ox, oy, uw, vh
        arrow_h(s, ox, ox + uw + 16, oy, INK, width=1.5, size=6)
        arrow_v(s, ox, oy, oy - vh - 16, INK, width=1.5, size=6)
        fit(s, ox + uw + 16, oy - 10, xname, 12, left=ox, anchor="end", fill=MUTED)
        fit(s, ox + 10, oy - vh - 6, yname, 12, right=ox + uw, fill=MUTED)

    def xy(self, u, v):
        return self.ox + u, self.oy - v

    def curve(self, f, col, width=2.5, dashed=False, u0=0, u1=None, n=40):
        u1 = self.uw if u1 is None else u1
        pts = [self.xy(u0 + (u1 - u0) * i / n, f(u0 + (u1 - u0) * i / n)) for i in range(n + 1)]
        if dashed:
            for i in range(0, n, 2):
                self.s.line(*pts[i], *pts[i + 1], col, width)
        else:
            polyline(self.s, pts, col, width)

    def mark(self, u, v, col, r=5):
        x, y = self.xy(u, v)
        self.s.dashed(x, y + r, x, self.oy, col, 1.2, dash=5, gap=4)
        self.s.circle(x, y, r, col)

    def swatch(self, x, y, col, dashed=False, width=2.5):
        if dashed:
            for k in range(3):
                self.s.line(x + k * 10, y, x + k * 10 + 6, y, col, width)
        else:
            self.s.line(x, y, x + 26, y, col, width)


# ====================================================================== 3
# The decision slide's pieces (user 09-29: "go ahead, add the decision slide").
TTFT_TERMS = (("t_dec", "decide", GREEN), ("T_GPU", "match the GPU part", SLATE), ("T_CPU(cut)", "load from CPU memory", AMBER),
              ("T_SSD(cut)", "load from the SSD", RED), ("T_rec(cut)", "recompute the rest", BLUE))
# Schematic widths of each term in the three sums (pixels, not measurements): one moment at which the CPU part wins.
DECISION_BARS = (("load nothing", (("t_dec", 14), ("T_GPU", 20), ("T_rec(cut)", 330))),
                 ("load the CPU part", (("t_dec", 14), ("T_GPU", 20), ("T_CPU(cut)", 70), ("T_rec(cut)", 196))),
                 ("load all cached", (("t_dec", 14), ("T_GPU", 20), ("T_CPU(cut)", 70), ("T_SSD(cut)", 226), ("T_rec(cut)", 60))))
# The decision slide's "too slow" picture: (group title, rows of (name, segments), verdict, colour); widths are schematic pixels.
DEC_COST_GROUPS = (("light load: the gap is small", (("fixed rule", (("T_GPU", 14), ("path", 96))),
                                                     ("decide", (("t_dec", 34), ("T_GPU", 14), ("path", 84)))),
                    "deciding costs more than it saves", RED),
                   ("heavy load: the gap is big", (("fixed rule", (("T_GPU", 14), ("path", 222))),
                                                   ("decide", (("t_dec", 34), ("T_GPU", 14), ("path", 96)))),
                    "the same decision pays", GREEN))
DECISION_CAPTION = ["Nothing is loaded or recomputed until the choice is made. This is one moment:",
                    "when the SSD's waiting reads rise or fall, or the GPU's batch grows or shrinks,",
                    "the bars change length and a different cut can win."]
WHY_THREE = ["Within one tier, every extra token loaded adds its transfer",
             "time and removes its recompute time; the tier's wait is paid",
             "once, when loading from it starts.",
             "So the time is a straight line in the tokens taken from that",
             "tier: taking part of a tier is never better than taking all",
             "of it or none of it.",
             "The best cut therefore sits at a tier boundary, and the",
             "boundaries are the three candidates: under the model, the",
             "smallest of the three sums is the true best cut."]


def fig_04(out):
    """THE DECISION (09-29). The five terms of slide 2 added up for one cut; the choice as its own line; the three sums drawn as
    stacked bars at one moment (schematic widths, no value); why three candidates are enough (within a tier the time is linear
    in the tokens loaded after a one-off wait, so the minimum sits at a tier boundary); how it is computed (three sums at the
    hit, nothing tried for real, the arithmetic is part of t_dec; a near-tie loads less)."""
    s = Svg("Slide 4: the decision -- the time to the first token as the sum of the five terms for one cut, the three sums as "
            "stacked bars, and why checking three cuts finds the best one; schematic, no measured number")
    shead(s, 4, "The decision: price the three cuts, take the smallest",
          "Add up the five terms for each cut, at the moment of the hit; the cut with the earliest first token wins.")

    # ---- the sum, one term per column, a plain label under each
    label(s, 40, 108, "THE TIME TO THE FIRST TOKEN, FOR ONE CUT", MUTED, size=11, right=700)
    FY = 146
    fit(s, 40, FY, "TTFT(cut)  =", 20, right=220, fill=INK, weight="bold")
    xs = [236, 380, 560, 784, 1010]
    for k, ((term, what, c), x) in enumerate(zip(TTFT_TERMS, xs)):
        if k:
            fit(s, x - 30, FY, "+", 20, right=x - 8, fill=INK, weight="bold")
        fit(s, x, FY, term, 20, right=x + 200, fill=c, weight="bold")
        fit(s, x, FY + 22, what, 12, right=x + 200, fill=MUTED)
    rrect(s, 40, 186, 1200, 40, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=6)
    centered(s, 640, 212, "chosen cut  =  the one of  { load nothing,  load the CPU part,  load all cached }  with the smallest TTFT(cut)",
             15, 50, 1230, fill=INK, weight="bold")
    fit(s, 40, 250, "TTFT: time to the first output token, from when the scheduler takes the request.   "
                    "T_load = T_CPU + T_SSD, as the next slides use it.", 12, right=1240, fill=MUTED)

    # ---- left: the three sums at one moment, as stacked bars
    label(s, 40, 290, "THE THREE SUMS, AT ONE MOMENT", MUTED, size=11, right=620)
    col = {term: c for term, _, c in TTFT_TERMS}
    widths = [sum(w for _, w in segs) for _, segs in DECISION_BARS]
    best = widths.index(min(widths))
    for k, (name, segs) in enumerate(DECISION_BARS):
        y = 306 + k * 46
        fit(s, 40, y + 22, name, 13, right=186, fill=INK, weight="bold")
        x = 196
        for term, w in segs:
            rrect(s, x, y, w, 30, _blend(col[term], 0.30), stroke=col[term], sw=1.2, rx=3)
            x += w
        if k == best:
            # the outline as four lines: svg2pptx reads every rect as filled
            x0, x1, y0, y1 = 192, 200 + widths[k], y - 4, y + 34
            for (a0, b0, a1, b1) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
                s.line(a0, b0, a1, b1, GREEN, 2.5)
            fit(s, x + 16, y + 21, "smallest: chosen", 13, right=660, fill=GREEN, weight="bold")
    ly = 306 + 3 * 46 + 8
    lx = 40
    for term, _, c in TTFT_TERMS:
        rrect(s, lx, ly - 10, 14, 12, _blend(c, 0.30), stroke=c, sw=1.2, rx=2)
        fit(s, lx + 20, ly, term, 12, right=lx + 118, fill=c)
        lx += 120
    # reworded 09-29 (user: "go ahead, reword the slide 4 caption"): the bars are one moment, and why a different cut can win
    para(s, 40, ly + 26, DECISION_CAPTION, size=13, lh=18, right=660, fill=INK)

    # ---- bottom left: when the decision itself is too slow (user 09-29: "maybe add some graphical explanation of it without
    # mentioning any proposition?"): the same t_dec beside a small gap (light load) and a big one (heavy load); schematic widths
    label(s, 40, 548, "WHEN THE DECISION ITSELF COSTS TOO MUCH", MUTED, size=11, right=660)
    for g, (title, rows, verdict, vcol) in enumerate(DEC_COST_GROUPS):
        gx = 40 + g * 316
        fit(s, gx, 572, title, 13, right=gx + 300, fill=INK, weight="bold")
        for r, (name, segs) in enumerate(rows):
            y = 582 + r * 26
            fit(s, gx, y + 14, name, 12, right=gx + 70, fill=MUTED)
            x = gx + 72
            for term, w in segs:
                c = {"t_dec": GREEN, "T_GPU": SLATE, "path": BLUE}[term]
                rrect(s, x, y, w, 18, _blend(c, 0.30), stroke=c, sw=1.2, rx=3)
                x += w
        fit(s, gx, 650, verdict, 13, right=gx + 300, fill=vcol, weight="bold")

    # ---- right: why three candidates are enough, and how it is computed
    card(s, 680, 274, 560, 250, GREEN, tint=0.06)
    label(s, 700, 302, "WHY THREE CANDIDATES ARE ENOUGH", MUTED, size=11, right=1230)
    para(s, 700, 330, WHY_THREE, size=14, lh=21, right=1230)
    rrect(s, 680, 536, 560, 104, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    label(s, 700, 560, "HOW IT IS COMPUTED", MUTED, size=11, right=1230)
    para(s, 700, 586, ["At the hit, with the current estimates: three sums of five", "terms. The arithmetic is part of t_dec.",
                       "On a near-tie, the cut that loads fewer tokens wins."], size=13, lh=19, right=1230)

    takeaway(s, "The decision is exact under the model: price the three cuts at the hit and take the smallest.")
    write(s, out)


# ====================================================================== 4
def fig_05(out):
    """PROPOSITION 1 (09-29, "let's work on the remaining slides"). The break-even length, derived on the slide from the model of
    slide 2 for the all-or-nothing cut on one tier: n_S* = W_S / (p(B, G) - b / R_S), a threshold on the CACHED length. What moves it, in words and as a schematic
    plot with no value on either axis. Their fixed token length is this rule with the state frozen (outline P1)."""
    s = Svg("Slide 5: proposition 1 -- set the two paths equal and the break-even length contains the tier's waiting reads and "
            "rate and the GPU's price per token; a schematic plot shows it move; no measured number")
    shead(s, 5, "Proposition 1: the break-even length moves with the engine's state",
          "Set the two paths equal and solve for the length: the answer contains the tier's state and the GPU's price per token.")

    # ---- left: the derivation
    label(s, 40, 112, "SET THE TWO PATHS EQUAL FOR THE CACHED PART", MUTED, size=11, right=610)
    rrect(s, 40, 124, 570, 188, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    fit(s, 60, 156, "load it all:", 14, right=230, fill=RED, weight="bold")
    fit(s, 236, 156, "W_S  +  b · n_S / R_S", 15, right=600, fill=RED, weight="bold")
    fit(s, 60, 188, "recompute it all:", 14, right=230, fill=BLUE, weight="bold")
    fit(s, 236, 188, "p(B, G) · n_S", 15, right=600, fill=BLUE, weight="bold")
    s.line(60, 204, 590, 204, GRID, 1)
    fit(s, 60, 234, "equal at", 14, right=230, fill=GREEN, weight="bold")
    fit(s, 236, 234, "n_S*  =  W_S / ( p(B, G)  −  b / R_S )", 17, right=600, fill=GREEN, weight="bold")
    para(s, 60, 262, ["n_S: the tokens cached on the SSD; the uncached rest is recomputed",
                      "either way, so it cancels. b: bytes per token. Longer than n_S*: load.",
                      "If the SSD moves a token slower than the GPU recomputes it, recompute."],
         size=12, lh=18, right=600, fill=MUTED)

    label(s, 40, 336, "WHAT MOVES IT", MUTED, size=11, right=610)
    moves = [(RED, "the tier gets busy: more waiting reads, a lower rate", "n_S* rises: load fewer hits"),
             (BLUE, "the GPU gets busy: a larger batch, a higher price per token", "n_S* falls: load more hits"),
             (GREEN, "a faster GPU: a lower price per token", "n_S* rises: recompute more hits")]
    for i, (c, cause, effect) in enumerate(moves):
        y = 362 + i * 50
        rrect(s, 40, y - 16, 6, 38, c, rx=3)
        fit(s, 58, y, cause, 13, right=610, fill=INK)
        fit(s, 58, y + 18, effect, 13, right=610, fill=c, weight="bold")

    card(s, 40, 516, 570, 132, SLATE, tint=0.06)
    para(s, 60, 548, ["A fixed token length is this rule with the state frozen. It",
                      "equals n_S* at one state. Away from it, every hit between the",
                      "fixed length and n_S* takes the slower path: it loads while the",
                      "tier is busy and recomputes while the GPU is."], size=13, lh=21, right=600)

    # ---- right: the schematic plot
    P = Plot(s, 690, 600, 520, 430, "", "time to the first token")
    # the axis name sits under the axis, clear of the busy-tier drop line (09-30)
    fit(s, 690 + 520 + 16, 600 + 56, "cached length n_S", 12, left=690, anchor="end", fill=MUTED)
    rec, rec_busy = (lambda u: 0.40 * u), (lambda u: 0.70 * u)
    load, load_busy = (lambda u: 60 + 0.16 * u), (lambda u: 100 + 0.17 * u)
    P.curve(rec, BLUE)
    P.curve(rec_busy, BLUE, dashed=True, u1=520 * 0.8)
    P.curve(load, RED)
    P.curve(load_busy, RED, dashed=True)
    marks = [(60 / 0.24, INK, "this state"), (100 / 0.23, RED, "tier busy"), (60 / 0.54, BLUE, "GPU busy")]
    for u, c, name in marks:
        f = load_busy if c is RED else load
        P.mark(u, f(u), c)
        x = P.ox + u
        centered(s, x, P.oy + 20, "n_S*", 13, x - 40, x + 40, fill=c, weight="bold")
        centered(s, x, P.oy + 36, name, 11, x - 44, x + 44, fill=c)
    lx, ly = 716, 204
    legend = [(BLUE, False, "recompute, this batch"), (BLUE, True, "recompute, a busy GPU"),
              (RED, False, "load, this tier"), (RED, True, "load, a busy tier")]
    for i, (c, d, name) in enumerate(legend):
        P.swatch(lx, ly + i * 22 - 4, c, dashed=d)
        fit(s, lx + 36, ly + i * 22, name, 12, right=960, fill=c)

    takeaway(s, "The break-even length is a function of the state: a fixed token length is right at one state only.")
    write(s, out)


# ====================================================================== 5
def fig_06(out):
    """PROPOSITION 2. A decision can save at most the gap between the two paths and costs t_dec on every hit it looks at, so it
    pays only where the expected gap exceeds its cost. The regime map is a schematic; the faster-GPU curve is labelled a
    PREDICTION (the decision runs on the host and does not get cheaper with the GPU) -- argued here, tested in slide 7's plan."""
    s = Svg("Slide 6: proposition 2 -- a decision pays only where the gap it can close exceeds its own cost; a schematic "
            "regime map over engine load, with the faster GPU as a prediction; no measured number")
    # the professor's question to the group, 09-29: "The major decision is whether a checking be done or not. How to make such
    # a decision." (user: "go ahead, apply both")
    shead(s, 6, "Proposition 2: whether to check and decide at all",
          "Checking the cache and choosing a cut cost time on every hit; they pay only where the gap they can close is larger.")

    label(s, 40, 112, "THE ARGUMENT", MUTED, size=11, right=610)
    y = para(s, 40, 140, ["On one hit, a decision can save at most the gap", "between the two paths:"], size=14, lh=20, right=610)
    fit(s, 60, y + 8, "| T_load  −  T_rec |", 16, right=600, fill=INK, weight="bold")
    y = para(s, 40, y + 44, ["It costs t_dec on every hit it looks at. So it pays only", "where the expected gap is larger than that:"],
             size=14, lh=20, right=610)
    rrect(s, 40, y - 6, 570, 44, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=6)
    centered(s, 325, y + 22, "E | T_load  −  T_rec |   >   t_dec", 17, 50, 600, fill=GREEN, weight="bold")

    label(s, 40, 348, "WHAT IT PREDICTS", MUTED, size=11, right=610)
    preds = [("At light load", ["both paths are fast and the gap is small:", "the cheapest rule is right."]),
             ("Under heavy load", ["the tier's waiting reads and the GPU's batch", "pull the paths apart: deciding is worth its cost."]),
             ("On a faster GPU", ["recompute gets cheaper; the decision runs on the", "host and does not, so it pays at a heavier load."])]
    yy = 374
    for head_, body in preds:
        fit(s, 40, yy, head_, 13, right=170, fill=INK, weight="bold")
        yy = para(s, 176, yy, body, size=13, lh=19, right=620) + 10

    # the first level: before the lookup, whether to check at all -- proposition 1's break-even at the best case
    card(s, 40, yy + 4, 580, 118, GREEN, tint=0.08)
    label(s, 58, yy + 26, "FIRST: WHETHER TO CHECK AT ALL", MUTED, size=11, right=610)
    para(s, 58, yy + 50, CHECK_OR_NOT, size=13, lh=19, right=612)

    # ---- right: the regime map
    gap, gap_fast, cost = (lambda u: 20 + 0.0013 * u * u), (lambda u: 12 + 0.0008 * u * u), 120
    ub, ubf = ((cost - 20) / 0.0013) ** 0.5, ((cost - 12) / 0.0008) ** 0.5
    s.rect(690 + 1, 600 - 430, ub - 1, 429, _blend(SLATE, 0.07))          # the regions first, so the axes draw over them
    s.rect(690 + ub, 600 - 430, 520 - ub, 429, _blend(GREEN, 0.08))
    P = Plot(s, 690, 600, 520, 430, "engine load, light to heavy", "time")
    centered(s, P.ox + ub / 2, 190, "the cheapest rule is right", 13, P.ox + 4, P.ox + ub - 4, fill=SLATE, weight="bold")
    centered(s, P.ox + (ub + 520) / 2, 190, "deciding pays", 13, P.ox + ub + 4, P.ox + 520, fill=GREEN, weight="bold")
    P.curve(lambda u: cost, GREEN, width=2.5)
    P.curve(gap, INK)
    P.curve(gap_fast, INK, dashed=True)
    P.mark(ub, cost, INK)
    P.mark(ubf, cost, MUTED)
    centered(s, P.ox + ub, P.oy + 20, "this GPU", 11, P.ox + ub - 44, P.ox + ub + 44, fill=INK, weight="bold")
    centered(s, P.ox + ubf, P.oy + 20, "faster GPU", 11, P.ox + ubf - 44, P.ox + ubf + 44, fill=MUTED, weight="bold")
    lx, ly = 716, 238
    for i, (c, d, name) in enumerate([(INK, False, "the gap, this GPU"), (INK, True, "the gap, a faster GPU (prediction)"),
                                      (GREEN, False, "the cost of deciding, t_dec")]):
        P.swatch(lx, ly + i * 22 - 4, c, dashed=d)
        fit(s, lx + 36, ly + i * 22, name, 12, right=P.ox + ub - 6, fill=c)

    takeaway(s, "Check and decide only where it can pay: skip the check when even the best case loses; at light load the cheapest rule wins.")
    write(s, out)


# ====================================================================== 6
# Every cell is a claim about someone else's system, read in full and quoted at source (docs/analysis/reference_notes/,
# RELATED_WORK.md, outline section 5). The minimum over path times is Mooncake's structure and the slide says so.
RELATED_ROWS = (
    ("LMCache", "a fixed token count, off by default", "no", "no", "no"),
    ("MTDS", "the reused length, matched to a policy; load times recorded", "recorded, not at the hit", "no: batch held fixed", "no"),
    ("py-kvcache", "a break-even length calibrated before serving", "modelled in code", "modelled in code", "no"),
    ("Mooncake", "estimators fitted offline; the fastest of the paths", "no", "predicted offline", "asserted negligible"),
    ("SGLang HiCache", "a fixed length, a timeout, a GPU-ready bit", "no", "one bit, not the default", "no"),
    ("llm-d", "a crossover calibrated per deployment, at the router", "no", "picks the peer only", "no"),
    ("ours", "the state of both paths at the hit", "the waiting reads and rate", "the batch's price per token", "counted on every hit"),
)
RELATED_COLS = ((40, 196, "system"), (196, 612, "its decision is a function of"), (612, 822, "the tier at the hit"),
                (822, 1032, "the GPU at the hit"), (1032, 1240, "cost of deciding"))


def fig_07(out):
    """WHERE IT SITS. One table, by what each decision is a FUNCTION OF (outline section 5); never "first to consider GPU load"
    (HiCache reads it as a bit, py-kvcache's code models it, Mooncake predicts it). FairCache and BatchLLM -- the two papers the
    professors matched to this work -- in one box: both order requests, upstream of this decision, composable with it."""
    s = Svg("Slide 7: where it sits -- six shipped or published decisions and ours, by what each is a function of and whether it "
            "reads the tier, the GPU and its own cost at the hit; FairCache and BatchLLM placed upstream")
    shead(s, 7, "Where it sits: what each system's decision is a function of",
          "Six systems already choose between loading and recomputing. They differ in what the choice reads, and when.")
    TY, HH, RH = 104, 34, 44
    rrect(s, 40, TY, 1200, HH, _blend(SLATE, 0.14), rx=6)
    for x0, x1, name in RELATED_COLS:
        fit(s, x0 + 12, TY + 22, name, 13, right=x1 - 6, fill=INK, weight="bold")
    for i, row in enumerate(RELATED_ROWS):
        y0 = TY + HH + i * RH
        ours = row[0] == "ours"
        if ours:
            rrect(s, 40, y0 + 2, 1200, RH - 2, _blend(GREEN, 0.12), stroke=GREEN, sw=1.5, rx=6)
        else:
            s.line(40, y0 + RH, 1240, y0 + RH, GRID, 1)
        for (x0, x1, _), cell in zip(RELATED_COLS, row):
            col = GREEN if ours else (MUTED if cell == "no" else INK)
            fit(s, x0 + 12, y0 + 28, cell, 13, right=x1 - 6, fill=col, weight="bold" if ours or x0 == 40 else "normal")
    y = TY + HH + len(RELATED_ROWS) * RH + 34
    para(s, 40, y, ["The structure, the fastest of the path times, is Mooncake's. What is new is that both paths are read at the hit,",
                    "in the run, and that the decision's own cost is counted rather than assumed away."], size=14, lh=20, right=1240)
    card(s, 40, y + 44, 1200, 92, PURPLE, tint=0.06)
    label(s, 60, y + 70, "UPSTREAM OF THIS DECISION", MUTED, size=11, right=700)
    para(s, 60, y + 96, ["FairCache chooses which tenant runs next and which block to evict. BatchLLM chooses which requests run together",
                         "so a shared prefix stays on the GPU. Both order requests; neither chooses between loading and recomputing a hit."],
         size=13, lh=19, right=1230)
    takeaway(s, "Each of the six decides by length, by a model calibrated before serving, or by one bit; ours reads the state.")
    write(s, out)


# ====================================================================== 7
PLAN_ROWS = (
    ("Proposition 1", "the break-even length moves",
     ["a sweep over prefix length and", "batch size, at a quiet tier and at one", "with waiting reads, on two GPUs"],
     ["the crossing length moves with", "the batch and with the tier's wait"],
     ["one length separates the two", "paths at every state"]),
    ("Proposition 2", "deciding has a price",
     ["the rule against a fixed length,", "at light and at heavy load, on two", "GPUs, every decision's cost recorded"],
     ["it ties at light load, wins under", "heavy load, and starts to pay at a", "heavier load on the faster GPU"],
     ["it loses at light load by more than", "its decision's cost, or never wins"]),
    ("The price per token", "the model's second assumption",
     ["the price read in the run against", "a profile taken offline, at every", "batch size"],
     ["the two agree within a band at", "every batch size"],
     ["they part beyond the band at", "some batch size"]),
    ("Proposition 3", "the engine's optimum, open",
     ["a rule that prices the delay it", "adds to others, against the rule", "that serves one request"],
     ["it lowers the time to the first", "token over all requests"],
     ["pricing the others' delay", "changes no decision"]),
)
PLAN_COLS = ((40, 250, "what is tested"), (250, 600, "the experiment"), (600, 920, "confirmed if"), (920, 1240, "refuted if"))


def fig_08(out):
    """HOW WE WILL TEST IT (outline section 4, corrected 09-29: a plan, no results, no numbers). Per proposition the experiment
    and what would confirm or refute it; the first experiment is the sweep over the professors' two variables."""
    s = Svg("Slide 8: how we will test it -- per proposition, the experiment and what would confirm or refute it; a plan, "
            "no results")
    shead(s, 8, "How we will test each proposition",
          "A plan, not results: for each proposition, the experiment and what would confirm it or refute it.")
    TY, HH, RH = 104, 34, 110
    rrect(s, 40, TY, 1200, HH, _blend(SLATE, 0.14), rx=6)
    for x0, x1, name in PLAN_COLS:
        fit(s, x0 + 12, TY + 22, name, 13, right=x1 - 6, fill=INK, weight="bold")
    for i, (name, sub, exp, yes, no) in enumerate(PLAN_ROWS):
        y0 = TY + HH + i * RH
        s.line(40, y0 + RH, 1240, y0 + RH, GRID, 1)
        fit(s, 52, y0 + 30, name, 15, right=244, fill=INK, weight="bold")
        fit(s, 52, y0 + 50, sub, 12, right=244, fill=MUTED)
        para(s, 262, y0 + 30, exp, size=13, lh=19, right=594)
        para(s, 612, y0 + 30, yes, size=13, lh=19, right=914, fill=GREEN)
        para(s, 932, y0 + 30, no, size=13, lh=19, right=1234, fill=RED)
    fit(s, 40, TY + HH + len(PLAN_ROWS) * RH + 30,
        "Each proposition can fail, and the plan says how it would.", 14, right=1240, fill=MUTED)
    takeaway(s, "The first experiment sweeps the two variables you raised: token length and GPU load.")
    write(s, out)


# ====================================================================== 8
def fig_09(out):
    """PROPOSITION 3, OPEN -- revised in full 09-29 (user: "remove what we ask for and just make this proposition slide clear as
    possible. it's okay to fully revise it"). One worked picture: request A and three requests behind it (B, C, D) on the GPU's
    prefill time, once when A loads and once when A recomputes -- A's first token comes a little sooner if it recomputes, and
    B, C and D each start much later. Then the two rules side by side (today's, for one request; the engine's, which adds the
    delay a cut imposes on the others), and why the second is open. Schematic widths; no number; no ask."""
    s = Svg("Slide 9: proposition 3, open -- a recompute that is fastest for one request delays the requests behind it; "
            "today's rule and the engine's rule side by side; why the engine's rule is open")
    shead(s, 9, "Proposition 3, open: the fastest path for one request can slow down the others",
          "Recomputing takes the GPU's time from the requests behind it; loading adds to the tier's waiting reads.")

    label(s, 40, 108, "ONE REQUEST, A, WITH THREE REQUESTS BEHIND IT: B, C, D", MUTED, size=11, right=800)
    X0 = 250
    def blk(x0, x1, y, txt, col, tint=0.16):
        stage(s, x0, x1, y, y + 28, txt, col, size=13, tint=tint, sw=1.5)

    # A loads: its read runs on the tier while B, C, D prefill; A's short prefill of the rest comes after
    fit(s, 40, 146, "if A loads", 14, right=180, fill=INK, weight="bold")
    fit(s, 236, 146, "tier", 11, left=180, anchor="end", fill=MUTED)
    blk(X0, X0 + 330, 128, "A's load", RED)
    fit(s, 236, 180, "GPU", 11, left=180, anchor="end", fill=MUTED)
    blk(X0, X0 + 130, 162, "B", SLATE, 0.10); blk(X0 + 130, X0 + 260, 162, "C", SLATE, 0.10)
    blk(X0 + 260, X0 + 390, 162, "D", SLATE, 0.10); blk(X0 + 390, X0 + 450, 162, "A", BLUE)
    A1 = X0 + 450                                   # A's first token when it loads
    # A recomputes: its whole prefill goes first on the GPU; B, C, D wait for it
    fit(s, 40, 244, "if A recomputes", 14, right=180, fill=INK, weight="bold")
    fit(s, 236, 244, "GPU", 11, left=180, anchor="end", fill=MUTED)
    blk(X0, X0 + 400, 226, "A recomputes its prefix and the rest", BLUE)
    blk(X0 + 400, X0 + 530, 226, "B", SLATE, 0.10); blk(X0 + 530, X0 + 660, 226, "C", SLATE, 0.10)
    blk(X0 + 660, X0 + 790, 226, "D", SLATE, 0.10)
    A2 = X0 + 400                                   # A's first token when it recomputes
    for x, y in ((A1, 160), (A2, 224)):
        diamond(s, x, y - 6, GREEN, r=6)
    fit(s, A1 + 10, 156, "A's first token", 12, right=A1 + 140, fill=GREEN, weight="bold")
    # what A gains and what each of the others loses
    s.dashed(A1, 192, A1, 298, GREEN, 1.2)          # A's two first-token moments, carried down to the gain arrow
    s.dashed(A2, 256, A2, 298, GREEN, 1.2)
    arrow_h(s, A1, A2, 292, GREEN, width=2.5, size=6)
    fit(s, A1 + 10, 297, "A gains this", 13, right=A1 + 140, fill=GREEN, weight="bold")
    s.dashed(X0, 258, X0, 334, MUTED, 1.2)
    arrow_h(s, X0 + 4, X0 + 396, 326, RED, width=2.5, size=7)
    fit(s, X0 + 410, 331, "B, C and D each start this much later", 13, right=1240, fill=RED, weight="bold")
    arrow_h(s, X0, 1170, 356, MUTED, width=1.5, size=6)
    fit(s, 1170, 376, "time", 11, left=X0, anchor="end", fill=MUTED)
    fit(s, 40, 400, "A's best choice is to recompute. For the engine, loading was better: A would lose a little, "
                    "and three requests would each gain a lot.", 14, right=1240, fill=INK, weight="bold")

    # the two rules side by side
    for k, (title, lines, formula, col) in enumerate(P3_RULES):
        x0 = 40 + k * 610
        card(s, x0, 424, 590, 118, col, tint=0.07)
        label(s, x0 + 20, 450, title, MUTED, size=11, right=x0 + 580)
        para(s, x0 + 20, 474, lines, size=13, lh=19, right=x0 + 580)
        fit(s, x0 + 20, 528, formula, 14, right=x0 + 580, fill=col, weight="bold")
    fit(s, 40, 562, "D_GPU(cut): the delay a recompute adds to the requests behind it.   "
                    "D_tier(cut): the delay a load adds to the tier's other reads.", 12, right=1240, fill=MUTED)

    # why it is open
    label(s, 40, 592, "WHY IT IS OPEN", MUTED, size=11, right=400)
    for k, line in enumerate(P3_OPEN):
        y = 614 + k * 19
        s.circle(48, y - 5, 3, INK)
        fit(s, 60, y, line, 13, right=1240, fill=INK)

    takeaway(s, "The best cut for one request is not always the best for the engine; pricing the others' delay is what we propose next.")
    write(s, out)


FIGURES = [(SLIDES[n][0] + ".svg", globals()[f"fig_{n:02d}"]) for n in sorted(SLIDES)]


def main(argv):
    deck = argv[1] if len(argv) > 1 else DECK
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    for name, fn in FIGURES:
        fn(os.path.join(deck, "svg", name))
        print("wrote", os.path.join(deck, "svg", name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
