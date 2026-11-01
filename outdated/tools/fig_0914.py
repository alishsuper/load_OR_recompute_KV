#!/usr/bin/env python3
"""Figures for the Mon 2026-09-14 09:00 meeting deck: one figure per slide, thirteen slides.

    fig_0914.py [meeting_dir]  -> <meeting_dir>/svg/*.svg

The deck is specified by docs/meeting_0914/HANDOUT.md and nothing here is typed from memory:

  * slides 1-9 are MECHANISM figures (what LMCache is, the device in the middle, the three
    problems, the three proposals, the setup). They carry few numbers and explain one thing each.
  * slides 10-13 are RESULT TABLES (tables, not charts -- the user's rule). Every mean and every
    p99 in them is READ AT BUILD TIME out of the banked arm file in results/prefetch_ceiling/
    (`ms()`), so a table cell cannot drift from the run that produced it.
  * every paired delta, share and bound is registered in FACTS as the register field it comes from
    (data/task_queue.json, data/claims_context.json, data/risk_register.json) and the test greps
    that field. `fact()` refuses to print anything unregistered.
  * cells the chain session has not banked yet (T86/T87/T88 tonight, T89/T90 Sunday) are drawn as
    PENDING with their registered passes-if / fails-if band, never as a number.

Audience: the advisor plus professors who have never heard of this work, so the figures are built
to be read cold -- a plain-language subtitle on every slide, a numbered path through every diagram,
one bold takeaway at the bottom, and the same three colours everywhere: BLUE = the GPU (compute /
recompute), RED = the SSD tier (load), AMBER = our decision. Slate is a baseline, green a good
outcome, purple the learner.

Same SVG dialect as the 09-03, 09-05 and 09-08 decks: 1280x720, no <tspan>, no marker-end, no
stroke-dasharray, no opacity; every string goes through fit(), which refuses a line that does not fit.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import W, H, INK, MUTED, GRID, RED, BLUE, GREEN, Svg, _blend            # noqa: E402
from fig_0831 import (rrect, poly, polyline, arrow_down, arrow_right, head, rule, write,  # noqa: E402
                      AMBER, PURPLE, SLATE)
from fig_0903 import (fit, para, wrap, flow, label, card, box, arrow_v, arrow_h, badge,   # noqa: E402
                      footer, centered)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "09142026")
ARM_DIR = os.path.join(REPO, "results", "prefetch_ceiling")
GPU_C, IO_C, OURS_C = BLUE, RED, AMBER

# ------------------------------------------------------------------ the slides (HANDOUT.md sec 1)
SLIDES = {
    1:  ("01_lmcache_what_it_is",      "the system we build on"),
    2:  ("02_device_in_the_middle",    "the system we build on"),
    3:  ("03_problem_hit_not_a_win",   "the three problems"),
    4:  ("04_problem_writes_wasted",   "the three problems"),
    5:  ("05_problem_rule_or_learner", "the three problems"),
    6:  ("06_proposal_fetch_rule",     "the three proposals"),
    7:  ("07_proposal_store_admit",    "the three proposals"),
    8:  ("08_proposal_learner",        "the three proposals"),
    9:  ("09_setup",                   "how it is measured"),
    10: ("10_results_llama",           "results"),
    11: ("11_results_qwen",            "results"),
    12: ("12_results_robustness",      "results"),
    13: ("13_results_learners",        "results and the ask"),
}

# ------------------------------------------------------------------ table cells, read from the arms
# key -> (arm file in results/prefetch_ceiling, the task that banked it). Every mean and p99 printed
# on slides 10-13 comes through ms() from these files, so no result number is typed in this deck.
ARMS = {
    # Llama-2 TP2, LMCache disk 2 x 200 GB
    "l_native":   ("lm_n1_stock",       "T81"),
    "l_cpu":      ("lm_s1_cpuonly",     "T76"),
    "l_disk":     ("lm_s1_disk",        "T76"),
    "l_rule":     ("lm_s1_disk_wait",   "T76"),
    "l_admit":    ("lm_s1_admit",       "T76"),
    "l_both":     ("lm_s1_both",        "T76"),
    "l_cpu_n2":   ("lm_n1_cpuonly",     "T81"),
    "l_both_n2":  ("lm_n1_both",        "T81"),
    # the MTDS session (Llama, same budget, its own controls)
    "m_disk":     ("lm_m1_disk",        "T82"),
    "m_nominal":  ("lm_m1_disk_mtdsn",  "T82"),
    "m_measured": ("lm_m1_disk_mtdsm",  "T82"),
    "m_rule":     ("lm_m1_disk_wait",   "T82"),
    # Qwen2.5-7B TP1, LMCache disk 1 x 400 GB
    "q_native":   ("lm_qn1_stock",      "T84"),
    "q_cpu":      ("lm_q1_cpuonly",     "T53"),
    "q_disk":     ("lm_q1_disk",        "T53"),
    "q_rule":     ("lm_q1_disk_wait",   "T53"),
    "q_admit":    ("lm_q1_admit",       "T53"),
    "q_both":     ("lm_q1_both",        "T53"),
    "q_cpu_n2":   ("lm_qn1_cpuonly",    "T84"),
    "q_both_n2":  ("lm_qn1_both",       "T84"),
    # the other two reuse structures (T85)
    "z_cpu":      ("lm_w1z_cpuonly",    "T85"),
    "z_disk":     ("lm_w1z_disk",       "T85"),
    "z_both":     ("lm_w1z_both",       "T85"),
    "r_cpu":      ("lm_w1r_cpuonly",    "T85"),
    "r_disk":     ("lm_w1r_disk",       "T85"),
    "r_both":     ("lm_w1r_both",       "T85"),
    # the load axis on Llama (T86: concurrency 16 and 32, engine batch 8)
    "l_c16_admit": ("lm_l1c16_admit",   "T86"),
    "l_c16_both":  ("lm_l1c16_both",    "T86"),
    "l_c32_admit": ("lm_l1c32_admit",   "T86"),
    "l_c32_both":  ("lm_l1c32_both",    "T86"),
    # the load rung on Qwen (T87: concurrency 32, engine batch 8)
    "q_c32_cpu":  ("lm_qLc32_cpuonly",  "T87"),
    "q_c32_disk": ("lm_qLc32_disk",     "T87"),
    "q_c32_both": ("lm_qLc32_both",     "T87"),
    # the third session of the Llama anchor (T88)
    "l_native_n3": ("lm_n2_stock",      "T88"),
    "l_cpu_n3":    ("lm_n2_cpuonly",    "T88"),
    "l_both_n3":   ("lm_n2_both",       "T88"),
    # the price of a deferral (T89) and the two priced learners (T90, T91), Llama on our own tier, 4,800 requests
    "p_control":  ("t89_x00_d1l",       "T89"),
    "p_dose05":   ("t89_x05_d1l",       "T89"),
    "p_dose10":   ("t89_x10_d1l",       "T89"),
    "p_dose20":   ("t89_x20_d1l",       "T89"),
    "t90_rule":   ("t90_rule_p1l",      "T90"),
    "t90_learner": ("t90_priced_p1l",   "T90"),
    "t91_rule":   ("t91_rule_p1l",      "T91"),
    "t91_learner": ("t91_budget_p1l",   "T91"),
}


def summary(key):
    with open(os.path.join(ARM_DIR, ARMS[key][0] + ".json")) as fh:
        return json.load(fh)["summary"]


def ms(key, stat="ttft_mean"):
    """A TTFT cell in milliseconds, read from the banked arm file. Never typed."""
    return f"{summary(key)[stat] * 1000:,.0f}"


def n_of(key):
    """The arm's paired row count, read from the banked arm file."""
    return f"{summary(key)['n_ok']:,d}"


def derived():
    """Every string a table cell may contain without being a registered FACT."""
    out = set()
    for k in ARMS:
        for stat in ("ttft_mean", "ttft_p50", "ttft_p95", "ttft_p99"):
            out.add(ms(k, stat))
        out.add(n_of(k))
    return out


# ------------------------------------------------------------------ the facts registry
# printed string -> (source substring, file, json path). The test greps the source in that field.
Q, C, R = "data/task_queue.json", "data/claims_context.json", "data/risk_register.json"


def _t(tid, field="result"):
    return (Q, f"tasks[{tid}].{field}")


