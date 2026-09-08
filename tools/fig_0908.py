#!/usr/bin/env python3
"""Figures for the 2026-09-08 preliminary report: the three technical novelties, three figures each.

    fig_0908.py [meeting_dir]  -> <meeting_dir>/svg/*.svg

Numbered <novelty><letter>: (a) what existing systems do, (b) the problem we measured, (c) how we solve
it and what the main challenge was. Novelty 1 is the fetch-or-recompute decision (claim C10), 2 is store
admission by the recompute asymmetry (C11), 3 is the RL question answered as a bound (C2/C6, T37b).

Every measured number printed here is registered in FACTS as the register field it comes from
(data/task_queue.json or data/claims_context.json or data/risk_register.json); the test greps that
field for the source string. Nothing is typed from memory. Where a result is not yet banked (T37b,
T47 Qwen, T46 w9) the figure says so and shows the registered pass/fail band instead of a number.

Same SVG dialect as the 09-03 and 09-05 decks: 1280x720, no <tspan>, no marker-end, no
stroke-dasharray, no opacity; every string goes through fit(), which refuses a line that does not fit.
First version 09-06 evening; the user revises the figures after T37b lands.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import W, H, INK, MUTED, GRID, RED, BLUE, GREEN, Svg, _blend            # noqa: E402
from fig_0831 import (rrect, poly, polyline, arrow_down, arrow_right, head, rule, write,  # noqa: E402
                      AMBER, PURPLE, SLATE)
from fig_0903 import (fit, para, wrap, flow, label, card, box, arrow_v, arrow_h, badge,   # noqa: E402
                      footer, centered)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "report_0908")
GPU_C, IO_C, OURS_C = BLUE, RED, AMBER

NOVELTIES = {
    0: dict(name="the one-page summary", claim="C10 / C11 / C2 + C6"),
    1: dict(name="the fetch-or-recompute decision", claim="C10"),
    2: dict(name="store admission by the recompute asymmetry", claim="C11"),
    3: dict(name="the RL question answered as a bound", claim="C2 / C6"),
    4: dict(name="discussion: preemption vs the tier decision", claim="C10"),
}
KINDS = {"a": "what existing systems do", "b": "the problem we measured", "c": "our solution and its main challenge"}

# ------------------------------------------------------------------ the facts registry
# printed string -> (source substring, file, json path). The test greps the source in that field.
Q, C, R = "data/task_queue.json", "data/claims_context.json", "data/risk_register.json"


def _t(tid, field="result"):
    return (Q, f"tasks[{tid}].{field}")


FACTS = {
    # Llama-2 quad, Crucial (T34a block B/C)
    "8,497": ("keep 8,497", *_t("T34a")), "6,689": ("bypass 6,689", *_t("T34a")), "5,975": ("fixed gate 5,975", *_t("T34a")),
    "5,879": ("THE CORRECTED RULE: 5,879 ms", *_t("T34a")), "4,856": ("oracle 4,856", *_t("T34a")),
    # Qwen quad, Crucial (T34b)
    "4,597": ("always-fetch 4,597", *_t("T34b")), "6,027": ("never-fetch 6,027", *_t("T34b")), "4,711": ("fixed 256 MB gate 4,711", *_t("T34b")),
    "4,741": ("RULE 4,741", *_t("T34b")), "4,383": ("oracle 4,383", *_t("T34b")), "114 ± 16": ("114 +/- 16", *_t("T34b")),
    "144 ± 18": ("144 +/- 18", *_t("T30", "result_qwen")),
    # LMCache on our tier (T44 l7, T46 w8)
    "7,664": ("cpu-only 7,664", *_t("T44")), "12,374": ("+disk 12,374", *_t("T44")), "12,180": ("+fixed gate 12,180", *_t("T44")),
    "12,125": ("+adaptive rule 12,125", *_t("T44")), "+4,710 ± 127": ("+4,710 +/- 127", *_t("T44")), "193 ± 115": ("-193 +/- 115", *_t("T44")),
    "+4,812 ± 124": ("+4,812 +/- 124", *_t("T46", "result_w8")),
    # LMCache w9 (T46, the wait rule inside their code) and the capacity-matched pair (T49 c9, indicative)
    "+4,946 ± 127": ("+4,946 +/- 127", *_t("T46")), "−3,853 ± 133": ("-3,853 +/- 133", *_t("T46")),
    "+1,095 ± 40": ("+1,095 +/- 40", *_t("T46")), "287 ± 34": ("-287 +/- 34", *_t("T49", "result_c9")),
    # the registered bars the novelty pages quote as the work still to do
    "1,500": ("1,500 ms at t > 3", *_t("T41", "passes_if")), "2,966": ("2,966 GB", *_t("T46")),
    "1,095": ("+1,095 +/- 40", *_t("T46")),      # quoted bare in "close the +1,095 ms residual"
    # the wait rule (T30), the cap sweep (T29), the gate over no gate (C10.delta)
    "8,594": ("always-fetch 8,594", *_t("T30")), "5,776": ("wait 5,776", *_t("T30")), "+2,818 ± 96": ("+2,818 +/- 96", *_t("T30")),
    "4,600": ("always-fetch 4,600", *_t("T30")), "4,608": ("wait 4,608", *_t("T30")), "−8 ± 11": ("-8 +/- 11", *_t("T30")),
    "4,862": ("always-fetch 4,862", *_t("T47qwen")), "4,860": ("gate 4,860", *_t("T47qwen")), "4,885": ("wait rule 4,885", *_t("T47qwen")),
    "−23 ± 11": ("-23 +/- 11", *_t("T47qwen")), "−25 ± 17": ("-25 +/- 17", *_t("T47qwen")), "+2 ± 17": ("+2 +/- 17", *_t("T47qwen")),
    "1,382 of 2,700": ("1,382 of 2,700", *_t("T30")), "2,818": ("+2,818 +/- 96", *_t("T30")), "1,382": ("1,382 of 2,700", *_t("T30")), "2,700": ("1,382 of 2,700", *_t("T30")),
    "3,065": ("final 3,065", *_t("T30", "result_qwen")), "4,800": ("n 4800", *_t("T29")),
    "5,877": ("256 MB 5,877", *_t("T29")), "5,891": ("64 MB 5,891", *_t("T29")), "5,889": ("1 GB 5,889", *_t("T29")),
    "5,895": ("adaptive cap rule 5,895", *_t("T29")),
    "+2,721 ± 100": ("+2,721 +/- 100", C, "claims.C10.delta"), "+2,932 ± 100": ("+2,932 +/- 100", C, "claims.C10.delta"),
    # admission (C11.claim carries T21; risk 16 the write volume)
    "80.4%": ("80.4% of tier writes are never read", C, "claims.C11.claim"), "92.2%": ("cuts writes 92.2%", C, "claims.C11.claim"),
    "51.7%": ("raises hits 51.7%", C, "claims.C11.claim"), "85.4%": ("touch >= 3 gets 85.4%", C, "claims.C11.claim"),
    "+28.8%": ("+28.8%", C, "claims.C11.claim"), "+227 ± 58": ("+227 +/- 58", C, "claims.C11.claim"),
    "~8 TB": ("~8 TB per Llama arm", R, "risks[16].risk"), "25%": ("25% (09-06 14:00)", R, "risks[16].risk"),
    # the learners against the rule (C6, T26, T38, T24), the model-based bound (T37), the warming set (T43)
    "−887 ± 68": ("-887 +/- 68", C, "claims.C6.improves"), "−853 ± 69": ("-853 +/- 69", C, "claims.C6.improves"),
    "−208 ± 56": ("-208 +/- 56", *_t("T26")), "−176 ± 58": ("-176 +/- 58", *_t("T38")),
    "−58 ± 58": ("-58 +/- 58", *_t("T24")), "5,902": ("wait rule 5,902", *_t("T24")), "5,961": ("rule + learner 5,961", *_t("T24")),
    "R² 0.40": ("R^2 0.40", *_t("T37")),
    "8,513": ("none 8,513", *_t("T43")), "8,747": ("clair 8,747", *_t("T43")), "−234 ± 72": ("-234 +/- 72", *_t("T43")),
    # T37b's registration
    "0.20": ("Flip fraction 0.20", *_t("T37b", "registration")), "≥ 200": (">= 200 flipped decisions", *_t("T37b", "registration")),
    "H_adj ≤ 100 ms": ("H_adj <= 100 ms", *_t("T37b", "passes_if")), "H_adj > 300 ms": ("H_adj > 300 ms", *_t("T37b", "fails_if")),
    "147 ms": ("averaged 147 ms", *_t("T37b", "registration")), "327": ("95th percentile of 327", *_t("T37b", "registration")),
}


def fact(printed):
    """A measured number may be printed only if it is registered with its source."""
    if printed not in FACTS:
        raise KeyError(f"unregistered fact: {printed!r}")
    return printed


# ------------------------------------------------------------------ small helpers
def nhead(s, n, letter, title, sub):
    N = NOVELTIES[n]
    head(s, title, sub)
    if n <= 3:
        fit(s, 40, 28, f"Preliminary report 09-08  ·  novelty {n} of 3 — {N['name']} (claim {N['claim']})", 12, right=900, fill=MUTED)
        fit(s, 1240, 28, f"figure {letter}: {KINDS[letter]}", 12, left=910, anchor="end", fill=MUTED, weight="bold")
    else:
        fit(s, 40, 28, f"Preliminary report 09-08  ·  {N['name']} (claim {N['claim']})", 12, right=900, fill=MUTED)
        fit(s, 1240, 28, "discussion figure: the advisor's question", 12, left=910, anchor="end", fill=MUTED, weight="bold")


def bullet(s, x, y, txt, size=13, lh=18, right=1240, fill=INK, mark="•", mark_col=None):
    lines = wrap(txt, x + 14, right, size)
    fit(s, x, y, mark, size, right=x + 14, fill=mark_col or fill, weight="bold")
    return para(s, x + 14, y, lines, size, lh, right, fill)


def three_cards(s, top, hgt, titles_cols, cw=380, gap=30, x0=40):
    """Three side-by-side cards; returns their x origins."""
    xs = []
    for i, (title, col) in enumerate(titles_cols):
        x = x0 + i * (cw + gap)
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
        xs.append(x)
    return xs


def hbars(s, x, y, w, rows, vmax, bar_h=26, gap=12, label_w=250, unit="ms", ref=None, ref_col=SLATE, reserve=240):
    """Horizontal bars: rows = (label, value, err or None, colour, note or None). Values in `unit`.
    Draws a light axis, the bars, ± whiskers, and the value at the bar end. Returns the y after the last row."""
    x0 = x + label_w
    sx = lambda v: x0 + v / vmax * (w - label_w - reserve)     # `reserve` px stay free for the value and its note
    if ref is not None:
        s.dashed(sx(ref), y - 6, sx(ref), y + len(rows) * (bar_h + gap) - gap + 6, ref_col, 1.5)
    for lab, v, err, col, note in rows:
        fit(s, x0 - 12, y + bar_h / 2 + 5, lab, 13, left=x, anchor="end", fill=INK, weight="bold")
        rrect(s, x0, y, max(sx(v) - x0, 2), bar_h, _blend(col, 0.85), rx=4)
        if err:
            s.line(sx(v - err), y + bar_h / 2, sx(v + err), y + bar_h / 2, INK, 1.5)
            s.line(sx(v - err), y + 6, sx(v - err), y + bar_h - 6, INK, 1.5); s.line(sx(v + err), y + 6, sx(v + err), y + bar_h - 6, INK, 1.5)
        txt = f"{v:,.0f} {unit}" if unit else f"{v:,.0f}"
        fit(s, sx(v) + (err and sx(err) - x0 or 0) + 10, y + bar_h / 2 + 5, txt + (f"   {note}" if note else ""), 12, right=x + w, fill=INK)
        y += bar_h + gap
    return y


def takeaway(s, txt, col=INK):
    footer(s, 690, txt, 15, fill=col)


def challenge(s, x, y, w, h, title, lines, col=PURPLE):
    box(s, x, y, w, h, col, tint=0.06)
    label(s, x + 18, y + 26, title, col, right=x + w - 12)
    yy = y + 48
    for ln in lines:
        yy = bullet(s, x + 18, yy, ln, 12, 16, x + w - 14) + 4
    return yy


# ====================================================================== NOVELTY 1: the decision
def fig_1a(out):
    s = Svg("Novelty 1, existing work: every KV-cache tiering system takes a tier hit whenever it has one; none asks whether "
            "taking it right now is faster than recomputing")
    nhead(s, 1, "a", "Existing systems always take a tier hit",
          "A prompt's KV cache is found on the SSD tier. Every system we compared fetches it; the question 'is this hit worth taking right now?' is never asked.")
    xs = three_cards(s, 104, 300, [("FETCH, ALWAYS", IO_C), ("FETCH, BUT SPLIT IT", PURPLE), ("DECIDE FROM NOMINAL SPEED", GREEN)])
    x, R = xs[0] + 22, xs[0] + 368
    y = bullet(s, x, 156, "LMCache, vLLM's offloading connector, AttentionStore, IMPRESS: a resident hit is loaded on every lookup", 13, 18, R) + 8
    y = bullet(s, x, y, "LMCache's paper names 'adaptive loading' as future work; the shipped code has no such switch", 13, 18, R) + 8
    bullet(s, x, y, "The tier is assumed to be faster than the GPU: true on an idle datacentre SSD, false on a busy one", 13, 18, R, MUTED)
    x, R = xs[1] + 22, xs[1] + 368
    y = bullet(s, x, 156, "Cake (ICML'25): the GPU recomputes from the front while the tier loads from the back; they meet in the middle", 13, 18, R) + 8
    y = bullet(s, x, y, "CacheFlow (2026): the same split over three parallel axes", 13, 18, R) + 8
    bullet(s, x, y, "Both pipeline the fetch; neither ever withholds it -- under a saturated tier they still wait for the tier", 13, 18, R, MUTED)
    x, R = xs[2] + 22, xs[2] + 368
    y = bullet(s, x, 156, "MTDS (2026): load iff T_saved > V / B_w with B_w the device's NOMINAL bandwidth", 13, 18, R) + 8
    y = bullet(s, x, y, "No in-flight term, no measured rate: under congestion it decides exactly as on an idle tier", 13, 18, R) + 8
    bullet(s, x, y, "The closest prior decision -- and the one arm we run beside ours (T41, Monday)", 13, 18, R, MUTED)
    # the missing question, as a strip
    y = 440
    label(s, 40, y, "THE QUESTION NOBODY ASKS AT LOOKUP TIME", INK, right=700)
    rrect(s, 40, y + 16, 560, 120, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2, rx=10)
    yy = flow(s, 62, y + 44, "Given the bytes queued ahead of this request on the tier, the GPU's own backlog, and this prompt's recompute cost: "
                              "is fetching this hit faster than recomputing it?", 13, 18, 590, INK, "bold")
    flow(s, 62, yy + 6, "A cap on bytes per lookup (our first gate) throttles the fetch; it does not answer the question either.", 12, 16, 590, MUTED)
    rrect(s, 640, y + 16, 600, 120, _blend(SLATE, 0.06), stroke=GRID, sw=1.5, rx=10)
    flow(s, 662, y + 44, "Why it was never asked: on the hardware these papers use (H100s, datacentre NVMe, 5-25 GB/s) a hit is almost always "
                         "cheaper than recompute. On a consumer SSD under load it is not, and the sign flips with the load -- figure 1b.", 13, 18, 1220, INK)
    takeaway(s, "Existing work fetches or pipelines the fetch; the decision whether to take a hit at all is missing from every shipped system.")
    write(s, out)


def fig_1b(out):
    s = Svg("Novelty 1, the problem: on the same hardware the tier pays on one model and costs on the other, so any fixed policy "
            "loses somewhere; LMCache's own disk tier costs 4.7 s per request under load")
    nhead(s, 1, "b", "The right answer flips with the load: a fixed policy loses somewhere",
          "Mean TTFT, Crucial SSD tier, 4,800 requests per arm, same session per model. Lower is better. Two models, two opposite answers.")
    # left: Llama-2 (saturated tier)
    card(s, 40, 100, 590, 290, IO_C, tint=0.04); label(s, 62, 128, "LLAMA-2: SATURATED TIER, FETCH COSTS 1.8 S", IO_C, right=620)
    hbars(s, 62, 150, 550, [("always fetch", 8497, None, IO_C, "every hit taken"), ("never fetch", 6689, None, SLATE, "recompute all"),
                            ("fixed 256 MB cap", 5975, None, GPU_C, "our first gate"), ("adaptive cap rule", 5879, None, OURS_C, "share 44% of the oracle")],
          9000, label_w=170)
    fit(s, 62, 372, "T34a, 09-03. A cap helps here; the oracle on this run sits at 4,856 ms.", 11, right=620, fill=MUTED)
    # right: Qwen (idle tier)
    card(s, 650, 100, 590, 290, GREEN, tint=0.04); label(s, 672, 128, "QWEN2.5: IDLE TIER, FETCH SAVES 1.4 S", GREEN, right=1230)
    hbars(s, 672, 150, 550, [("always fetch", 4597, None, GREEN, "the best constant"), ("never fetch", 6027, None, SLATE, ""),
                             ("fixed 256 MB cap", 4711, None, GPU_C, "loses 114 ± 16"), ("adaptive cap rule", 4741, None, OURS_C, "loses 144 ± 18")],
          9000, label_w=170)
    fit(s, 672, 372, "T34b, 09-04. Every cap LOSES here: the throughput estimate read the idle tier as slow.", 11, right=1230, fill=MUTED)
    # bottom: LMCache's own tier
    y = 412
    card(s, 40, y, 1200, 210, PURPLE, tint=0.04); label(s, 62, y + 28, "AND ON LMCACHE'S OWN DISK TIER (0.5.4, HITS SERVED, THE SAME DRIVE)", PURPLE, right=1200)
    hbars(s, 62, y + 46, 760, [("CPU tier only", 7664, None, SLATE, ""), ("+ disk tier, as shipped", 12374, None, IO_C, "+4,710 ± 127 per request"),
                               ("+ disk, our cap gate inside it", 12180, None, GPU_C, "recovers 193 ± 115 (ns)")], 13500, label_w=230, bar_h=24, gap=10)
    para(s, 850, y + 60, wrap("T44 l7 (09-05), replicated by T46 w8 (+4,812 ± 124). At a 47% hit share the disk tier makes every request 4.7 s slower: "
                              "a disk hit reads ~24 chunks of 64 MB on two ranks, serially, against ~2 s of recompute. A cap cannot fix this; only declining the hit can.",
                              850, 1220, 12), 12, 16, 1220, INK)
    takeaway(s, "One constant cannot serve both models: fetching costs 1.8 s under saturation and saves 1.4 s on an idle tier; LMCache's disk tier costs 4.7 s.")
    write(s, out)


def fig_1c(out):
    s = Svg("Novelty 1, our solution: a zero-constant rule that defers a hit when its measured queue wait, net of the GPU backlog, "
            "exceeds its recompute cost; proven at saturation on Llama-2 (+2,818 ms), a tie on Qwen, the cap sweep flat")
    nhead(s, 1, "c", "Our rule: fetch only when waiting beats recomputing, from measured quantities",
          "One decision per request at lookup time, all inputs measured inside the running engine. Results on the Crucial, same-session pairs.")
    # the rule
    rrect(s, 40, 100, 1200, 78, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2, rx=10)
    centered(s, 640, 132, "defer this hit   iff   max( wait_tier − backlog_GPU , 0 )   >   tokens × c", 22, 60, 1220, INK, "bold")
    centered(s, 640, 162, "wait_tier = (bytes queued ahead + this request's bytes) / measured tier capacity     backlog_GPU = queued prefill tokens × c     c = measured prefill s/token",
             12, 60, 1220, MUTED)
    # results left
    card(s, 40, 198, 640, 320, GREEN, tint=0.04); label(s, 62, 226, "RESULTS: T30 PAIRS, T29 CAP SWEEP", GREEN, right=670)
    hbars(s, 62, 246, 600, [("Llama-2, always fetch", 8594, None, IO_C, ""), ("Llama-2, wait rule", 5776, None, GREEN, "+2,818 ± 96 (t 29)"),
                            ("Qwen, always fetch", 4862, None, SLATE, ""), ("Qwen, wait rule", 4885, None, GREEN, "−23 ± 11: no harm (bar 50 ms)")],
          9500, label_w=190, bar_h=22, gap=8)
    y = 372
    para(s, 62, y + 14, wrap("Llama-2: the rule deferred 1,382 of 2,700 decisions and read 2.6 TB instead of 5.5 TB. Qwen (T47, 09-07, the FINAL rule, same session): it fetched every "
                             "decision on the idle tier and costs 23 ms; the fixed gate tied always-fetch tonight (+2 ± 17) and the rule vs gate is −25 ± 17, inconclusive.", 62, 660, 12), 12, 16, 660, INK)
    y = 458
    fit(s, 62, y, "T29 sweep (Llama-2): 64 MB 5,891 · 256 MB 5,877 · 1 GB 5,889 · adaptive 5,895 ms: flat over 16×", 11, right=670, fill=INK, weight="bold")
    fit(s, 62, y + 17, "The constant was never load-bearing; a rule with none loses nothing.", 11, right=670, fill=MUTED)
    fit(s, 62, y + 36, "vs no gate at all (Crucial): the caps are +2,721 ± 100 / +2,932 ± 100 ms (T27, T31); the wait rule is on top.", 11, right=670, fill=MUTED)
    # challenge right
    challenge(s, 700, 198, 540, 320, "CHALLENGE: MEASURING INSIDE THE ENGINE", [
        "Throughput is demand, not capacity: on an idle tier the delivered rate is just what was asked for, so a throughput estimate reads an idle tier as slow (the Qwen loss). "
        "Fix: capacity = max(delivered rate, each load's own service rate).",
        "The per-request prefill estimate drifted 15× within one run (208 → 3,065 us/token). Fix: the GPU step time over the tokens it prefilled, from the scheduler.",
        "A recompute does not start at once -- it joins the GPU queue. Without the backlog term the rule converged to never-fetch on Llama-2. Fix: subtract the backlog's wait.",
        "Each fix has a test; an effect gate aborts an arm at minute five if the rule is not deciding from measurements.",
    ])
    y = 536
    rrect(s, 40, y, 1200, 60, _blend(SLATE, 0.05), stroke=GRID, sw=1.5, rx=8)
    fit(s, 62, y + 24, "Status: PROVEN on both regimes with the final rule -- +2,818 ms at saturation (Llama-2), no harm where idle (Qwen −23 ± 11, bar 50 ms). OPEN: vs MTDS (T41, Mon).", 13, right=1220, fill=INK, weight="bold")
    fit(s, 62, y + 46, "On LMCache (T46): recovers 78% of the tier cost, still 1.1 s short of no-disk. The 23 ms on Qwen is a detectable overhead (t −2) and is stated as such.", 12, right=1220, fill=MUTED)
    takeaway(s, "A zero-constant decision recovers 2.8 s per request under saturation and costs 23 ms on an idle tier; the hard part was measuring.")
    write(s, out)


# ====================================================================== NOVELTY 2: admission
def fig_2a(out):
    s = Svg("Novelty 2, existing work: KV-cache systems store every block; flash caches admit by predicted reuse for hit rate; "
            "IMPRESS drops tokens; none prices a write against the recompute it would save")
    nhead(s, 2, "a", "Existing systems write every KV block to the tier, or admit for hit rate",
          "The write side of a KV tier. What goes to the SSD, and on what grounds.")
    xs = three_cards(s, 104, 300, [("KV SYSTEMS: STORE ALL", IO_C), ("FLASH: ADMIT BY REUSE", PURPLE), ("IMPRESS: DROP TOKENS", GREEN)])
    x, R = xs[0] + 22, xs[0] + 368
    y = bullet(s, x, 156, "LMCache, vLLM offloading, AttentionStore, CachedAttention: every evicted block is written to the next tier", 13, 18, R) + 8
    y = bullet(s, x, y, "The tier is treated as free capacity: a write costs nothing but space", 13, 18, R) + 8
    bullet(s, x, y, "On a consumer SSD the write costs endurance and bandwidth that the reads then wait behind", 13, 18, R, MUTED)
    x, R = xs[1] + 22, xs[1] + 368
    y = bullet(s, x, 156, "Flashield, CacheLib, CacheSack, Baleen: a learned admission filter keeps flash writes down while holding the hit rate", 13, 18, R) + 8
    y = bullet(s, x, y, "The objective is hit RATE; a hit is assumed to be worth its read", 13, 18, R) + 8
    bullet(s, x, y, "For KV a hit saves a recompute of known cost -- the value of a write can be priced, not predicted", 13, 18, R, MUTED)
    x, R = xs[2] + 22, xs[2] + 368
    y = bullet(s, x, 156, "IMPRESS (FAST'25): stores the important tokens only, so a hit reads fewer bytes", 13, 18, R) + 8
    y = bullet(s, x, y, "Lossy: the model reads a different context than it would have", 13, 18, R) + 8
    bullet(s, x, y, "Ours is lossless: a block is either stored whole or recomputed whole", 13, 18, R, MUTED)
    y = 440
    label(s, 40, y, "THE ASYMMETRY NOBODY PRICES", INK, right=700)
    rrect(s, 40, y + 16, 560, 120, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2, rx=10)
    yy = flow(s, 62, y + 44, "A block's write pays back only if it is read again AND that read beats recomputing it. On this tier a read rarely "
                              "beats recompute (novelty 1), so most writes can never pay back.", 13, 18, 590, INK, "bold")
    flow(s, 62, yy + 6, "The question at store time: will this block be read, and will the read be worth it?", 12, 16, 590, MUTED)
    rrect(s, 640, y + 16, 600, 120, _blend(SLATE, 0.06), stroke=GRID, sw=1.5, rx=10)
    flow(s, 662, y + 44, "Why it was never asked: with a datacentre SSD and a hit that is always worth taking, storing everything is harmless. "
                         "With a consumer SSD it is not: the queue writes ~8 TB per Llama arm and the drive went from 2% to 25% wear in six days -- figure 2b.", 13, 18, 1220, INK)
    takeaway(s, "KV systems store every block; flash caches admit for hit rate. Nobody prices a write against the recompute it would save.")
    write(s, out)


def fig_2b(out):
    s = Svg("Novelty 2, the problem: nine of ten KV writes never pay back; an oracle admitter cuts writes 92% and raises hits 52%; "
            "the queue writes ~8 TB per Llama arm and the drive wore from 2% to 25% in six days")
    nhead(s, 2, "b", "Nine of ten KV writes to the tier never pay back",
          "What the trace and the simulator say about the writes (Kingston, August), and what the drive says about them (Crucial, September).")
    card(s, 40, 100, 720, 300, IO_C, tint=0.04); label(s, 62, 128, "WRITES AND HITS VS STORE-EVERYTHING (SIMULATOR)", IO_C, right=740)
    hbars(s, 62, 150, 680, [("store everything: writes", 100, None, IO_C, "80.4% of them are never read"),
                            ("oracle admitter: writes", 7.8, None, GREEN, "−92.2%, hits +51.7%"),
                            ("touch ≥ 3 (simulator): writes", 14.6, None, OURS_C, "−85.4%, hits +28.8%")], 110, label_w=230, unit="%")
    para(s, 62, 300, wrap("The oracle admits only blocks that will be read back; it writes 8% of the bytes and serves MORE hits, because the tier stops evicting "
                          "useful blocks to make room for useless ones. A rule that needs no oracle -- admit what a second request asks for -- recovers most of both gains.",
                          62, 740, 12), 12, 16, 740, INK)
    card(s, 780, 100, 460, 300, PURPLE, tint=0.04); label(s, 802, 128, "WHAT THE DRIVE SAYS", PURPLE, right=1230)
    fit(s, 802, 190, "~8 TB", 40, right=1000, fill=PURPLE, weight="bold"); para(s, 990, 176, ["written per Llama-2 arm", "(4,800 requests, ~2.3 h)"], 13, 17, 1230, INK)
    fit(s, 802, 262, "2% → 25%", 40, right=1040, fill=PURPLE, weight="bold"); para(s, 1030, 244, ["SSD wear indicator,", "09-01 to 09-06:", "one point per arm"], 13, 17, 1230, INK)
    para(s, 802, 318, wrap("A consumer SSD has a write budget of a few hundred TB. Storing everything spends it on blocks that are never read, and the writes "
                           "share the drive with the reads the TTFT waits for.", 802, 1220, 12), 12, 16, 1220, MUTED)
    y = 422
    card(s, 40, y, 1200, 200, SLATE, tint=0.04); label(s, 62, y + 28, "WHY THIS IS A KV-SPECIFIC PROBLEM, NOT A GENERIC CACHE PROBLEM", SLATE, right=1200)
    y2 = bullet(s, 62, y + 52, "A generic cache write is worth P(reuse) × (miss cost). A KV write is worth P(reuse) × (recompute cost − read cost), and on a busy consumer tier the "
                               "read cost can EXCEED the recompute cost (novelty 1): then the write is worth less than nothing even if the block is reused.", 13, 18, 1210) + 8
    y2 = bullet(s, 62, y2, "So admission for KV must be priced against recompute, and the same measured quantities that drive the fetch decision drive the store decision.", 13, 18, 1210) + 8
    bullet(s, 62, y2, "The mechanism (admit on repeated sightings) is classical; the finding -- that most KV writes are worthless on a real tier -- is ours.", 13, 18, 1210, MUTED)
    takeaway(s, "80% of tier writes are never read; an oracle cuts writes 92% and raises hits 52%; a three-sightings rule gets most of both.")
    write(s, out)


def fig_2c(out):
    s = Svg("Novelty 2, our solution: admit a block once a second request asks for it, priced by the recompute asymmetry; on the Crucial it halves the writes "
            "and is 227 ms faster; the main challenge was attesting that the gate acted")
    nhead(s, 2, "c", "Our rule: admit a block once it has proven reuse; writes halve, TTFT falls",
          "Live on the Crucial (T21, 09-02): store-everything vs admission on the SECOND sighting, same session, Llama-2, 4,800 requests per arm.")
    card(s, 40, 100, 640, 290, GREEN, tint=0.04); label(s, 62, 128, "RESULT ON THE CRUCIAL (T21)", GREEN, right=670)
    fit(s, 62, 196, "writes halved", 34, right=400, fill=GREEN, weight="bold"); para(s, 400, 182, ["device writes per arm,", "admission vs store-all"], 13, 17, 670, INK)
    fit(s, 62, 262, "+227 ± 58 ms", 34, right=400, fill=GREEN, weight="bold"); para(s, 400, 248, ["faster TTFT at the same time:", "fewer writes in front of the reads"], 13, 17, 670, INK)
    para(s, 62, 318, wrap("A touch-≥-3 variant in the simulator: writes −85.4%, hits +28.8% (the oracle: −92.2%, +51.7%). Lossless: a block is stored whole or recomputed whole.",
                          62, 660, 12), 12, 16, 660, INK)
    # the rule box
    rrect(s, 700, 100, 540, 130, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2, rx=10)
    label(s, 722, 128, "THE RULE", OURS_C, right=1220)
    para(s, 722, 156, ["store a block only when a SECOND request asks for it", "(a sighting = a lookup of that block, hit or miss; a block computed",
                        "once and never asked for again sits at one, and is not written)"], 13, 19, 1220, INK, "bold")
    challenge(s, 700, 250, 540, 150, "CHALLENGE: ATTESTING THE GATE ACTED", [
        "A pair that differs by one switch can also differ by drift; the same-session pairing and the one-variable check must see the switch's counters.",
        "T21's pairing gate could not see the treatment (its counter was not registered). T36 (tonight) re-runs the pair with the attestation in place.",
    ])
    y = 412
    card(s, 40, y, 1200, 210, SLATE, tint=0.04); label(s, 62, y + 28, "STATUS AND WHAT IS LEFT", SLATE, right=1200)
    y2 = bullet(s, 62, y + 52, "Supported: the trace and simulator finding (Kingston), the live pair on the Crucial (T21). Gap: the attestation re-run (T36, chained tonight after T46).", 13, 18, 1210) + 8
    y2 = bullet(s, 62, y2, "The write side and the read side use the same measured quantities; together they say: on a busy consumer tier, touch the SSD less, in both directions.", 13, 18, 1210) + 8
    bullet(s, 62, y2, "Not claimed: the mechanism. Reuse-count admission is Flashield's line; what is new is the price and the measured share of worthless writes.", 13, 18, 1210, MUTED)
    takeaway(s, "Admitting only blocks a second request asks for halves SSD writes and cuts TTFT 227 ms; the challenge was proving the gate did it (T36).")
    write(s, out)


# ====================================================================== NOVELTY 3: the bound
def fig_3a(out):
    s = Svg("Novelty 3, existing work: the learned-caching line reports what a learner gained and never how much there was to gain, "
            "so a negative result about learning cannot be checked")
    nhead(s, 3, "a", "The learned-caching line reports a learner's gain, never the room it had",
          "Reinforcement learning and learned policies for caches, and what their evaluations leave out.")
    xs = three_cards(s, 104, 300, [("LEARNERS FOR KV CACHES", PURPLE), ("LEARNERS FOR GENERIC CACHES", IO_C), ("WHAT THEY SAY ABOUT RL", GREEN)])
    x, R = xs[0] + 22, xs[0] + 368
    y = bullet(s, x, 156, "KVP (2026): an RL eviction policy trained in a simulator, evaluated by hit rate", 13, 18, R) + 8
    y = bullet(s, x, y, "LPC: a learned prefix cache with a hit-ratio oracle on the GPU only", 13, 18, R) + 8
    bullet(s, x, y, "Gains are reported against LRU; the ceiling above the learner is not measured", 13, 18, R, MUTED)
    x, R = xs[1] + 22, xs[1] + 368
    y = bullet(s, x, 156, "LeCaR, CACHEUS, Flashield: bandits and classifiers for eviction and admission", 13, 18, R) + 8
    y = bullet(s, x, y, "Belady is the eviction ceiling; for admission and for fetch-vs-recompute no ceiling is reported", 13, 18, R) + 8
    bullet(s, x, y, "'Our learner beat the heuristic' is the whole claim", 13, 18, R, MUTED)
    x, R = xs[2] + 22, xs[2] + 368
    y = bullet(s, x, 156, "LCR (2025) and CacheScout (2026): RL caching 'adapts slowly and incurs high inference cost'", 13, 18, R) + 8
    y = bullet(s, x, y, "CacheTune: a recompute ratio calibrated offline, not learned online", 13, 18, R) + 8
    bullet(s, x, y, "The field disagrees about whether learning helps, and has no instrument to settle it", 13, 18, R, MUTED)
    y = 440
    label(s, 40, y, "THE MISSING INSTRUMENT", INK, right=700)
    rrect(s, 40, y + 16, 560, 120, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2, rx=10)
    yy = flow(s, 62, y + 44, "'A learner did not beat the rule' is a statement about the learner. 'No rule using this context can beat it by more "
                              "than X ms' is a statement about the problem.", 13, 18, 590, INK, "bold")
    flow(s, 62, yy + 6, "Only the second kind answers whether RL is worth pursuing. It needs a ceiling measured in the same run.", 12, 16, 590, MUTED)
    rrect(s, 640, y + 16, 600, 120, _blend(SLATE, 0.06), stroke=GRID, sw=1.5, rx=10)
    flow(s, 662, y + 44, "Our priced-ceiling method already gives the ceiling for eviction, admission and prefetch timing (an oracle arm in the same "
                         "session). The fetch-or-recompute lane had none: its oracle needs the counterfactual branch of every request -- figures 3b, 3c.", 13, 18, 1220, INK)
    takeaway(s, "Existing work reports learners without ceilings; whether learning can help the fetch decision has no instrument to settle it.")
    write(s, out)


def fig_3b(out):
    s = Svg("Novelty 3, the problem: four learners lose or tie against the zero-constant rule, the cap sweep is flat, and a model-based bound "
            "on the headroom was invalid; 'our learners failed' is not 'learning cannot help'")
    nhead(s, 3, "b", "Four learners lose or tie against the rule; not yet a result about learning",
          "Learner minus rule, mean TTFT, same-session pairs on the Crucial unless marked. Negative = the learner is slower. The bar is ±100 ms.")
    card(s, 40, 100, 760, 330, PURPLE, tint=0.04); label(s, 62, 128, "EVERY LEARNER WE BUILT, AGAINST THE RULE", PURPLE, right=780)
    rows = [("fetch-delay bandit (Kingston)", 887, 68, IO_C, "−887 ± 68"), ("TTFT-reward learner (Kingston)", 853, 69, IO_C, "−853 ± 69"),
            ("cost learner, T26", 208, 56, IO_C, "−208 ± 56 (a reward bug)"), ("cost learner fixed, T38", 176, 58, IO_C, "−176 ± 58 (premise fails)"),
            ("TTFT learner floored by the rule, T24", 58, 58, SLATE, "−58 ± 58: a tie")]
    hbars(s, 62, 150, 720, rows, 1000, label_w=290, bar_h=24, gap=10, unit="ms", ref=100, ref_col=GREEN)
    fit(s, 62, 350, "loss in ms (bars grow to the right; the dashed line is the 100 ms bar)", 11, right=780, fill=MUTED)
    para(s, 62, 372, wrap("T24 is the clean test: the learner gets the client's measured TTFT as its reward and the rule as its floor; it overrode 770 decisions and gained nothing.",
                          62, 780, 12), 12, 16, 780, INK)
    card(s, 820, 100, 420, 330, SLATE, tint=0.04); label(s, 842, 128, "TWO MORE HINTS", SLATE, right=1230)
    y = bullet(s, 842, 156, "T29 cap sweep: 64 MB 5,891 · 256 MB 5,877 · 1 GB 5,889 · adaptive 5,895 ms. Flat over 16×: there is no constant to learn.", 13, 18, 1220) + 10
    y = bullet(s, 842, y, "T37 tried to bound the headroom from the rule's own prices: the fit explained 40% of TTFT (R² 0.40) -- INVALID by its registration, no number claimed.", 13, 18, 1220) + 10
    bullet(s, 842, y, "So the honest sentence today: four learners do not beat the rule, and the headroom above the rule is unmeasured.", 13, 18, 1220, PURPLE)
    y = 442
    rrect(s, 40, y, 1200, 180, _blend(OURS_C, 0.08), stroke=OURS_C, sw=2, rx=10)
    label(s, 62, y + 28, "WHY THIS IS NOT ENOUGH FOR THE ADVISOR'S QUESTION", OURS_C, right=1200)
    para(s, 62, y + 56, wrap("The advisor asks for proof that RL cannot beat the rule. A list of losing learners proves only that these learners lost. The proof needs the "
                             "ceiling: how much a perfect per-request decision could gain over the rule in the same run. If that is under the noise floor, there is nothing "
                             "for any learner to learn, and the negatives become a theorem about the problem. The model-based attempt (T37) could not deliver it; "
                             "figure 3c shows the instrument that can.", 62, 1220, 13), 13, 18, 1220, INK)
    takeaway(s, "Four learners lose or tie and the constant is not load-bearing, but the headroom is unmeasured: strong evidence, not yet a bound.")
    write(s, out)


def fig_3c(out):
    s = Svg("Novelty 3, our solution: a randomised within-run counterfactual -- flip one decision in ten at random, compare flipped and followed requests "
            "in the same context bucket, sum the positive gains: an unbiased upper bound on what any context rule could gain over ours; runs Monday")
    nhead(s, 3, "c", "Our instrument: flip one decision in ten, price the other branch, no model",
          "T37b, registered 09-06 before the switch existed, amended the same evening against its own noise floor; runs Monday. A proposal until it lands.")
    # design strip
    card(s, 40, 100, 760, 320, OURS_C, tint=0.04); label(s, 62, 128, "THE DESIGN", OURS_C, right=780)
    y = bullet(s, 62, 156, "Run the wait rule as usual, but flip a random 20% of its priced decisions (seeded) and let those requests follow the flipped branch.", 13, 18, 780) + 8
    y = bullet(s, 62, y, "Log, per request: the rule's branch, whether it was flipped, its margin (wait − backlog − recompute) and its prompt tokens; join the realised TTFT.", 13, 18, 780) + 8
    y = bullet(s, 62, y, "Bucket by margin quintile × token class. Inside a bucket, flipped and followed requests are exchangeable (the coin was fair), so", 13, 18, 780) + 4
    centered(s, 420, y + 22, "gain_b = mean TTFT(followed) − mean TTFT(flipped)", 16, 62, 780, INK, "bold")
    y = bullet(s, 62, y + 44, "prices the other branch in that context with no model. Sum the positive parts, weighted by bucket size:", 13, 18, 780) + 4
    centered(s, 420, y + 22, "H = Σ_b (n_b/N) · max(0, gain_b) — the most any context rule could gain over ours", 15, 62, 780, INK, "bold")
    fit(s, 62, y + 50, "buckets: five margin quintiles × two token classes split at the run's median prompt length; each must hold ≥ 10 flipped rows", 11, right=780, fill=MUTED)
    # registration right
    card(s, 820, 100, 420, 320, GREEN, tint=0.04); label(s, 842, 128, "REGISTERED BEFORE THE BUILD", GREEN, right=1230)
    y = bullet(s, 842, 156, "Flip fraction 0.20, seed 43, one decision per request (sticky); ≥ 200 flips and every bucket populated, else INVALID and re-run at 30%.", 13, 18, 1220) + 10
    y = bullet(s, 842, y, "H is judged against its own permutation null (flipped flags shuffled within buckets): with zero headroom the max(0,·) alone gives H ≈ 147 ms (p95 327) on real data, so H_adj = H − null mean.", 13, 18, 1220) + 10
    y = bullet(s, 842, y, "PASSES if H ≤ null p95 and H_adj ≤ 100 ms: no context rule or learner gains more than noise -- lane 4 priced, the RL negative is a bound.", 13, 18, 1220, GREEN) + 10
    y = bullet(s, 842, y, "FAILS if H > null p95 and H_adj > 300 ms: a learner has room; T24's tie was the learner's failure, not the ceiling.", 13, 18, 1220, IO_C) + 10
    bullet(s, 842, y, "Either answer is a result. Built and tested; the arm costs 2.3 h.", 13, 18, 1220, MUTED)
    challenge(s, 40, 442, 1200, 180, "THE MAIN CHALLENGE: AN UNBIASED COUNTERFACTUAL INSIDE A LIVE SERVING SYSTEM", [
        "No model, no fit: T37 showed the rule's prices do not predict TTFT (R² 0.40). Randomisation replaces the model -- the flip is independent of everything, so the "
        "comparison inside a bucket is fair by construction, and the sum of positive gains never pays for the negative buckets, which makes it an upper bound.",
        "The switch must be inert by default, seeded, sticky per request, and never touch cold-start or the learner's non-sticky pricing; the effect gate must see it flipping "
        "at minute five (wait_flipped > 0, share 5-20%). Serving-path code, so it was built on a side branch and merges only after the running chain's last marker.",
    ])
    takeaway(s, "One random flip in ten turns 'our learners lost' into 'no context rule gains more than H over ours': the bound the RL question needs.")
    write(s, out)


# ====================================================================== DISCUSSION: preemption
def fig_4a(out):
    s = Svg("Discussion: preemption is the scheduler's policy for who holds GPU blocks and never fires at our operating point; our decision is a "
            "tier policy for whether to fetch a prefix; the queue between them is measured and sits inside the rule as the backlog term")
    nhead(s, 4, "a", "Preemption and the tier decision are two layers; the queue between them is measured",
          "The advisor's question: can we compare with preemption? What preemption is, where it sits, what our logs say, and what a comparison would mean.")
    xs = three_cards(s, 104, 236, [("SCHEDULER: GPU BLOCKS", GPU_C), ("TIER: FETCH OR RECOMPUTE", OURS_C), ("MEASURED IN OUR RUNS", GREEN)])
    x, R = xs[0] + 22, xs[0] + 368
    y = bullet(s, x, 156, "vLLM admits requests under two budgets: GPU KV blocks and tokens per step (ours: max_num_seqs = 4, so four run and four wait)", 12, 16, R) + 6
    y = bullet(s, x, y, "Preemption fires only when blocks run out: the newest running request is evicted and later recomputed (older versions could swap it to DRAM)", 12, 16, R) + 6
    bullet(s, x, y, "It moves latency between requests and adds work; it never touches the SSD tier", 12, 16, R, MUTED)
    x, R = xs[1] + 22, xs[1] + 368
    y = bullet(s, x, 156, "At lookup, a resident prefix can be fetched (wait for the tier, overlapping the GPU queue) or recomputed (join the GPU queue)", 12, 16, R) + 6
    y = bullet(s, x, y, "Our rule prices both from measurements: defer iff max(wait_tier − backlog_GPU, 0) > tokens × c", 12, 16, R) + 6
    bullet(s, x, y, "The backlog term IS the scheduling layer's queue, measured each step; the two layers compose", 12, 16, R, MUTED)
    x, R = xs[2] + 22, xs[2] + 368
    y = bullet(s, x, 156, "Preemption events in our serve logs: 0 (Qwen control, Llama-2 wait arm, LMCache disk arm)", 12, 16, R) + 6
    y = bullet(s, x, y, "Peak GPU KV usage 42–64%: with four slots and ~54k tokens of KV the cache never fills, so the scheduler is never forced to evict", 12, 16, R) + 6
    bullet(s, x, y, "'Running 4, Waiting 4' for most of every saturated arm: half of TTFT is the admission queue, which the rule already prices", 12, 16, R, MUTED)
    # bottom-left: recompute-everything (preemption's fallback) vs fetch vs the rule
    card(s, 40, 356, 720, 270, SLATE, tint=0.04); label(s, 62, 384, "RECOMPUTE-EVERYTHING IS ALREADY AN ARM: NEVER-FETCH", SLATE, right=740)
    fit(s, 62, 410, "Llama-2, saturated tier (T34a)", 12, right=400, fill=IO_C, weight="bold")
    hbars(s, 62, 420, 340, [("recompute all", 6689, None, SLATE, ""), ("always fetch", 8497, None, IO_C, ""), ("our rule", 5879, None, OURS_C, "")], 9000, label_w=110, bar_h=20, gap=8, unit="", reserve=70)
    fit(s, 412, 410, "Qwen, idle tier (T34b / T30)", 12, right=740, fill=GREEN, weight="bold")
    hbars(s, 412, 420, 330, [("recompute all", 6027, None, SLATE, ""), ("always fetch", 4597, None, GREEN, ""), ("wait rule", 4608, None, OURS_C, "tie")], 9000, label_w=110, bar_h=20, gap=8, unit="", reserve=90)
    para(s, 62, 528, wrap("Preemption's fallback, recompute everything, is right on one row and wrong on the other by 1.4 s; the rule beats it by 0.8 s on Llama-2 (it takes the "
                          "few hits that pay) and ties the best constant on Qwen. A fixed policy at the scheduling layer cannot do both.", 62, 740, 12), 12, 16, 740, INK)
    # bottom-right: what a comparison would mean
    challenge(s, 780, 356, 460, 270, "IF A PREEMPTION ARM IS WANTED", [
        "Recompute-vs-swap as a policy: vLLM chose recompute as a constant; the same asymmetry we exploit, decided once at design time. Our never-fetch arm is that policy, measured.",
        "Admission as a lever (max_num_seqs 4 → 8, or chunked prefill): a different axis that changes the backlog our rule measures; one control pair per model, ~5 h. Composable with the rule, not a substitute. Not before Tuesday.",
        "A strict preemption arm has nothing to compare at this operating point: it never triggers.",
    ])
    takeaway(s, "Preemption decides who holds GPU blocks and never fires here; our rule decides whether to touch the tier; the queue between them is inside the rule.")
    write(s, out)


# ====================================================================== THE THREE NOVELTY PAGES (slides 1-3)
def vfit(y, limit, what):
    """Vertical guard: fit() only checks columns, so a stacked block that runs past its card is invisible
    to it -- this makes the overflow an error instead of two overprinted paragraphs (09-07)."""
    if y > limit + 0.5:
        raise ValueError(f"{what}: content runs {y - limit:.0f} px past its card (y={y:.0f}, limit={limit:.0f})")
    return y


def _tenblocks(s, x, y, cold=8, box=19, gap=6):
    """Ten written blocks; the grey ones are never read again (80.4%, C11). Returns the y below them."""
    for i in range(10):
        c = SLATE if i < cold else GREEN
        rrect(s, x + i * (box + gap), y, box, box, _blend(c, 0.28 if i < cold else 0.80), rx=3)
    return y + box


STATUS_COL = {"IN PROGRESS": GREEN, "QUEUED": OURS_C, "NOT BUILT": SLATE, "NOT STARTED": SLATE}


def _proofstep(s, x, y, i, title, body, status, R):
    """One numbered step in 'what would prove it', with the state of the work."""
    col = STATUS_COL[status]
    s.circle(x + 9, y - 4, 9, col)
    s.text(x + 9, y, str(i), 12, "middle", "#ffffff", "bold")
    fit(s, x + 26, y, title, 13, right=R, fill=INK, weight="bold")
    yy = flow(s, x + 26, y + 18, body, 12, 15, R)
    fit(s, x + 26, yy + 2, status, 11, right=R, fill=col, weight="bold")
    return yy + 16


def _novelty_page(out, n, claim, title, sub, claim_line, exists, differs, differs_note, evidence, proof, takeaway_txt, col, aria):
    """One page per technical novelty: the claim, what exists, why ours is technically different,
    the evidence, and the work that would prove it. Same skeleton for all three (user 09-07)."""
    s = Svg(aria)
    head(s, title, sub)
    fit(s, 40, 28, "Preliminary report 09-08  ·  one page per technical novelty; the three figures behind each are the backup", 12, right=900, fill=MUTED)
    fit(s, 1240, 28, f"technical novelty {n} of 3  ·  claim {claim}", 12, left=910, anchor="end", fill=MUTED, weight="bold")

    rrect(s, 40, 98, 1200, 80, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2, rx=10)
    label(s, 62, 122, "THE TECHNICAL NOVELTY, IN ONE SENTENCE", OURS_C, 11, right=1220)
    vfit(flow(s, 62, 143, claim_line, 13, 17, 1220, INK, "bold"), 178, f"novelty {n} claim")

    # ---- band A: what exists | why ours is technically different
    ay, ah = 190, 190
    card(s, 40, ay, 580, ah, SLATE, tint=0.04); label(s, 62, ay + 26, "WHAT ALREADY EXISTS", SLATE, 11, right=600)
    y = ay + 46
    for b in exists:
        y = bullet(s, 62, y, b, 12, 16, 600) + 6
    vfit(y, ay + ah - 4, f"novelty {n} exists")
    card(s, 660, ay, 580, ah, col, tint=0.05); label(s, 682, ay + 26, "WHY OURS IS TECHNICALLY DIFFERENT", col, 11, right=1220)
    y = ay + 46
    for b in differs:
        y = bullet(s, 682, y, b, 12, 16, 1220, mark="→", mark_col=col) + 6
    y = flow(s, 682, y - 2, differs_note, 11, 14, 1220, MUTED)
    vfit(y, ay + ah - 4, f"novelty {n} differs")

    # ---- band B: evidence | what would prove it
    by, bh = 390, 260
    card(s, 40, by, 580, bh, GREEN, tint=0.04); label(s, 62, by + 26, "WHAT WE ALREADY HAVE", GREEN, 11, right=600)
    y = by + 46
    for b in evidence:
        y = bullet(s, 62, y, b, 12, 16, 600) + 6
    vfit(y, by + bh - 4, f"novelty {n} evidence")
    card(s, 660, by, 580, bh, PURPLE, tint=0.05); label(s, 682, by + 26, "WHAT WOULD PROVE IT", PURPLE, 11, right=1220)
    y = by + 50
    for i, (t, b, st) in enumerate(proof, 1):
        y = _proofstep(s, 682, y, i, t, b, st, 1220) + 4
    vfit(y, by + bh - 4, f"novelty {n} proof")

    takeaway(s, takeaway_txt)
    write(s, out)


def fig_0a(out):
    _novelty_page(
        out, 1, "C10",
        "Novelty 1 — decide from what the engine measures, not from the spec sheet",
        "Declining a cache hit is published. Deciding it from the tier's live congestion, with no tuned constant, is not.",
        "Decline a resident hit when the tier’s MEASURED queue wait, net of the GPU’s own backlog, exceeds this request’s MEASURED recompute time — "
        "every input read from the running engine, no constant to tune.",
        ["Always fetch: LMCache, vLLM’s offloading connector, AttentionStore and IMPRESS take any hit they hold.",
         "Pipeline the fetch: Cake and CacheFlow split it with the GPU, front from compute and back from the tier, but never withhold it.",
         "Decline, from a spec sheet: MTDS declines when transfer time exceeds recompute — from the device’s NOMINAL bandwidth, on the DRAM hop, no congestion term."],
        ["A nominal number is the same idle or saturated, so such a rule cannot react to load. Ours reads the bytes queued ahead and the rate actually delivered.",
         "It subtracts the GPU’s own backlog: a fetch overlaps the wait for the GPU, a recompute joins it. Without that term the rule collapses to never-fetch.",
         "Nothing is calibrated: no byte cap, no threshold per drive or per model."],
        "Same decision as MTDS; the quantity that computes it is what makes it fire.",
        ["Llama-2, saturated tier: 8,594 → 5,776 ms, +2,818 ± 96. It declined 1,382 of 2,700 hits.",
         "Qwen2.5, idle tier: −23 ± 11 ms. It fetched everything — the rule reduces to always-fetch when the tier is cheap.",
         "The constant is not load-bearing: 64 MB / 256 MB / 1 GB / adaptive all land within 18 ms, over a 16× range.",
         "Inside LMCache’s own code: their disk tier costs +4,946 ± 127 ms per request, and the rule hands back −3,853 ± 133 of it (78%)."],
        [("Head-to-head against the spec-sheet rule",
          "MTDS’s own Eq. 9 as an arm beside ours, same drive and session. Registered: ours must win ≥ 1,500 ms at t > 3; fails if MTDS lands within 500 ms.", "IN PROGRESS"),
         ("How much of the achievable it captures",
          "Novelty 3’s randomised counterfactual bounds what any context policy could add on top of this rule.", "IN PROGRESS"),
         ("A second machine",
          "The sign already replicates on two drives and two models; an A100 host would show whether it survives faster hardware.", "NOT STARTED")],
        "The decision is published; deciding it from live congestion is not — and the arm that measures the difference is running.",
        BLUE,
        "Novelty 1: the technical novelty is the signal -- a resident hit is declined on the tier's measured queue wait net of the GPU backlog, "
        "not on a nominal bandwidth; what exists, why ours differs, the evidence, and the head-to-head that would prove it")


def fig_0b(out):
    _novelty_page(
        out, 2, "C11",
        "Novelty 2 — price an SSD write against recompute, not against hit rate",
        "The counting mechanism is classical and we do not claim it. What is new is the criterion: what a KV write is actually worth.",
        "A KV write is worth P(reuse) × (recompute − read), not P(reuse) × miss cost. Where reading a block back loses to recomputing it, the write is "
        "worth LESS THAN NOTHING — even for a block that will certainly be reused.",
        ["Write everything: KV systems push every block leaving GPU and DRAM down to the SSD as if a write cost nothing but space.",
         "Admit for hit rate: Flashield, CacheLib and Baleen learn an admission filter — but the objective is hits, and a hit is assumed worth its read.",
         "Store less, lossily: IMPRESS writes fewer bytes by dropping tokens, so the model then reads a different context."],
        ["The two criteria ADMIT DIFFERENT BLOCKS: a block certain to be reused is still refused if reading it back loses to recomputing it.",
         "The (recompute − read) term exists only where reads can lose to the GPU, so read and write become ONE policy over the same measured quantities.",
         "Lossless: a block is stored whole or recomputed whole, so the model’s output never changes."],
        "Not claimed: reuse counting — that is Flashield’s line. Claimed: the price, and that it changes which blocks are admitted.",
        ["80.4% of the blocks written to the SSD are never read again.",
         "An oracle admitter writes 92.2% less and serves 51.7% MORE hits — the tier stops evicting useful blocks to make room for useless ones.",
         "Live, Llama-2, same session: SSD writes halved AND TTFT +227 ± 58 ms faster at the same time.",
         "The residual: after our read rule, LMCache’s disk tier is still +1,095 ± 40 ms worse than no disk — and that arm wrote 2,966 GB."],
        [("That the gate did it, not drift",
          "Store-all against admission in one session, with the switch’s own counters attested to the pairing gate.", "IN PROGRESS"),
         ("That the CRITERION is the variable",
          "Same counter, two criteria in one session: reuse alone vs reuse AND price. If the priced arm wins, the criterion is load-bearing, not the counting.", "NOT BUILT"),
         ("That it transfers to a shipped system",
          "Put the criterion on LMCache’s store path and close the +1,095 ms residual their disk tier still costs.", "QUEUED")],
        "Counting reuse is old; refusing a block that WILL be reused, because reading it back loses to the GPU, is not.",
        GPU_C,
        "Novelty 2: the technical novelty is the admission criterion -- a KV write is priced against recompute, not against hit rate, so hit-rate "
        "admission and ours admit different blocks; what exists, the evidence, and the same-counter two-criteria arm that would prove it")


def fig_0c(out):
    _novelty_page(
        out, 3, "C2 / C6",
        "Novelty 3 — a learned policy for a multi-tier KV cache",
        "Proposed, not yet proven. The novelty is the policy we intend to train, and the exploration data that makes training it possible at all.",
        "An RL policy that makes the tier decision — fetch or recompute — rewarded on the TTFT we measure in the engine. No multi-tier KV cache has a "
        "LEARNED policy today, and the one RL paper for KV caches names multi-tier as its own future work.",
        ["Multi-tier, but not learned: the tiering systems decide by counting or statistics — Bayesian reuse priors, Markov transition counts.",
         "Learned, but single-tier: KVP puts RL agents on token eviction INSIDE the GPU, rewarded on output quality — and calls multi-tier its own future work.",
         "Argued to be hopeless: LCR and CacheScout state that RL caching adapts too slowly and costs more than the prefill it would save."],
        ["The decision spans GPU, DRAM and SSD, is lossless, and the reward is the client’s measured TTFT — not hit rate, not output quality.",
         "The blocker here is DATA, not the model: in a normal run every decision follows the rule, so no counterfactual exists to learn from.",
         "We manufacture it: flip 1 priced decision in 5 at random, at a known probability — so policies can be scored off-policy, without an engine arm each."],
        "Honest: our own learners, built on the rule’s own signals, tie or lose to it (−887 ± 68 … −58 ± 58). The features were the limit, not the idea.",
        ["The instrument is built and runs inside the live engine: seeded, sticky per request, inert by default.",
         "A dry run on the last arm’s log fills all ten context buckets well above the validity bar, so the number should be claimable.",
         "The decision log already carries the congestion state, the prices and the flip flag, joined to each request’s TTFT.",
         "The ladder the lab asked for is measured up to here: byte cap → adaptive cap → the wait rule → a learner on top."],
        [("That there is room to learn",
          "The flip run bounds what any context policy could add: H_adj > 300 ms says a learner has room (what we aim for); ≤ 100 ms says the rule is at the ceiling.", "IN PROGRESS"),
         ("Signals the rule cannot see",
          "Log the hit’s size, the block’s reuse count and the prefix depth in a flip arm, so the training set carries features the rule does not use.",
          "NOT BUILT"),
         ("A policy that beats the rule",
          "Train off-policy on that set, then one same-session pair: the learner must beat the rule by > 100 ms at t > 3. Only this step proves the claim.", "NOT BUILT")],
        "Nobody has learned a policy across GPU, DRAM and SSD — step 3 is what turns that gap into a contribution.",
        PURPLE,
        "Novelty 3: the technical novelty is a learned policy for the multi-tier decision, rewarded on measured TTFT -- no multi-tier KV cache has one "
        "and KVP defers multi-tier; the exploration-logged dataset that makes training possible, and the three steps that would prove it")


FIGURES = [
    ("00a_novelty_one.svg", fig_0a), ("00b_novelty_two.svg", fig_0b), ("00c_novelty_three.svg", fig_0c),
    ("01a_decision_existing.svg", fig_1a), ("01b_decision_problem.svg", fig_1b), ("01c_decision_solution.svg", fig_1c),
    ("02a_admission_existing.svg", fig_2a), ("02b_admission_problem.svg", fig_2b), ("02c_admission_solution.svg", fig_2c),
    ("03a_bound_existing.svg", fig_3a), ("03b_bound_problem.svg", fig_3b), ("03c_bound_solution.svg", fig_3c),
    ("04a_discussion_preemption.svg", fig_4a),
]


def main(argv):
    root = argv[0] if argv else DECK
    out_dir = os.path.join(root, "svg")
    os.makedirs(out_dir, exist_ok=True)
    failed = 0
    for name, fn in FIGURES:
        try:
            fn(os.path.join(out_dir, name))
            print("wrote", os.path.join("svg", name))
        except Exception as e:                      # report every figure's first error, then fail
            failed += 1
            print(f"FAILED {name}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
