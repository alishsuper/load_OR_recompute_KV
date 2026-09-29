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
from fig_1on1 import INK, MUTED, GRID, RED, BLUE, GREEN, Svg, _blend                    # noqa: E402
from fig_0831 import rrect, head, write, poly, AMBER, PURPLE, SLATE                       # noqa: E402
from fig_0903 import fit, label, box, arrow_v, arrow_h, footer, centered, para, card            # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "09302026")

# Where the two decision points live, as the code says on 09-21 (LMCache 0.5.4). These are LOCATIONS, not measurements.
TODAY_WHERE = "LocalDiskBackend.batched_contains"
PROPOSED_WHERE = "vllm_v1_adapter.py, the min_retrieve_tokens line"
REQUIRED_SENTENCE = "reads the scheduler's state, reorders nothing"

# The three rows of the strip under the two panels: the difference in words, one cell per side.
STRIP = (("who decides", "each TP worker, inside the storage backend", "the scheduler, once per engine"),
         ("what it can see", "its own drive -- nothing of the GPU's state", "the drive's answer, B, the free blocks, the waiting reads"),
         ("so the recompute side is priced", "with a constant", "from the GPU's real state; the rule " + REQUIRED_SENTENCE))

# The deck is the eight slides of the 09-29 plan (docs/proposal/outline_2026-09-27.md); a figure is numbered by its place in
# that plan, so a slide still to be drawn leaves its number free (01 is the question slide).
DECK_SLIDES = 8
SLIDES = {1: ("01_the_question", "the question"), 2: ("02_where_and_when", "where and when"), 3: ("03_the_model", "the model")}

# One x-grid for both panels: WHEN is the column, and it is the same column in both.
SCHED = [(150, 236, "arrival", MUTED),
         (250, 400, "waiting reads", PURPLE),
         (414, 512, "taken", MUTED),
         (526, 656, "GPU prefix match", BLUE),
         (670, 786, "lookup", AMBER),
         (800, 930, "blocks allocated", MUTED),
         (1132, 1236, "first token", GREEN)]
LOOK0, LOOK1 = 670, 786            # the lookup column: the scheduler asks, the worker answers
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