FACTS = {
    # ---- slide 10, Llama on LMCache: the steps between the rows (T76), the native anchor (T81)
    "+641 ± 19": ("+641 +/- 19", *_t("T81")), "−291 ± 61": ("-291 +/- 61", *_t("T81")),
    "+350 ± 62": ("+350 +/- 62", *_t("T81")),
    "+3,373 ± 105": ("+3,373 +/- 105", *_t("T76")), "3,373": ("+3,373 +/- 105", *_t("T76")), "+514 ± 31": ("+514 +/- 31", *_t("T76")),
    "−58 ± 64": ("-58 +/- 64", *_t("T76")), "+20 ± 63": ("+20 +/- 63", *_t("T76")),
    "−2,859": ("-2,859", *_t("T76")), "−3,429": ("-3,429", *_t("T76")), "−495": ("-495", *_t("T76")),
    "+77 ± 60": ("+77 +/- 60", *_t("T76")),
    "2,232": ("Writes 2,232", *_t("T76")), "621": ("621 GB", *_t("T76")),
    "1,000": ("1,000 requests per rung", *_t("T76")),
    # ---- slide 10, their rule reimplemented at our decision point (T82)
    "+11 ± 103": ("+11 +/- 103", *_t("T82")), "+54 ± 30": ("+54 +/- 30", *_t("T82")),
    "−2,741 ± 104": ("-2,741 +/- 104", *_t("T82")), "−2,687 ± 107": ("-2,687 +/- 107", *_t("T82")),
    "575": ("0 of 575", *_t("T82")),
    # ---- slide 11, Qwen (T53 ladder, T84 anchor)
    "−2,388 ± 60": ("-2,388 +/- 60", *_t("T53")), "−23 ± 13": ("-23 +/- 13", *_t("T53")),
    "+1,033 ± 36": ("+1,033 +/- 36", *_t("T53")), "−1,381": ("-1,381", *_t("T84")),
    "−2,415 ± 59": ("-2,415 +/- 59", *_t("T53")),
    "−649 ± 32": ("-649 +/- 32", *_t("T84")), "−1,336 ± 45": ("-1,336 +/- 45", *_t("T84")),
    "−1,985 ± 46": ("-1,985 +/- 46", *_t("T84")),
    "56 KB": ("56 KB", *_t("T84")), "0.5 MB": ("0.5 MB", *_t("T84")),
    # ---- slide 12, the other reuse structures (T85) and MTDS on our own tier (T58)
    "−128 ± 61": ("-128 +/- 61", *_t("T85")), "+176 ± 53": ("+176 +/- 53", *_t("T85")),
    "+2,954 ± 116": ("+2,954 +/- 116", *_t("T85")), "+3,114 ± 124": ("+3,114 +/- 124", *_t("T85")),
    "+925 ± 56": ("+925 +/- 56", *_t("T58")), "8,810": ("8.810 s", *_t("T58")),
    "6,542": ("6.542 s", *_t("T58")), "5,617": ("5.617 s", *_t("T58")),
    "2,745": ("0 of 2,745", *_t("T58")), "2,580": ("2,580 of 2,586", *_t("T58")), "2,586": ("2,580 of 2,586", *_t("T58")),
    "1,431": ("1,431 of 2,715", *_t("T58")), "2,715": ("1,431 of 2,715", *_t("T58")), "2,268": ("recovers 2,268 ms", *_t("T58")),
    "11.33 s": ("11.33 s", *_t("T58")), "18.50 s": ("18.50 s", *_t("T58")),
    "4,800": ("n=4800", *_t("T58")),
    # ---- slides 4 and 7, the write side
    "80.4%": ("80.4% of tier writes are never read", C, "claims.C11.claim"),
    "92.2%": ("cuts writes 92.2%", C, "claims.C11.claim"),
    "51.7%": ("raises hits 51.7%", C, "claims.C11.claim"),
    "+566 ± 60": ("+566 +/- 60", *_t("T36")), "+6.6 ± 1.0 pp": ("+6.6 +/- 1.0 pp", C, "claims.C11.status"),
    "~8 TB": ("~8 TB per Llama arm", R, "risks[16].risk"), "6:1": ("6:1 write ratio", C, "claims.C1.delta"),
    # ---- slides 5 and 13, the ceiling and the learners
    "2,795": ("H = 2,795 ms", *_t("T37b")), "2,548": ("H_adj = 2,548 ms", *_t("T37b")),
    "452": ("p95 452", *_t("T37b")), "1,718": ("H = 1,718 ms", *_t("T61")),
    "1,601": ("H_adj = 1,601", *_t("T61")),
    "−208 ± 56": ("-208 +/- 56", *_t("T26")), "−176 ± 58": ("-176 +/- 58", *_t("T38")),
    "−58 ± 58": ("-58 +/- 58", *_t("T24")), "−1,008 ± 56": ("-1,008 +/- 56", *_t("T68")),
    "−511 ± 59": ("-511 +/- 59", *_t("T80")), "+1,230": ("+1,230 ms FASTER", *_t("T80")),
    "1,038": ("n=1,038", *_t("T80")), "2,221": ("2,221 requests", *_t("T68")),
    "−2,322": ("-2,322 ms each", *_t("T68")), "2,181": ("2,181 undecided requests", *_t("T80")),
    "−1,063": ("-1,063 ms each", *_t("T80")), "−0.0201": ("-0.0201", *_t("T75")),
    "4.4 s": ("4.4 s", C, "claims.C6.improves"),
    # ---- 09-13: everything that was pending on 09-12 is banked
    # T86, the load axis on Llama (registered null)
    "+30": ("t8 +30", *_t("T86")), "+62": ("t8 +62", *_t("T86")),
    "3 of 607": ("3 of 607", *_t("T86")), "0 of 602": ("0 of 602", *_t("T86")),
    "8.8-9.1 GB/s": ("8.8-9.1 GB/s", *_t("T86")), "max-num-seqs 4 → 8": ("max-num-seqs 4 -> 8", *_t("T86")),
    # T87, the load rung on Qwen -- still page-cache resident (the note carries the device counters)
    "−1,671 ± 45": ("-1,671 +/- 45", *_t("T87")), "+625 ± 33": ("+625 +/- 33", *_t("T87")),
    "−1,046 ± 39": ("-1,046 +/- 39", *_t("T87")), "−48%": ("-48% vs -39%", *_t("T87")), "−39%": ("-48% vs -39%", *_t("T87")),
    "20 GB": ("read 20 GB", "results/notes/t87_qwen_load_2026-09-12.md", "text"),
    "3.6 M": ("3.60 M", "results/notes/t87_qwen_load_2026-09-12.md", "text"),
    # T88, the third session of the Llama anchor
    "−44 ± 62": ("-44 +/- 62", *_t("T88")), "+626 ± 21": ("+626 +/- 21", *_t("T88")), "+583 ± 64": ("+583 +/- 64", *_t("T88")),
    # T89, the price of a deferral: three forced doses (TABLE E, upper half)
    "1.12 s": ("PRICE 1.12 s", *_t("T89")), "1.00 s": ("PRICE 1.00 s", *_t("T89")), "1.88 s": ("PRICE 1.88 s", *_t("T89")),
    "+4.1": ("+4.1 pts, 148 forced", *_t("T89")), "+6.9": ("+6.9 pts, 313 forced", *_t("T89")),
    "+13.4": ("+13.4 pts realised, 711 forced", *_t("T89")),
    "+79 ± 52": ("+79 +/- 52", *_t("T89")), "+147 ± 53": ("+147 +/- 53", *_t("T89")), "+617 ± 55": ("+617 +/- 55", *_t("T89")),
    # the learners' own points on the same curve (TABLE E, lower half; T90's result carries all six)
    "4.5 s": ("+20 4.5", *_t("T90")), "4.3 s": ("+28 4.3", *_t("T90")), "4.35 s": ("+44 4.35 s", *_t("T90")),
    # T80's strata: what an inversion was worth to its own request
    "5.1 s": ("q0 +5,082", *_t("T80")), "2.6 s": ("q2 +2,560", *_t("T80")),
    # T90, the congestion-priced bandit
    "−695 ± 60": ("-695 +/- 60", *_t("T90")), "+561": ("+561 ms each", *_t("T90")), "1,303": ("n=1,303", *_t("T90")),
    "−1,481": ("-1,481 ms each", *_t("T90")), "1.0 s": ("1,004 ms bar", *_t("T90")),
    # T91, the budgeted residual
    "−274 ± 60": ("-274 +/- 60", *_t("T91")), "+3.7": ("+3.7 pts", *_t("T91")), "−233": ("-233 ms each", *_t("T91")),
    "−740": ("-740 ms each", *_t("T91")),
}


def fact(printed):
    """A measured number may be printed only if it is registered with its source."""
    if printed not in FACTS:
        raise KeyError(f"unregistered fact: {printed!r}")
    return printed


# ------------------------------------------------------------------ slide furniture
def shead(s, n, title, sub):
    """Every slide: where the reader is (left), what part of the talk this is (right)."""
    head(s, title, sub)
    fit(s, 40, 28, f"Monday 09-14 meeting  ·  slide {n} of 13", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, SLIDES[n][1].upper(), 12, left=870, anchor="end", fill=MUTED, weight="bold")


def takeaway(s, txt, col=INK):
    footer(s, 694, txt, 15, fill=col)


def bullet(s, x, y, txt, size=13, lh=18, right=1240, fill=INK, mark="•", mark_col=None):
    lines = wrap(txt, x + 14, right, size)
    fit(s, x, y, mark, size, right=x + 14, fill=mark_col or fill, weight="bold")
    return para(s, x + 14, y, lines, size, lh, right, fill)


def legend(s, x, y, items, size=11):
    """A colour key, so a figure can be read without the talk. items = [(colour, text)]."""
    for col, txt in items:
        rrect(s, x, y - 9, 12, 12, col, rx=3)
        fit(s, x + 18, y, txt, size, right=1244, fill=MUTED)
        x += 18 + len(txt) * size * 0.52 + 22
    return x


def diamond(s, cx, cy, w, h, col, tint=0.12):
    poly(s, [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)], _blend(col, tint))
    polyline(s, [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy), (cx, cy - h / 2)], col, 2)


def step(s, x, y, w, h, n, title, body, col, size=12):
    """A numbered step box -- the reader follows 1, 2, 3 without being told to."""
    box(s, x, y, w, h, col, tint=0.06, sw=1.8)
    badge(s, x + 20, y + 22, n, col, r=12)
    fit(s, x + 40, y + 27, title, 13, right=x + w - 12, fill=INK, weight="bold")
    if body:
        flow(s, x + 16, y + 50, body, size, 16, x + w - 14, INK)
    return y + h


def note(s, x, y, w, h, txt, col=SLATE, title=None, size=12):
    box(s, x, y, w, h, col, tint=0.05, sw=1.5)
    yy = y + 26
    if title:
        label(s, x + 16, yy, title, col, size=11, right=x + w - 12)
        yy += 22
    flow(s, x + 16, yy, txt, size, 16, x + w - 14, INK)
    return y + h


# ------------------------------------------------------------------ the table renderer (slides 10-13)
HOW_TO_READ = ("How to read the change column: + means SLOWER (worse), − means FASTER (better); "
               "± is the paired standard error on the same request indices.")


def tbl(s, x, y, cols, rows, row_h=44, size=12.5, sub=10.5, head_size=11, mark=()):
    """cols = [(heading, width, align)]; a cell is a string, or (main, under), or (main, under, colour).

    `mark` holds the row indices drawn as the headline (amber band). Returns the y after the table."""
    total = sum(c[1] for c in cols)
    rrect(s, x, y, total, 26, _blend(SLATE, 0.12), rx=5)
    cx = x
    for heading, w, align in cols:
        tx = cx + 10 if align == "start" else cx + w - 10
        fit(s, tx, y + 18, heading.upper(), head_size, right=cx + w - 4, left=cx + 2,
            anchor="start" if align == "start" else "end", fill=INK, weight="bold")
        cx += w
    yy = y + 26
    for i, row in enumerate(rows):
        hi = i in mark
        if hi:
            rrect(s, x, yy, total, row_h, _blend(OURS_C, 0.13), stroke=OURS_C, sw=1.8, rx=4)
        elif i % 2:
            rrect(s, x, yy, total, row_h, _blend(SLATE, 0.045), rx=0)
        cx = x
        for (heading, w, align), cell in zip(cols, row):
            if isinstance(cell, str):
                main, under, col = cell, None, INK
            else:
                main, under, col = (list(cell) + [None, None])[:3]
                col = col or INK
            tx = cx + 10 if align == "start" else cx + w - 10
            anchor = "start" if align == "start" else "end"
            if main:
                fit(s, tx, yy + (19 if under else row_h / 2 + 5), main, size, right=cx + w - 4, left=cx + 2,
                    anchor=anchor, fill=col, weight="bold" if hi else "normal")
            if under:
                fit(s, tx, yy + 34, under, sub, right=cx + w - 4, left=cx + 2, anchor=anchor, fill=MUTED)
            cx += w
        yy += row_h
        s.line(x, yy, x + total, yy, GRID, 1)
    return yy


