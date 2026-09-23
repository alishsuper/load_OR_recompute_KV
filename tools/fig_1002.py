#!/usr/bin/env python3
"""Figures for the Fri 2026-10-02 meeting. T116 first: WHERE and WHEN the fetch-or-recompute decision happens.

    fig_1002.py [meeting_dir]  -> <meeting_dir>/svg/*.svg          (default: slides/10022026)

WHY THIS FIGURE. The professors' fifth question on 09-21 -- "specify where and when exactly this decision happens" -- was the
one question on slide 3 that had no picture. The answer exists in the code and had never been drawn. One request's life is
drawn left to right on TWO lanes (the scheduler's and a worker's), so that WHEN is the horizontal position and WHERE is the
lane. The five terms of the model are the spans underneath. Both decision points are marked: today's, inside each TP worker at
LocalDiskBackend.batched_contains, and the proposed one, on the scheduler side at the line where LMCache compares
min_retrieve_tokens. That contrast is also the answer to their third question (GPU load in the recompute time): GPU load can
only be priced where the GPU's state is visible, and that is the scheduler.

RULES THIS FIGURE KEEPS (registration T116; user 09-20/09-21): schematic, NO measured number on it -- not one millisecond,
byte or percentage; "waiting reads", never "queue" or "backlog"; the word "scheduling" is never used of our rule; the sentence
"reads the scheduler's state, reorders nothing" is printed on the figure. Drawn 09-23 on the user's go ("go ahead and draw
it"), folder chosen by the user ("use that slides folder"). Same SVG dialect as every deck since 08-27: 1280x720, no <tspan>,
no marker-end, no stroke-dasharray, no opacity; every string through fit(), which refuses to ship text that overflows.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import INK, MUTED, RED, BLUE, GREEN, Svg, _blend                          # noqa: E402
from fig_0831 import rrect, head, write, AMBER, PURPLE, SLATE                             # noqa: E402
from fig_0903 import fit, flow, label, box, arrow_v, arrow_h, footer, centered             # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "10022026")

# Where the two decision points live, as the code says on 09-21 (LMCache 0.5.4). These are LOCATIONS, not measurements.
TODAY_WHERE = "LocalDiskBackend.batched_contains"
PROPOSED_WHERE = "vllm_v1_adapter.py, the min_retrieve_tokens line"
REQUIRED_SENTENCE = "reads the scheduler's state, reorders nothing"

SLIDES = {1: ("01_where_and_when", "where and when")}


def shead(s, n, title, sub):
    head(s, title, sub)
    fit(s, 40, 28, f"Friday 10-02 meeting  ·  slide {n} of {len(SLIDES)}", 12, right=860, fill=MUTED)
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


def marker(s, x, y, txt, col):
    """A small filled tag naming a decision point, anchored at a lane."""
    w = 8 + len(txt) * 8.2
    rrect(s, x - w / 2, y - 11, w, 20, col, rx=10)
    centered(s, x, y + 4, txt, 12, x - w / 2, x + w / 2, fill="#ffffff", weight="bold")


# ====================================================================== 1
def fig_01(out):
    s = Svg("Slide 1: one request's life on two lanes, the scheduler's and a worker's; the five terms of the model as spans "
            "underneath; today's decision point inside the worker and the proposed one on the scheduler side, marked")
    shead(s, 1, "Where and when the fetch-or-recompute decision happens",
          "One request, left to right. Its position is WHEN; its lane is WHERE. No number on this figure is a measurement.")

    # ---- lanes
    SY0, SY1 = 150, 206          # the scheduler's lane
    WY0, WY1 = 262, 318          # a worker's lane
    for y0, y1, name in ((SY0, SY1, "SCHEDULER"), (WY0, WY1, "TP WORKER")):
        rrect(s, 40, y0, 1200, y1 - y0, "#f7f7f9", stroke=None, rx=10)
        label(s, 44, y0 + 34, name, MUTED, size=10, right=148)
    # a second worker, drawn faintly, because today the decision is repeated in every one of them
    rrect(s, 40, 330, 1200, 22, "#fbfbfc", stroke=None, rx=8)
    fit(s, 52, 345, "and every other TP worker: the same lookup, answered again", 11, right=560, fill=MUTED)

    # ---- the scheduler's stages, in order
    X = [(150, 236, "arrival", MUTED),
         (250, 400, "waiting reads", PURPLE),
         (414, 512, "taken", MUTED),
         (526, 656, "GPU prefix match", BLUE),
         (670, 786, "lookup", AMBER),
         (800, 930, "blocks allocated", MUTED),
         (1132, 1236, "first token", GREEN)]
    for x0, x1, txt, col in X:
        stage(s, x0, x1, SY0 + 10, SY1 - 10, txt, col, size=13, weight="bold" if txt == "lookup" else "normal")
    for (a0, a1, _, _), (b0, b1, _, _) in zip(X[:-1], X[1:]):
        if b0 - a1 < 40:
            arrow_h(s, a1 + 2, b0 - 2, (SY0 + SY1) / 2, MUTED, width=2, size=6)

    # ---- the worker's stages
    stage(s, 670, 786, WY0 + 10, WY1 - 10, "answers it", AMBER, size=13)
    stage(s, 800, 960, WY0 + 10, WY1 - 10, "load: CPU or SSD", RED, size=13)
    stage(s, 974, 1118, WY0 + 10, WY1 - 10, "prefill the rest", BLUE, size=13)
    arrow_h(s, 962, 972, (WY0 + WY1) / 2, MUTED, width=2, size=6)

    # ---- what crosses the lanes: the round trip, the hand-off, the answer
    arrow_v(s, 712, SY1 - 10, WY0 + 10, AMBER, width=2.5, size=7)          # the lookup goes down
    arrow_v(s, 744, WY0 + 10, SY1 - 10, AMBER, width=2.5, size=7)          # the answer comes back
    arrow_v(s, 865, SY1 - 10, WY0 + 10, MUTED, width=2, size=6)            # blocks -> load
    s.line(1046, WY0 + 10, 1046, SY0 + 46, GREEN, 2)                      # prefill -> first token
    arrow_h(s, 1046, 1130, SY0 + 46, GREEN, width=2, size=6)

    # ---- the two decision points
    marker(s, 728, WY1 + 14, "TODAY: decided here", RED)
    fit(s, 640, WY1 + 64, f"inside each TP worker, at {TODAY_WHERE}", 12, right=1100, fill=RED)
    fit(s, 640, WY1 + 80, "once per worker, after the scheduler has already committed", 12, right=1060, fill=RED)
    marker(s, 728, SY0 - 16, "PROPOSED: decide here", GREEN)
    fit(s, 500, SY0 - 54, "on the scheduler side, at " + PROPOSED_WHERE + " -- one decision per engine,", 12, right=1240,
        fill=GREEN)
    fit(s, 500, SY0 - 40, "where B, free blocks and the waiting reads are visible. It " + REQUIRED_SENTENCE + ".",
        12, right=1240, fill=GREEN)

    # ---- the five terms, as spans under the stages they are spent in
    TY = 438
    label(s, 40, TY - 12, "THE FIVE TERMS OF THE MODEL, WHERE EACH IS SPENT", MUTED, size=11, right=600)
    span(s, 250, 400, TY, "W  waiting", PURPLE)
    span(s, 526, 656, TY, "T_GPU", BLUE)
    span(s, 670, 786, TY, "t_dec", AMBER)
    span(s, 800, 960, TY, "T_CPU  or  T_SSD", RED)
    span(s, 974, 1118, TY, "T_rec", BLUE)
    fit(s, 250, TY + 44, "the largest term at load", 11, right=400, fill=PURPLE)
    fit(s, 526, TY + 44, "vLLM's own hit", 11, right=656, fill=BLUE)
    fit(s, 670, TY + 44, "the round trip", 11, right=786, fill=AMBER)
    fit(s, 800, TY + 44, "what the decision buys", 11, right=960, fill=RED)
    fit(s, 974, TY + 44, "what it saves", 11, right=1118, fill=BLUE)
    fit(s, 1240, TY - 12, "first token = W + t_dec + T_GPU + (T_CPU or T_SSD) + T_rec", 13, left=560, anchor="end", fill=INK,
        weight="bold")

    # ---- the two answers, spelled out
    y = 500
    box(s, 40, y, 590, 160, RED, tint=0.05, sw=1.5)
    label(s, 56, y + 24, "WHERE -- TODAY", RED, size=11, right=300)
    flow(s, 56, y + 46, "The prototype decides inside the storage backend, in every TP worker, once the scheduler has "
         "already taken the request and asked for its lookup. Each worker sees only its own drive: not the GPU's state, not "
         "the other workers, not the requests still waiting. That is why the recompute side is priced with a constant.",
         12, 16, 616, INK)
    box(s, 650, y, 590, 160, GREEN, tint=0.05, sw=1.5)
    label(s, 666, y + 24, "WHERE -- PROPOSED", GREEN, size=11, right=900)
    flow(s, 666, y + 46, "Move the decision to the scheduler side, at the line where LMCache already compares the hit "
         "against min_retrieve_tokens. One decision per engine, taken where B, the free blocks and the waiting reads are "
         "visible, so the recompute side can be priced from the GPU's real state. The rule " + REQUIRED_SENTENCE + ".",
         12, 16, 1226, INK)

    takeaway(s, "WHEN: at the lookup, after the GPU's own match and before any block is allocated.  "
                "WHERE: today a worker; proposed, the scheduler.")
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