def panel(s, y0, col, title, sees, decides_in_worker):
    """One request's life on the scheduler's lane and two workers'; the decision drawn where this side takes it.

    Returns the y after the panel. Geometry: title line, a routing channel above the scheduler's lane (used only by the
    proposed side, kept on both so the lanes align), the scheduler's lane, a worker's lane, another worker's thin lane."""
    rrect(s, 40, y0, 1200, 180, _blend(col, 0.035), stroke=col, sw=1.2, rx=10)
    fit(s, 48, y0 + 14, title, 12, right=720, fill=col, weight="bold")
    fit(s, 1232, y0 + 14, sees, 12, left=724, anchor="end", fill=col)
    SY, AY, BY = y0 + 34, y0 + 98, y0 + 148      # lane tops: scheduler / a worker / another worker
    SH, AH, BH = 44, 44, 26
    lane(s, SY, SH, "SCHEDULER")
    lane(s, AY, AH, "TP WORKER")
    lane(s, BY, BH, "ANOTHER WORKER", size=8)
    sb0, sb1 = SY + 5, SY + SH - 5                # stage boxes inset in their lane
    ab0, ab1 = AY + 5, AY + AH - 5
    bb0, bb1 = BY + 4, BY + BH - 4
    smid, amid, bmid = (sb0 + sb1) / 2, (ab0 + ab1) / 2, (bb0 + bb1) / 2

    # the scheduler's stages, in order
    for x0, x1, txt, c in SCHED:
        stage(s, x0, x1, sb0, sb1, txt, c, size=13, weight="bold" if txt == "lookup" else "normal")
    for (a0, a1, _, _), (b0, b1, _, _) in zip(SCHED[:-1], SCHED[1:]):
        if b0 - a1 < 40:
            arrow_h(s, a1 + 2, b0 - 2, smid, MUTED, width=2, size=6)

    # the worker's stages
    stage(s, LOOK0, LOOK1, ab0, ab1, "answers it", AMBER, size=13)
    stage(s, 800, 960, ab0, ab1, "load: CPU or SSD", RED, size=13)
    stage(s, 974, 1118, ab0, ab1, "prefill the rest", BLUE, size=13)
    arrow_h(s, 962, 972, amid, MUTED, width=2, size=6)
    stage(s, LOOK0, LOOK1, bb0, bb1, "answers it, again", AMBER, size=11, sw=1.5)

    # what crosses the lanes: the lookup goes down, the answer comes back, blocks -> load, prefill -> first token
    arrow_v(s, 704, sb1, ab0, AMBER, width=2.5, size=7)
    if decides_in_worker:
        arrow_v(s, 752, ab0, sb1, AMBER, width=2.5, size=7)                 # the answer comes back, already decided
    else:
        arrow_v(s, LOOK1, ab0, smid + 11, GREEN, width=2.5, size=7)         # the answer lands AT the decision
    arrow_v(s, 865, sb1, ab0, MUTED, width=2, size=6)
    s.line(1046, ab0, 1046, smid, GREEN, 2)
    arrow_h(s, 1046, 1130, smid, GREEN, width=2, size=6)

    if decides_in_worker:
        # TODAY: the diamond sits in the worker, at the storage backend; its one input is the worker's own drive.
        # And it is repeated in the other worker, which decides again on the same lookup.
        box(s, 540, ab0, 112, ab1 - ab0, SLATE, tint=0.08, sw=1.5)
        centered(s, 596, amid + 4.7, "its own drive", 13, 544, 648, fill=SLATE)
        arrow_h(s, 654, LOOK0 - 12, amid, RED, width=2.5, size=7)
        diamond(s, LOOK0, amid, RED)
        diamond(s, LOOK0, bmid, RED, r=7)
    else:
        # PROPOSED: one diamond, on the scheduler's lane where the lookup's answer lands and LMCache compares
        # min_retrieve_tokens. Three inputs: the waiting reads and the GPU prefix match (B, the free blocks) routed
        # through the channel above the lane, and the drive's answer coming up from the worker.
        ch1, ch2 = y0 + 22, y0 + 28
        s.line(325, sb0, 325, ch1, PURPLE, 2); s.line(325, ch1, LOOK1, ch1, PURPLE, 2)
        s.line(591, sb0, 591, ch2, BLUE, 2); s.line(591, ch2, LOOK1, ch2, BLUE, 2)
        arrow_v(s, LOOK1, ch1, smid - 12, GREEN, width=2.5, size=7)
        diamond(s, LOOK1, smid, GREEN)
    return y0 + 180