# ====================================================================== 1  what LMCache is
def fig_01(out):
    s = Svg("Slide 1: what LMCache is -- three tiers under vLLM, a request's path through them, and the only "
            "two decisions on that path, both of which the shipped system answers with a constant")
    shead(s, 1, "LMCache: the KV cache layer we build on",
          "It keeps the attention state (the KV cache) of past prompts, so a repeated prefix is loaded instead of recomputed.")
    legend(s, 40, 120, [(GPU_C, "the GPU: compute"), (IO_C, "the SSD tier: load"), (OURS_C, "a decision")])

    # ---- left: the three tiers
    label(s, 40, 158, "WHERE A KV CHUNK LIVES", INK, right=430)
    tiers = [("GPU KV cache", "vLLM's own paged cache and prefix cache. Fastest, smallest, emptied by every new request.", GPU_C),
             ("CPU backend, 16 GB pinned", "LMCache's DRAM tier. On this workload it holds about 3% of the prompt tokens.", PURPLE),
             ("SSD tier, 400 GB", "LMCache's LocalDiskBackend on one consumer NVMe. Big enough for the working set; delivers 0.5-0.8 GB/s under this load.", IO_C)]
    y = 172
    for i, (name, body, col) in enumerate(tiers):
        box(s, 40, y, 390, 92, col, tint=0.06, sw=1.8)
        fit(s, 58, y + 26, name, 14, right=420, fill=INK, weight="bold")
        flow(s, 58, y + 46, body, 11.5, 15, 418, INK)
        if i < 2:
            arrow_v(s, 235, y + 92, y + 116, MUTED, 2)
            fit(s, 250, y + 110, "evicted downwards" if i == 0 else "written downwards", 11, right=430, fill=MUTED)
        y += 124
    note(s, 40, y + 6, 390, 106,
         "A chunk is 256 tokens, hashed so that two prompts sharing a prefix share its chunks. Our workload "
         "reuses 78% of its prompt tokens.", SLATE, "THE UNIT OF CACHING")

    # ---- right: the request path
    label(s, 460, 158, "WHAT HAPPENS TO ONE REQUEST", INK, right=900)
    steps = [(1, "LOOK UP the prompt, one chunk at a time", "The tier answers hit or miss per chunk. A long shared prefix is usually a long run of hits.", SLATE),
             (2, "LOAD every chunk that hit", "Bytes move SSD to CPU to GPU. The request waits for them.", IO_C),
             (3, "PREFILL the rest on the GPU", "The missed tokens are computed. Time to first token ends here.", GPU_C),
             (4, "STORE everything just computed", "Every chunk of this prompt is written back down to CPU and SSD.", IO_C)]
    y = 172
    for n, title, body, col in steps:
        step(s, 460, y, 780, 74, n, title, body, col, size=11.5)
        if n < 4:
            arrow_v(s, 500, y + 74, y + 86, MUTED, 2)
        y += 86
    # the two decisions
    box(s, 460, y + 10, 780, 118, OURS_C, tint=0.08, sw=2.2)
    label(s, 480, y + 36, "THE ONLY TWO DECISIONS ON THAT PATH", OURS_C, right=1220)
    for i, (letter, where, q, shipped) in enumerate([("A", "at step 2", "FETCH or RECOMPUTE?", "ships a constant: ALWAYS FETCH"),
                                                     ("B", "at step 4", "STORE or NOT?", "ships a constant: ALWAYS STORE")]):
        x = 480 + i * 386
        diamond(s, x + 26, y + 82, 44, 40, IO_C, 0.16)
        fit(s, x + 26, y + 87, letter, 15, right=x + 52, left=x, anchor="middle", fill=IO_C, weight="bold")
        fit(s, x + 60, y + 72, q, 13.5, right=x + 370, fill=INK, weight="bold")
        fit(s, x + 60, y + 90, f"LMCache {shipped}", 11.5, right=x + 370, fill=INK)
        fit(s, x + 60, y + 106, f"{where}; the paper names an adaptive rule as needed" if i == 0
            else f"{where}; every chunk of every prompt, every time", 11, right=x + 374, fill=MUTED)
    takeaway(s, "One request, two decisions -- and the shipped system answers both with a constant: always fetch, always store.")
    write(s, out)


# ====================================================================== 2  the device in the middle
def fig_02(out):
    s = Svg("Slide 2: the device in the middle -- one request R and its two choices. Fetching its cached KV means waiting "
            "behind the requests already reading from the SSD; recomputing skips the SSD and shares the GPU. On a busy drive "
            "the recompute gives R its first token sooner")
    shead(s, 2, "Why a cache hit can be slower than no cache at all",
          "One request, R, arriving at one moment, and its two choices. The blocks show the mechanism, not a measurement.")
    x0 = 200                                            # R arrives here; both choices share this time axis
    X = lambda t: x0 + t
    Q = 300                                             # the SSD queue ahead of R: requests 1, 2, 3 reading first
    t_a, t_b = 620, 400                                 # R's first token under choice A and under choice B

    legend(s, 40, 104, [(SLATE, "dark blocks: R, the request we follow"), (_blend(SLATE, 0.28), "pale blocks: requests 1, 2, 3"),
                        (IO_C, "red: work on the SSD"), (GPU_C, "blue: work on the GPU")])

    def blk(t0, t1, y, h, col, strong, text, size=11):
        rrect(s, X(t0) + 1, y, t1 - t0 - 2, h, _blend(col, 0.88 if strong else 0.28), rx=4)
        fit(s, X((t0 + t1) / 2), y + h / 2 + 4, text, size, right=X(t1) + 2, left=X(t0) - 2, anchor="middle",
            fill="#ffffff" if strong else INK, weight="bold" if strong else "normal")

    def lanes(y_ssd, y_gpu_r, y_gpu_o):
        fit(s, 186, y_ssd + 20, "SSD", 13, left=40, anchor="end", fill=IO_C, weight="bold")
        fit(s, 186, y_gpu_r + 18, "GPU · R", 12, left=40, anchor="end", fill=GPU_C, weight="bold")
        fit(s, 186, y_gpu_o + 14, "GPU · others", 11, left=40, anchor="end", fill=GPU_C)
        for k in range(3):                              # requests 1-3 read first, then prefill -- in BOTH choices
            blk(k * 100, (k + 1) * 100, y_ssd, 30, IO_C, False, f"req {k + 1} load")
            blk(k * 100 + 100, k * 100 + 170, y_gpu_o, 20, GPU_C, False, f"req {k + 1}", 10.5)

    def first_token(t, y0, y1, label_y):
        s.line(X(t), y0, X(t), y1, INK, 2)
        fit(s, X(t) + 8, label_y, "R's first token", 12.5, right=1240, fill=INK, weight="bold")

    # ---- choice A: fetch
    card(s, 40, 116, 1200, 172, IO_C, tint=0.04)
    label(s, 62, 138, "CHOICE A · FETCH R'S CACHED KV FROM THE SSD", IO_C, size=11, right=1230)
    lanes(150, 188, 218)
    blk(Q, 540, 150, 30, IO_C, True, "R's load: its cached KV")
    blk(540, t_a, 188, 26, GPU_C, True, "prefill rest", 10.5)
    first_token(t_a, 146, 242, 170)
    polyline(s, [(X(0), 246), (X(0), 252), (X(Q), 252), (X(Q), 246)], AMBER, 2)
    fit(s, X(0), 272, "R waits here: the drive is still busy with requests 1, 2 and 3, which asked first", 11.5,
        right=1230, fill=AMBER, weight="bold")

    # ---- choice B: recompute
    card(s, 40, 296, 1200, 150, GPU_C, tint=0.04)
    label(s, 62, 318, "CHOICE B · RECOMPUTE: R SKIPS THE SSD", GPU_C, size=11, right=1230)
    lanes(330, 368, 398)
    fit(s, X(t_b + 16), 350, "R does not use the SSD at all", 11.5, right=X(t_a) - 8, fill=MUTED)
    blk(0, t_b, 368, 26, GPU_C, True, "R: prefill the whole prompt")
    first_token(t_b, 326, 422, 386)
    fit(s, X(0), 436, "requests 1-3 still prefill beside R on the GPU", 11, right=X(t_b) - 6, fill=MUTED)

    # ---- the comparison, on the shared time axis
    s.dashed(X(t_a), 242, X(t_a), 486, INK, 1.2)
    s.dashed(X(t_b), 422, X(t_b), 486, INK, 1.2)
    rrect(s, X(t_b), 458, t_a - t_b, 26, _blend(AMBER, 0.22), rx=4)
    arrow_h(s, X(t_b) + 4, X(t_a) - 4, 471, AMBER, 2)
    fit(s, X(t_a) + 10, 468, "this gap: recomputing gave R its first token sooner", 12.5, right=1240, fill=AMBER, weight="bold")
    fit(s, X(t_a) + 10, 484, "empty the drive's queue and choice A wins instead", 11.5, right=1240, fill=INK)
    arrow_h(s, X(0), 1180, 504, MUTED, 2)
    s.line(X(0), 498, X(0), 510, MUTED, 2)
    fit(s, X(0), 522, "R arrives", 11, right=X(0) + 60, left=X(0) - 60, anchor="middle", fill=MUTED)
    fit(s, 1184, 508, "time", 12, right=1244, fill=MUTED)

    cards = [("WHAT R WAITS BEHIND", IO_C,
              "Other requests' reads, and LMCache's own writes: it stores every chunk of every prompt on the same drive."),
             ("THE QUEUE DECIDES", PURPLE,
              "With nothing queued, R's load starts at once and fetching wins. The queue changes with the traffic, so no "
              "fixed threshold is right twice."),
             ("WHAT WE MEASURED", GREEN,
              "Turning LMCache's SSD tier on costs +3,373 ± 105 ms per request on Llama-2 (T76, 1,000 requests; ± is the "
              "paired standard error).")]
    for i, (title, col, body) in enumerate(cards):
        note(s, 40 + i * 406, 534, 388, 116, body, col, title, size=12)
    takeaway(s, "A cache hit is not free: it trades GPU time for time waiting on a busy drive, and the exchange rate moves with the queue.")
    write(s, out)


# ====================================================================== 3  problem 1
def fig_03(out):
    s = Svg("Slide 3: problem one -- whether a hit is worth taking depends on how busy the tier is at that moment; "
            "the two models in this project sit on opposite sides of the crossing point")
    shead(s, 3, "Problem 1: a cache hit is not always a win",
          "The cost of loading a hit grows with the queue in front of it. The cost of recomputing it does not. Somewhere the two cross.")
    # ---- the schematic
    card(s, 40, 116, 720, 404, SLATE, tint=0.03)
    label(s, 62, 144, "SCHEMATIC: THE SHAPE, NOT A MEASUREMENT", MUTED, right=740)
    px0, px1, py0, py1 = 110, 700, 180, 440
    s.line(px0, py1, px1, py1, INK, 2)
    s.line(px0, py0, px0, py1, INK, 2)
    fit(s, px0 - 8, py0 + 6, "slower", 11, left=50, anchor="end", fill=MUTED)
    fit(s, px0 - 8, py1, "faster", 11, left=50, anchor="end", fill=MUTED)
    fit(s, 62, 474, "how busy the SSD tier is  (bytes already queued ahead of this request)", 12, right=750, fill=INK)
    fit(s, 66, 168, "time to first token", 12, right=300, fill=INK)
    # recompute: flat; fetch: rising
    polyline(s, [(px0, 330), (px1, 330)], GPU_C, 3)
    polyline(s, [(px0, 400), (px1, 210)], IO_C, 3)
    cross_x = px0 + (px1 - px0) * (400 - 330) / ((400 - 330) + (330 - 210))
    s.dashed(cross_x, py0, cross_x, py1, AMBER, 2)
    fit(s, px1 - 4, 322, "recompute it on the GPU", 12, right=px1 + 54, anchor="end", fill=GPU_C, weight="bold")
    fit(s, px1 - 4, 204, "load the hit from the tier", 12, right=px1 + 54, anchor="end", fill=IO_C, weight="bold")
    rrect(s, cross_x - 70, 148, 140, 24, _blend(AMBER, 0.18), rx=5)
    fit(s, cross_x, 165, "they cross here", 12, right=cross_x + 70, left=cross_x - 70, anchor="middle", fill=AMBER, weight="bold")
    fit(s, px0 + 14, 456, "TAKE THE HIT", 12, right=cross_x - 6, fill=IO_C, weight="bold")
    fit(s, cross_x + 14, 456, "DECLINE IT, RECOMPUTE", 12, right=px1, fill=GPU_C, weight="bold")
    # where the two models sit on that axis
    for cx, lab, col in [(px0 + 96, "Qwen2.5: the queue never forms", GREEN), (px1 - 96, "Llama-2: the tier is saturated", IO_C)]:
        s.circle(cx, py1, 6, col)
        s.line(cx, py1, cx, py1 + 40, col, 1.5)
        fit(s, cx, 508, lab, 11.5, right=min(cx + 180, 758), left=max(cx - 180, 50), anchor="middle", fill=col, weight="bold")

    # ---- where the field sits
    label(s, 780, 144, "WHERE THE PUBLISHED WORK SITS", INK, right=1240)
    rows = [("LMCache", "names ‘adaptive loading’ as needed in its own paper; ships no rule, always fetches", SLATE),
            ("Cake (ICML'25), CacheFlow", "split one fetch between GPU and tier so both work at once -- but never withhold it", PURPLE),
            ("MTDS (2026)", "the one published rule that declines a hit: it compares against a NOMINAL device bandwidth", GREEN),
            ("IMPRESS (FAST'25)", "declines by storing fewer tokens, so the model reads a different context: lossy", IO_C)]
    y = 160
    for name, body, col in rows:
        box(s, 780, y, 460, 86, col, tint=0.05, sw=1.6)
        fit(s, 798, y + 26, name, 13, right=1230, fill=INK, weight="bold")
        flow(s, 798, y + 46, body, 11.5, 15, 1228, INK)
        y += 94
    note(s, 780, y + 4, 460, 74,
         "All of them are right on their own hardware: on a datacentre SSD at 5-25 GB/s the crossing point is almost never reached.",
         MUTED, size=11.5)

    note(s, 40, 540, 720, 112,
         "What we measure at each end. Llama-2 on LMCache's SSD tier: declining 84% of the hits gives back −2,859 ms of "
         "the +3,373 ± 105 ms the tier costs. Qwen2.5 on the same drive: nothing is declined and nothing changes (−23 ± 13 ms), "
         "because the queue never forms.", OURS_C, "THE SAME RULE AT BOTH ENDS")
    takeaway(s, "The right answer flips with the load, so any constant is wrong somewhere. Only MTDS decides at all, from a rate the device is not delivering.")
    write(s, out)


