#!/usr/bin/env python3
"""DRAFT figures for the Fri 2026-10-09 results deck -- written 10-05 for the user's check, NOT yet part of the deck.

The deck (tools/fig_1009.py, 11 slides, built 09-30) predates the coin sweeps, the conversation and production workloads and the
externality readings. These drafts carry those results as candidate slides; they live in slides/10092026/drafts/ and touch no
existing figure, number or file name (user 09-27: a question about a figure is a question; the deck's own slides change only on
the user's go). Each draft uses the deck's helpers, header style and validated colours (categorical slots 1-2 for the two
models; text in ink). Every number drawn is in the note the draft cites.

    .venv/bin/python tools/fig_1009_drafts.py      ->  slides/10092026/drafts/svg/*.svg
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import INK, MUTED, GRID, Svg, _blend                                             # noqa: E402
from fig_0831 import rrect, head, write, polyline, SLATE                                       # noqa: E402
from fig_0903 import fit, label, footer, centered, para, card                                  # noqa: E402
from fig_1009 import LLAMA_C, QWEN_C, MEETING                                                  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "slides", "10092026", "drafts", "svg")
T136 = "results/notes/t136_llama_coin_sweep_2026-10-02.md"
T137 = "results/notes/t137_qwen_coin_sweep_2026-10-03.md"
T140 = "results/notes/t140_qwen_short_sweep_2026-10-04.md"

# load - recompute, ms of TTFT, anchor load: (session 1 B=4, session 1 B=8, session 2 B=4, session 2 B=8), by hit length.
# Rows as printed in the two notes' anchor tables; 1,536 and 3,328 appear in two workloads each and are kept apart.
LLAMA = [(768, (26, 60, -13, 39)), (1536, (66, 136, -126, 28)), (1536, (361, 169, 422, 261)), (3328, (2400, 212, 818, 623)),
         (3328, (1411, 1592, 694, 1082)), (3840, (2765, 1106, 1442, 1170)), (6656, (735, 1020, 420, 1470)),
         (7936, (2965, 2712, 1657, 1871))]                                                     # T136
QWEN = [(768, (-109, -155, -151, -157)), (1536, (-278, -285, -466, -318)), (1536, (-313, -456, -360, -465)),
        (3328, (-657, -994, -979, -732)), (3328, (-550, -888, -681, -908)), (3840, (-523, -765, -446, -754)),
        (6656, (-1373, -1685, -2088, -1603)), (7936, (-1645, -1991, -2540, -2026))]             # T137
T133 = "results/notes/t133_sched_rule_session5_2026-10-01.md"
T139 = "results/notes/t139_conversation_workload_s3_2026-10-03.md"
T97 = "results/notes/t97_production_trace_p1p2_2026-10-04.md"
# the rule minus LMCache's own threshold K=4096, ms of mean TTFT, per session: (anchor load, deep waiting)
RULE_K = [("two documents per request", "long hits, one or two documents; 5 sessions", (-498, -799, -589, -587, -629), (-3787, -3634, -4190, -3809, -4110), -620, -3906),
          ("conversations (ShareGPT-shaped)", "mixed hit lengths; 3 sessions", (31, -122, -29), (361, -460, -99), -40, -66),
          ("production trace (Mooncake)", "197 session hits per 1,000; one pair per load", (165,), (-822,), 165, -822)]
RUNG2 = "results/notes/rung2_externality_by_queue_2026-10-04.md"
# what one neighbour's LOAD (instead of a recompute) adds to a request's TTFT, ms: (estimate, low, high) per state (RUNG2's tables)
EXT = [("anchor load, B=4", (307, 183, 432), (-154, -230, -78)), ("anchor load, B=8", (36, -53, 125), (-133, -180, -86)),
       ("deep waiting, B=4", (369, -251, 988), (-331, -617, -44)), ("deep waiting, B=8", (380, -87, 848), (-330, -565, -96))]
T97REG = "docs/notes/t97_trace_workload_2026-10-03.md"
# the two Mooncake FAST'25 traces (T97REG's table): share of hits that are a HOT prefix only, share of requests with session reuse,
# share of requests longer than an 8k window (all in %), requests in the trace
TRACES = [("conversation trace", "12,031 requests", 81, 18, 46, "18 %"), ("tool-agent trace", "23,608 requests", 94, 6, 23, "5-6 %")]
SOURCES = {"d1_a_coin_per_hit": [T136, T137, T140], "d2_the_rule_on_three_workloads": [T133, T139, T97],
           "d3_what_one_load_costs_the_others": [RUNG2], "d4_where_production_reuse_lives": [T97REG]}


def dhead(s, title, sub, tag="PROPOSITION 1: THE DIRECT TEST"):
    head(s, title, sub)
    fit(s, 40, 28, f"{MEETING}  ·  DRAFT for review (not in the deck yet)", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, tag, 12, left=870, anchor="end", fill=MUTED, weight="bold")


def fig_d1(out):
    """A coin per hit (T136 Llama-2, T137 / T140 Qwen2.5): load minus recompute by hit length at the anchor load. Per length:
    the range over two sessions x two batches (a thin bar) and their mean (a dot), a line through the means."""
    s = Svg("Draft: a coin per hit -- load minus recompute by hit length at the anchor load; Qwen2.5 below zero at every length, "
            "Llama-2 at or above zero at every length, both gaps growing with the hit")
    dhead(s, "Proposition 1, the direct test: a coin decides each hit",
          "Every cache hit is loaded or recomputed by a coin on the request. Anchor load, mean TTFT of loaded minus recomputed hits, ms.")
    X0, X1, Y0, Y1 = 150, 900, 150, 560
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
    for rows, c in ((LLAMA, LLAMA_C), (QWEN, QWEN_C)):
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
    s.circle(X0 + 10, Y1 + 66, 4.5, LLAMA_C); fit(s, X0 + 22, Y1 + 70, "Llama-2-7B (two RTX 3090s), T136", 12, right=X0 + 330, fill=INK)
    s.circle(X0 + 350, Y1 + 66, 4.5, QWEN_C); fit(s, X0 + 362, Y1 + 70, "Qwen2.5-7B (one RTX 3090), T137", 12, right=X0 + 680, fill=INK)
    fit(s, X0 + 690, Y1 + 70, "bar: the range over two sessions and B = 4, 8", 11, right=1240, fill=MUTED)
    card(s, 990, 150, 250, 150, QWEN_C, tint=0.06)
    label(s, 1006, 176, "QWEN2.5: LOAD WINS", MUTED, size=10, right=1232)
    para(s, 1006, 202, ["768 tokens: -109 to -157", "~730 tokens, 12 more arms,", "three loads: -125 to -202", "no break-even at any length"],
         size=13, lh=20, right=1232)
    card(s, 990, 320, 250, 150, LLAMA_C, tint=0.06)
    label(s, 1006, 346, "LLAMA-2: IT NEVER DOES", MUTED, size=9, right=1232)
    para(s, 1006, 372, ["768 tokens, a tie:", "+26, +60, -13, +39", "from 3,328 tokens recompute", "leads in both sessions"],
         size=13, lh=20, right=1232)
    card(s, 990, 490, 250, 110, SLATE, tint=0.05)
    label(s, 1006, 516, "WHY THEY DIFFER", MUTED, size=10, right=1232)
    para(s, 1006, 542, ["KV per token per layer:", "Qwen 2,048 B", "Llama-2 16,384 B"], size=13, lh=19, right=1232)
    para(s, 40, 654, ["Does a KV cache have value whenever it produces a hit, regardless of its length? On Qwen2.5 yes, at every length we could",
                      "produce. On Llama-2 at this load no -- a longer hit is a larger loss. Hit length scales the gap; it does not set its sign."],
         size=13, lh=19, right=1240, fill=INK)
    footer(s, 700, "The sign of a hit's value is the model's and the engine's state, not the hit's length: no single length threshold is right.", 15, fill=INK)
    write(s, out)


def fig_d2(out):
    """The rule minus K=4096 on three workloads (Llama-2, B=4): one dot per session, a tick at the mean, per load."""
    s = Svg("Draft: the rule against LMCache's fixed threshold K=4096 on three workloads, Llama-2 -- one dot per session at the "
            "anchor load and under deep waiting; ahead on two-document prompts in five of five sessions, a tie at the anchor on "
            "conversations and the production trace, ahead under deep waiting")
    dhead(s, "Proposition 2, evidence: the rule against a fixed threshold, three workloads",
          "Llama-2-7B, B=4. Mean TTFT of the rule minus LMCache's own threshold K=4096, ms; one dot per session, the tick is the mean.",
          tag="PROPOSITION 2: EVIDENCE")
    rows_y = [250, 360, 470]
    panels = [("anchor load (8 offered)", 330, 720, -1000, 500, (-1000, -500, 0, 500), 2),
              ("deep waiting (32 offered)", 800, 1230, -5000, 1000, (-5000, -4000, -3000, -2000, -1000, 0, 1000), 3)]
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
                      "Mixed, mostly shorter hits (conversations, a production trace): a tie at the anchor load, and the rule ahead under deep waiting only in the",
                      "tail -- P95 -5,629 on the production trace. The two panels have different scales."],
         size=13, lh=19, right=1240, fill=INK)
    footer(s, 700, "The rule wins where hits are long and the drive is busy, and ties LMCache's fixed threshold elsewhere: it adapts, the threshold cannot.", 15, fill=INK)
    write(s, out)


def fig_d3(out):
    """What one neighbour's load costs a request (T138's estimator, the waiting queue in the strata): estimate and interval per
    state, the two models on one axis."""
    s = Svg("Draft: what one neighbour's load adds to a request's TTFT, per state -- positive on Llama-2 (a load costs the others), "
            "negative on Qwen2.5 (a load helps the others), at the anchor load and under deep waiting")
    dhead(s, "Proposition 3, first evidence: what one load costs the others",
          "The coin makes each request's loading neighbours random. ms of TTFT per neighbour that loads instead of recomputing; bar = 95 % interval.",
          tag="PROPOSITION 3: FIRST EVIDENCE")
    X0, X1, VMIN, VMAX = 330, 900, -1000, 1000
    xs = lambda v: X0 + (X1 - X0) * (v - VMIN) / (VMAX - VMIN)
    rows_y = [230, 310, 410, 490]
    for t in (-1000, -500, 0, 500, 1000):
        s.line(xs(t), 190, xs(t), 530, INK if t == 0 else GRID, 1.2 if t == 0 else 1)
        centered(s, xs(t), 550, f"{t:+,}" if t else "0", 11, xs(t) - 34, xs(t) + 34, fill=MUTED)
    centered(s, xs(-500), 180, "a load HELPS the others", 12, xs(-1000), xs(0) - 10, fill=MUTED)
    centered(s, xs(500), 180, "a load COSTS the others", 12, xs(0) + 10, xs(1000), fill=MUTED)
    for (name, llama, qwen), y in zip(EXT, rows_y):
        fit(s, 40, y + 4, name, 14, right=310, fill=INK, weight="bold")
        s.line(X0, y, X1, y, GRID, 1)
        for (est, lo, hi), c, dy in ((llama, LLAMA_C, -11), (qwen, QWEN_C, 11)):
            a, b = max(lo, VMIN), min(hi, VMAX)
            rrect(s, xs(a), y + dy - 2.5, xs(b) - xs(a), 5, _blend(c, 0.35), stroke=c, sw=1.0, rx=2.5)
            s.circle(xs(est), y + dy, 6.5, "#ffffff"); s.circle(xs(est), y + dy, 4.5, c)
    # selective direct labels: the two states where both models are clear of zero or nearly, at the right edge
    fit(s, X1 + 16, rows_y[0] - 7, "Llama-2 +307", 12, right=X1 + 150, fill=INK, weight="bold")
    fit(s, X1 + 16, rows_y[0] + 15, "Qwen2.5 -154", 12, right=X1 + 150, fill=INK, weight="bold")
    fit(s, X1 + 16, rows_y[3] - 7, "Llama-2 +380", 12, right=X1 + 150, fill=INK, weight="bold")
    fit(s, X1 + 16, rows_y[3] + 15, "Qwen2.5 -330", 12, right=X1 + 150, fill=INK, weight="bold")
    s.circle(X0 + 10, 584, 4.5, LLAMA_C); fit(s, X0 + 22, 588, "Llama-2-7B", 12, right=X0 + 160, fill=INK)
    s.circle(X0 + 180, 584, 4.5, QWEN_C); fit(s, X0 + 192, 588, "Qwen2.5-7B", 12, right=X0 + 330, fill=INK)
    card(s, 1060, 200, 180, 190, SLATE, tint=0.05)
    label(s, 1076, 226, "HOW IT IS READ", MUTED, size=10, right=1232)
    para(s, 1076, 252, ["banked coin arms,", "exploratory;", "under deep waiting", "the waiting queue is", "in the strata -- it is", "what drifts"],
         size=13, lh=20, right=1232)
    para(s, 40, 632, ["The sign is the model's. On Qwen2.5 a neighbour's load frees the GPU for the others: clear of zero in all four states. On Llama-2 it holds",
                      "the engine up: clear at the anchor load, the same sign but not yet resolved under deep waiting -- where each load has several times more neighbours."],
         size=13, lh=19, right=1240, fill=INK)
    footer(s, 700, "The engine's best choice is not the request's: the next step is a rule that weighs each load by the queue waiting behind it.", 15, fill=INK)
    write(s, out)


HOT_C, SESSION_C = "#c3c9d1", "#256abf"      # emphasis: the part the tiers decide about in the deck's dark ordinal blue, the rest gray


def fig_d4(out):
    """Where the reuse lives in two production traces (Mooncake FAST'25): hits that are only a hot prefix (the GPU keeps it)
    against requests that reuse their own session's earlier turns (what the tiers decide about)."""
    s = Svg("Draft: where prefix reuse lives in two production traces -- 81 and 94 percent of hits are a hot system prompt the GPU "
            "keeps; 18 and 6 percent of requests reuse their own session's earlier turns, which is what the tiers decide about")
    dhead(s, "What to cache, and where: two production traces",
          "Mooncake's published serving traces (prefix-block ids per request, no text). Share of each trace, percent.",
          tag="THE WORKLOAD QUESTION")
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


FIGURES = [("d1_a_coin_per_hit.svg", fig_d1), ("d2_the_rule_on_three_workloads.svg", fig_d2),
           ("d3_what_one_load_costs_the_others.svg", fig_d3), ("d4_where_production_reuse_lives.svg", fig_d4)]


def main(argv):
    out = argv[1] if len(argv) > 1 else OUT
    os.makedirs(out, exist_ok=True)
    for name, fn in FIGURES:
        fn(os.path.join(out, name))
        print("wrote", os.path.join(out, name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