# ====================================================================== 1
def fig_01(out):
    """THE QUESTION (09-29, the user: "wait how about slide 1?"). Their starting point first -- LMCache's token-length idea, a
    fixed number of tokens below which a hit is recomputed -- then the two paths a hit can take, each named by what its time
    depends on, and the question: is one fixed length right while the engine's state moves? The answer-shaped sentence is the
    outline's section 0 as corrected 09-27 (length is an input of the decision, not the decision). No number, no result."""
    s = Svg("Slide 1: the question -- a cached prefix can be loaded or recomputed; the two paths and what each one's time "
            "depends on; LMCache's fixed token length as the starting point; schematic, no measured number")
    shead(s, 1, "When is it faster to recompute a cached prefix than to load it?",
          "A cache hit gives two ways to get the same KV. The question is which one reaches the first token sooner.")

    # ---- A. the two paths a hit can take, each named by what its time depends on
    HX0, HX1 = 40, 250                                     # the hit
    stage(s, HX0, HX1, 196, 262, "a cached prefix", SLATE, size=15, weight="bold")
    centered(s, (HX0 + HX1) / 2, 284, "L tokens, already stored", 12, HX0, HX1, fill=MUTED)
    diamond(s, 300, 229, GREEN, r=16)
    centered(s, 300, 272, "which way?", 12, 256, 350, fill=GREEN, weight="bold")
    arrow_h(s, HX1 + 2, 282, 229, MUTED, width=2, size=6)
    UY, DY, H = 150, 264, 48                               # the load path above, the recompute path below
    s.line(316, 229, 340, 229, GREEN, 2)
    s.line(340, UY + H / 2, 340, DY + H / 2, GREEN, 2)
    arrow_h(s, 340, 366, UY + H / 2, GREEN, width=2, size=6)
    arrow_h(s, 340, 366, DY + H / 2, GREEN, width=2, size=6)
    fit(s, 370, UY - 10, "Load it", 14, right=860, fill=RED, weight="bold")
    stage(s, 370, 860, UY, UY + H, "read it from CPU memory or the drive, into the GPU", RED, size=14)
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
    fit(s, AX1 + 14, AY + 34, "prompt length", 12, left=420, anchor="end", fill=MUTED)
    fit(s, 60, CY + CH - 16, "A function of the prompt's length alone, set before serving.", 13, right=610, fill=MUTED)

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
def fig_02(out):
    s = Svg("Slide 2: one request's life on the scheduler's lane and the workers', drawn twice -- today and proposed -- on "
            "one x-grid; the decision is a diamond and the arrows into it are what it can see; the five terms as spans")
    shead(s, 2, "Where and when the fetch-or-recompute decision happens",
          "One request, left to right, drawn twice. Its column is WHEN (the same in both); its lane is WHERE. "
          "No number here is a measurement.")
    diamond(s, 50, 98, INK, r=7)
    fit(s, 64, 102, "= the decision.  The arrows into it are what it can see; the lane it sits on is where it is taken.",
        12, right=1000, fill=MUTED)

    y = panel(s, 112, RED, "TODAY -- decided inside every TP worker, at " + TODAY_WHERE,
              "sees: its own drive. Not the waiting reads, not B, not the free blocks", True)
    y = panel(s, y + 8, GREEN, "PROPOSED -- decided once, on the scheduler side, at " + PROPOSED_WHERE,
              "sees: the drive's answer, B, the free blocks, the waiting reads", False)

    # ---- the difference in words: three rows, one cell per side
    y += 10
    rrect(s, 40, y, 1200, 88, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    label(s, 250, y + 14, "TODAY", RED, size=10, right=400)
    label(s, 724, y + 14, "PROPOSED", GREEN, size=10, right=900)
    for i, (what, today, proposed) in enumerate(STRIP):
        ry = y + 34 + i * 24
        if i:
            s.line(48, ry - 16, 1232, ry - 16, GRID, 1)
        fit(s, 48, ry, what, 12, right=246, fill=INK, weight="bold")
        fit(s, 250, ry, today, 12, right=716, fill=RED)
        fit(s, 724, ry, proposed, 12, right=1236, fill=GREEN)
    y += 88

    # ---- the five terms, as spans under the columns they are spent in (the same columns in both panels)
    TY = y + 30
    label(s, 40, TY - 12, "THE FIVE TERMS OF THE MODEL, WHERE EACH IS SPENT", MUTED, size=11, right=600)
    span(s, 250, 400, TY, "W  waiting", PURPLE)
    span(s, 526, 656, TY, "T_GPU", BLUE)
    span(s, 670, 786, TY, "t_dec", AMBER)
    span(s, 800, 960, TY, "T_CPU  or  T_SSD", RED)
    span(s, 974, 1118, TY, "T_rec", BLUE)
    fit(s, 250, TY + 40, "the largest term at load", 11, right=400, fill=PURPLE)
    fit(s, 526, TY + 40, "vLLM's own hit", 11, right=656, fill=BLUE)
    fit(s, 670, TY + 40, "the round trip", 11, right=786, fill=AMBER)
    fit(s, 800, TY + 40, "what the decision buys", 11, right=960, fill=RED)
    fit(s, 974, TY + 40, "what it saves", 11, right=1118, fill=BLUE)
    fit(s, 1240, TY - 12, "first token = W + t_dec + T_GPU + (T_CPU or T_SSD) + T_rec", 13, left=560, anchor="end", fill=INK,
        weight="bold")

    takeaway(s, "Same WHEN on both sides: at the lookup, before any block is allocated.  "
                "Different WHERE: every worker today; the scheduler, once, proposed.")
    write(s, out)


# ====================================================================== 3
def fig_03(out):
    """THE MODEL, drawn (09-29, the user's go: "let's create next slide"). One request's prompt as a bar split by where each part
    already sits; the cut says how much is loaded and how much recomputed; the two paths are drawn as the stages they spend time in;
    the equations under them; the four assumptions in plain words. No measured number (proposal rule, user 09-29): the professors'
    two variables -- token length L and GPU load, through the price per token p(B, G) -- sit on the recompute path; the tier's
    state sits on the load path; the decision is a cost on both."""
    s = Svg("Slide 3: the model -- a prompt split by where its parts sit, the cut, the load path and the recompute path, the "
            "equations and the four assumptions; schematic, no measured number")
    shead(s, 3, "The model: two paths to the first token, one choice, and the price of choosing",
          "A cached prefix can be loaded or recomputed; which is faster depends on its length and on the engine's state at that moment.")

    # ---- A. the prompt, split by where each part already sits; the cut
    label(s, 40, 104, "ONE REQUEST'S PROMPT, L TOKENS", MUTED, size=11, right=400)
    BY, BH = 112, 34
    segs = [(40, 250, "already on the GPU", BLUE), (250, 470, "cached in CPU memory", AMBER),
            (470, 780, "cached on the drive", RED), (780, 1000, "not cached", SLATE)]
    for x0, x1, txt, c in segs:
        stage(s, x0, x1, BY, BY + BH, txt, c, size=13, tint=0.14, sw=1.5)
    CUT = 470
    for x in (250, 780):                     # the other two places the cut may sit
        s.line(x, BY - 6, x, BY + BH + 6, INK, 1)
    s.line(CUT, BY - 10, CUT, BY + BH + 30, INK, 3)
    fit(s, CUT + 6, BY - 12, "the cut", 12, right=560, fill=INK, weight="bold")
    centered(s, 145, BY + BH + 32, "used as it is", 12, 40, 248, fill=MUTED)
    # what the cut splits: load to its left (the cached part), recompute to its right
    s.line(250, BY + BH + 16, CUT - 4, BY + BH + 16, RED, 3)
    centered(s, (250 + CUT) / 2, BY + BH + 32, "LOAD this part", 12, 250, CUT - 4, fill=RED, weight="bold")
    s.line(CUT + 4, BY + BH + 16, 1000, BY + BH + 16, BLUE, 3)
    centered(s, (CUT + 1000) / 2, BY + BH + 32, "RECOMPUTE this part", 12, CUT + 4, 1000, fill=BLUE, weight="bold")
    para(s, 1016, BY + 10, ["The cut has three places: load", "nothing, the CPU part, or every", "cached token."],
         size=12, lh=16, right=1240, fill=MUTED)

    # ---- B. the two paths, as the stages they spend time in
    DY = 226
    diamond(s, 64, DY + 46, GREEN, r=14)
    centered(s, 64, DY + 84, "decide", 12, 30, 100, fill=GREEN, weight="bold")
    centered(s, 64, DY + 100, "costs t_dec", 11, 22, 108, fill=GREEN)
    LY, RY, H = DY + 4, DY + 84, 42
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
    para(s, 1134, LY + 34, ["B: the batch", "G: this GPU", "L: prompt tokens"], size=12, lh=17, right=1240, fill=MUTED)

    # ---- C. the equations
    EY = 382
    rrect(s, 40, EY, 1200, 104, "#ffffff", stroke=GRID, sw=1.2, rx=8)
    rows = [("T_load(cut)  =  W_C + bytes_C / R_C  +  W_S + bytes_S / R_S", "each tier's current wait and current rate", RED),
            ("T_rec(cut)  =  p(B, G)  \u00b7  (L  \u2212  tokens loaded)", "the price per token under this batch, on this GPU", BLUE),
            ("first token  =  t_dec  +  T_load(cut)  +  T_rec(cut)", "take the cut with the least; a tie loads less", GREEN)]
    for i, (eq, why, c) in enumerate(rows):
        ry = EY + 28 + i * 30
        fit(s, 60, ry, eq, 15, right=700, fill=c, weight="bold")
        fit(s, 720, ry, why, 13, right=1228, fill=MUTED)

    # ---- D. the assumptions, in plain words
    AY = 520
    label(s, 40, AY, "WHAT THE MODEL ASSUMES", MUTED, size=11, right=400)
    assumptions = [
        "the tier's wait and rate are known at the hit, from the loads that just finished -- a recent average, not the worst case",
        "the price per token is known from the engine's own steps, read only from requests large enough to price",
        "for one request the load finishes before its prefill starts, so the two paths add rather than overlap",
        "the decision is taken once per engine, on the scheduler side, where the batch and the waiting reads are known",
    ]
    for i, a in enumerate(assumptions):
        ay = AY + 24 + i * 24
        s.circle(52, ay - 5, 3, INK) if hasattr(s, "circle") else fit(s, 44, ay, "\u00b7", 16, right=56, fill=INK)
        fit(s, 64, ay, a, 13, right=1240, fill=INK)

    takeaway(s, "Token length and GPU load sit on the recompute path; the tier's state sits on the load path; deciding costs on both.")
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