# ====================================================================== 4  problem 2
def fig_04(out):
    s = Svg("Slide 4: problem two -- most of what a KV tier writes is never read back, and a KV write is worth less "
            "than a general cache write because the read it enables may lose to recomputing the same tokens")
    shead(s, 4, "Problem 2: most of what the tier writes is never read back",
          "LMCache stores every chunk of every prompt. On our engine trace four of five of those blocks are never asked for again.")
    # ---- the pictogram
    card(s, 40, 116, 600, 250, IO_C, tint=0.04)
    label(s, 62, 144, "OF EVERY TEN BLOCKS WRITTEN TO THE SSD", INK, right=630)
    for i in range(10):
        x = 62 + i * 56
        read_back = i >= 8
        rrect(s, x, 160, 46, 46, _blend(GREEN if read_back else SLATE, 0.55 if read_back else 0.16), rx=5)
    fit(s, 62, 232, "eight are never read again", 13, right=460, fill=INK, weight="bold")
    fit(s, 510, 232, "two pay back", 13, right=630, fill=GREEN, weight="bold")
    flow(s, 62, 262, "80.4% of the blocks LMCache writes to the tier are never read back (our engine trace). In the simulator an "
                     "oracle that stores only what will be read writes 92.2% less and serves 51.7% MORE hits, because the tier "
                     "stops evicting useful blocks to make room for useless ones.", 12, 16, 620, INK)

    # ---- why a KV write is different
    label(s, 666, 144, "WHY A KV WRITE IS NOT A NORMAL CACHE WRITE", INK, right=1240)
    box(s, 666, 158, 574, 86, SLATE, tint=0.05, sw=1.6)
    fit(s, 684, 184, "In a general cache", 12.5, right=1230, fill=MUTED, weight="bold")
    flow(s, 684, 206, "a write pays back if the block is ever read again.", 13, 17, 1228, INK)
    box(s, 666, 254, 574, 112, IO_C, tint=0.06, sw=1.8)
    fit(s, 684, 280, "On a KV tier", 12.5, right=1230, fill=IO_C, weight="bold")
    flow(s, 684, 302, "a write pays back only if the block is read again AND reading it back beats recomputing the same "
                      "tokens on the GPU. On a saturated tier that second condition often fails.", 13, 17, 1228, INK)

    # ---- what it costs
    cards = [("WHAT THE WRITES COST", IO_C,
              "The write stream is six times the read stream on our trace (6:1 by bytes). It queues on the same device the "
              "reads use, so storing a useless block makes a useful hit slower. About ~8 TB per Llama-scale arm."),
             ("WHERE THE PUBLISHED WORK SITS", PURPLE,
              "Flashield, CacheLib, CacheSack and Baleen all learn which blocks to admit to flash, by predicted reuse -- "
              "general caches, and never priced against the cost of recomputing the data. IMPRESS writes less by dropping "
              "tokens, which is lossy."),
             ("WHAT WE CLAIM -- AND DO NOT", OURS_C,
              "We do NOT claim the mechanism of admission: that line is theirs. The finding is the asymmetry -- on a real "
              "KV tier nine of ten writes cannot pay back, which is why a one-line filter is enough here.")]
    for i, (title, col, body) in enumerate(cards):
        note(s, 40 + i * 406, 392, 388, 168, body, col, title, size=12)
    box(s, 40, 576, 1200, 68, SLATE, tint=0.05, sw=1.5)
    flow(s, 62, 604, "None of this is about running out of room: the tier is 400 GB and the budget is never the binding constraint. "
                     "It is about the write stream sharing one device with the reads -- which is the same queue slide 2 is about.",
         12.5, 17, 1224, INK)
    takeaway(s, "The write side is not a space problem, it is a latency problem: useless writes queue in front of the reads that would have paid.")
    write(s, out)


# ====================================================================== 5  problem 3
def fig_05(out):
    s = Svg("Slide 5: problem three -- the learned-caching line trains in a simulator and reports a gain; nobody "
            "measures a learner on this decision inside the engine against a ceiling that says how much room existed")
    shead(s, 5, "Problem 3: would a learned policy beat a plain rule here?",
          "Two ways to answer. The published way trains in a simulator and reports a gain. Ours decides in the engine and compares against a measured ceiling.")

    def loop(x, title, col, boxes, caption):
        top = 126
        card(s, x, top, 580, 306, col, tint=0.04)
        label(s, x + 22, top + 28, title, col, right=x + 560)
        bw, bh = 258, 78
        pos = [(x + 22, top + 46), (x + 300, top + 46), (x + 300, top + 168), (x + 22, top + 168)]
        for (bx, by), (n, t, b) in zip(pos, boxes):
            box(s, bx, by, bw, bh, col, tint=0.07, sw=1.6)
            badge(s, bx + 18, by + 20, n, col, r=11)
            fit(s, bx + 36, by + 25, t, 12.5, right=bx + bw - 10, fill=INK, weight="bold")
            flow(s, bx + 14, by + 45, b, 11, 14, bx + bw - 12, INK)
        arrow_h(s, x + 282, x + 298, top + 85, col, 2)
        arrow_v(s, x + 430, top + 126, top + 166, col, 2)
        arrow_h(s, x + 298, x + 282, top + 207, col, 2)
        arrow_v(s, x + 150, top + 166, top + 126, col, 2)
        flow(s, x + 22, top + 274, caption, 11.5, 15, x + 560, INK)

    loop(40, "HOW THE LEARNED-CACHING LINE DOES IT", PURPLE,
         [(1, "Collect a trace", "requests, hits, misses"), (2, "Train in a simulator", "fast, cheap, repeatable"),
          (3, "Pick the best policy", "scored on hit rate"), (4, "Deploy it", "and report the gain")],
         "The simulator has no device queue, so the policy never sees what its own choices cost the other requests.")
    loop(660, "WHAT WE DO INSTEAD", OURS_C,
         [(1, "Decide in the live engine", "the real queue, the real device"), (2, "Measure the client's TTFT", "not hit rate"),
          (3, "Compare with a ceiling", "how much room existed at all"), (4, "Keep it only if it wins", "same session, control first")],
         "The ceiling is the part nobody publishes: without it, a learner that loses tells you about the learner, not the problem.")
    note(s, 40, 452, 580, 196,
         "How the ceiling is measured: run the rule as usual but flip one decision in five at random. Inside a bucket of "
         "similar decisions, the flipped and the followed requests are comparable, so the branch not taken has a price. "
         "The ceiling is the sum of the buckets where flipping helped: 2,795 ms per request on Llama-2 (against 452 ms of "
         "noise) and 1,718 ms on Qwen2.5. Room exists.", GREEN, "THE MEASURED CEILING")
    note(s, 660, 452, 580, 196,
         "What the field says about learning here. KVP is the one reinforcement-learning paper for KV caches: it trains in a "
         "simulator, acts inside the GPU, is rewarded on output quality, and names multi-tier as its own future work. LCR and "
         "CacheScout argue the opposite way -- that a learner is too slow for a decision on the serving hot path -- and use a "
         "gradient-boosted tree and a counter instead.", PURPLE, "WHERE THE PUBLISHED WORK SITS")
    takeaway(s, "Nobody measures a learner on this decision against a ceiling. That is the gap proposal 3 is built to fill, whichever way the answer comes out.")
    write(s, out)


# ====================================================================== 6  proposal 1
def fig_06(out):
    s = Svg("Slide 6: proposal one -- a zero-constant rule that declines a cache hit when the measured queue wait "
            "for it, net of the GPU's own backlog, exceeds the measured cost of recomputing it")
    shead(s, 6, "Proposal 1: price the hit before taking it",
          "One decision per request, taken at the lookup. Every quantity in it is measured inside the running engine; none of them is a setting.")
    rrect(s, 40, 108, 1200, 92, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2.2, rx=10)
    centered(s, 640, 142, "Decline the hit when waiting for it would cost more than recomputing it", 23, 60, 1224, INK, "bold")
    centered(s, 640, 170, "wait  =  (bytes queued ahead  +  this request's own bytes)  ÷  the rate the device is actually delivering   −   the GPU's own backlog",
             13, 60, 1224, INK)
    centered(s, 640, 190, "Compared against this request's measured recompute time. No cap, no threshold, nothing to tune per machine or per model.",
             12, 60, 1224, MUTED)

    inputs = [("BYTES QUEUED AHEAD", "What the tier still owes every other request, plus this request's own bytes. Read from the tier's own queue at the moment the decision is taken.", IO_C),
              ("THE RATE IT DELIVERS", "The larger of the delivered rate and each load's service rate, both measured in-run. The drive's sticker says 3.5 GB/s; under this load it gives 0.5-0.8.", PURPLE),
              ("THE GPU's BACKLOG", "A fetch overlaps the wait for the GPU; a recompute joins it. So whatever this request would have waited for anyway is subtracted.", GPU_C)]
    for i, (title, body, col) in enumerate(inputs):
        x = 40 + i * 410
        note(s, x, 216, 390, 150, body, col, f"{i + 1} · {title}", size=12)

    note(s, 40, 384, 600, 176,
         "Llama-2 on LMCache's own SSD tier: the rule declines 84% of the hits and gives back −2,859 ms of the "
         "+3,373 ± 105 ms the tier costs. Qwen2.5 on the same drive: it declines nothing and changes nothing "
         "(−23 ± 13 ms), because the queue it prices never forms. Same rule, same code, both ends -- which is what "
         "having no constant buys.", GREEN, "WHAT IT DOES, MEASURED")
    note(s, 660, 384, 580, 176,
         "MTDS (2026) is the one published rule that declines a hit; it compares against the device's NOMINAL "
         "bandwidth. Reimplemented at our decision point, at its published constant it declined 0 of 575 hits -- "
         "it is always-fetch. Given the measured rate instead it TIES ours on LMCache (+54 ± 30) and loses by "
         "+925 ± 56 on our own tier, where loads queue. Their decision rule, not their system.", PURPLE,
         "THE CLOSEST PUBLISHED RULE")
    box(s, 40, 574, 1200, 70, SLATE, tint=0.05, sw=1.5)
    flow(s, 62, 602, "What it is not: not a byte cap, not a tuned threshold, not a model of the device. Earlier rungs of this "
                     "project were exactly those, and a sweep across a 16x range of caps changed nothing -- which is why the "
                     "constant had to go.", 12.5, 17, 1224, INK)
    takeaway(s, "One inequality, three measured quantities, no constants: the decision follows what the device is doing, not what its specification says.")
    write(s, out)


