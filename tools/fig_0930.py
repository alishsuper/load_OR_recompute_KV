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
from fig_0903 import fit, label, box, arrow_v, arrow_h, footer, centered                   # noqa: E402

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

SLIDES = {1: ("01_where_and_when", "where and when")}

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
    fit(s, 40, 28, f"Wednesday 09-30 meeting  ·  slide {n} of {len(SLIDES)}", 12, right=860, fill=MUTED)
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
    s = Svg("Slide 1: one request's life on the scheduler's lane and the workers', drawn twice -- today and proposed -- on "
            "one x-grid; the decision is a diamond and the arrows into it are what it can see; the five terms as spans")
    shead(s, 1, "Where and when the fetch-or-recompute decision happens",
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