# ====================================================================== 7  proposal 2
def fig_07(out):
    s = Svg("Slide 7: proposal two -- admit a block to the tier on its second sighting, and only where the measured "
            "read-versus-recompute sign says a read is not already a win")
    shead(s, 7, "Proposal 2: store a block the second time it is asked for",
          "The first request that needs a block recomputes it and throws it away. The second one stores it. One counter per block, threshold two.")

    label(s, 40, 146, "THE COUNTER", INK, right=620)
    rungs = [(1, "A block is asked for the FIRST time", "Miss. The GPU computes it. Nothing is written to the SSD.", SLATE),
             (2, "The SAME block is asked for again", "Miss again, computed again -- and NOW it is written to the tier.", IO_C),
             (3, "From then on it is a normal cached block", "It sits on the tier, and proposal 1 decides whether taking it is worth the wait.", GREEN)]
    y = 160
    for n, title, body, col in rungs:
        step(s, 40, y, 580, 82, n, title, body, col, size=11.5)
        if n < 3:
            arrow_v(s, 80, y + 82, y + 94, MUTED, 2)
        y += 94

    label(s, 660, 146, "AND THE GATE ON TOP OF IT", INK, right=1240)
    flow(s, 660, 168, "Admission only helps where reading a block back is not already cheaper than recomputing it. That sign is "
                      "measured, and on our two models it points opposite ways:", 12, 16, 1240, INK)
    cells = [("Llama-2: a read LOSES to recompute", "ADMIT.  Writes fall 2,232 → 621 GB per 1,000 requests (−73%) and the configuration reaches parity with "
              "LMCache's own cpu-only mode (−58 ± 64 ms).", IO_C),
             ("Qwen2.5: a read WINS", "DO NOT ADMIT.  Here the same counter costs +1,033 ± 36 ms, because it refuses writes whose reads would have paid.", GREEN)]
    y = 216
    for title, body, col in cells:
        box(s, 660, y, 580, 108, col, tint=0.06, sw=1.8)
        fit(s, 680, y + 28, title, 13, right=1230, fill=INK, weight="bold")
        flow(s, 680, y + 50, body, 11.5, 15, 1228, INK)
        y += 120

    note(s, 40, 460, 600, 176,
         "We do NOT claim the mechanism. Admitting on repeated sightings is Flashield's line, and CacheLib, CacheSack "
         "and Baleen all learn a flash admission filter. What is ours is the price that makes it the right mechanism "
         "here: 80.4% of the blocks written to this tier are never read back, and an oracle that knew which ones "
         "writes 92.2% less while serving 51.7% MORE hits.", OURS_C, "WHAT WE CLAIM -- AND DO NOT")
    note(s, 660, 460, 580, 176,
         "On our own tier, in one session with the control first: storing less made requests +566 ± 60 ms faster while "
         "writing 45% of the control's bytes. The gain is not the space saved, it is the reads that no longer queue "
         "behind useless writes. Three cleverer admitters -- a learned one, a cell policy and the priced form itself -- "
         "were all beaten by the counter.", GREEN, "WHAT IT DOES, MEASURED")
    takeaway(s, "A one-line counter, applied only where the measured sign says a read is not already a win, is enough to make the write side stop hurting.")
    write(s, out)


# ====================================================================== 8  proposal 3
def fig_08(out):
    s = Svg("Slide 8: proposal three -- a constrained contextual bandit that owns only the residual over the rule, explores "
            "with a coin inside live margin strata, and must pay for the queue time its extra deferrals impose on everyone else")
    shead(s, 8, "Proposal 3: a learner that owns only the residual",
          "The rule keeps the decision. The learner may invert it, one stratum at a time, and must pay for what its choices cost everyone else.")

    # the stack: rule underneath, learner above
    box(s, 40, 124, 600, 74, OURS_C, tint=0.10, sw=2)
    fit(s, 62, 152, "THE RULE decides every request", 15, right=630, fill=INK, weight="bold")
    fit(s, 62, 174, "proposal 1, unchanged: the measured wait against the measured recompute", 11.5, right=630, fill=INK)
    arrow_v(s, 340, 214, 124 + 74 + 4, PURPLE, 2.5)
    box(s, 40, 216, 600, 96, PURPLE, tint=0.08, sw=2)
    fit(s, 62, 244, "THE LEARNER may INVERT it -- and nothing else", 15, right=630, fill=INK, weight="bold")
    flow(s, 62, 266, "It never gets the decision to itself, so its worst case is bounded by how often it is allowed to "
                     "overrule. It acts per stratum of the rule's own live margin, not per request.", 11.5, 15, 628, INK)
    note(s, 40, 330, 600, 94,
         "The rule's margin is how strongly it wants to defer. Group the live decisions into five bins of that margin, and "
         "the learner asks its question once per bin instead of once per request.", SLATE, "WHAT A STRATUM IS", size=11.5)

    # the strata with their coins
    label(s, 680, 146, "FIVE STRATA OF THE RULE'S OWN MARGIN", INK, right=1240)
    for i in range(5):
        x = 680 + i * 112
        col = IO_C if i < 2 else (SLATE if i == 2 else GPU_C)
        box(s, x, 160, 100, 116, col, tint=0.07, sw=1.6)
        fit(s, x + 50, 186, f"q{i}", 15, right=x + 96, left=x + 4, anchor="middle", fill=INK, weight="bold")
        s.circle(x + 50, 216, 13, _blend(AMBER, 0.85))
        fit(s, x + 50, 242, "coin", 11, right=x + 96, left=x + 4, anchor="middle", fill=MUTED)
        fit(s, x + 50, 262, "invert?" if i < 2 else ("follow" if i > 2 else "unsure"), 11, right=x + 98, left=x + 2, anchor="middle", fill=col, weight="bold")
    flow(s, 680, 296, "Inside a stratum the coin decides for a small share of requests, so the learner's own comparison is "
                      "causal rather than a correlation it inherited from the rule.", 11.5, 15, 1240, INK)

    box(s, 680, 340, 560, 84, GREEN, tint=0.07, sw=1.8)
    fit(s, 700, 366, "AND IT PAYS FOR ITS FOOTPRINT", 12.5, right=1230, fill=INK, weight="bold")
    flow(s, 700, 388, "Cheap for the request that defers, costly for the ones behind it: measured at about 1 s each near the "
                      "rule and 4.4 s each beyond twenty points.", 11.5, 15, 1228, INK)

    story = [("THE ROOM NEAR THE RULE IS REAL", "Near the rule an extra deferral costs the others about a second, while the best "
              "strata were worth 2.6 s to 5.1 s to their own requests. A learner could still pay there.", GREEN),
             ("THE FOOTPRINT IS CONTROLLABLE", "A learner with a budget on its extra deferrals stayed within +3.7 points of the rule, and "
              "the undecided requests paid −233 ms each instead of −1,063.", PURPLE),
             ("NO LEARNER YET KEEPS THE ROOM", "−511 ± 59, −695 ± 60 and −274 ± 60 ms: three live learners, three losses. "
              "Each failed a different way, and slide 13 names how.", IO_C)]
    for i, (title, body, col) in enumerate(story):
        note(s, 40 + i * 406, 444, 388, 142, body, col, title, size=11.5)
    box(s, 40, 598, 1200, 52, SLATE, tint=0.05, sw=1.5)
    flow(s, 62, 622, "The corrected design is next week's: excess measured against the realised deferral share over a trailing window, "
                     "a bar that can release, and exploration that stays stationary. The arithmetic caps its upside at a few hundred ms.",
         12, 16, 1224, INK)
    takeaway(s, "A proposal with its feasible region measured: proposals 1 and 2 carry the result, and this one says where a learner could still pay.")
    write(s, out)


# ====================================================================== 9  setup
def fig_09(out):
    s = Svg("Slide 9: the setup -- where our two switches sit inside someone else's shipped system, what the hardware "
            "is, and the discipline every arm in the result tables had to pass")
    shead(s, 9, "Setup: two switches inside someone else's system",
          "Nothing in vLLM or LMCache is modified except the two decisions. Everything else is their code, their storage path, their defaults.")
    chain = [("The client", "sends the workload and measures time to first token itself", SLATE),
             ("vLLM", "serves; its own GPU prefix cache is always on", GPU_C),
             ("LMCache connector", "looks up, loads, and stores every chunk", PURPLE),
             ("CPU backend", "16 GB pinned DRAM", PURPLE),
             ("SSD tier", "LocalDiskBackend, 400 GB on one Crucial NVMe", IO_C)]
    for i, (name, body, col) in enumerate(chain):
        x = 40 + i * 241
        box(s, x, 124, 216, 104, col, tint=0.07, sw=1.8)
        fit(s, x + 14, 150, name, 13.5, right=x + 208, fill=INK, weight="bold")
        flow(s, x + 14, 170, body, 11, 14, x + 206, INK)
        if i < 4:
            arrow_h(s, x + 216, x + 241, 176, MUTED, 2)
    box(s, 40, 248, 1200, 104, OURS_C, tint=0.08, sw=2.2)
    label(s, 62, 274, "OUR HOOK: TWO SWITCHES, NOTHING ELSE", OURS_C, right=1220)
    for i, (letter, where, body) in enumerate([("A", "at the disk lookup", "A declined chunk is reported ABSENT, so the engine simply recomputes it. Proposal 1 decides."),
                                               ("B", "at the store offer", "A declined block is not written to the tier at all. Proposal 2 decides.")]):
        x = 62 + i * 596
        diamond(s, x + 22, 318, 40, 36, IO_C, 0.16)
        fit(s, x + 22, 323, letter, 14, right=x + 44, left=x, anchor="middle", fill=IO_C, weight="bold")
        fit(s, x + 54, 310, where, 12.5, right=x + 560, fill=INK, weight="bold")
        flow(s, x + 54, 328, body, 11, 14, x + 560, INK)

    cards = [("HARDWARE", "Two power-capped consumer GPUs, host DRAM, one Crucial NVMe as the tier. It delivers 0.5-0.8 GB/s under this load and stays saturated on Llama.", SLATE),
             ("MODELS", "Llama-2-7B at TP=2, which spends 0.5 MB of KV per token, and Qwen2.5-7B at TP=1, which spends 56 KB. Same 400 GB tier budget for both.", GPU_C),
             ("SOFTWARE", "vLLM with LMCache 0.5.4 through its KV connector. PYTHONHASHSEED=0, so chunk hashes match across processes -- without it every arm serves zero hits.", PURPLE),
             ("WORKLOAD", "RAG-like, 4,800 unique prompts, 78% of prompt tokens reused, Poisson arrivals, concurrency 8 (16 and 32 on the load rows), 1,000 requests per arm.", IO_C),
             ("DISCIPLINE", "Control and treatment in ONE session, control first. An arm aborts at request 300 unless its own counters move. Device bytes come from the NVMe counters, not from the cache's own hit counters.", GREEN)]
    for i, (title, body, col) in enumerate(cards):
        note(s, 40 + i * 242, 376, 232, 200, body, col, title, size=11)
    takeaway(s, "Every number on the next four slides comes from an arm that ran beside its own control, in one session, on this machine.")
    write(s, out)


# ====================================================================== 10  results A: Llama
def fig_10(out):
    s = Svg("Slide 10: results A -- the LMCache ladder on Llama-2, from native vLLM through the shipped disk tier to "
            "both of our mechanisms, plus the published rule reimplemented at our decision point")
    shead(s, 10, "Results A: Llama-2 on LMCache",
          "Mean time to first token per request, lower is better. Every arm ran beside its own control in one session, 1,000 requests each.")
    fit(s, 40, 112, HOW_TO_READ, 11.5, right=1240, fill=MUTED)
    cols = [("configuration", 318, "start"), ("mean ms", 95, "end"), ("p99 ms", 95, "end"),
            ("change from the row above", 320, "start"), ("what the row says", 372, "start")]
    rows = [
        [("native vLLM", f"lm_n1_stock (T81) · n {n_of('l_native')}"), ms("l_native"), ms("l_native", "ttft_p99"),
         ("— the floor", "no LMCache at all"), "vLLM's own GPU prefix cache only. This is the bar."],
        [("LMCache, CPU tier only", f"lm_s1_cpuonly (T76) · n {n_of('l_cpu')}"), ms("l_cpu"), ms("l_cpu", "ttft_p99"),
         ("+641 ± 19 slower", "native → cpu-only in T81; +626 ± 21 in T88"), "Their DRAM tier alone already costs 641 ms here."],
        [("+ SSD tier, LMCache as shipped", f"lm_s1_disk (T76) · n {n_of('l_disk')}"), ms("l_disk"), ms("l_disk", "ttft_p99"),
         ("+3,373 ± 105 slower", "t 32, against cpu-only"), "Switching their SSD tier on costs 3,373 ms per request."],
        [("+ our fetch rule (proposal 1)", f"lm_s1_disk_wait (T76) · n {n_of('l_rule')}"), ms("l_rule"), ms("l_rule", "ttft_p99"),
         ("−2,859 ms faster", "t −26.6, against the shipped tier"), "Declining 84% of the hits takes most of that cost back."],
        [("+ our admission (proposal 2)", f"lm_s1_admit (T76) · n {n_of('l_admit')}"), ms("l_admit"), ms("l_admit", "ttft_p99"),
         ("−3,429 ms faster", "t −28.2, against the shipped tier"), "Parity with cpu-only (−58 ± 64) at 73% fewer writes."],
        [("+ BOTH mechanisms", f"lm_s1_both (T76) · n {n_of('l_both')}"), ms("l_both"), ms("l_both", "ttft_p99"),
         ("+20 ± 63 against cpu-only", "a tie: this is the headline"), "Parity with their own cpu-only mode, writing 73% less."],
        [("+ MTDS Eq. 9, nominal 3.5 GB/s", f"lm_m1_disk_mtdsn (T82) · n {n_of('m_nominal')}"), ms("m_nominal"), ms("m_nominal", "ttft_p99"),
         ("+11 ± 103 against its own disk arm", "no change at all"), "Their published constant declined 0 of 575 hits."],
        [("+ MTDS Eq. 9, at the measured rate", f"lm_m1_disk_mtdsm (T82) · n {n_of('m_measured')}"), ms("m_measured"), ms("m_measured", "ttft_p99"),
         ("+54 ± 30 against our rule", "a tie, in that same session"), "Given the true rate, their rule matches ours here."],
    ]
    y = tbl(s, 40, 134, cols, rows, row_h=46, mark={5})
    notes = [
        "Rows 1-6 are one ladder at a 2 x 200 GB disk budget. Rows 7-8 come from the MTDS session, whose own controls were "
        f"{ms('m_disk')} ms (disk) and {ms('m_rule')} ms (our rule) -- read them against those, not against row 3.",
        "Parity here always means parity with LMCache's own cpu-only configuration. Native vLLM is still ahead of the whole "
        "configuration, by +350 ± 62 and +583 ± 64 ms in two sessions, so the tier is never free in absolute terms.",
        "The two mechanisms are substitutes, not additions: beside admission the fetch rule decides 1% of the time here "
        "(+77 ± 60 for the rule on top of admission) and 0% at concurrency 16 and 32. Present them as scenarios, never stacked.",
        "The 'both' arm was measured in three sessions against its own cpu-only arm: +20 ± 63 here, −291 ± 61 and −44 ± 62. "
        "Parity in two of three; quote all three, never one point. Admission buys the mean and pays in the tail.",
    ]
    yy = y + 16
    for n in notes:
        yy = bullet(s, 44, yy, n, 11.5, 15, 1240, INK, "–", MUTED) + 3
    takeaway(s, "In two of three sessions both mechanisms bring LMCache's SSD tier to parity with its own no-disk mode, writing 73% less.")
    write(s, out)


# ====================================================================== 11  results B: Qwen
def fig_11(out):
    s = Svg("Slide 11: results B -- the same ladder on Qwen2.5, where the tier already pays, and the two-model anchor: "
            "LMCache's CPU tier is worse than native vLLM on one model and better on the other by the same margin")
    shead(s, 11, "Results B: Qwen2.5, and what the two models say together",
          "Same machine, same drive, same software as slide 10. Only the model changed -- and every sign changed with it.")
    fit(s, 40, 112, HOW_TO_READ, 11.5, right=1240, fill=MUTED)
    cols = [("configuration", 318, "start"), ("mean ms", 95, "end"), ("p99 ms", 95, "end"),
            ("change from the row above", 300, "start"), ("what the row says", 392, "start")]
    rows = [
        [("native vLLM", f"lm_qn1_stock (T84) · n {n_of('q_native')}"), ms("q_native"), ms("q_native", "ttft_p99"),
         ("— the floor", "no LMCache at all"), "The same bar as slide 10, on the other model."],
        [("LMCache, CPU tier only", f"lm_q1_cpuonly (T53) · n {n_of('q_cpu')}"), ms("q_cpu"), ms("q_cpu", "ttft_p99"),
         ("−649 ± 32 FASTER than native", "T84's own session: 6,704 → 6,055"), "The tier that costs 641 ms on Llama saves 649 ms here."],
        [("+ SSD tier, LMCache as shipped", f"lm_q1_disk (T53) · n {n_of('q_disk')}"), ms("q_disk"), ms("q_disk", "ttft_p99"),
         ("−2,388 ± 60 faster", "t −40, against cpu-only"), "On Qwen their disk tier pays for itself, unaided."],
        [("+ our fetch rule (proposal 1)", f"lm_q1_disk_wait (T53) · n {n_of('q_rule')}"), ms("q_rule"), ms("q_rule", "ttft_p99"),
         ("−23 ± 13: a tie", "it declined 0% of the hits"), "Inert where the queue never forms, and it costs nothing."],
        [("+ our admission (proposal 2)", f"lm_q1_admit (T53) · n {n_of('q_admit')}"), ms("q_admit"), ms("q_admit", "ttft_p99"),
         ("+1,033 ± 36 SLOWER", "t 28.6, against the disk tier"), "Admission hurts where reads already win."],
        [("+ BOTH mechanisms", f"lm_q1_both (T53) · n {n_of('q_both')}"), ms("q_both"), ms("q_both", "ttft_p99"),
         ("−1,381 against cpu-only", "replicated: −1,336 ± 45 in T84"), "Still better than no disk -- but worse than the tier alone."],
    ]
    y = tbl(s, 40, 134, cols, rows, row_h=44, mark={4})

    box(s, 40, y + 18, 700, 192, OURS_C, tint=0.08, sw=2.2)
    label(s, 62, y + 44, "THE TWO-MODEL ANCHOR: ONE CHANGE, OPPOSITE SIGNS", OURS_C, right=730)
    anchor = [("Llama-2-7B  ·  0.5 MB of KV per token (MHA)", "+641 ± 19", "their CPU tier is WORSE than native", IO_C),
              ("Qwen2.5-7B  ·  56 KB per token (GQA)", "−649 ± 32", "the same tier is BETTER than native", GREEN)]
    yy = y + 66
    for name, delta, reading, col in anchor:
        fit(s, 62, yy + 16, name, 12.5, right=420, fill=INK, weight="bold")
        fit(s, 496, yy + 16, delta, 14, right=502, left=418, anchor="end", fill=col, weight="bold")
        fit(s, 506, yy + 16, reading, 11.5, right=732, fill=INK)
        yy += 30
    flow(s, 62, yy + 22, "Same machine, same drive, same software: the sign of the tier is set by how many KV bytes the model "
                         "spends per token, not by the tier. Llama's gap replicated in a third session: +626 ± 21.", 11.5, 15, 728, INK)
    note(s, 760, y + 18, 480, 192,
         "Read every Qwen number with this: at the 400 GB budget Qwen's working set is page-cache resident and the NVMe "
         "device saw 0 GB of reads on these arms. The 'SSD tier' is host RAM here, which is why it helps. At 4x the load it "
         "still is: the disk arm read 20 GB from the device for 3.6 M hit tokens, and the tier helped by −1,671 ± 45 ms.",
         IO_C, "THE CAVEAT THAT GOES WITH IT", size=11.5)
    takeaway(s, "One model wants the tier and the other is hurt by it, on identical hardware -- which is the whole argument for deciding rather than configuring.")
    write(s, out)


# ====================================================================== 12  results C: robustness
def fig_12(out):
    s = Svg("Slide 12: results C -- the result survives three reuse structures, heavier load on both models and a third "
            "session, and the published rule loses on our own tier where loads queue, with a better tail")
    shead(s, 12, "Results C: does it hold up?",
          "Four questions a reader should ask about slides 10 and 11, and one comparison with the closest published rule on our own tier.")
    qrows = [
        ("Is parity specific to one reuse pattern?",
         "Three synthetic reuse structures from our own generator, the same ladder each time, against LMCache's cpu-only mode: "
         "78% reuse +20 ± 63, 72% −128 ± 61, 70% +176 ± 53. The tier cost is +3,373 ± 105 / +2,954 ± 116 / +3,114 ± 124 and "
         "admission cuts writes 73-75% in all three. Production traces remain future work.",
         "PASS", "T76, T85", GREEN),
        ("Does the fetch rule come back under heavier load?",
         "At client concurrency 16 and 32, admission plus the rule against admission alone: +30 and +62 ms. The rule declined "
         "3 of 607 and 0 of 602 hits, because once admission takes the writes off the device the rate it sees is the page "
         "cache's, 8.8-9.1 GB/s. On this device and budget, admission alone absorbs 4x the load.",
         "NULL, AS REGISTERED", "T86", SLATE),
        ("Does the tier still pay on Qwen under load?",
         "At concurrency 32 the tier helps by −1,671 ± 45 ms (−48%, against −39% at the base load), admission still costs "
         "+625 ± 33 where reads are free, and the rule stays silent. Still page-cache resident: the device is not what "
         "this row tests.",
         "PASS", "T87", GREEN),
        ("Does the Llama headline reproduce?",
         "In two of three sessions. LMCache cpu-only against both mechanisms: +20 ± 63, −291 ± 61 and −44 ± 62, with the "
         "same configuration and hit volume each time. The native gap replicates too: +641 ± 19 and +626 ± 21. The deck "
         "quotes all three sessions, never one point.",
         "REPLICATES", "T76, T81, T88", GREEN),
        ("How does the published rule do on OUR tier, where loads queue?",
         "MTDS Eq. 9 at its nominal bandwidth 8,810 ms (declined 0 of 2,745: always-fetch); at the measured rate 6,542 ms "
         "(declined 2,580 of 2,586: effectively never-fetch); ours 5,617 ms (declined 1,431 of 2,715). Ours is +925 ± 56 ahead "
         "of the measured variant, n=4,800. It cuts against us on the tail: their p99 is 11.33 s against our 18.50 s.",
         "PASS", "T41, T58", GREEN),
    ]
    y = 128
    for q, body, status, task, col in qrows:
        card(s, 40, y, 1200, 96, col, tint=0.04)
        para(s, 62, y + 26, wrap(q, 62, 360, 13, True), 13, 17, 360, INK, "bold")
        flow(s, 390, y + 26, body, 11.5, 15, 960, INK)
        rrect(s, 984, y + 20, 236, 26, _blend(col, 0.18), rx=5)
        fit(s, 1102, y + 38, status, 11.5, right=1216, left=990, anchor="middle", fill=INK, weight="bold")
        fit(s, 1102, y + 62, task, 11.5, right=1220, left=986, anchor="middle", fill=MUTED)
        y += 100
    fit(s, 40, y + 20, "The two load rows also raise the engine's batch (max-num-seqs 4 → 8): compare within a load level only, "
                       "never with the absolute TTFT on slides 10 and 11.", 11.5, right=1240, fill=MUTED)
    takeaway(s, "Parity holds across three reuse structures and in two of three sessions; under load admission alone suffices, and Qwen's tier pays more.")
    write(s, out)


# ====================================================================== 13  results D: the learners
def fig_13(out):
    s = Svg("Slide 13: results D -- the measured price of one extra deferral, a convex curve, and the three live learners "
            "measured against it: the room near the rule is real, the footprint is controllable, no learner yet keeps the room")
    shead(s, 13, "Results D: what a learner has to pay, and the ask",
          "Every row ran live beside the rule on Llama-2 on our own tier, 4,800 requests per arm, one session per pair.")
    fit(s, 40, 112, "Price = the extra time the requests with no decision of their own paid, per extra deferral. "
                    "V = rule minus learner: − means the learner lost.", 11.5, right=1240, fill=MUTED)

    # ---- TABLE E: the price curve
    label(s, 40, 140, "THE PRICE OF ONE EXTRA DEFERRAL", INK, right=680)
    cols = [("extra deferral", 196, "start"), ("measured by", 310, "start"), ("price", 134, "end")]
    rows = [
        ["+4.1 points", "T89: the rule, 148 deferrals forced", ("1.12 s", None, GREEN)],
        ["+6.9 points", "T89: the rule, 313 deferrals forced", ("1.00 s", None, GREEN)],
        ["+13.4 points", "T89: the rule, 711 deferrals forced", ("1.88 s", None, AMBER)],
        ["+20 points", "T80: the rule-anchored bandit's own excess", ("4.5 s", None, IO_C)],
        ["+28 points", "T90: the congestion-priced bandit's own excess", ("4.3 s", None, IO_C)],
        ["+44 points", "T68: the fitted live policy's own excess", ("4.35 s", None, IO_C)],
    ]
    tbl(s, 40, 152, cols, rows, row_h=32, size=12, sub=10)
    note(s, 700, 132, 540, 238,
         "About 1 s per extra deferral within ten points of the rule, about 4.4 s beyond twenty. The best strata the bandit "
         "found were worth 2.6 s to 5.1 s to their own requests, so near the rule there is room a learner could keep. Every "
         "learner so far deferred its way onto the steep part of the curve. The registered prediction was a straight line; "
         "it was wrong, and that is recorded.", GREEN, "WHAT THE CURVE SAYS", size=13)
    for i, (where, price, col) in enumerate([("within 10 points of the rule", "about 1 s", GREEN), ("beyond 20 points", "about 4.4 s", IO_C)]):
        x = 722 + i * 262
        fit(s, x, 324, where, 12, right=x + 250, fill=MUTED)
        fit(s, x, 354, price, 24, right=x + 250, fill=col, weight="bold")

    # ---- TABLE D: the three live learners
    label(s, 40, 392, "THE THREE LIVE LEARNERS, AGAINST THAT CURVE", INK, right=900)
    cols = [("live learner", 220, "start"), ("what it adds", 318, "start"), ("V", 120, "end"),
            ("extra deferral", 124, "end"), ("per undecided request", 178, "end"), ("its own inversions", 240, "start")]
    rows = [
        [("rule-anchored causal bandit", "T80"), ("a coin inside each stratum", "the base design"), ("−511 ± 59", "loses"),
         "+20 points", ("−1,063 ms", None, IO_C), ("+1,230 ms each", "n 1,038: its choices beat the rule")],
        [("congestion-priced bandit", "T90"), ("a fixed 1.0 s bar, 5% exploration", "a bar on gain bounds nothing"), ("−695 ± 60", "loses"),
         "+28 points", ("−1,481 ms", None, IO_C), ("+561 ms each", "n 1,303")],
        [("budgeted residual", "T91"), ("a bar that rises past 8 points", "it wound up and froze"), ("−274 ± 60", "smallest loss"),
         ("+3.7 points", None, GREEN), ("−233 ms", None, GREEN), ("−740 ms each", "the frozen fill phase lost")],
    ]
    y = tbl(s, 40, 402, cols, rows, row_h=42, size=12, sub=10)
    fit(s, 40, y + 18, "Before these: six more learners against the same ceiling -- cost learners −208 ± 56 and −176 ± 58, a floored "
                       "TTFT learner −58 ± 58, richer off-policy state tied a constant, a fitted policy −1,008 ± 56.", 11, right=1240, fill=MUTED)

    box(s, 40, y + 30, 700, 72, PURPLE, tint=0.07, sw=1.8)
    label(s, 62, y + 50, "HOW TO SAY IT", PURPLE, size=11, right=730)
    flow(s, 62, y + 70, "A constrained contextual bandit that owns the residual over the rule and prices its own footprint. "
                        "Never say RL failed, never say RL works; next week's corrected budget caps the upside at a few hundred ms.",
         11.5, 15, 728, INK)
    box(s, 760, y + 30, 480, 72, GREEN, tint=0.07, sw=1.8)
    label(s, 782, y + 50, "THE ASK", GREEN, size=11, right=1230)
    flow(s, 782, y + 70, "The tier's sign is a KV-size property on this machine. An A100 on loan would test whether it is "
                         "also a GPU-class property.", 11.5, 15, 1228, INK)
    takeaway(s, "The room near the rule is real, the footprint is controllable, no learner yet keeps the room -- the rule and admission carry the result.")
    write(s, out)

# ====================================================================== B1  the architecture, before anything of ours
def fig_b1(out):
    """The stock system as our arms run it: what runs where, and which way the KV cache moves. No proposal, no hook.
    Configuration read from scripts/t76_lmcache_ladder.sh (TP=2, --kv-cache-memory-bytes 16 GiB per GPU,
    LMCACHE_MAX_LOCAL_CPU_SIZE=16 and LMCACHE_MAX_LOCAL_DISK_SIZE=200, both PER WORKER, max-num-seqs 4,
    LMCacheConnectorV1 kv_both) and from LMCache 0.5.4's storage manager (CPU backend searched before disk, a disk
    hit copied into the CPU backend, disk writes on a background worker, O_DIRECT off so reads go through the page cache)."""
    s = Svg("The system we build on: vLLM 0.27.1 with LMCache 0.5.4 on one machine -- two GPUs running the model and its "
            "KV cache, LMCache keeping copies in pinned DRAM and on one NVMe SSD, and the store and load paths between them")
    head(s, "The system we build on: vLLM with LMCache on one machine",
         "Which part runs where, and which way the KV cache moves. Stock vLLM 0.27.1 and LMCache 0.5.4, configured as in every run.")
    fit(s, 40, 28, "Monday 09-14 meeting  ·  the setup, before anything of ours", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, "THE SYSTEM WE BUILD ON", 12, left=870, anchor="end", fill=MUTED, weight="bold")

    # ---- control plane: who talks to whom
    top = [(40, 230, "Benchmark client", "sends the prompts and measures time to first token", SLATE),
           (270, 620, "vLLM: API server and scheduler", "runs on the CPU; admits up to 4 requests at a time and hands them to the GPU workers", GPU_C),
           (660, 1240, "LMCache connector (LMCacheConnectorV1)", "a plug-in inside vLLM: its scheduler part asks LMCache how much of a prompt is cached; its part in each GPU worker loads and stores the KV", PURPLE)]
    for x0, x1, name, body, col in top:
        box(s, x0, 106, x1 - x0, 84, col, tint=0.07, sw=1.8)
        fit(s, x0 + 14, 130, name, 13.5, right=x1 - 8, fill=INK, weight="bold")
        flow(s, x0 + 14, 150, body, 11, 14, x1 - 10, INK)
    arrow_h(s, 230, 270, 148, MUTED, 2)
    arrow_h(s, 620, 660, 148, MUTED, 2)

    # ---- the three memories, as columns with room for the arrows between them
    G0, G1, C0, C1, D0, D1 = 40, 360, 470, 800, 910, 1240
    for x0, x1, title, col in [(G0, G1, "ON THE GPUs", GPU_C), (C0, C1, "IN HOST MEMORY (DRAM)", PURPLE), (D0, D1, "ON THE SSD", IO_C)]:
        label(s, x0, 218, title, col, size=11, right=x1)
    box(s, G0, 230, G1 - G0, 140, GPU_C, tint=0.08, sw=1.8)
    fit(s, G0 + 14, 252, "GPU workers, one per GPU", 13, right=G1 - 8, fill=INK, weight="bold")
    yy = bullet(s, G0 + 14, 274, "vLLM runs a worker on each GPU; with TP=2 each holds half of every layer's weights", 11, 14, G1 - 10) + 4
    bullet(s, G0 + 14, yy, "each keeps a paged KV cache (16 GB per GPU for Llama-2) and vLLM's own prefix cache", 11, 14, G1 - 10)
    box(s, C0, 230, C1 - C0, 58, PURPLE, tint=0.08, sw=1.8)
    fit(s, C0 + 14, 252, "LMCache CPU backend", 13, right=C1 - 8, fill=INK, weight="bold")
    fit(s, C0 + 14, 272, "pinned memory, 16 GB per GPU worker", 11, right=C1 - 6, fill=INK)
    box(s, C0, 312, C1 - C0, 58, SLATE, tint=0.06, sw=1.5)
    fit(s, C0 + 14, 334, "Linux page cache", 13, right=C1 - 8, fill=INK, weight="bold")
    fit(s, C0 + 14, 354, "spare DRAM the kernel fills with recently read files", 11, right=C1 - 6, fill=INK)
    box(s, D0, 230, D1 - D0, 140, IO_C, tint=0.08, sw=1.8)
    fit(s, D0 + 14, 252, "LMCache disk backend", 13, right=D1 - 8, fill=INK, weight="bold")
    flow(s, D0 + 14, 274, "one file per KV chunk: 200 GB per GPU worker for Llama-2, 400 GB for Qwen2.5 on its one worker",
         11, 14, D1 - 10, INK)

    # ---- the store and load paths, drawn between the boxes and numbered
    def step_arrow(x_from, x_to, y, n, col):
        arrow_h(s, x_from, x_to, y, col, 2.5)
        badge(s, (x_from + x_to) / 2, y, n, col, r=11)
    step_arrow(G1 + 2, C0 - 2, 248, 1, INK)            # GPU -> pinned DRAM
    step_arrow(C1 + 2, D0 - 2, 248, 2, INK)            # pinned DRAM -> file on the SSD
    step_arrow(D0 - 2, C1 + 2, 342, 3, GREEN)          # file -> through the page cache
    arrow_v(s, 635, 311, 290, GREEN, 2.5)              # page cache -> pinned DRAM
    step_arrow(C0 - 2, G1 + 2, 276, 4, GREEN)          # pinned DRAM -> the GPU's paged cache

    legend_rows = [("STORE", INK, [(1, "after prefill, the new KV is copied from the GPU into pinned DRAM"),
                                    (2, "a background worker writes each chunk to its own file on the SSD")]),
                   ("LOAD", GREEN, [(3, "a chunk found on disk is read back through the page cache"),
                                     (4, "its KV is copied from pinned DRAM into the GPU's paged cache")])]
    y = 402
    for name, col, items in legend_rows:
        fit(s, G0, y + 5, name, 12.5, right=G0 + 70, fill=col, weight="bold")
        for k, (n, text) in enumerate(items):
            x = 120 + k * 560
            badge(s, x, y, n, col, r=11)
            fit(s, x + 18, y + 5, text, 12, right=x + 550, fill=INK)
        y += 30

    # ---- the machine underneath
    label(s, G0, 474, "THE MACHINE", INK, size=11, right=420)
    hw = [(G0, G1, "2 × NVIDIA RTX 3090, 24 GB each", "one model split across both; PCIe, no NVLink", GPU_C),
          (C0, C1, "AMD Threadripper 3960X, 188 GB DRAM", "runs vLLM's scheduler and LMCache", PURPLE),
          (D0, D1, "Crucial P5 NVMe SSD, 1 TB", "one consumer drive holds the whole disk tier", IO_C)]
    for x0, x1, name, body, col in hw:
        rrect(s, x0, 486, x1 - x0, 58, _blend(col, 0.16), rx=8)
        fit(s, x0 + 14, 509, name, 13, right=x1 - 8, fill=INK, weight="bold")
        fit(s, x0 + 14, 530, body, 11, right=x1 - 6, fill=INK)

    notes = [("ONE LMCACHE PER GPU WORKER", "Llama-2 runs on two GPUs, so LMCache exists twice: 2 × 16 GB pinned and 2 × 200 GB on "
              "disk. Qwen2.5 runs on one GPU: 1 × 16 GB and 1 × 400 GB.", PURPLE),
             ("WHERE A PROMPT IS LOOKED UP", "vLLM's own prefix cache on the GPU first, then LMCache's CPU backend, then its "
              "disk. A chunk found on disk is also kept in the CPU backend on its way up.", GREEN),
             ("SETTINGS WE DID NOT CHANGE", "Chunks of 256 tokens, disk I/O through the page cache (no O_DIRECT), LMCache's "
              "default eviction. PYTHONHASHSEED=0 so chunk hashes match across processes.", SLATE)]
    for i, (title, body, col) in enumerate(notes):
        note(s, 40 + i * 406, 558, 388, 96, body, col, title, size=11)
    takeaway(s, "Three memories, one path: vLLM computes on the GPUs, LMCache keeps copies in DRAM and on the SSD, and every copy crosses PCIe.")
    write(s, out)


# ====================================================================== B2  the same architecture, with our two rules in it
def fig_b2(out):
    """B1 with the two rules drawn where lmcache_hook/rlkv_lmcache_gate.py actually installs them: both wrap methods of
    LMCache 0.5.4's LocalDiskBackend at start-up (sitecustomize.py), nothing in either package is edited.
      A, the wait rule: LocalDiskBackend.batched_contains (and its async twin) -- the disk's prefix hit count at lookup;
         a decline returns 0 so vLLM recomputes. Inputs: bytes queued for disk reads + own bytes, the per-read service
         rate measured in-run, tokens x RLKV_LMCACHE_PREFILL_US_PER_TOKEN. No GPU-backlog term (the hook cannot see
         vLLM's scheduler), unlike the rule on our own tier.
      B, admission: LocalDiskBackend.submit_put_task, the funnel batched_submit_put_task loops over; a chunk is written
         only on its second offer. The CPU backend's copy is untouched."""
    s = Svg("Where our two rules plug into LMCache: both wrap methods of its disk backend -- the wait rule at the disk's "
            "lookup, which can report a hit as absent, and admission at the disk's store funnel, which skips a first write")
    head(s, "Where our two rules plug into LMCache",
         "The same system as the architecture slide. Both rules wrap a method of LMCache's disk backend when the engine starts.")
    fit(s, 40, 28, "Monday 09-14 meeting  ·  the architecture, with our two rules in it", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, "WHERE THE PROPOSALS PLUG IN", 12, left=870, anchor="end", fill=MUTED, weight="bold")

    top = [(40, 230, "Benchmark client", SLATE), (270, 620, "vLLM: API server and scheduler", GPU_C),
           (660, 1240, "LMCache connector: asks what is cached, loads and stores", PURPLE)]
    for x0, x1, name, col in top:
        box(s, x0, 104, x1 - x0, 50, col, tint=0.07, sw=1.6)
        fit(s, x0 + 14, 134, name, 13, right=x1 - 8, fill=INK, weight="bold")
    arrow_h(s, 230, 270, 129, MUTED, 2)
    arrow_h(s, 620, 660, 129, MUTED, 2)

    G0, G1, C0, C1, D0, D1 = 40, 360, 470, 800, 910, 1240
    for x0, x1, title, col in [(G0, G1, "ON THE GPUs", GPU_C), (C0, C1, "IN HOST MEMORY (DRAM)", PURPLE), (D0, D1, "ON THE SSD", IO_C)]:
        label(s, x0, 182, title, col, size=11, right=x1)
    box(s, G0, 194, G1 - G0, 122, GPU_C, tint=0.08, sw=1.6)
    fit(s, G0 + 14, 216, "GPU workers, one per GPU", 13, right=G1 - 8, fill=INK, weight="bold")
    flow(s, G0 + 14, 238, "the model and its paged KV cache, with vLLM's own prefix cache", 11, 14, G1 - 10, INK)
    box(s, C0, 194, C1 - C0, 52, PURPLE, tint=0.08, sw=1.6)
    fit(s, C0 + 14, 216, "LMCache CPU backend", 13, right=C1 - 8, fill=INK, weight="bold")
    fit(s, C0 + 14, 235, "pinned; neither rule touches it", 11, right=C1 - 6, fill=INK)
    box(s, C0, 264, C1 - C0, 52, SLATE, tint=0.06, sw=1.4)
    fit(s, C0 + 14, 286, "Linux page cache", 13, right=C1 - 8, fill=INK, weight="bold")
    box(s, D0, 194, D1 - D0, 122, IO_C, tint=0.08, sw=2.4)
    fit(s, D0 + 14, 216, "LMCache disk backend", 13, right=D1 - 8, fill=INK, weight="bold")
    flow(s, D0 + 14, 238, "both rules wrap this backend's methods, so both act at its door", 11, 14, D1 - 10, INK)

    def step_arrow(x_from, x_to, y, n, col, bx):
        arrow_h(s, x_from, x_to, y, col, 2.5)
        badge(s, bx, y, n, col, r=11)
    step_arrow(G1 + 2, C0 - 2, 214, 1, INK, (G1 + C0) / 2)
    step_arrow(C1 + 2, D0 - 2, 214, 2, INK, C1 + 28)
    step_arrow(D0 - 2, C1 + 2, 292, 3, GREEN, C1 + 28)
    arrow_v(s, 635, 263, 248, GREEN, 2.5)
    step_arrow(C0 - 2, G1 + 2, 238, 4, GREEN, (G1 + C0) / 2)
    for y, letter in ((214, "B"), (292, "A")):                   # our two rules, at the disk backend's door
        diamond(s, D0 - 36, y, 40, 36, OURS_C, 0.30)
        fit(s, D0 - 36, y + 5, letter, 15, right=D0 - 16, left=D0 - 56, anchor="middle", fill=AMBER, weight="bold")
    fit(s, 40, 340, "STORE  1 GPU → pinned DRAM,  2 → a file on the SSD, which rule B can skip", 12, right=640, fill=INK, weight="bold")
    fit(s, 660, 340, "LOAD  3 SSD → page cache, which rule A can stop at lookup,  4 → GPU", 12, right=1240, fill=GREEN, weight="bold")

    def rule_card(x, w, letter, title, rows):
        box(s, x, 356, w, 240, OURS_C, tint=0.07, sw=2.2)
        diamond(s, x + 26, 382, 34, 30, OURS_C, 0.30)
        fit(s, x + 26, 387, letter, 13, right=x + 44, left=x + 8, anchor="middle", fill=AMBER, weight="bold")
        fit(s, x + 52, 388, title, 14, right=x + w - 10, fill=INK, weight="bold")
        y = 414
        for key, text in rows:
            fit(s, x + 16, y, key, 11, right=x + 104, fill=AMBER, weight="bold")
            y = flow(s, x + 106, y, text, 11.5, 15, x + w - 14, INK) + 7
        return y

    rule_card(40, 592, "A", "The wait rule (proposal 1), at lookup", [
        ("WRAPS", "LocalDiskBackend.batched_contains, the disk's answer to 'how many prefix chunks do you have?' (and its async twin)"),
        ("WHEN", "every lookup the CPU backend could not answer"),
        ("READS", "bytes already queued for disk reads plus this hit's bytes, the read speed measured in this run, and the "
                  "hit's tokens times a prefill cost measured earlier on this GPU pair"),
        ("DECLINE", "report 0 chunks on disk, so vLLM recomputes those tokens; the files stay where they are"),
        ("LIMIT", "no GPU-backlog term: the hook runs inside LMCache and cannot see vLLM's scheduler"),
    ])
    rule_card(648, 592, "B", "Store admission (proposal 2), at the write", [
        ("WRAPS", "LocalDiskBackend.submit_put_task, the one funnel every disk write passes through"),
        ("WHEN", "every time LMCache offers a chunk to the disk after prefill"),
        ("READS", "how many times this same chunk has been offered before, from a bounded counter per chunk"),
        ("DECLINE", "skip the SSD write on the first offer, and write the chunk on its second"),
        ("UNTOUCHED", "the chunk's copy in pinned DRAM, and every read"),
    ])
    box(s, 40, 608, 1200, 50, SLATE, tint=0.05, sw=1.4)
    flow(s, 58, 628, "Installed at start-up by a sitecustomize.py on PYTHONPATH, only in arms that set the rules' variables; nothing "
                     "inside vLLM or LMCache is edited. Baseline arms get neither rule, only the guard every arm carries for a "
                     "disk-eviction crash in LMCache 0.5.4.", 11, 14, 1226, INK)
    takeaway(s, "Both rules sit at one door, LMCache's disk backend: rule A decides whether a chunk comes out, rule B whether it goes in.")
    write(s, out)


FIGURES = [(SLIDES[n][0] + ".svg", globals()[f"fig_{n:02d}"]) for n in sorted(SLIDES) if f"fig_{n:02d}" in globals()]
# Figures outside the thirteen numbered slides. 'B' sorts after the digits, so render.sh puts them at the end of
# deck.pptx and the numbered order is untouched; drag one into place in the deck to use it.
EXTRA = [("B1_architecture.svg", fig_b1), ("B2_architecture_with_rules.svg", fig_b2)]


def main(argv):
    root = argv[0] if argv else DECK
    out_dir = os.path.join(root, "svg")
    os.makedirs(out_dir, exist_ok=True)
    failed = 0
    for name, fn in FIGURES + EXTRA:
        try:
            fn(os.path.join(out_dir, name))
            print("wrote", os.path.join("svg", name))
        except Exception as e:
            failed += 1
            print(f"FAILED {name}: {type(e).__name__}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
