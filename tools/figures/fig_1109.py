#!/usr/bin/env python3
"""The 11-16 meeting folder (moved from 11-09 on 11-06; the user, 11-02 after the 11-02 meeting): the two tables shown on 11-02 -- slide 13 of the presented deck
(TTFT: comparison with LMCache) and slide 16 (decision 1 + decision 2 with LMCache) -- each followed by a companion slide with what
Prof. Du asked for: the flow of the decision, its inputs, and the per-decision breakdown behind every cell (how many hits were loaded or
recomputed and why; the queue wait the slides did not show; where the time goes; where the bottleneck is).

    .venv/bin/python3 tools/figures/fig_1109.py slides/11162026 && bash tools/figures/render_deck.sh slides/11162026

Numbers: slides/11162026/data/breakdown14.json and breakdown20.json, written by tools/decision_breakdown.py and tools/wait_breakdown.py
from the banked arms (the arm names are in those tools); the tables shown on 11-02 are transcribed from
slides/11022026/KV_report_Alisher_11022026.pptx. Decision numbering as presented on 11-02: decision 1 = load or recompute (at admission),
decision 2 = the conditional preload (at arrival).
"""
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
from fig_1on1 import INK, MUTED, GRID, GREEN, Svg, _blend  # noqa: E402
from fig_0831 import rrect, head, rule, write, AMBER, SLATE, PURPLE  # noqa: E402
from fig_0903 import fit, label, footer, para, card, arrow_v, arrow_h, _adv, qline  # noqa: E402
from fig_1019 import two_row_header, wrap  # noqa: E402

RED, BLUE = "#c0392b", "#2a78d6"
NEW_FILL = "#fff0a0"                                       # the deck's "changed" band (fig_1019.NEW_FILL)


def best_legend(s, what="the lowest TTFT of each row"):
    """The user, 11-04: "on every slide can you point out which numbers is the best among all baselines and runs?" -- the best cell of
    each comparison is green and bold on every table slide; this line, top right, says so."""
    fit(s, 1240, 22, f"green: {what}", 10, left=600, anchor="end", fill=GREEN, weight="bold")


def is_best(v, vals):
    """v is (one of) the lowest of vals -- ties all marked."""
    return float(v) <= min(float(x) for x in vals) + 1e-9


def slash(s, x, y, size, right):
    """A muted '/' between two values drawn separately (an SVG text drops its edge spaces); returns where the next value starts."""
    fit(s, x + 0.3 * size, y, "/", size, right=right, fill=MUTED)
    return x + 0.3 * size + _adv("/", size, False) + 0.3 * size


def hl(s, x, y, w, h):
    """A yellow band behind a corrected cell; drawn before the text it marks."""
    s.rect(x, y, w, h, NEW_FILL)


CORRECTED_20 = {("Llama-2-7B", "gated"): "7.69"}            # 11-02 (the user: "fix it and highlight it"): T202's last-8 gate instead of T193's 7.84
DECK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "slides", "11162026")


def data(name):
    return json.load(open(os.path.join(DECK, "data", name)))


# ---------------------------------------------------------------------------------------------- slide 14, as presented on 11-02
PRESENTED_14 = (("Llama-3-8B", "busy, 8 requests", "7.29", "4.67", "4.62"),                    # 11-06: Llama-3 first, the headline model (the lab's style)
                ("Llama-3-8B", "overloaded, 32 requests", "40.13", "25.41", "25.46"),
                ("Qwen2.5-7B", "busy", "6.73", "3.72", "3.71"),
                ("Qwen2.5-7B", "overloaded", "38.09", "21.14", "21.10"),
                ("Llama-2-7B", "busy", "7.74", "7.76", "10.93"),
                ("Llama-2-7B", "overloaded", "42.25", "42.60", "64.02"))
KEYS_14 = ("Llama-3-8B | busy (up to 8)", "Llama-3-8B | overloaded (up to 32)", "Qwen2.5-7B | busy (up to 8)", "Qwen2.5-7B | overloaded (up to 32)",
           "Llama-2-7B | busy (up to 8)", "Llama-2-7B | overloaded (up to 32)")


def fig_14(out):
    s = Svg("Slide 14 as presented on 11-02: mean time to first token, LMCache always recompute, decision 1 (load or recompute), LMCache "
            "always load; three models at the busy and the overloaded load")
    qline(s, "Q1")
    head(s, "TTFT: comparison with LMCache", "Mean time to first token per request, seconds; 1,000 requests per run, each cell the mean of two runs.")
    cols = ((40, 190, "MODEL", ""), (194, 400, "WORKLOAD", "requests offered at once"), (404, 660, "ALWAYS RECOMPUTE", "LMCache official code, loading off; s"),
            (664, 920, "DECISION 1", "load or recompute, our rule at admission; s"), (924, 1240, "ALWAYS LOAD", "LMCache official code, as shipped; s"))
    y_end = 164 + (len(PRESENTED_14) - 1) * 44 + 16
    two_row_header(s, cols, y_end)
    for i, (model, load, never, rule_, ship) in enumerate(PRESENTED_14):
        y = 164 + i * 44
        fit(s, 40, y, model, 15, right=190, fill=INK, weight="bold"); fit(s, 194, y, load, 13, right=400, fill=MUTED)
        for x, v, r in ((404, never, 660), (664, rule_, 920), (924, ship, 1240)):
            fit(s, x, y, v, 17, right=r, fill=GREEN if is_best(v, (never, rule_, ship)) else INK, weight="bold")
        s.line(40, y + 16, 1240, y + 16, GRID, 0.8)
    fit(s, 40, y_end + 26, "Cached hits of 6,656 tokens (Llama) and 3,328 (Qwen); the GPU batch B = 4; busy = bursts of up to 8 requests, overloaded = up to 32; 1,000 requests per run.", 12, right=1240, fill=INK)
    fit(s, 40, y_end + 46, "Our rule at admission prices, from the state measured at that moment, three ways to serve a hit (recompute all, load the CPU part, load all) and takes the cheapest.", 12, right=1240, fill=MUTED)
    fit(s, 40, y_end + 66, "What each cell hides -- how many hits the rule loaded or recomputed, and why -- is on the next slide.", 12, right=1240, fill=MUTED)
    best_legend(s)
    within, below = [], []                                                 # 11-06: the claim against the better fixed policy, in percent
    for _, _, never, rule_, ship in PRESENTED_14:
        n, z, a = float(never), float(rule_), float(ship); b, w = min(n, a), max(n, a)
        within.append(100 * (z - b) / b); below.append(100 * (w - z) / w)
    footer(s, 694, f"Decision 1 is within {max(within):.0f} % of the better fixed policy on every model and load, and {min(below):.0f}-{max(below):.0f} % below the worse one, "
           "without being told which.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 14_1: what the rule did, and why
FLOW_1 = (("A request arrives and waits in the queue", "seconds under load; the running set is full"),
          ("At admission: LMCache's lookup -- the hit's chunks per tier", "on the GPU (its prefix cache) | in CPU memory | on the SSD; 256 tokens a chunk"),
          ("Measured at that moment, by the workers and the scheduler", "p: us per token from the batch's last prefills; R_S: MB/s from the last SSD reads; W_S: how long the last loads waited on the drive; t0: a read's fixed cost; R_C: the CPU copy, at most the host link"),
          ("Three prices", "recompute all = p x tokens | the CPU part = bytes_C / R_C + p x the rest | load all = W_S + t0 + bytes_S / R_S + bytes_C / R_C"),
          ("The cheapest wins; a tie loads less; a probe keeps R_S measured", "LMCache loads the chosen chunks, vLLM prefills the rest; milliseconds per decision"))


def fig_14_1(out):
    d = data("breakdown14.json")
    s = Svg("Slide 14.1: the flow of decision 1 with its measured inputs, and the per-decision breakdown behind every cell of slide 14 -- hits, "
            "how many loaded or recomputed, the two prices at the hit, and the rule against the per-request oracle")
    qline(s, "Q1", "the why")
    head(s, "What the rule did, and why: every hit priced at admission",
         "Left: the flow and its measured inputs. Right: per cell of the previous slide, what the rule chose, the prices it saw, the per-request oracle.")
    # ---- the flow
    x0, w, y = 40, 460, 112
    for k, (title, detail) in enumerate(FLOW_1):
        lines = wrap(detail, 10, w - 36)
        h = 34 + 13 * len(lines)
        col = (SLATE, BLUE, AMBER, PURPLE, GREEN)[k]
        rrect(s, x0, y, w, h, _blend(col, 0.08), stroke=col, sw=1.4, rx=6)
        fit(s, x0 + 14, y + 18, f"{k + 1}  {title}", 11, right=x0 + w - 8, fill=INK, weight="bold")
        para(s, x0 + 14, y + 33, lines, size=10, lh=13, right=x0 + w - 8, fill=INK)
        if k < len(FLOW_1) - 1:
            arrow_v(s, x0 + 40, y + h + 2, y + h + 14, MUTED, width=1.4, size=5)
        y += h + 18
    # ---- the table
    X = 530
    cols = ((X, X + 110, "CELL", ""), (X + 114, X + 158, "HITS", "of 1,000"), (X + 162, X + 230, "LOADED", "whole+CPU"), (X + 234, X + 302, "RECOMP", "hits"),
            (X + 306, X + 346, "p", "us/token"), (X + 350, X + 400, "R_S", "MB/s"), (X + 404, X + 458, "W_S", "ms, p50"),
            (X + 462, X + 562, "PRICED", "load vs recomp, ms"), (X + 566, 1240, "RULE / ORACLE", "mean TTFT, ms"))
    y_end = 164 + (len(KEYS_14) - 1) * 36 + 16
    for xx, right, name, unit in cols:
        label(s, xx, 116, name, MUTED, size=9, right=right)
        if unit:
            fit(s, xx, 129, unit, 9, right=right, fill=MUTED)
    s.line(X, 136, 1240, 136, GRID, 1)
    for i, key in enumerate(KEYS_14):
        rows = d[key]; y = 164 + i * 36
        model, load = key.split(" | ")
        fit(s, X, y, model, 11, right=X + 110, fill=INK, weight="bold"); fit(s, X, y + 12, load, 9, right=X + 110, fill=MUTED)
        mean = lambda f: st.mean(f(r) for r in rows)  # noqa: E731
        loaded = mean(lambda r: r["classes"].get("all", 0) + r["classes"].get("cpu", 0) + r["classes"].get("probe", 0))
        cells = ((X + 114, f"{mean(lambda r: r['n_hit']):.0f}", X + 158), (X + 162, f"{loaded:.0f}", X + 230), (X + 234, f"{mean(lambda r: r['classes'].get('recompute', 0)):.0f}", X + 302),
                 (X + 306, f"{mean(lambda r: r['p_us']):.0f}", X + 346), (X + 350, f"{mean(lambda r: r['rS_mbps'] or 0):,.0f}", X + 400), (X + 404, f"{mean(lambda r: r['wS_ms_p50']):,.0f}", X + 458),
                 (X + 462, f"{mean(lambda r: r['t_load_ms']):,.0f} vs {mean(lambda r: r['t_rec_ms']):,.0f}", X + 562),
                 (X + 566, f"{mean(lambda r: r['mean']['rule']):,.0f} vs {mean(lambda r: r['oracle']):,.0f}", 1240))
        for xx, v, r in cells:
            fit(s, xx, y, v, 11, right=r, fill=INK)
        better = mean(lambda r: r["load_better_share"])
        fit(s, X + 566, y + 12, f"load better for {better:.2f} of hits", 9, right=1240, fill=MUTED)
        s.line(X, y + 16, 1240, y + 16, GRID, 0.8)
    yb = y_end + 20
    notes = ("Two-run means; loaded = loaded whole + the CPU part only. The oracle: for each request the better of LMCache's two fixed runs, paired by request id -- the bound no per-hit choice can beat.",
             "Why Llama-2 recomputes: the run writes 2.2 TB of KV to the drive, so a load waits 1.3-1.8 s in the drive's queue (W_S) and reads 0.85 GB per rank; 3,328 tokens prefill in 0.9-1.1 s. Qwen2.5 and Llama-3: W_S at most 0.35 s, reads of 0.05-0.25 s.",
             "What it says to 'better than both': the rule sits within 30-200 ms of the oracle in every cell -- at most 2-3 % is left to any per-hit choice at these loads. The gains must come from elsewhere: the wait before admission (slide 20).")
    for k, t in enumerate(notes):
        lines = wrap(t, 10, 690)
        para(s, X, yb + k * 44, lines, size=10, lh=12, right=1240, fill=INK if k else MUTED)
    footer(s, 694, "Llama-2 recomputes because the drive's queue wait alone exceeds the prefill; the others load; the rule is within 3 % of the per-request oracle.", 15)
    write(s, out)



# ---------------------------------------------------------------------------------------------- slide 16, as presented (the deck's slide 23, "Another job on the SSD")
PRESENTED_16 = (("Qwen2.5-7B", "Other job writing to SSD", "6.14", "6.16", "19.23"), ("Qwen2.5-7B", "SSD quiet", "7.32", "4.65", "4.55"), ("Qwen2.5-7B", "Whole Run", "6.73", "5.41", "11.89"),
                ("Llama-3-8B", "Other job writing to SSD", "6.76", "6.85", "23.4"), ("Llama-3-8B", "SSD quiet", "7.74", "5.39", "4.94"), ("Llama-3-8B", "Whole Run", "7.25", "6.12", "14.14"),
                ("Llama-2-7B", "Other job writing to SSD", "7.03", "7.22", "41.82"), ("Llama-2-7B", "SSD quiet", "8.39", "8.51", "11.38"), ("Llama-2-7B", "Whole Run", "7.71", "7.87", "26.6"))
PHASES_16 = (("0-249", "quiet"), ("250-499", "job writing"), ("500-749", "quiet"), ("750-999", "job writing"))


def fig_16(out):   # RETIRED from the deck 11-07 (the user: 16_2 supersedes it); kept with its presented numbers for the record
    s = Svg("Slide 16 as presented on 11-02 (the deck's slide 23, from its appendix): another job on the SSD -- mean TTFT under LMCache always recompute, "
            "decision 1 and LMCache always-load, per model, while the other job writes, on the quiet drive and over the whole run")
    qline(s, "Q1")
    head(s, "Another job on the SSD", "Mean time to first token per request, seconds; 1,000 requests per run, each cell the mean of two runs; the other job writes for half of them.")
    cols = ((40, 190, "MODEL", ""), (194, 440, "WORKLOAD", "requests"), (444, 700, "ALWAYS RECOMPUTE", "LMCache, loading off; s"),
            (704, 940, "DECISION 1", "load or recompute at the hit; s"), (944, 1240, "ALWAYS LOAD", "LMCache as shipped; s"))
    y_end = 164 + (len(PRESENTED_16) - 1) * 34 + 14
    two_row_header(s, cols, y_end)
    for i, (model, phase, never, rule_, ship) in enumerate(PRESENTED_16):
        y = 164 + i * 34
        if i % 3 == 0:
            fit(s, 40, y, model, 14, right=190, fill=INK, weight="bold")
        fit(s, 194, y, phase, 12, right=440, fill=INK if phase == "Whole Run" else MUTED, weight="bold" if phase == "Whole Run" else None)
        for x, v, r in ((444, never, 700), (704, rule_, 940), (944, ship, 1240)):
            fit(s, x, y, v, 15, right=r, fill=GREEN if is_best(v, (never, rule_, ship)) else INK, weight="bold")
        s.line(40, y + 14, 1240, y + 14, GRID, 1.2 if i % 3 == 2 else 0.6)
    yb = y_end + 26
    label(s, 40, yb, "REQUESTS", MUTED, size=10, right=190); label(s, 40, yb + 16, "SSD", MUTED, size=10, right=190)
    for k, (rng, state) in enumerate(PHASES_16):
        x = 194 + k * 200
        fit(s, x, yb, rng, 12, right=x + 190, fill=INK, weight="bold")
        fit(s, x, yb + 16, state, 12, right=x + 190, fill=RED if state != "quiet" else GREEN, weight="bold")
    fit(s, 1000, yb + 8, "Whole run: all 1,000", 12, right=1240, fill=MUTED)
    fit(s, 40, yb + 44, "Busy load (up to 8), B = 4; the other job writes to the SSD at full speed in two phases. On Qwen2.5 and Llama-3 the better fixed policy flips with the drive; Llama-2 stays never-load.", 12, right=1240, fill=INK)
    fit(s, 40, yb + 64, "What each cell hides -- how many hits decision 1 loaded, probed or recomputed in each phase, and what it read from the drive -- is on the next slide.", 12, right=1240, fill=MUTED)
    best_legend(s)
    footer(s, 694, "Decision 1 follows the drive: within 0.2 s of the better fixed policy in every phase; over the run 1.3 s (Qwen2.5), 1.1 s (Llama-3) ahead of both.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 16_1: what the rule did on the shared drive, and why
FLOW_16 = (("A second job writes to the same SSD for half the run", "requests 250-499 and 750-999 at the drive's full speed (a 1.5 TB cap a phase); quiet for 0-249 and 500-749; the same index ranges in every arm"),
           ("At every hit decision 1 reads the drive, not a model of it", "R_S: MB/s from the last SSD reads; W_S: how long the last loads waited on the drive; p: us per token from the batch; t0: a read's fixed cost"),
           ("A one-chunk probe keeps the drive measured", "a decision that declines every hit would stop seeing the drive: it loads one chunk when its last sample is old, so R_S and W_S follow the writer starting and stopping"),
           ("Three prices, the cheapest wins", "recompute all = p x tokens | the CPU part = bytes_C / R_C + p x the rest | load all = W_S + t0 + bytes_S / R_S + bytes_C / R_C; a tie loads less"),
           ("Read by phase, paired by request", "decision 1's TTFT against never-load and LMCache as shipped on the same requests; the per-request oracle: the better fixed run per request"))
ROWS_16_1 = (("Qwen2.5-7B", "quiet"), ("Qwen2.5-7B", "writing"), ("Qwen2.5-7B", "whole"), ("Llama-3-8B", "quiet"), ("Llama-3-8B", "writing"), ("Llama-3-8B", "whole"),
             ("Llama-2-7B", "quiet"), ("Llama-2-7B", "writing"), ("Llama-2-7B", "whole"))


def fig_16_1(out):
    d = data("shared.json")
    s = Svg("Slide 16.1: the shared-drive experiment explained -- the writer's schedule, what decision 1 reads at every hit, the probe, the three prices; "
            "per model and phase, how many hits decision 1 loaded, probed or recomputed, the drive's rate and wait it read, the prices, and its TTFT against the fixed runs and the oracle")
    qline(s, "Q1", "the why")
    head(s, "What decision 1 did on the shared drive, and why",
         "Left: the experiment and its measured inputs. Right: per model and phase of the previous slide, what decision 1 chose, what it read, where it landed.")
    x0, w, y = 40, 440, 112
    for k, (title, detail) in enumerate(FLOW_16):
        lines = wrap(detail, 10, w - 36)
        h = 34 + 13 * len(lines)
        col = (RED, BLUE, AMBER, PURPLE, GREEN)[k]
        rrect(s, x0, y, w, h, _blend(col, 0.08), stroke=col, sw=1.4, rx=6)
        fit(s, x0 + 14, y + 18, f"{k + 1}  {title}", 11, right=x0 + w - 8, fill=INK, weight="bold")
        para(s, x0 + 14, y + 33, lines, size=10, lh=13, right=x0 + w - 8, fill=INK)
        if k < len(FLOW_16) - 1:
            arrow_v(s, x0 + 40, y + h + 2, y + h + 14, MUTED, width=1.4, size=5)
        y += h + 18
    X = 510
    cols = ((X, X + 98, "CELL", ""), (X + 102, X + 144, "HITS", ""), (X + 148, X + 192, "LOAD", "all+CPU"), (X + 198, X + 250, "PROBE", "1 chunk"), (X + 256, X + 320, "RECOMP", ""),
            (X + 326, X + 366, "R_S", "MB/s"), (X + 372, X + 412, "W_S", "ms, p50"), (X + 418, X + 508, "PRICED", "load vs recomp"), (X + 514, X + 656, "D1 / N / S", "decision 1 / never / ship, ms"), (X + 662, 1240, "ORACLE", "ms"))
    y_end = 164 + (len(ROWS_16_1) - 1) * 36 + 16
    for xx, right, name, unit in cols:
        label(s, xx, 116, name, MUTED, size=9, right=right)
        if unit:
            fit(s, xx, 129, unit, 9, right=right, fill=MUTED)
    s.line(X, 136, 1240, 136, GRID, 1)
    for i, (model, phase) in enumerate(ROWS_16_1):
        p = d[model]["phases"][phase]; y = 164 + i * 36
        fit(s, X, y, model if phase == "quiet" else "", 11, right=X + 98, fill=INK, weight="bold")
        fit(s, X, y + 12, {"quiet": "SSD quiet", "writing": "job writing", "whole": "whole run"}[phase], 9, right=X + 98, fill=RED if phase == "writing" else MUTED)
        c = p["classes"]; loaded = c.get("all", 0) + c.get("cpu", 0)
        vals = ((X + 102, f"{p['n_hit']:.0f}", X + 144), (X + 148, f"{loaded:.0f}", X + 192), (X + 198, f"{c.get('probe', 0):.0f}", X + 250), (X + 256, f"{c.get('recompute', 0):.0f}", X + 320),
                (X + 326, f"{p['rS_mbps']:,.0f}" if p["rS_mbps"] else "--", X + 366), (X + 372, f"{p['wS_ms_p50']:,.0f}" if p["wS_ms_p50"] is not None else "--", X + 412),
                (X + 418, f"{p['t_load_ms']:,.0f} vs {p['t_rec_ms']:,.0f}" if p["t_load_ms"] else "--", X + 508),
                (X + 662, f"{p['oracle']:,.0f}", 1240))
        for xx, v, r in vals:
            fit(s, xx, y, v, 10, right=r, fill=INK, weight="bold" if phase == "whole" else None)
        trio = (p["rule"], p["never"], p["ship"]); xx = X + 514; bold = phase == "whole"
        for j, v in enumerate(trio):
            txt = f"{v:,.0f}"
            fit(s, xx, y, txt, 10, right=X + 656, fill=GREEN if is_best(v, trio) else INK, weight="bold" if (bold or is_best(v, trio)) else None)
            xx += _adv(txt, 10, bold or is_best(v, trio))
            if j < 2:
                xx = slash(s, xx, y, 10, X + 656)
        if p["load_better_share"] is not None:
            fit(s, X + 514, y + 12, f"load better for {p['load_better_share']:.2f} of hits", 9, right=X + 656, fill=MUTED)
        s.line(X, y + 16, 1240, y + 16, GRID, 1.2 if phase == "whole" else 0.6)
    yb = y_end + 20
    notes = ("Two-run means; loaded = loaded whole + the CPU part only; a probe loads one chunk to re-measure the drive. The oracle: the better of the two fixed runs per request, paired by id.",
             "While the job writes, R_S collapses and W_S runs to seconds, so decision 1 recomputes most hits (and loads only CPU parts); on the quiet drive it loads on Qwen2.5 and Llama-3 and recomputes on Llama-2 (512 KB a token). The flip is read from the drive, not scheduled.",
             "Decision 1 sits within 0.2 s of the better fixed policy in every phase and 0.1-0.4 s from the oracle; the probes are its price for measuring a drive it has stopped using.")
    for k, t in enumerate(notes):
        para(s, X, yb + k * 44, wrap(t, 10, 710), size=10, lh=12, right=1240, fill=INK if k else MUTED)
    best_legend(s, "the lowest of decision 1 / never / ship in each row (the oracle is a bound, not a run)")
    footer(s, 694, "It recomputes while the other job writes and loads when the drive is quiet, because it reads the drive at every hit; no fixed policy can.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 16_2: the three baselines in the same sessions (T219, B)
MODELS_16_2 = ("Llama-3-8B", "Qwen2.5-7B", "Llama-2-7B")      # 11-05: Llama-2 via L (T223), its own bars: a tie with the best is the registered expectation
SHORT_16_2 = {"Llama-3-8B": "Llama-3", "Qwen2.5-7B": "Qwen2.5", "Llama-2-7B": "Llama-2", "Gemma-3-4B": "Gemma-3"}
QUEUED_16_2 = {"Gemma-3-4B": "queued: after Qwen3-8B, only if the chain is early (sessions u8 / v8)"}   # 11-07: G3 (T234), the chain's fallback
PHASE_NAMES_16_2 = (("writing", "Other job writing to SSD"), ("quiet", "SSD quiet"), ("whole", "Whole Run"))
BASE_16_2 = (("n", "always recompute"), ("a", "always load"), ("e", "the estimate"))


def fig_16_2(out):
    _fig_16_2(out, MODELS_16_2)


def fig_16_2_G3(out):
    """11-07: the 16_2 table for Gemma-3-4B alone (T234, G3: B's design on Prof. Du's third model) -- its own slide, so 16_2 keeps its three
    rows and its notes; created when the task starts, filled as its arms bank."""
    return _fig_16_2(out, ("Gemma-3-4B",), "t234.json")


def _fig_16_2(out, models, json_name="t219.json"):
    d = data(json_name)
    if json_name != "t219.json" and not any(r for m in models for r in d[m]["runs"] if r):   # 11-07 (the user): a per-task slide exists only once it runs
        return False
    s = Svg("Slide 16: decision 1 against all three baselines on the shared drive, in the same sessions -- LMCache always recompute, LMCache always "
            "load and the offline estimate after Mooncake's Algorithm 1 -- per model, while the other job writes, on the quiet drive and over the run")
    qline(s, "Q1")
    head(s, "Another job on the SSD: decision 1 against all three baselines, same sessions",
         "Mean TTFT per request, s; all four arms in each session, 1,000 requests each; each cell the mean of two runs.")
    cols = ((40, 170, "MODEL", ""), (174, 350, "WORKLOAD", "requests"), (354, 540, "ALWAYS RECOMPUTE", "LMCache, loading off; s"), (544, 690, "ALWAYS LOAD", "LMCache as shipped; s"),
            (694, 840, "THE ESTIMATE", "after Mooncake; s"), (844, 980, "DECISION 1", "read at the hit; s"), (984, 1240, "D1 MINUS BEST", "per request, run 1 / run 2; ms"))
    rows = [(m, ph, name) for m in models for ph, name in PHASE_NAMES_16_2]
    y_end = 164 + (len(rows) - 1) * 38 + 18
    two_row_header(s, cols, y_end)
    for i, (model, ph, name) in enumerate(rows):
        c = d[model]; runs = [r for r in c["runs"] if r]; y = 164 + i * 38
        if ph == "writing":
            fit(s, 40, y, model, 14, right=170, fill=INK, weight="bold")
            if c["n_runs"] == 2:
                fit(s, 40, y + 14, c["verdict"], 9, right=170, fill=GREEN if c["verdict"] in ("CONFIRMS", "TIES THE BEST") else RED, weight="bold")
        fit(s, 174, y, name, 12, right=350, fill=INK if ph == "whole" else MUTED, weight="bold" if ph == "whole" else None)
        if not runs:
            fit(s, 354, y, QUEUED_16_2.get(model, "runs tonight (sessions u8 / v8)"), 12, right=980, fill=MUTED)
            s.line(40, y + 18, 1240, y + 18, GRID, 1.2 if ph == "whole" else 0.6); continue
        m = {k: sum(r["ttft_s"][k][ph] for r in runs) / len(runs) for k in ("n", "a", "e", "z")}
        best = min(m, key=m.get)
        for (x0, x1), k in zip(((354, 540), (544, 690), (694, 840), (844, 980)), ("n", "a", "e", "z")):
            fit(s, x0, y, f"{m[k]:.2f}", 15, right=x1, fill=GREEN if k == best else INK, weight="bold")
        bx = min(("n", "a", "e"), key=m.get)
        dd = [r["d"][ph][bx][0] for r in runs]
        col = GREEN if all(v < -300 for v in dd) else (RED if all(v > 300 for v in dd) else INK)
        fit(s, 984, y, " / ".join(f"{v:+,.0f}" for v in dd) + ("" if len(runs) == 2 else " / running"), 14, right=1240, fill=col, weight="bold")
        fit(s, 984, y + 13, "against " + dict(BASE_16_2)[bx], 9, right=1240, fill=MUTED)
        s.line(40, y + 18, 1240, y + 18, GRID, 1.2 if ph == "whole" else 0.6)
    yb = y_end + 24
    label(s, 40, yb, "REQUESTS", MUTED, size=10, right=170); label(s, 40, yb + 16, "SSD", MUTED, size=10, right=170)
    for k, (rng, state) in enumerate(PHASES_16):
        x = 174 + k * 200
        fit(s, x, yb, rng, 12, right=x + 190, fill=INK, weight="bold")
        fit(s, x, yb + 16, state, 12, right=x + 190, fill=RED if state != "quiet" else GREEN, weight="bold")
    fit(s, 1000, yb + 8, "Whole run: all 1,000", 12, right=1240, fill=MUTED)
    l3 = [r for r in d["Llama-3-8B"]["runs"] if r] if "Llama-3-8B" in models else []
    if l3:
        ld = lambda cl: cl.get("all", 0) + cl.get("cpu", 0)  # noqa: E731
        e_l = sum(ld(r["classes"]["e"]) for r in l3) / len(l3); e_n = sum(sum(r["classes"]["e"].values()) for r in l3) / len(l3)
        z_l = sum(ld(r["classes"]["z"]) for r in l3) / len(l3)
        notes = ("All four arms in the same sessions (u8 forward, v8 reverse), up to 8 offered, B = 4; the other job writes to the SSD at full speed on requests "
                 "250-499 and 750-999. Slide 16 (other sessions) had Llama-3 at 7.25 / 6.12 / 14.14 s for always recompute / decision 1 / always load.",
                 f"The estimate prices a load from constants fitted on the quiet drive: on Llama-3 it loads {'every hit' if e_l >= e_n - 0.5 else f'{e_l:.0f} of {e_n:.0f} hits'} ({e_n:.0f}; decision 1 loads {z_l:.0f}). "
                 "It cannot see the writer, so while the job writes it pays what always load pays; on the quiet drive it is as good as always load.",
                 "Decision 1 recomputes while the job writes and loads on the quiet drive: within each phase the better fixed policy is a little ahead of it, "
                 "but no fixed policy is ahead in both, so over the run it is first.")
        for k, t in enumerate(notes):
            para(s, 40, yb + 50 + k * 40, wrap(t, 11, 1180), size=11, lh=14, right=1240, fill=INK if k else MUTED)
    if models == ("Gemma-3-4B",):
        notes = ("Why this model: Prof. Du's third model (Floodgate). 34 layers, 5 of every 6 with a 1,024-token sliding window, so of a 6.7k-token hit only "
                 "the global layers' KV is reusable beyond the window (about 40 KB a token against Llama-3's 128): a load is small and a recompute cheap.",
                 "Said before the run: decision 1 ties always-recompute or leads it by little, and beats always-load and the estimate, which pay the writer's "
                 "queue on every hit. Goal 2 on a third model; nothing for goal 1 to hide. The estimate's constants come from a pilot (decision 1 alone, k8).",
                 "B's design on one GPU (TP=1): up to 8 offered, B = 4, 1,000 requests of hiloc4800G3 (Gemma's tokenizer, 6,766 tokens a request), the CPU tier "
                 "24 GB, the other job writing to the SSD on requests 250-499 and 750-999; sessions u8 (forward), v8 (reverse).")
        for k, t in enumerate(notes):
            para(s, 40, yb + 50 + k * 40, wrap(t, 11, 1180), size=11, lh=14, right=1240, fill=INK if k else MUTED)
    done = [m for m in models if d[m]["n_runs"] == 2]
    word = {"CONFIRMS": "beats all three", "TIES THE BEST": "ties the best, beats the other two",
            "REFUTES / CONFIRMS": "trails the best, beats always load", "INCONCLUSIVE / CONFIRMS": "near the best, beats always load",
            "REFUTES / REFUTES": "trails always recompute, beats always load"}   # Llama-2 (L, 11-06): the probe's reads in the writer's queue
    if done:
        txt = "Over the run, in both runs, decision 1 " + "; ".join(f"{word.get(d[m]['verdict'], d[m]['verdict'])} on {SHORT_16_2[m]}" for m in done)
        left = [SHORT_16_2[m] for m in models if m not in done]
        txt += f"; {', '.join(left)} runs tonight (L)." if left else "."
    else:
        txt = "Decision 1 against all three baselines in the same sessions: the cells fill as the runs bank."
    best_legend(s)
    footer(s, 694, txt, 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 17, as presented, corrected
PRESENTED_17 = (("up to 8", "2.82", "4.57", "4.68", "4.07", "4.29"), ("up to 16", "9.62", "12.09", "11.49", "9.75", "9.92"), ("up to 32", "23.26", "25.08", "23.26", "21.91", "22.01"))
CORRECTED_17 = {("up to 32", 0): "26.26", ("up to 32", 1): "25.08"}   # the 11-02 row had slipped one column: 25.08 is the rule alone, 23.26 the wait


def fig_17(out):
    s = Svg("Slide 17 as presented on 11-02 -- the preload on Llama-3-8B at bursts of up to 8, 16 and 32 -- with the up-to-32 row corrected and the "
            "corrected cells highlighted, and the rule-alone runs' mean queue wait beside each load")
    qline(s, "Q2")
    head(s, "The preload on Llama-3-8B", "Mean TTFT per request, s, at bursts of up to 8, 16 and 32 requests; two runs each; the wait: the rule-alone runs' mean queue wait.")
    cols = ((40, 210, "LOAD", "requests offered at once"), (214, 456, "LMCACHE OFFICIAL", "loads every hit at admission; s"), (460, 702, "DECISION 1", "load or recompute, at admission; s"),
            (706, 968, "DECISION 1 + PRELOAD", "every hit read into CPU memory while it waits; s"), (972, 1240, "DECISION 1 + DECISION 2", "the preload only where the read fits the wait; s"))
    y_end = 164 + (len(PRESENTED_17) - 1) * 56 + 30
    two_row_header(s, cols, y_end)
    for i, (load, wait, *vals) in enumerate(PRESENTED_17):
        y = 164 + i * 56
        fit(s, 40, y, load, 15, right=210, fill=INK, weight="bold"); fit(s, 40, y + 20, f"queue wait {wait} s", 10, right=210, fill=MUTED)
        now = [CORRECTED_17.get((load, j), v) for j, v in enumerate(vals)]
        for j, ((x, _, _, _), v) in enumerate(zip(cols[1:], vals)):
            if (load, j) in CORRECTED_17:
                v = CORRECTED_17[(load, j)]; hl(s, x - 4, y - 18, 236, 30)
            fit(s, x, y, v, 17, right=x + 200, fill=GREEN if is_best(v, now) else INK, weight="bold")
        s.line(40, y + 30, 1240, y + 30, GRID, 0.8)
    hl(s, 36, y_end + 12, 1208, 36)
    fit(s, 40, y_end + 26, "Corrected: on 11-02 the up-to-32 row read 25.08 / 23.26 in its first two cells -- decision 1's own TTFT and the mean queue wait had slipped one column to the left.", 11, right=1240, fill=INK)
    fit(s, 40, y_end + 41, "LMCache official at up to 32 is 26.26 s (its own two runs, T210); decision 1 alone 25.08 s; the preload and the gated choice were right.", 11, right=1240, fill=INK)
    fit(s, 40, y_end + 66, "Each cell the mean of two runs; the preload cells at 8, 16 and 32 and the gated cells come from sessions of their own (slide 21 of the 11-02 deck names them).", 12, right=1240, fill=MUTED)
    best_legend(s)
    footer(s, 694, "On Llama-3 the preload's gain grows with the wait, 0.61 to 3.16 s a request; decision 2 keeps most of it at every load.", 15)
    write(s, out)

# ---------------------------------------------------------------------------------------------- slide 17_1: where the time goes as the wait grows
LOADS_17 = ("up to 8", "up to 16", "up to 32")


def fig_17_1(out):
    d = data("loads.json")
    s = Svg("Slide 17.1: the preload-at-longer-waits experiment explained -- the flow of decision 2 and its inputs; per load (up to 8, 16, 32) and arm on "
            "Llama-3, the queue wait and the service after admission, the drive's reads, the store path, the decode speed, the preloads at admission, and the "
            "paired change in TTFT by request class")
    qline(s, "Q2", "the why")
    head(s, "Where the time goes as the wait grows: Llama-3 at up to 8, 16 and 32",
         "Left: the flow of decision 2 and its inputs. Right: per load and arm, the wait and the service, the drive, the preloads, the decode speed.")
    x0, w, y = 40, 430, 112
    for k, (title, detail) in enumerate(FLOW_2):
        lines = wrap(detail, 10, w - 36)
        h = 34 + 13 * len(lines)
        col = (SLATE, BLUE, AMBER, PURPLE, GREEN)[k]
        rrect(s, x0, y, w, h, _blend(col, 0.08), stroke=col, sw=1.4, rx=6)
        fit(s, x0 + 14, y + 18, f"{k + 1}  {title}", 11, right=x0 + w - 8, fill=INK, weight="bold")
        para(s, x0 + 14, y + 33, lines, size=10, lh=13, right=x0 + w - 8, fill=INK)
        if k < len(FLOW_2) - 1:
            arrow_v(s, x0 + 40, y + h + 2, y + h + 14, MUTED, width=1.4, size=5)
        y += h + 18
    X = 500
    cols = ((X, X + 92, "ARM", ""), (X + 96, X + 150, "TTFT", "s"), (X + 154, X + 206, "WAIT", "queue, s"), (X + 210, X + 272, "AFTER", "admission"),
            (X + 276, X + 338, "DRIVE", "read, GB"), (X + 342, X + 404, "STORE", "waits"), (X + 408, X + 462, "STEP", "decode ms"), (X + 466, 1240, "PRELOADS AT ADMISSION", "whole in CPU | part | still on disk"))
    for xx, right, name, unit in cols:
        label(s, xx, 116, name, MUTED, size=9, right=right)
        if unit:
            fit(s, xx, 129, unit, 9, right=right, fill=MUTED)
    s.line(X, 136, 1240, 136, GRID, 1)
    y = 158
    NAMES = {"ship": "as shipped", "rule": "decision 1", "preload": "+ preload", "gated": "+ decision 2"}
    for load in LOADS_17:
        fit(s, X, y, f"Llama-3-8B, {load}", 11, right=X + 200, fill=INK, weight="bold"); y += 15
        blk = load
        for k in ARMS_20:
            r = d[load][k]; w_ = r["wait_s"]
            pf = r["pf"]
            pre = f"{pf['pf_admit_cpu_only']} | {pf['pf_admit_mixed']} | {pf['pf_admit_disk_only']}" if pf else "--"
            tt = [d[blk][kk]["ttft_ms"] for kk in ARMS_20]
            vals = ((X, NAMES[k], X + 92, INK), (X + 96, f"{r['ttft_ms'] / 1e3:.2f}", X + 150, GREEN if is_best(r["ttft_ms"], tt) else INK), (X + 154, f"{w_:.2f}", X + 206, INK), (X + 210, f"{r['ttft_ms'] / 1e3 - w_:.2f}", X + 272, INK),
                    (X + 276, f"{r['read_gb']:,.0f}", X + 338, RED if r["read_gb"] > 300 else INK), (X + 342, "/".join(str(x) for x in r["waits"]), X + 404, RED if max(r["waits"]) > 0 else INK),
                    (X + 408, f"{r['decode_ms']:.0f}", X + 462, INK), (X + 466, pre, 1240, INK))
            for xx, v, rr, c in vals:
                fit(s, xx, y, v, 10, right=rr, fill=c, weight="bold" if c == GREEN else "normal")
            y += 14
        y += 6
    s.line(X, y - 2, 1240, y - 2, GRID, 0.8)
    label(s, X, y + 12, "PAIRED WITH DECISION 1 ALONE: MEAN CHANGE IN TTFT BY CLASS, MS", MUTED, size=9, right=1240)
    y += 26
    for load in LOADS_17:
        for arm, key in (("+ preload", "preload_by_class"), ("+ decision 2", "gated_by_class")):
            parts = []
            for cls, name in CLASSES:
                v = d[load].get(key, {}).get(cls)
                if v:
                    n = sum(x[0] for x in v) / len(v); dm = sum(x[1] for x in v) / len(v)
                    parts.append(f"{name} (n {n:.0f}) {dm:+,.0f}")
            fit(s, X, y, f"{load}, {arm}:", 9, right=X + 150, fill=INK, weight="bold")
            fit(s, X + 152, y, "; ".join(parts), 9, right=1240, fill=INK)
            y += 12
    notes = ("Two runs per cell; the preload arms and the gated arms come from sessions of their own, each paired with the rule-alone arm of its session (slide 21 of the 11-02 deck names them).",
             "The wait is where the time is: 2.8 of 4.7 s at up to 8, 9.6 of 11.5 at 16, 23.3 of 25.1 at 32. A preload moves the hit's read into that wait, so the request admits with the hit in CPU memory and the engine spends no step on the read; the queue drains faster for everyone, misses included (-0.24 / -0.75 / -1.40 s).",
             "The drive reads the same bytes in every arm (about 210 GB): the preload moves the read, it does not add one; the CPU tier never ran short (no store waits); decode steps are 10-15 % faster with the engine unblocked. Decision 2 admits most preloads on Llama-3 (541 / 740 / 730 whole at admission) and keeps 0.48 / 1.86 / 3.07 of the 0.61 / 1.74 / 3.16 s.")
    y += 10
    for k, t in enumerate(notes):
        lines = wrap(t, 10, 730)
        para(s, X, y, lines, size=10, lh=12, right=1240, fill=INK if k else MUTED)
        y += 12 * len(lines) + 8
    best_legend(s, "the lowest TTFT of each load")
    footer(s, 694, "The queue wait is 60 to 93 % of TTFT; a preload hides the read in it and frees engine time, so the gain grows with the wait, for everyone.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 20, as presented, plus the wait
PRESENTED_20 = (("Llama-3-8B", "4.57", "4.68", "4.07", "4.29"), ("Qwen2.5-7B", "3.72", "3.73", "3.69", "3.70"), ("Llama-2-7B", "10.93", "7.64", "8.44", "7.84"))   # 11-06: Llama-3 first
ARMS_20 = ("ship", "rule", "preload", "gated")


def fig_20(out):
    d = data("breakdown20.json")
    s = Svg("Slide 20 as presented on 11-02, with the queue wait added under every cell: LMCache as shipped, decision 1 alone, decision 1 + the "
            "preload of every hit, decision 1 + decision 2 (the conditional preload); three models at the busy load")
    qline(s, "Q2")
    head(s, "Comparing <decision 1 + decision 2> with LMCache", "Mean TTFT per request, s, at the busy load (bursts of up to 8), B = 4, 1,000 requests, two runs; under each cell the mean queue wait.")
    cols = ((40, 210, "MODEL", ""), (214, 456, "LMCACHE OFFICIAL", "loads every hit at admission; s"), (460, 702, "DECISION 1", "load or recompute, at admission; s"),
            (706, 968, "DECISION 1 + PRELOAD", "every hit read into CPU memory while it waits; s"), (972, 1240, "DECISION 1 + DECISION 2", "the preload only where the read fits the wait; s"))
    y_end = 164 + (len(PRESENTED_20) - 1) * 56 + 30
    two_row_header(s, cols, y_end)
    for i, (model, *vals) in enumerate(PRESENTED_20):
        y = 164 + i * 56
        fit(s, 40, y, model, 15, right=210, fill=INK, weight="bold")
        now = [CORRECTED_20.get((model, k), v) for v, k in zip(vals, ARMS_20)]
        for (x, _, _, _), v, k in zip(cols[1:], vals, ARMS_20):
            if (model, k) in CORRECTED_20:
                v = CORRECTED_20[(model, k)]; hl(s, x - 4, y - 18, 236, 48)
            fit(s, x, y, v, 17, right=x + 200, fill=GREEN if is_best(v, now) else INK, weight="bold")
            w = d[model][k]["wait_s"]
            fit(s, x, y + 20, f"queue wait {w:.2f} s  |  after admission {float(v) - w:.2f} s", 10, right=x + 240, fill=MUTED)
        s.line(40, y + 30, 1240, y + 30, GRID, 0.8)
    fit(s, 40, y_end + 26, "decision 1 -- how many cached tokens to load at admission: none, the CPU part, or all, priced from the measured state (previous slides).", 12, right=1240, fill=INK)
    fit(s, 40, y_end + 46, "decision 2 -- at arrival, start reading the hit's SSD chunks into CPU memory while the request waits, only if the read fits the expected wait and recent reads have been finishing.", 12, right=1240, fill=INK)
    fit(s, 40, y_end + 66, "The queue wait is most of the time to first token at this load: 5-7 s of 8-11 on Llama-2, 2.5-2.8 of 4.1-4.7 on Llama-3, 2.3 of 3.7 on Qwen2.5. Where the time goes: next slide.", 12, right=1240, fill=MUTED)
    hl(s, 36, y_end + 76, 1208, 36)
    fit(s, 40, y_end + 90, "Corrected: the Llama-2 cell under decision 1 + decision 2 read 7.84 on 11-02 (the gate over the last 20 reads, T193); 7.69 is the same choice with the gate over the", 11, right=1240, fill=INK)
    fit(s, 40, y_end + 105, "last 8 reads, the version run since 10-28 (T202) -- its preloads each pay 0.7 s (next slide). Both are two-run means beside their own rule-alone runs.", 11, right=1240, fill=INK)
    best_legend(s)
    pct = {}                                                               # 11-06: decision 1 + 2 against LMCache as shipped and against the best other arm, in percent
    for model, ship, rule_, preload, gated in PRESENTED_20:
        g = float(CORRECTED_20.get((model, "gated"), gated)); best = min(float(ship), float(rule_), float(preload))
        pct[model] = (100 * (float(ship) - g) / float(ship), 100 * (g - best) / best)
    footer(s, 694, f"At the busy load decision 1 + 2 is {pct['Llama-3-8B'][0]:.0f} % below LMCache as shipped on Llama-3 ({pct['Llama-3-8B'][1]:.0f} % above the plain preload) "
           f"and {pct['Llama-2-7B'][0]:.0f} % below on Llama-2; a tie on Qwen2.5.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 20_1: where the time goes
FLOW_2 = (("At arrival: will this request wait?", "the running set is full, or others wait ahead; otherwise nothing to do"),
          ("LMCache's lookup: the hit's chunks on the SSD", "the predicted wait W_q = (ahead + 1) / the admission rate over the last 60 s"),
          ("The fit: W_S + (B_q + bytes) / R_pre <= 0.8 x W_q", "B_q: the preloads already queued; R_pre: how fast recent preloads completed; the whole hit or nothing"),
          ("Outcome gate: 0.8 of the last 8 reads done by admission", "else no preload; one request in 8 always tries, so the measuring never stops"),
          ("Read into CPU memory, pinned until admission", "dropped if its turn comes after the deadline; at admission decision 1 prices what is there"))
CLASSES = (("no hit", "misses"), ("hit, recomputed", "hits recomputed"), ("whole hit in CPU memory, loaded", "hits preloaded whole"), ("hit, part loaded", "hits part loaded"))


def fig_20_1(out):
    d = data("breakdown20.json")
    s = Svg("Slide 20.1: the flow of decision 2 with its inputs, and where the time goes behind every cell of slide 20 -- the queue wait and the "
            "service after admission, what the preload moved and what it cost the drive, the store path and the decode steps, per model and arm")
    qline(s, "Q2", "the why")
    head(s, "Where the time goes, and where the bottleneck is",
         "Left: the flow of decision 2 and its inputs. Right: per arm, the wait and the service, the drive, the CPU tier's waits, the decode speed.")
    x0, w, y = 40, 430, 112
    for k, (title, detail) in enumerate(FLOW_2):
        lines = wrap(detail, 10, w - 36)
        h = 34 + 13 * len(lines)
        col = (SLATE, BLUE, AMBER, PURPLE, GREEN)[k]
        rrect(s, x0, y, w, h, _blend(col, 0.08), stroke=col, sw=1.4, rx=6)
        fit(s, x0 + 14, y + 18, f"{k + 1}  {title}", 11, right=x0 + w - 8, fill=INK, weight="bold")
        para(s, x0 + 14, y + 33, lines, size=10, lh=13, right=x0 + w - 8, fill=INK)
        if k < len(FLOW_2) - 1:
            arrow_v(s, x0 + 40, y + h + 2, y + h + 14, MUTED, width=1.4, size=5)
        y += h + 18
    X = 500
    cols = ((X, X + 92, "ARM", ""), (X + 96, X + 150, "TTFT", "s"), (X + 154, X + 206, "WAIT", "queue, s"), (X + 210, X + 272, "AFTER", "admission"),
            (X + 276, X + 338, "DRIVE", "read, GB"), (X + 342, X + 404, "STORE", "waits"), (X + 408, X + 462, "STEP", "decode ms"), (X + 466, 1240, "PRELOADS AT ADMISSION", "whole in CPU | part | still on disk"))
    for xx, right, name, unit in cols:
        label(s, xx, 116, name, MUTED, size=9, right=right)
        if unit:
            fit(s, xx, 129, unit, 9, right=right, fill=MUTED)
    s.line(X, 136, 1240, 136, GRID, 1)
    y = 158
    NAMES = {"ship": "as shipped", "rule": "decision 1", "preload": "+ preload", "gated": "+ decision 2"}
    for model in ("Llama-2-7B", "Qwen2.5-7B", "Llama-3-8B"):
        fit(s, X, y, model, 11, right=X + 200, fill=INK, weight="bold"); y += 15
        blk = model
        for k in ARMS_20:
            r = d[model][k]; w_ = r["wait_s"]
            pf = r["pf"]
            pre = f"{pf['pf_admit_cpu_only']} | {pf['pf_admit_mixed']} | {pf['pf_admit_disk_only']}" if pf else "--"
            tt = [d[blk][kk]["ttft_ms"] for kk in ARMS_20]
            vals = ((X, NAMES[k], X + 92, INK), (X + 96, f"{r['ttft_ms'] / 1e3:.2f}", X + 150, GREEN if is_best(r["ttft_ms"], tt) else INK), (X + 154, f"{w_:.2f}", X + 206, INK), (X + 210, f"{r['ttft_ms'] / 1e3 - w_:.2f}", X + 272, INK),
                    (X + 276, f"{r['read_gb']:,.0f}", X + 338, RED if r["read_gb"] > 300 else INK), (X + 342, "/".join(str(x) for x in r["waits"]), X + 404, RED if max(r["waits"]) > 0 else INK),
                    (X + 408, f"{r['decode_ms']:.0f}", X + 462, INK), (X + 466, pre, 1240, INK))
            for xx, v, rr, c in vals:
                fit(s, xx, y, v, 10, right=rr, fill=c, weight="bold" if c == GREEN else "normal")
            y += 14
        y += 6
    s.line(X, y - 2, 1240, y - 2, GRID, 0.8)
    # the paired differences by class
    label(s, X, y + 12, "PAIRED WITH DECISION 1 ALONE: MEAN CHANGE IN TTFT BY CLASS, MS", MUTED, size=9, right=1240)
    y += 26
    for model in ("Llama-2-7B", "Qwen2.5-7B", "Llama-3-8B"):
        for arm, key in (("+ preload", "preload_by_class"), ("+ decision 2", "gated_by_class")):
            parts = []
            for cls, name in CLASSES:
                v = d[model].get(key, {}).get(cls)
                if v:
                    n = sum(x[0] for x in v) / len(v); dm = sum(x[1] for x in v) / len(v)
                    parts.append(f"{name} (n {n:.0f}) {dm:+,.0f}")
            fit(s, X, y, f"{model}, {arm}:", 9, right=X + 150, fill=INK, weight="bold")
            fit(s, X + 152, y, "; ".join(parts), 9, right=1240, fill=INK)
            y += 12
    best_legend(s, "the lowest TTFT of each model")
    footer(s, 694, "Llama-2: the preload's reads starve the drive the stores need and cost every request; Llama-3: the preload drains the queue for everyone.", 15)
    write(s, out)



# ---------------------------------------------------------------------------------------------- slide 00: Prof. Du's feedback, 11-02
ASKED = (("1", "Explain the why, per decision", "For each run: which hits were loaded, which recomputed, and why; “why is more important than the data itself” (16:03-20:30, 25:50; rec. 2 00:29)."),
         ("2", "Why does recompute win on Llama-2 at all?", "“If recompute is always better, there's no point of doing cache” -- the mechanism, with numbers (13:00-14:00)."),
         ("3", "Characterize the load", "What busy / overloaded mean; the arrival rate; whether 32 saturates or 8 is light; the range in between -- “maybe B equal to 16” (23:03-25:30; rec. 2)."),
         ("4", "Profile the workload", "Prompt-length and hit-length distributions; real trace or synthetic; “1,000 requests seems to be too small” (14:39-15:42)."),
         ("5", "Show the GPU's computing load in the decision", "“Consider what is the computing load at this moment” (12:01) -- we do (p from the batch); make it visible beside the results."),
         ("6", "Prefill-only or mixed prefill / decode?", "Prefill is compute-bound; vLLM has disaggregated prefill / decode; “try out both and see” (08:33-10:40)."),
         ("7", "The three tiers as one managed capacity", "Reserve GPU memory for the preload too, from storage or from CPU memory; “a management issue of the three layers” (00:25-02:00)."))
CLARIFY = (("The unit of every number", "Per-request mean time to first token over 1,000 requests -- not the time to run the set (12:13-12:56)."),
           ("Batch and load, next to the numbers", "B = 4; busy = bursts of up to 8; overloaded = up to 32; and how the requests arrive (10:40-11:40)."),
           ("Decision numbering", "In the talk: decision 1 = load or recompute, decision 2 = the preload (05:23, 27:39); this folder follows the talk."))
QUOTES = (("“Keep on going.” (00:20)", ""), ("“You should come up with a decision better than both of them.” (19:59)", ""),
          ("“Why is more important than the data itself.” (rec. 2, 00:29)", ""), ("“I hope you align with my direction ... OK, good.” (30:20-30:31)", ""))
ANSWERS = ("This folder answers 1, 2 and 5 (slides 14.1 and 20.1) and clarifies the unit, the load and the numbering. "
           "Planned next: the load sweep in between (3) and the workload profile (4). To discuss before building: 6 and 7.")


def _verdict_of(name, path):
    """A verdict string from the deck's data, or 'pending' if the file or key is missing."""
    try:
        d = data(name)
        for k in path:
            d = d[k]
        return str(d)
    except Exception:  # noqa: BLE001
        return "pending"


def fig_01(out):
    """11-06 (the deck in the lab's style): the three questions the results answer, where each is answered, and the answer so far."""
    s = Svg("Slide 01: what the results answer -- Q1 (goal 2) does decision 1 beat the three baselines; Q2 (goal 1) does decision 2 beat decision 1 and "
            "the plain preload; Q3 where does it fail and why; each with the slides that answer it and the answer so far; the SLO view beside")
    head(s, "What the results answer", "Three questions, the slides that answer each, and the answer so far; Llama-3-8B is the headline model, Qwen2.5-7B and Llama-2-7B repeat it.")
    word = {"CONFIRMS": "CONFIRMS", "TIES THE BEST": "ties the best", "REFUTES / REFUTES": "trails always-recompute, beats always-load", "PENDING": "pending"}
    t219 = {m: word.get(_verdict_of("t219.json", (m, "verdict")), _verdict_of("t219.json", (m, "verdict"))) for m in ("Llama-3-8B", "Qwen2.5-7B", "Llama-2-7B")}
    t228 = {k: _verdict_of("t228.json", ("verdicts", k)) for k in ("gated_best", "room_best", "drive_best")}
    t222 = {k: _verdict_of("t222.json", ("verdicts", k)) for k in ("gated_best", "room_best", "drive_best")}
    h_line = (f"Slide decision_2_H -- the same at up to 32: gate {t222['gated_best']}, room check {t222['room_best']}, drive gate {t222['drive_best']}."
              if t222["gated_best"] != "PENDING" else
              "Slide decision_2_H -- the same at up to 32, one session: no decision-2 version best (the drive gate +0.5 s behind decision 1), so the second session was not run.")
    g_cells = [_verdict_of("t215.json", (k, "verdict")) for k in ("Llama-3-8B | s8b4", "Llama-3-8B | s32b4", "Qwen2.5-7B | s8b4", "Qwen2.5-7B | s32b4", "Llama-2-7B | s8b4", "Llama-2-7B | s32b4")]
    cards = (("Q1", "Does decision 1 beat always-recompute, always-load and the estimate?  (goal 2)",
              ("Slide 14 -- the quiet drive, 3 models x 2 loads: decision 1 within 1 % of the better fixed policy everywhere, 29-45 % below the worse one.",
               f"Slide 16.2 -- another job writing to the SSD: Llama-3 {t219['Llama-3-8B']}, Qwen2.5 {t219['Qwen2.5-7B']}, Llama-2 {t219['Llama-2-7B']} (by 1.4 s: the probe's reads in the writer's queue).",
               f"Slide decision_1_G -- against the offline estimate after Mooncake: {sum(v == 'CONFIRMS' for v in g_cells)} of 6 cells CONFIRMS.")),
             ("Q2", "Does decision 2, the gated preload, beat decision 1 and the plain preload?  (goal 1)",
              ("Slide 20 -- the busy load: on Llama-3 decision 1 + 2 is 6 % below LMCache as shipped and 5 % above the plain preload; slide 17 -- at 8 / 16 / 32 the gated choice gains 0.5 / 1.9 s.",
               f"Slide decision_2_P -- P2, a shared host at up to 16: gate {t228['gated_best']}, room check {t228['room_best']}, drive gate {t228['drive_best']}.",
               h_line)),
             ("Q3", "Where does it fail, and why?",
              ("Llama-2 with a writer on the drive (16.2): the one-chunk probe is a 64 MB read that waits behind the writer -- decision 1's choices were right, the measurement cost 2.5 s a request.",
               "At up to 32 (decision_2_H): preloads already in flight when the writer starts cannot be taken back; the drive gate fixes the writer phase but over-refuses on the quiet drive.",
               "Closed-loop overload (17.2): at up to 16 and 32 every policy misses most deadlines; the policies separate only in the tail -- the offered-rate sweep is the next view.")))
    for j, (tag, q, lines) in enumerate(cards):
        x0 = 40 + j * 400; w = 380; y0 = 112
        card(s, x0, y0, w, 340, Q_COL_1[tag], tint=0.05)
        fit(s, x0 + 18, y0 + 26, tag, 20, right=x0 + w - 10, fill=Q_COL_1[tag], weight="bold")
        para(s, x0 + 18, y0 + 48, wrap(q, 12, w - 36), size=12, lh=15, right=x0 + w - 10, fill=INK, weight="bold")
        y = y0 + 110
        for ln in lines:
            ls = wrap(ln, 11, w - 36); para(s, x0 + 18, y, ls, size=11, lh=14, right=x0 + w - 10, fill=INK); y += 14 * len(ls) + 12
    para(s, 40, 482, wrap("The SLO view (slides 16.3, 17.2, decision_2_P.1): the same arms as the share of requests within M x R(P) and the p99 TTFT, M = 2, 4, 6, "
                          "the way SlackServe reports; R(P) is the model's prefill cost per token times the prompt's tokens.", 11, 1200), size=11, lh=14, right=1240, fill=MUTED)
    footer(s, 694, "Goal 2 holds on Llama-3 and Qwen2.5 and fails on Llama-2 for a named reason; goal 1 is open: P2 decides it at up to 16.", 15)
    write(s, out)


Q_COL_1 = {"Q1": GREEN, "Q2": BLUE, "Q3": AMBER}


# ---------------------------------------------------------------------------------------------- slide 02: the models (11-07)
# (name, params / bf16 size, attention geometry, KV a token, a 6.7k-token hit, fits our two 3090s, what is interesting, goal 1, goal 2, status)
MODELS_02 = (
    ("Llama-3-8B", "8.0 B, 16 GB", "32 x 8 x 128", "128 KB", "0.86 GB", "TP=2", "GQA: a load costs about what a recompute costs -- the live trade-off; the headline model",
     "low chance: 96-99 % of preloads pay, nothing to gate", "high chance on a busy drive (21 of 21 runs)", "used"),
    ("Qwen2.5-7B", "7.6 B, 15 GB", "28 x 4 x 128", "57 KB", "0.38 GB", "TP=1", "the smallest KV: loads are almost free, so always-load is hard to beat",
     "low chance: a preload moves TTFT by 0.04 s", "high chance on a busy drive (6 of 6 runs)", "used"),
    ("Llama-2-7B", "6.7 B, 13 GB", "32 x 32 x 128 (MHA)", "512 KB", "3.4 GB", "TP=2", "the heaviest KV a token: recomputing is right nearly everywhere",
     "low chance to win, high to tie: the rate rule refuses 83-96 %", "low chance: ties recompute (11 of 25 runs)", "used"),
    ("Llama-3.1-8B", "8.0 B, 16 GB", "32 x 8 x 128", "128 KB", "0.86 GB", "TP=2", "Floodgate's headline model; Llama-3's architecture, KV and tokenizer",
     "high chance: fastest arm in 3 of 3 heavy-writer sessions", "high chance: 3 s ahead of recompute, current version", "queued (T231)"),
    ("Qwen3-14B", "14.8 B, 29.5 GB", "40 x 8 x 128", "160 KB", "1.07 GB", "TP=2 (14.8 GB a rank)", "the most room for decision 2: 2x the prefill, slower decode, 1.1 GB hits",
     "middle chance, best odds: 35 % of preloads do not pay", "high chance: 2 of 2, 3.1 s ahead of recompute", "queued (T232)"),
    ("Qwen3-8B", "8.2 B, 16.4 GB", "36 x 8 x 128", "144 KB", "0.96 GB", "TP=2", "Floodgate's second model; Llama-3's economics; the Qwen workload tokenizes identically",
     "middle chance: lowest mean, ahead in 2 of 3 sessions", "high chance: 2.9 s ahead of recompute, current version", "queued (T229)"),
    ("Gemma-3-4B", "4.3 B, 8.6 GB", "34 x 4 x 256, 5 global layers, window 1,024", "136 KB nominal, ~37 reusable", "~0.26 GB", "TP=2", "Floodgate's third model; hybrid local / global attention (LMCache's sliding-window path)",
     "low chance: little to hide", "middle chance: a tie with always-load is likely", "downloaded, planned"),
    ("Qwen2.5-14B", "14.8 B, 29.5 GB", "48 x 8 x 128", "192 KB", "1.3 GB", "TP=2", "the heaviest standard-attention KV that fits our GPUs",
     "middle chance: as Qwen3-14B", "high chance", "candidate"),
    ("Phi-4", "14.7 B, 29.3 GB", "40 x 10 x 128", "200 KB", "1.3 GB", "TP=2", "a dense 14 B with 10 KV heads; MIT licence",
     "middle chance: as Qwen3-14B", "high chance", "candidate"),
    ("Mistral-7B-v0.3", "7.2 B, 14.5 GB", "32 x 8 x 128", "128 KB", "0.86 GB", "TP=2", "a Llama-3 twin by geometry -- another name, not a new regime",
     "low chance: Llama-3's economics (not run)", "high chance on a busy drive (not run)", "candidate"),
    ("Gemma-3-12B", "12.2 B, 24.4 GB", "48 x 8 x 240, 8 global layers, window 1,024", "360 KB nominal, ~60 reusable", "~0.4 GB", "TP=2", "the larger Gemma; the same windowed layers",
     "low chance: little to hide", "middle chance", "candidate"),
)


# 11-09 (the user): the models grouped by similarity -- KV a token and the attention design decide the game; the goal-1 groups first
MODEL_GROUPS_02 = (
    ("Llama-3 geometry -- GQA, 32 x 8 x 128, 128 KB a token: a load costs about what a recompute costs", ("Llama-3.1-8B", "Llama-3-8B", "Mistral-7B-v0.3")),
    ("Larger GQA KV -- 144-200 KB a token: more bytes to hide, and a longer prefill to save", ("Qwen3-8B", "Qwen3-14B", "Qwen2.5-14B", "Phi-4")),
    ("Small KV -- 57 KB a token: loads are almost free", ("Qwen2.5-7B",)),
    ("Sliding-window attention -- little KV to reuse beyond the window", ("Gemma-3-4B", "Gemma-3-12B")),
    ("Full multi-head attention -- 512 KB a token: recompute is right nearly everywhere", ("Llama-2-7B",)),
)
BAND_FILL = "#eef2f6"
GROUP_SHORT_02 = {"Llama-3 geometry": "Llama-3 geometry", "Larger GQA KV": "larger GQA KV", "Small KV": "small KV",
                  "Sliding-window attention": "sliding window", "Full multi-head attention": "full MHA"}


def takeaway_02(g1, g2):
    """11-10 (the user: "update it when the results are in"): slide 02's takeaway computed from the results by group -- where goal 1 is
    confirmed (with the models), and in how many of the groups run goal 2 is, naming the groups where it is refuted."""
    hit = lambda res: any(r.startswith("CONFIRMS") for r in (res or []))  # noqa: E731
    g1_in, g2_in, run, refuted = [], [], [], []
    for title, names in MODEL_GROUPS_02:
        short = GROUP_SHORT_02[title.split(" -- ")[0]]
        if not any(g1.get(n) or g2.get(n) for n in names):
            continue
        run.append(short)
        ms = [n for n in names if hit(g1.get(n))]
        if ms:
            g1_in.append(f"{short} ({', '.join(ms)})")
        if any(hit(g2.get(n)) for n in names):
            g2_in.append(short)
        elif any(g2.get(n) for n in names):
            refuted.append(f"{short} ({', '.join(n for n in names if g2.get(n))})")
    a = ("goal 1 confirmed only in " + g1_in[0]) if len(g1_in) == 1 else ("goal 1 confirmed in " + " and ".join(g1_in)) if g1_in else "goal 1 not confirmed in any group yet"
    b = f"goal 2 in {len(g2_in)} of the {len(run)} groups run" + (", all but " + " and ".join(refuted) if refuted else "")
    return f"By group: {a}; {b}."


D2_TASKS_02 = (("t228.json", "P2", "Llama-3-8B", False), ("t231.json", "L31", "Llama-3.1-8B", False), ("t232.json", "Q14", "Qwen3-14B", False),
               ("t229.json", "Q3", "Qwen3-8B", False), ("t233.json", "E2", "Llama-3-8B", True), ("t235.json", "E2L", "Llama-3.1-8B", True), ("t237.json", "H31", "Llama-3.1-8B", False))   # (data, letter, model, compact: no a / e arms)
B_TASKS_02 = {"Llama-3-8B": "B", "Qwen2.5-7B": "B", "Llama-2-7B": "L", "Gemma-3-4B": "G3"}
MODEL_30_TO_02 = {}                                                     # 11-08: MODELS_30 names the models in full now


def _model_results():
    """11-08 (the user): per model, the goals confirmed so far and by which task (letters), from the tasks' own data; and the model's tasks' state.
    goal 2 = decision 1 vs the three baselines (a P2-design task's bar (4), or the 16_2 table's verdict); goal 1 = decision 1 + decision 2 best of
    all arms (any version's bar). One finished session reads 'holds' / 'best of all by ...' and is not a CONFIRMS."""
    g1, g2 = {}, {}
    for name, letter, model, compact in D2_TASKS_02:
        try:
            d = data(name)
        except FileNotFoundError:
            continue
        runs = [r for r in d["runs"] if r]
        if not runs:
            continue
        v = d["verdicts"]
        if not compact:
            if v["d1_beats_baselines"] == "CONFIRMS":
                g2.setdefault(model, []).append(f"CONFIRMS ({letter})")
            elif len(runs) == 1:
                m = runs[0]["ttft_s"]; z = m["z"]["whole"]; best = min(m[k]["whole"] for k in ("n", "a", "e"))
                g2.setdefault(model, []).append(f"holds by {best - z:.1f} s, 1 session ({letter})" if z < best - 0.3 else f"not ahead, 1 session ({letter})")
            else:
                g2.setdefault(model, []).append(f"{v['d1_beats_baselines']} ({letter})")
        wins = [D2_SHORT[k] for k in "gcdf" if v.get(D2_BAR[k]) == "CONFIRMS"]
        if wins:
            g1.setdefault(model, []).append(f"CONFIRMS: {', '.join(wins)} ({letter})")
        elif len(runs) == 1:
            arms = runs[0]["d"]["whole"]; vs = [k for k in "gcdf" if (k + "z") in arms]
            others = [x for x in ("n", "a", "e", "z", "p") if any((k + x) in arms for k in vs)]
            best = min(vs, key=lambda k: arms[k + "z"][0])
            if all(arms[best + x][0] < 0 for x in others if (best + x) in arms):
                g1.setdefault(model, []).append(f"1 session ({letter}): {D2_SHORT[best]} best of all, {arms[best + 'z'][0]:+,.0f} ms vs d1")
            else:
                g1.setdefault(model, []).append(f"1 session ({letter}): no version best of all")
        else:
            worst = "REFUTES" if all(v.get(D2_BAR[k]) == "REFUTES" for k in "gcdf" if D2_BAR[k] in v) else "INCONCLUSIVE"
            g1.setdefault(model, []).append(f"{worst} ({letter})")
    try:
        b = data("t219.json")
        for model, letter in B_TASKS_02.items():
            if model in b and b[model]["n_runs"] == 2:
                g2.setdefault(model, []).append(f"{b[model]['verdict']} ({letter})")
    except FileNotFoundError:
        pass
    st = _queue_status(); state = {}
    for letter, tid, *_ in PRIORITY_30:
        if not tid or letter not in MODELS_30:
            continue
        for m in [x.strip() for x in MODELS_30[letter].split(",")]:
            m02 = MODEL_30_TO_02.get(m, m)
            s = st.get(tid, "").lower()
            kind = "running" if s.startswith("running") else "queued" if s.startswith(("armed", "paused")) else "done" if s.startswith("done") else None
            if kind:
                state.setdefault(m02, {}).setdefault(kind, []).append(letter)
    return g1, g2, state


def fig_02(out):
    """11-07 (the user): one slide on every model used, queued or considered -- size, attention, KV, the hit, our GPUs, the interest, the fit.
    11-08 (the user): the goals each model has confirmed, by which task, from the data; kept current as results bank."""
    g1r, g2r, state = _model_results()
    s = Svg("Slide 02: the models used, queued and considered -- parameters and bf16 size, attention geometry (layers x KV heads x head dimension), "
            "KV bytes a token, the bytes of a 6.7k-token hit, whether the model fits our two 24 GB GPUs, what is interesting about it, and how it fits "
            "goal 1 (decision 2 best of all) and goal 2 (decision 1 against the three baselines)")
    head(s, "The models: used, queued, considered", "KV a token decides the game: a hit must be worth hiding (goal 1) while recompute still competes (goal 2). Two RTX 3090 (24 GB each).")
    cols = ((40, 176, "MODEL", "params, bf16"), (180, 340, "ATTENTION", "layers x KV heads x dim"), (344, 440, "KV", "per token"), (444, 506, "HIT", "6.7k tokens"),
            (510, 562, "FITS", ""), (566, 790, "WHAT IS INTERESTING", ""), (794, 964, "GOAL 1", "d2 best of all: chance, result"), (968, 1120, "GOAL 2", "d1 vs baselines: chance"), (1124, 1240, "STATE", "tasks by letter"))
    row_h = 38; band_h = 17; y0 = 158                                       # 11-09: grouped -- a band per group, rows 44 -> 38 px to fit
    by_name = {m[0]: m for m in MODELS_02}
    layout, y = [], y0
    for gtitle, names in MODEL_GROUPS_02:
        layout.append(("band", gtitle, y)); y += band_h
        for nm in names:
            layout.append(("row", by_name[nm], y)); y += row_h
    two_row_header(s, cols, y - row_h + 24)
    for kind, payload, y in layout:
        if kind == "band":
            s.rect(40, y - 12, 1200, 16, BAND_FILL)                           # drawn over the column lines, so the group's name reads whole
            fit(s, 44, y, payload, 9, right=1236, fill=INK, weight="bold")
            continue
        name, size, att, kv, hit, fits, why, g1, g2, st = payload
        used = st.startswith("used"); queued = st.startswith("queued")
        fit(s, 40, y, name, 12, right=176, fill=INK, weight="bold"); fit(s, 40, y + 12, size, 8, right=176, fill=MUTED)
        para(s, 180, y, wrap(att, 9, 156), size=9, lh=11, right=340, fill=INK)
        para(s, 344, y, wrap(kv, 9, 92), size=9, lh=11, right=440, fill=INK, weight="bold")
        fit(s, 444, y, hit, 10, right=506, fill=INK); fit(s, 510, y, fits.split(" (")[0], 9, right=562, fill=INK)
        para(s, 566, y, wrap(why, 9, 220)[:3], size=9, lh=11, right=790, fill=INK)
        chance = lambda t: GREEN if t.startswith(("high", "CONFIRMS", "holds", "TIES")) else (AMBER if t.startswith(("middle", "1 session", "INCONCLUSIVE")) else (RED if t.startswith(("low", "REFUTES", "not ahead")) else INK))  # noqa: E731
        res1, res2 = g1r.get(name, []), g2r.get(name, [])                                 # 11-08: the results first (bold), the chance said before the run beneath
        for x0, x1, w, res, chance_txt in ((794, 964, 166, res1, g1), (968, 1120, 148, res2, g2)):
            lines = [(l, chance(chance_txt), "bold") for l in wrap(chance_txt, 9, w)][:2]   # 11-11 (the user): the chance from the logs first
            for r in res:
                for l in wrap(r, 9, w):
                    if len(lines) < 3:
                        lines.append((l, MUTED, None))
            for j, (l, col, wt) in enumerate(lines):
                fit(s, x0, y + 11 * j, l, 9, right=x1, fill=col, weight=wt)
        stt = state.get(name, {})
        st_lines = ([f"running: {' '.join(stt['running'])}"] if stt.get("running") else []) + ([f"queued: {' '.join(stt['queued'])}"] if stt.get("queued") else []) \
                   + ([f"used: {' '.join(stt['done'])}"] if stt.get("done") else []) or [st]
        st_col = BLUE if stt.get("running") or stt.get("queued") else (INK if stt.get("done") or used else MUTED)
        para(s, 1124, y, sum((wrap(l, 9, 112) for l in st_lines), [])[:3], size=9, lh=11, right=1240, fill=st_col, weight="bold" if (stt or used or queued) else None)
        s.line(40, y + 28, 1240, y + 28, GRID, 0.6)
    fit(s, 40, 660, "Bold: the chance of each goal, re-read from every session's logs on 11-11 (a preload 'pays' when its read took less than recomputing the hit). Grey: the last registered result and its task.", 10, right=1240, fill=MUTED)
    footer(s, 694, takeaway_02(g1r, g2r), 15)                                # 11-10: from the results by group, not the pre-run expectation
    write(s, out)


def fig_00(out):
    s = Svg("Slide 0: Prof. Du's feedback on 11-02, from the user's recordings (31 min and 4 min, transcribed): what he asked to see, what to clarify "
            "on the slides, where he agreed; and what this folder answers")
    head(s, "Prof. Du's feedback, 11-02", "From the two recordings of the meeting (31 and 4 minutes, transcribed); timestamps in the long one unless marked rec. 2.")
    # left: what he asked for
    x0, y0, wdt = 40, 112, 620
    card(s, x0, y0, wdt, 470, BLUE, tint=0.05)
    fit(s, x0 + 18, y0 + 24, "What he asked to see", 14, right=x0 + wdt - 10, fill=INK, weight="bold")
    y = y0 + 48
    for n, title, detail in ASKED:
        fit(s, x0 + 18, y, f"{n}.  {title}", 11, right=x0 + wdt - 10, fill=INK, weight="bold")
        lines = wrap(detail, 10, wdt - 60)
        para(s, x0 + 36, y + 14, lines, size=10, lh=13, right=x0 + wdt - 10, fill=INK)
        y += 16 + 13 * len(lines) + 8
    # right top: clarify
    x1, w1 = 680, 560
    card(s, x1, y0, w1, 212, AMBER, tint=0.05)
    fit(s, x1 + 18, y0 + 24, "What to make clear on the slides", 14, right=x1 + w1 - 10, fill=INK, weight="bold")
    y = y0 + 48
    for title, detail in CLARIFY:
        fit(s, x1 + 18, y, title, 11, right=x1 + w1 - 10, fill=INK, weight="bold")
        lines = wrap(detail, 10, w1 - 50)
        para(s, x1 + 36, y + 14, lines, size=10, lh=13, right=x1 + w1 - 10, fill=INK)
        y += 16 + 13 * len(lines) + 6
    # right bottom: direction, in his words
    y2 = y0 + 230
    card(s, x1, y2, w1, 240, GREEN, tint=0.05)
    fit(s, x1 + 18, y2 + 24, "Direction, in his words", 14, right=x1 + w1 - 10, fill=INK, weight="bold")
    y = y2 + 50
    for q, _ in QUOTES:
        lines = wrap(q, 11, w1 - 50)
        para(s, x1 + 18, y, lines, size=11, lh=15, right=x1 + w1 - 10, fill=INK)
        y += 15 * len(lines) + 12
    para(s, 40, 612, wrap(ANSWERS, 11, 1200), size=11, lh=15, right=1240, fill=MUTED)
    footer(s, 694, "The ask is the why behind every number, a decision that beats both fixed policies, and the load range where that shows.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide 30: the plan to Monday, highest priority first
# 11-03 (the user: "keeping highest priority on the top"; "keep updating slide 30 so I know which tasks are complete, what slide they
# impact ... short and concise"). One line per task; the status column is read from data/task_queue.json at every render, so the slide
# follows the queue. Goal 1: decision 1 + 2 best of all arms; goal 2: decision 1 ahead of, or level with, the three baselines.
PRIORITY_30 = (   # (letter, queue id or None, name, what it tests, slide it feeds, status when the id is not in the queue); highest priority first
    ("P", "T220", "Shared host", "Does decision 1 + 2 beat all 5 other arms when the SSD is shared and DRAM is small?", "decision_2_P", ""),
    ("B", "T219", "Shared SSD, 3 baselines", "Does decision 1 beat always-recompute, always-load and the estimate on a shared SSD?", "16", ""),
    ("P'", "T221", "Shared host + room check", "P again, plus decision 2 that skips preloads for 30 s after a store wait", "decision_2_P", ""),
    ("H", "T222", "Shared host at 32", "P at up to 32, where the preload gains more; a pilot picks the CPU tier", "decision_2_H", ""),
    ("L", "T223", "Shared SSD, Llama-2", "Decision 1 vs the 3 baselines on Llama-2, same sessions as B (fills 16)", "16", "held: built, not queued; waits for your word"),
    ("H*", "T227", "Finish H", "Re-run H's 2 voided decision-2 arms (another user's GPU job), then the futility check", "decision_2_H", ""),
    ("P2", "T228", "E at 16", "H's 8 arms at P's setting (up to 16, 4 GB tier, the writer), where decision 2 already led", "decision_2_P", ""),
    ("Q", "T225", "Shared host, Qwen2.5 long", "H's design on Qwen2.5 with 7-16K-token hits (long documents), where its preload can matter", "decision_2_Q", ""),
    ("C'", "T230", "Never-load at 16, 32", "Slide 17_2's missing always-recompute cells on Llama-3, the quiet drive (one arm each)", "17_2", ""),
    ("Q3", "T229", "Shared host, Qwen3-8B", "P2's 8 arms + E2 on Qwen3-8B (KV like Llama-3's): goal 1 on one of Prof. Du's models", "decision_2_Q3", ""),
    ("L31", "T231", "Shared host, Llama-3.1-8B", "P2's 8 arms on Prof. Du's model (Llama-3's architecture): the second goal-1 check", "decision_2_L31", ""),
    ("Q14", "T232", "Shared host, Qwen3-14B", "P2's 8 arms + E2 on the model with the most room for decision 2 (1.1 GB hits)", "decision_2_Q14", ""),
    ("Q14*", "T236", "Qwen3-14B, session 2", "P2's design on Qwen3-14B again (q6): is 'best of all by 0.27 s' repeatable?", "decision_2_Q14", ""),
    ("FW", "T238", "Fixed-writer pilot", "E2L's 6 arms, the other job's writes made equal: do two sessions agree within 0.3 s?", "decision_2_P_8", ""),
    ("RN", "T239", "Decision 1, current rate", "Decision 1 at the drive's current rate: does it stop recomputing after the writer?", "decision_2_P_9", ""),
    ("PR", "T240", "Preload vs the rule", "On the fixed decision 1: does the plain preload win, and does the rule keep up with it?", "decision_2_P_10", ""),
    ("HW", "T241", "Heavy-writer pilot", "A harsh but fair writer: does the plain preload lose, and does the drive gate not?", "new slide", ""),
    ("HQ", "T244", "Heavy writer, Qwen3-8B", "T241's five arms and writer on the second model: does the full system's lead carry over?", "new slide", ""),
    ("ST", "T243", "Stability tests", "One change at a time on one arm: what makes two sessions differ?", "new slide", ""),
    ("CW", "T242", "Clock writer", "The writer busy by the clock: is the plain preload still punished, does a gate remove it?", "new slide", ""),
    ("H31", "T237", "Llama-3.1-8B at 32", "P2's nine arms at up to 32, 8 GB tier: longer waits to hide a load in; E2 against E", "decision_2_H31", ""),
    ("E2L", "T235", "E2 on Llama-3.1", "L31 again, E2 as the sixth arm: replicate E's lead on his model and test E2", "decision_2_E2_L31",
     "built 11-07; lands at Llama-3.1's end, then runs after Qwen3-14B"),
    ("E2", "T233", "Shared host, E2 on Llama-3", "P2 again with the drive gate v2: re-opens at once, abandons in flight, caps bytes; 6 arms", "decision_2_E2",
     "built 11-07; lands at Llama-3.1's end, then runs after E2 on Llama-3.1"),
    ("P'*", "T226", "P''s lost arm", "Re-run of decision 1 + 2 at 16 (the gate's old 1,000 ceiling ended it at 900 requests)", "decision_2_P", ""),
    ("S", None, "Deck in Prof. Du's style", "Questions framing, Llama-3 headline + repeat tables, claims vs the best baseline, SLO views", "01, 14-20", "done 11-07: questions, models, repeat tables, SLO view per model"),
    ("G3", "T234", "Gemma-3-4B, B's design", "Decision 1 vs the 3 baselines on his third model (goal 2); too little KV for goal 1", "16_4", "built 11-07: the chain's fallback, lands with E2"),
    ("SG", None, "ShareGPT multi-turn", "Decision 1 vs the 3 baselines on their dataset (the long conversations); goal 2", "new slide", "planned: next week (generator, then 2 sessions)"),
    ("R", None, "Offered-rate sweep", "Attainment and p99 vs the offered rate, open-loop arrivals (SlackServe's x-axis)", "17_3", "planned: next week"),
    ("D'", None, "CPU-memory tenant", "P with another job on the CPU's memory instead of the SSD", "new slide", "if P fails"),
    ("E", "T224", "Drive-aware gate", "Decision 2 that refuses a preload while the drive's measured wait is high; H's 8th arm", "decision_2_H, Q", "built 11-04; runs as H's and Q's arm d"),
    ("A", "T217", "Mixed hit lengths", "Decision 1 vs the 3 baselines with short and long hits in one run", "14, 14_1", ""),
    ("D", "T216", "Shared SSD at 16", "Decision 1 + 2 at 16 on a shared SSD with full DRAM", "new slide if run", ""),
    ("L'", None, "Llama-2, no probe", "L again with the probe off (T204's setting): the tie with always recompute on Llama-2", "16", "not queued (user 11-06): later, on your word"),
    ("F", None, "Arrival rate", "Where does decision 2 stop paying as arrivals slow down?", "new slide", "if time remains"),
    ("G", "T215", "Mooncake comparison", "Decision 1 vs the estimate after Mooncake, 3 models x 2 loads", "decision_1_G", ""),
    ("C", "T218", "Load 16, Llama-3", "Always-recompute and the estimate at 16 for slide 17", "17", ""),
)
TASK_LETTER = {tid: letter for letter, tid, *_ in PRIORITY_30 if tid}      # 11-08 (the user): a task is named by its letter on every slide, never by its T-number
MODELS_30 = {"P": "Llama-3-8B", "B": "Llama-3-8B, Qwen2.5-7B", "P'": "Llama-3-8B", "H": "Llama-3-8B", "L": "Llama-2-7B", "L'": "Llama-2-7B", "H*": "Llama-3-8B", "P2": "Llama-3-8B",
             "Q": "Qwen2.5-7B", "Q3": "Qwen3-8B", "L31": "Llama-3.1-8B", "Q14": "Qwen3-14B", "Q14*": "Qwen3-14B", "H31": "Llama-3.1-8B", "FW": "Llama-3.1-8B", "RN": "Llama-3.1-8B", "PR": "Llama-3.1-8B", "HW": "Llama-3.1-8B", "HQ": "Qwen3-8B", "CW": "Llama-3.1-8B", "ST": "Llama-3.1-8B", "E2": "Llama-3-8B", "E2L": "Llama-3.1-8B", "C'": "Llama-3-8B", "S": "all", "G3": "Gemma-3-4B", "SG": "Llama-3-8B", "R": "Llama-3-8B", "P'*": "Llama-3-8B", "D'": "Llama-3-8B", "E": "Llama-3-8B, Qwen2.5-7B", "A": "Llama-3-8B", "D": "Llama-3-8B, Qwen2.5-7B, Llama-2-7B", "F": "Llama-3-8B", "G": "Llama-3-8B, Qwen2.5-7B, Llama-2-7B", "C": "Llama-3-8B"}
GOAL_30 = {"P": 1, "B": 2, "P'": 1, "H": 1, "P2": 1, "H*": 1, "Q": 1, "Q3": 1, "L31": 1, "Q14": 1, "Q14*": 1, "H31": 1, "FW": 0, "RN": 0, "PR": 1, "HW": 1, "HQ": 1, "CW": 1, "ST": 0, "E2": 1, "E2L": 1, "C'": 2, "S": 0, "G3": 2, "SG": 2, "R": 2, "P'*": 1, "L": 2, "L'": 2, "M": 1, "D'": 1, "E": 1, "A": 2, "D": 1, "F": 1, "G": 2, "C": 2}


def _queue_status():
    """id -> status: the queue's text, except that an armed / running / paused task whose logs and processes show it running (11-07, the
    user: the yellow row must follow what runs NOW, not the stored text, which moves only at a cool-down commit) reads
    "running: arm k of n" (tools/analysis/derive_status.py's evidence)."""
    try:
        q = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "task_queue.json")))
        st = {t["id"]: t.get("status", "") for t in q["tasks"]}
    except Exception:  # noqa: BLE001 -- a slide renders without the queue
        return {}
    try:
        import derive_status as DS
        ps = DS._ps()
        for t in q["tasks"]:
            s = str(t.get("status", ""))
            if not s.lower().startswith(("armed", "running", "paused")):
                continue
            ev = DS.derive(t, ps)
            if ev and ev.startswith(("running", "started")):
                st[t["id"]] = "running: " + (ev[len("running, "):] if ev.startswith("running, ") else ev.replace("started, ", "").replace(" banked, no marker yet", " banked") if ev != "running" else "an arm is up")
    except Exception:  # noqa: BLE001 -- the evidence is a bonus; the stored text stands
        pass
    return st


def _queue_eta():
    """id -> 'Fri 09:00' from the queue's eta_end ('Fri 11-06 09:00'); shown on slide 30 for running / armed / paused tasks (11-05)."""
    try:
        q = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "task_queue.json")))
        out = {}
        for t in q["tasks"]:
            parts = str(t.get("eta_end", "")).split()
            if len(parts) == 3:
                out[t["id"]] = f"{parts[0]} {parts[2]}"
        return out
    except Exception:  # noqa: BLE001
        return {}


def _queue_order():
    """id -> (the queue's run order, its start): slide 30 lists the running task first, then the queued ones in the order they will run
    (11-07, the user: "the list is not sorted" -- PRIORITY_30's order is the plan's priority, not the chain's)."""
    try:
        q = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "task_queue.json")))
        return {t["id"]: (t.get("order", 999), str(t.get("start", ""))) for t in q["tasks"]}
    except Exception:  # noqa: BLE001
        return {}


def _rows_30():
    """The plan's rows with their status from the queue: (letter, tid, name, tests, slide, status, done)."""
    st_ = _queue_status(); eta = _queue_eta()
    out = []
    for letter, tid, name, tests, slide, fixed in PRIORITY_30:
        status = st_.get(tid, fixed) if tid else fixed
        live = status.lower().startswith(("running", "armed", "paused"))
        out.append((letter, tid, name, tests, slide, status, status.lower().startswith(("done", "descoped")), eta.get(tid) if (tid and live) else None, live))
    return out


def row_h_30(n):
    """The plan tables' row height: 38 px up to 13 rows, then whatever keeps the last row above the footer (11-10, the user: slide 30.1
    "getting bigger ... make it more compact"), never under 20 px."""
    return max(20, min(38, (650 - 160) // max(n - 1, 1)))


def _table_30(s, rows, status_col):
    cols = ((40, 88, "TASK", ""), (92, 262, "NAME", ""), (266, 372, "MODELS", ""), (376, 876, "WHAT IT TESTS", ""), (880, 984, "SLIDE", ""), (988, 1240, "STATUS", "from the task queue"))
    row_h = row_h_30(len(rows))
    tight = row_h < 26                                                        # 11-10: a long table -- one status line, smaller type
    y_end = 160 + (max(len(rows), 1) - 1) * row_h + (row_h - 14)
    two_row_header(s, cols, y_end)
    for i, (letter, tid, name, tests, slide, status, done, eta, _live) in enumerate(rows):
        y = 160 + i * row_h
        col = {1: BLUE, 2: GREEN}.get(GOAL_30[letter], SLATE)                        # 11-06: 0 = the deck itself (grey)
        if status.lower().startswith("running"):
            s.rect(40, y - 15, 1200, row_h, "#fff1a8")                   # 11-06: the running task stands out (a solid colour: the pptx converter keeps no opacity)
        fit(s, 40, y, letter + ("\u00a0" if letter.endswith("'") else ""), 14, right=88, fill=col, weight="bold")   # a trailing apostrophe is dropped by the rasterizer; * = a re-run of one arm
        fit(s, 92, y, name, 12, right=262, fill=INK, weight="bold")
        if tid and eta:
            fit(s, 92, y + 14, f"ends ~{eta}", 9, right=262, fill=MUTED)                      # 11-08: the letter in the first column names the task; no T-number
        if tight:
            def one(x, txt, size, right):                                     # 11-10: one line, shrunk until it fits its column
                while size > 6 and _adv(txt, size) > right - x:
                    size -= 0.2
                fit(s, x, y, txt, round(size, 1), right=right, fill=INK if x != 988 else status_col(status))
            one(266, MODELS_30.get(letter, "--"), 9, 372); one(376, tests, 10.5, 876); one(880, slide, 10.5, 984); one(988, status, 10, 1240)
        else:
            para(s, 266, y, wrap(MODELS_30.get(letter, "--"), 9, 102)[:2], size=9, lh=11, right=372, fill=INK)                 # 11-06: the models a task runs on; 11-08: full names, two lines when a task spans models
            fit(s, 376, y, tests, 11, right=876, fill=INK)
            fit(s, 880, y, slide, 11, right=984, fill=INK)
            para(s, 988, y, wrap(status, 10, 248)[:2], size=10, lh=12, right=1240, fill=status_col(status))
        s.line(40, y + row_h - 14, 1240, y + row_h - 14, GRID, 0.6)
    return y_end


def fig_30(out):
    order = _queue_order()                                                  # 11-07: in run order -- the running task first, then the queue's order
    rows = sorted((r for r in _rows_30() if r[8]), key=lambda r: (0 if r[5].lower().startswith("running") else 1, order.get(r[1], (999, ""))))   # 11-06: running and queued only
    s = Svg("Slide 30: the plan -- the tasks running or queued, in run order: what each tests, the slide it feeds, its status from the task "
            "queue; goal 1: decision 1 + decision 2 best of all arms; goal 2: decision 1 against the three baselines; finished tasks are on "
            "slide 30.1, planned ones on 30.2")
    head(s, "The plan: running and queued",
         "Blue: goal 1 (d1 + d2 best of all arms). Green: goal 2 (d1 vs the 3 baselines). Yellow row: running now. Done: 30.1; planned, not queued: 30.2.")
    _table_30(s, rows, lambda st: INK)
    st_ = _queue_status()
    now = [l for l, tid, *_ in PRIORITY_30 if tid and st_.get(tid, "").lower().startswith("running")]
    nxt = [r[0] for r in rows if r[5].lower().startswith("armed")]
    footer(s, 694, "Goal 1: decision 2 must lead decision 1 by more than 0.3 s. Running now: " + (", ".join(now) or "none")
           + ("; then " + ", ".join(nxt) if nxt else "") + " (from the task queue).", 15)
    write(s, out)


def fig_30_2(out):
    """11-06 (the user): the tasks planned or built but not queued -- slide 30 keeps only what runs or is queued."""
    rows = [r for r in _rows_30() if not r[6] and not r[8]]
    s = Svg("Slide 30.2: the plan's tasks that are planned or built but not queued -- what each would test, the slide it would feed, its state; "
            "goal 1 blue, goal 2 green, the deck grey, as on slide 30")
    head(s, "Planned or built, not queued", "Each row moves to slide 30 when it is queued (the queue's status says so); blue: goal 1, green: goal 2, grey: the deck.")
    _table_30(s, rows, lambda st: INK)
    footer(s, 694, f"{len(rows)} task(s) waiting for a decision or for time; none of them holds the GPU.", 15)
    write(s, out)


def fig_30_1(out):
    rows = [r for r in _rows_30() if r[6]]
    s = Svg("Slide 30.1: the plan's finished tasks -- what each tested, the slide it fed, its result from the task queue; goal 1 blue, goal 2 "
            "green, as on slide 30")
    head(s, "Done so far", "The plan's finished tasks, in their goal colours (blue: goal 1; green: goal 2); the result line is the task queue's.")
    _table_30(s, rows, lambda st: GREEN if st.lower().startswith("done") else MUTED)
    n_done = sum(1 for r in rows if r[5].lower().startswith("done")); n_desc = len(rows) - n_done
    footer(s, 694, f"{n_done} task(s) done" + (f", {n_desc} descoped" if n_desc else "") + "; each moves here from slide 30 when its queue status says so.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_1_G: the offline-estimate rule (T215)
LOAD_14 = {("Llama-3-8B", "s8b4"): "busy, 8 requests", ("Llama-3-8B", "s32b4"): "overloaded, 32 requests", ("Qwen2.5-7B", "s8b4"): "busy", ("Qwen2.5-7B", "s32b4"): "overloaded",
           ("Llama-2-7B", "s8b4"): "busy", ("Llama-2-7B", "s32b4"): "overloaded"}   # 11-06: Llama-3 heads the table
ROWS_G = (("Llama-2-7B", "s8b4"), ("Llama-2-7B", "s32b4"), ("Llama-3-8B", "s8b4"), ("Llama-3-8B", "s32b4"), ("Qwen2.5-7B", "s8b4"), ("Qwen2.5-7B", "s32b4"))
CARDS_G = (("What the comparator is", "Mooncake's Algorithm 1 loads a hit when an estimated transfer time is below an estimated prefill time, both from estimates fitted before the run; nothing is read at the hit. Here: our rule's three cuts priced from constants -- p and R_S the two-run means of the banked rule runs of the same cell, no queue term, a 60 ms read cost, the CPU copy at the host link -- the most favourable fit it could have. Beside it, the same rule with every term measured at the hit, in the same session."),
           ("Why it pays on Llama-2", "The estimate loads every hit: 0.85 GB a rank at 2.5 GB/s against 1.2 s of prefill prices the load at 0.45 s. The worker measured a queue wait of 1.6 s at the same hits -- the run's own stores keep the drive busy -- so a load really costs over 2 s. The rule, reading that wait, recomputes 540 of 564 hits. The loads also slow the engine: the live prefill cost read 400 us/token against the fitted 282."),
           ("Why it ties on Llama-3 and Qwen2.5", "Where the drive's wait is small (0.2 s on Llama-3, 0.04 s on Qwen2.5) the constants are right: the two rules load the same hits, 99 % of them, and tie at 8 and on Qwen2.5 at 32. On Llama-3 at 32 the estimate reads 0.56 s faster with the same decisions: the gap sits in one burst of each run, drift at a 26 s TTFT, not a choice. One term separates the rules, the state at the hit."))


def _g_runs(cell, f, fmt, pend="running"):
    return " / ".join(fmt(f(r)) if r else pend for r in cell["runs"])


def fig_decision_1_G(out):
    d = data("t215.json")
    s = Svg("Slide decision_1_G: decision 1 (load or recompute, every term measured at the hit) against an offline-estimate rule after Mooncake's "
            "Algorithm 1 (the same cuts priced from constants fitted before the run) on three models at two loads; what each did and the term the estimate cannot see")
    qline(s, "Q1")
    head(s, "Decision 1 against an offline-estimate rule, after Mooncake's Algorithm 1",
         "Three cuts priced from constants fitted before the run, nothing read at the hit; beside the rule, same session, two runs; mean TTFT, s.")
    cols = ((40, 140, "MODEL", ""), (144, 234, "LOAD", "requests offered"), (238, 380, "FIXED RUNS", "slide 14's two; s"), (384, 500, "DECISION 1", "the rule; s"),
            (504, 610, "ESTIMATE", "constants; s"), (614, 790, "ESTIMATE - RULE", "per request, run 1 / run 2; ms"), (794, 1000, "WHAT IT DID", "hits loaded; the rule's"),
            (1004, 1240, "WHAT IT CANNOT SEE", "priced load vs measured wait; ms"))
    y_end = 164 + (len(ROWS_G) - 1) * 44 + 16
    two_row_header(s, cols, y_end)
    for i, (model, state) in enumerate(ROWS_G):
        c = d[f"{model} | {state}"]; y = 164 + i * 44
        fixed = next(r for r in PRESENTED_14 if r[0] == model and r[1] == LOAD_14[(model, state)])
        fit(s, 40, y, model, 13, right=140, fill=INK, weight="bold"); fit(s, 144, y, "up to " + state[1:-2], 12, right=234, fill=MUTED)
        four = [float(fixed[2]), float(fixed[4])] + [v for v in (c["z_s"], c["e_s"]) if v]
        xx = 238
        for j, v in enumerate((fixed[2], fixed[4])):
            b = is_best(v, four)
            fit(s, xx, y, v, 13, right=380, fill=GREEN if b else INK, weight="bold" if b else None); xx += _adv(v, 13, b)
            if j == 0:
                xx = slash(s, xx, y, 13, 380)
        pend = "running" if state == "s8b4" or c["n_runs"] else "tonight"
        fit(s, 384, y, f"{c['z_s']:.2f}" if c["z_s"] else pend, 15, right=500, fill=(GREEN if is_best(c["z_s"], four) else INK) if c["z_s"] else MUTED, weight="bold" if c["z_s"] else None)
        worse = c["e_s"] and c["z_s"] and c["e_s"] - c["z_s"] > 0.3
        fit(s, 504, y, f"{c['e_s']:.2f}" if c["e_s"] else pend, 15, right=610, fill=(GREEN if is_best(c["e_s"], four) else RED if worse else INK) if c["e_s"] else MUTED, weight="bold" if c["e_s"] else None)
        fit(s, 614, y, _g_runs(c, lambda r: r["d"][0], lambda v: f"{v:+,.0f}", pend), 13, right=790, fill=INK if c["n_runs"] else MUTED, weight="bold" if c["n_runs"] else None)
        if c["verdict"]:
            v = c["verdict"]; txt = {1: "pays, the queue unseen", 2: "a tie"}[c["bar"]]
            if v == "CONFIRMS":
                fit(s, 614, y + 12, f"{v}: {txt}", 9, right=790, fill=GREEN, weight="bold")
            else:                                          # 11-03: Llama-3 at 32 -- the same hits loaded in both arms; the gap is one burst's drift
                fit(s, 614, y + 12, f"{v}: same hits, burst drift", 9, right=790, fill=MUTED, weight="bold")
        elif c["n_runs"] == 1:
            fit(s, 614, y + 12, "one run so far; both decide", 9, right=790, fill=MUTED)
        if c["n_runs"]:
            runs = [r for r in c["runs"] if r]
            ld = lambda cl: cl.get("all", 0) + cl.get("cpu", 0)  # noqa: E731
            e_l = st.mean(ld(r["e_classes"]) for r in runs); e_n = st.mean(sum(r["e_classes"].values()) for r in runs); z_l = st.mean(ld(r["z_classes"]) for r in runs)
            fit(s, 794, y, f"loaded {e_l:.0f} of {e_n:.0f}; the rule {z_l:.0f}", 11, right=1000, fill=INK)
            pl = st.mean(r["e_load_ms"] or 0 for r in runs); mw = st.mean(r["e_mwait_ms"] or 0 for r in runs)
            fit(s, 1004, y, f"priced {pl:,.0f}, waited {mw:,.0f}", 11, right=1240, fill=RED if mw > 2 * pl else INK)
            fit(s, 1004, y + 12, "the queue wait it never prices" if mw > 2 * pl else "right where the state matches the fit", 9, right=1240, fill=MUTED)
        s.line(40, y + 16, 1240, y + 16, GRID, 0.8)
    yb = y_end + 22
    for k, (title, body) in enumerate(CARDS_G):
        x0 = 40 + k * 400; w = 380
        card(s, x0, yb, w, 196, (SLATE, RED, GREEN)[k], tint=0.05)
        fit(s, x0 + 18, yb + 24, title, 12, right=x0 + w - 10, fill=INK, weight="bold")
        para(s, x0 + 18, yb + 42, wrap(body, 10, w - 36), size=10, lh=13, right=x0 + w - 10, fill=INK)
    fit(s, 40, yb + 214, "G: sessions e8 / f8 at up to 8 and g8 / h8 at up to 32, 1,000 requests each, B = 4, our copy; the difference paired per request; bars: Llama-2 beyond +300 ms in both runs, the others within 300 ms.", 10, right=1240, fill=MUTED)
    fit(s, 40, yb + 228, "Said as 'after Mooncake's Algorithm 1', never 'Mooncake': theirs picks a prefill instance over a network (their paper's only baseline is vLLM); this keeps only its load-or-recompute core on one box.", 10, right=1240, fill=MUTED)
    best_legend(s, "the lowest TTFT of each row, fixed runs included")
    footer(s, 694, "The estimate ties our rule where the state matches its fit, and pays 4.1 s a request at 8 and 22.6 s at 32 where the queue is unseen.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P: the shared host at up to 16 (P2 = T228)
# 11-06 (the user: "that slide already has a table"): P2's two-session, eight-arm table REPLACES P's one-session table of six arms; P and P'
# (one session each, P's gated arm lost to the gate's old ceiling) are the footnote and the third card. Same format as decision_2_H.
FIRST_RUNS_P = ("P (s8, 11-03): decision 1 16.66, + preload 18.01, + decision 2 17.27 s",            # results/notes/t220_result_2026-11-04.md
                "P' (t8, 11-04): decision 1 17.19, + preload 20.08, + room check 16.93 s")            # results/notes/t221_result_2026-11-05.md
D2_NAMES = {"g": "decision 2", "c": "the room check", "d": "the drive gate", "f": "the drive gate v2"}
D2_BAR = {"g": "gated_best", "c": "room_best", "d": "drive_best", "f": "e2_best"}        # the verdict each decision-2 version answers for
D2_SHORT = {"g": "gate", "c": "room check", "d": "drive gate", "f": "E2"}


# one slide per model in this format (11-07): (json, the model, the task, its two sessions, the third card's title and text, the aria text)
D2_SLIDES = {
    "decision_2_P": ("t228.json", "Llama-3-8B", "Llama-3", "P2", ("a4", "b4"),
                     ("The first runs, one session each", "; ".join(FIRST_RUNS_P) + ". P2 runs the same arms twice: a4 (forward) first, then b4 (reverse) if the futility "
                      "check after a4 finds one decision-2 version ahead of every arm."),
                     "P2 -- decision 1 + decision 2 against every other arm on a shared host at up to 16 (Llama-3-8B, a 4 GB CPU tier, another job writing to the "
                     "SSD half the run): eight arms in two sessions; the first runs P and P' in the footnote"),
    "decision_2_L31": ("t231.json", "Llama-3.1-8B", "Llama-3.1", "L31", ("g6", "h6"),
                       ("Why this model", "Prof. Du's model (Floodgate's headline): Llama-3's architecture, KV geometry (128 KB a token) and tokenizer, so P2's economics on his "
                        "model -- the second goal-1 check. No pilot: the estimate keeps Llama-3's constants; the first arm is the engine smoke. Sessions g6 (forward), h6 (reverse)."),
                       "T231 -- P2's design on Llama-3.1-8B: eight arms in two sessions on the shared host at up to 16"),
    "decision_2_Q14": ("t232.json", "Qwen3-14B", "Qwen3-14B", "Q14", ("p6", "q6"),
                       ("Why this model", "The most room for decision 2: 160 KB of KV a token (a 6.7k-token hit is 1.1 GB), a prefill about twice Llama-3's and slower decode "
                        "-- about 0.5 s of load to hide and longer waits to hide it in. TP=2 (14.8 GB a rank); the pilot i6 (decision 1 alone) is the engine smoke and "
                        "fits the estimate's constants. Sessions p6 (forward), q6 (reverse)."),
                       "T232 -- P2's design on Qwen3-14B: a pilot, then nine arms (E2 included) in two sessions on the shared host at up to 16"),
    "decision_2_Q3": ("t229.json", "Qwen3-8B", "Qwen3-8B", "Q3", ("f5", "j5"),
                      ("Why this model", "Floodgate's second model: 144 KB of KV a token (2.6x Qwen2.5-7B's, 1.1x Llama-3's), standard attention; its tokenizer gives the Qwen "
                       "workload the same ids as Qwen2.5's. The pilot p5 (decision 1 alone) is the engine smoke and fits the estimate. Sessions f5 (forward), j5 (reverse); "
                       "last in the chain."),
                      "T229 -- P2's design on Qwen3-8B: a pilot, then nine arms (E2 included) in two sessions on the shared host at up to 16"),
    "decision_2_E2": ("t233.json", "Llama-3-8B", "Llama-3, E2", "E2", ("i7", "j7"),
                      ("Why E2", "P2 ended with a decision-2 version best in each session but a different one each time: one of them took an 8-9 s hit in a writer "
                       "phase (the host slowed under promotions and stores), while the drive gate E took none but gave back the quiet half. E2 = E that re-opens "
                       "from the last three loads' waits instead of a slow average, abandons a promotion in flight at its next batch once the writer starts, and "
                       "caps the bytes in flight at 512 MB. Six arms (always-load and the estimate omitted: 22 s behind in both P2 sessions); sessions i7, j7."),
                      "T233 -- E2 on Llama-3-8B: P2's setting with the drive gate v2 as the sixth arm, two sessions on the shared host at up to 16"),
    "decision_2_E2_L31": ("t235.json", "Llama-3.1-8B", "Llama-3.1, E2", "E2L", ("q7", "q8"),
                          ("Why E2 here", "T231 had the drive gate E best of all in its first session (-1.3 s against decision 1 per request) and leading the second: the "
                           "first goal-1 result on Prof. Du's model. Two more sessions on the same setting replicate E's lead, and the sixth arm asks whether E2 -- E "
                           "that re-opens from the last three loads' waits, abandons a promotion in flight once the writer starts, and caps bytes in flight -- "
                           "recovers the quiet half on top of it. Always-load, the estimate and the room check omitted; sessions q7, q8."),
                          "T235 -- E2 on Llama-3.1-8B: T231's setting with the drive gate v2 as the sixth arm, two sessions on the shared host at up to 16"),
}
D2_SLIDES["decision_2_H31"] = ("t237.json", "Llama-3.1-8B", "Llama-3.1-8B", "H31", ("m8", "p8"),
                               ("Why at up to 32", "L31 confirmed goal 1 on Llama-3.1 at up to 16 with the drive gate E (best of all eight arms in both sessions). At "
                                "up to 32 the queue waits are longer, so a load has more time to hide in, and the by-load view is the one SlackServe's tables use. "
                                "The same nine arms as Q14; the CPU tier 8 GB (H's pilot choice at 32); sessions m8 (forward), p8 (reverse)."),
                               "H31 -- P2's nine arms on Llama-3.1-8B at up to 32 with an 8 GB tier, two sessions on the shared host")
D2_ARMS = {"decision_2_E2": "nzpgdf", "decision_2_E2_L31": "nzpgdf", "decision_2_Q14": "naezpgcdf", "decision_2_Q3": "naezpgcdf", "decision_2_H31": "naezpgcdf"}   # 11-08: the Qwen3 tasks run E2 too
D2_SETTING = {"decision_2_H31": (32, 8)}                                  # 11-08: (the load, the CPU tier GB) where a task differs from P2's (16, 4)
D2_CARD2 = {"decision_2_H31": ("What goal 1 needs here", "A decision-2 version must beat every other arm by more than 0.3 s over the run in both sessions. At up to 32 on "
                               "Llama-3-8B (H) E over-refused on the quiet drive -- the run's own stores kept the load wait near its 0.5 s limit -- and the plain "
                               "preload ended best; E2 judges the last three loads, so it can re-open there and still refuse under the writer.")}                                      # the arm letters a slide shows; P2's eight (ARMS_H) by default
ARM_F = ("f", "+ the drive gate v2", "E2: re-opens at once, abandons in flight, caps bytes")
_WORDS = {6: "six", 8: "eight", 9: "nine"}


def fig_decision_2_P(out):
    return _fig_shared_host_16(out, "decision_2_P")


def fig_decision_2_L31(out):
    return _fig_shared_host_16(out, "decision_2_L31")


def fig_decision_2_Q14(out):
    return _fig_shared_host_16(out, "decision_2_Q14")


def fig_decision_2_Q3(out):
    return _fig_shared_host_16(out, "decision_2_Q3")


def fig_decision_2_E2(out):
    return _fig_shared_host_16(out, "decision_2_E2")


def fig_decision_2_E2_L31(out):
    return _fig_shared_host_16(out, "decision_2_E2_L31")


def fig_decision_2_H31(out):
    return _fig_shared_host_16(out, "decision_2_H31")


REPEAT_D2 = (("decision_2_P", "Llama-3-8B"), ("decision_2_L31", "Llama-3.1-8B"), ("decision_2_Q14", "Qwen3-14B"), ("decision_2_Q3", "Qwen3-8B"), ("decision_2_E2", "Llama-3-8B, E2"), ("decision_2_E2_L31", "Llama-3.1-8B, E2"), ("decision_2_H31", "Llama-3.1-8B, up to 32"))


def fig_decision_2_models(out):
    """11-07 (the lab's style): the goal-1 comparison repeated across the models, one row each, from the same data as their own slides."""
    s = Svg("Slide decision_2_P.2: decision 1 + decision 2 against decision 1 and the plain preload, repeated across the models on the shared host "
            "at up to 16 -- per model the mean TTFT of decision 1, of decision 1 + the plain preload and of the best decision-2 version, its margins "
            "per request against both, and the verdict over both sessions; rows fill as each task banks")
    qline(s, "Q2")
    head(s, "Decision 1 + decision 2 across the models: the shared host at up to 16",
         "Mean TTFT, s, over both sessions; the best decision-2 version per model named; margins per request against decision 1 / the plain preload, ms.")
    cols = ((40, 210, "MODEL", "task"), (214, 344, "DECISION 1", "s"), (348, 520, "+ PLAIN PRELOAD", "s"), (524, 740, "+ DECISION 2", "best version; s"),
            (744, 920, "MARGIN", "vs d1 / vs preload; ms"), (924, 1240, "VERDICT", "both sessions, 300 ms"))
    y0 = 170; row_h = 48
    items = []                                                             # 11-07 (the user): a row only for a task that has started (banked or running), never for a queued one
    for key, model in REPEAT_D2:
        json_name, _, _, task, sessions, *_ = D2_SLIDES[key]
        try:
            d = data(json_name)
        except FileNotFoundError:
            continue
        runs = [r for r in d["runs"] if r]; part = d.get("partial", {})
        if runs or any(part.get(f"lm_{sx}") for sx in sessions):
            items.append((key, model, d))
    two_row_header(s, cols, y0 + (max(len(items), 1) - 1) * row_h + 24)
    for i, (key, model, d) in enumerate(items):
        y = y0 + i * row_h; json_name, _, _, task, sessions, *_ = D2_SLIDES[key]; vs = "".join(k for k in "gcdf" if k in D2_ARMS.get(key, "naezpgcd"))
        fit(s, 40, y, model, 13, right=210, fill=INK, weight="bold"); fit(s, 40, y + 13, task, 9, right=210, fill=MUTED)
        runs = [r for r in d["runs"] if r]; part = d.get("partial", {})
        if not runs:
            pa = part.get(f"lm_{sessions[0]}", {}) if d else {}
            state = "running" if pa else "queued"
            for (x0, x1, k) in ((214, 344, "z"), (348, 520, "p"), (524, 740, "g")):
                fit(s, x0, y, f"{pa[k]:.2f}" if pa.get(k) is not None else state, 13, right=x1, fill=MUTED)
            fit(s, 744, y, "--", 12, right=920, fill=MUTED); fit(s, 924, y, "fills as the task banks" if state == "running" else "not started", 11, right=1240, fill=MUTED)
        else:
            m = lambda k: _h_mean(runs, lambda r: r["ttft_s"][k]["whole"])  # noqa: E731
            dz = {k: _h_mean(runs, lambda r, k=k: r["d"]["whole"][k + "z"][0]) for k in vs}; dp = {k: _h_mean(runs, lambda r, k=k: r["d"]["whole"][k + "p"][0]) for k in vs}
            best = min(dz, key=dz.get); z, p, g = m("z"), m("p"), m(best)
            fit(s, 214, y, f"{z:.2f}", 15, right=344, fill=INK, weight="bold"); fit(s, 348, y, f"{p:.2f}", 15, right=520, fill=INK, weight="bold")
            fit(s, 524, y, f"{g:.2f}", 15, right=620, fill=GREEN if g < min(z, p) else INK, weight="bold"); fit(s, 624, y, D2_NAMES[best], 10, right=740, fill=MUTED)
            fit(s, 744, y, f"{dz[best]:+,.0f} / {dp[best]:+,.0f}", 14, right=920, fill=GREEN if dz[best] < -300 and dp[best] < -300 else (RED if dz[best] > 300 else INK), weight="bold")
            v = d["verdicts"]; vb = v.get(D2_BAR[best], "PENDING")
            fit(s, 924, y, f"{D2_NAMES[best]} best of all: {vb}" + (f" ({len(runs)} of 2 sessions)" if len(runs) < 2 else ""), 10, right=1240,
                fill=GREEN if vb == "CONFIRMS" else (RED if vb == "REFUTES" else INK))
        s.line(40, y + 22, 1240, y + 22, GRID, 0.8)
    yb = y0 + max(len(items), 1) * row_h + 12
    para(s, 40, yb, wrap("The setting of slide decision_2_P on every model: up to 16 requests offered, the CPU tier 4 GB a rank, another job writing to the SSD on "
                          "requests 250-499 and 750-999, eight arms a session, two sessions (forward, reverse). The best decision-2 version is the one with the "
                          "largest per-request lead over decision 1 across the sessions; its own slide carries the other versions and the phases.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    pool = {}                                                              # 11-09 (descriptive, not a verdict): every banked session of a model, per version
    for key, model in REPEAT_D2:
        json_name, *_ = D2_SLIDES[key]
        try:
            runs = [r for r in data(json_name)["runs"] if r]
        except FileNotFoundError:
            continue
        mname = model.split(",")[0]
        for r in runs:
            for k in "gcdf":
                if (k + "z") in r["d"]["whole"]:
                    others = [x for x in "naezp" if (k + x) in r["d"]["whole"]]
                    pool.setdefault((mname, k), []).append((r["d"]["whole"][k + "z"][0], all(r["d"]["whole"][k + x][0] < 0 for x in others)))
    lines = []
    for (mname, k), v in sorted(pool.items()):
        if len(v) >= 2:
            lines.append(f"{mname} {D2_SHORT[k]}: {sum(x for x, _ in v) / len(v) / 1e3:+.2f} s vs d1 over {len(v)} sessions, fastest in {sum(f for _, f in v)}/{len(v)}")
    best_by_model = {}
    for l in lines:
        m = l.split(" ")[0]; val = float(l.split(": ")[1].split(" s")[0])
        if m not in best_by_model or val < best_by_model[m][0]:
            best_by_model[m] = (val, l)
    if best_by_model:
        para(s, 40, yb + 44, wrap("Pooled, descriptive (every banked session of the model, the best version): " + "; ".join(v[1] for v in best_by_model.values()) + ".", 10, 1200),
             size=10, lh=13, right=1240, fill=INK)
    best_legend(s, "the best decision-2 version below both decision 1 and the plain preload")
    footer(s, 694, "One row per model, the same setting: where decision 2 leads decision 1 and the plain preload by more than 0.3 s in both sessions, goal 1 holds.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P.3: every arm on every model
# 11-09 (the user): "one slide where you show all the models + baselines and only whole run comparison ... rows are the models and columns are
# baselines and decisions" -- the whole-run column of each model's own slide (decision_2_P, _L31, _Q14, _Q3, _E2_L31, _H31) turned on its side
EVERY_ARM_COLS = (("n", "Always-recompute", "LMCache, never loads"), ("a", "Always-load", "LMCache as shipped"), ("e", "The estimate", "after Mooncake"),
                  ("z", "Decision 1", "load or recompute"), ("p", "+ plain preload", "every hit at arrival"), ("g", "+ decision 2", "the outcome gate"),
                  ("c", "+ room check", "decision 2, CPU room"), ("d", "+ drive gate", "decision 2, E"), ("f", "+ drive gate v2", "decision 2, E2"))
EVERY_ARM_GROUPS = (("BASELINES", "nae", MUTED), ("DECISION 1", "zp", MUTED), ("DECISION 1 + DECISION 2: FOUR VERSIONS", "gcdf", BLUE))
EVERY_ARM_SHORT = {"n": "always-recompute", "a": "always-load", "e": "the estimate", "z": "decision 1", "p": "the plain preload", **D2_SHORT}


def every_arm_rows():
    """One row per model and setting, in REPEAT_D2's order: (model, its tasks and sessions, the setting when it is not P2's or None,
    {arm: mean whole-run TTFT, s}, completed sessions, {arm: the sessions behind its mean}). 11-09 (the user: "merge the two Llama-3.1 rows
    into one"): a model's tasks at the same setting share the row (Llama-3.1-8B: L31 and E2L), and each arm's mean is over the COMPLETED
    sessions that ran it -- a cell from fewer than the row's sessions says how many. A row with no completed session shows its running
    session's banked arms (muted, no green)."""
    groups = {}
    for key, model in REPEAT_D2:
        json_name, _, _, task, sessions, *_ = D2_SLIDES[key]
        try:
            d = data(json_name)
        except FileNotFoundError:
            continue
        runs = [r for r in d["runs"] if r]; part = d.get("partial", {}); letters = D2_ARMS.get(key, "naezpgcd")
        pa = next((part[f"lm_{sx}"] for sx in sessions if part.get(f"lm_{sx}")), None)
        if not runs and not pa:
            continue                                                       # a task that has not started has no place on the slide
        g = groups.setdefault((model.split(", ")[0], D2_SETTING.get(key, (16, 4))), {"tasks": [], "planned": 0, "runs": [], "pa": None})
        g["tasks"].append(task); g["planned"] += len(sessions); g["runs"] += [(r, letters) for r in runs]
        if g["pa"] is None and pa:
            g["pa"] = {k: v for k, v in pa.items() if k in letters and v is not None}
    rows = []
    for (name, (load, tier)), g in groups.items():
        runs = g["runs"]
        if runs:
            cnt = {k: sum(1 for r, L in runs if k in L and k in r["ttft_s"]) for k, _, _ in EVERY_ARM_COLS}
            cnt = {k: c for k, c in cnt.items() if c}
            vals = {k: sum(r["ttft_s"][k]["whole"] for r, L in runs if k in L and k in r["ttft_s"]) / c for k, c in cnt.items()}
        else:
            vals, cnt = g["pa"], {}
        rows.append((name, " + ".join(g["tasks"]) + ": " + (f"{len(runs)} of {g['planned']} sessions" if runs else "running"),
                     f"up to {load}, a {tier} GB tier" if (load, tier) != (16, 4) else None, vals, len(runs), cnt))
    return rows


def fig_decision_2_every_arm(out):
    s = Svg("Slide decision_2_P.3: every arm on every model over the whole run -- one row per model and setting (its tasks' sessions pooled per arm), one column per arm: "
            "the three baselines, decision 1, decision 1 + the plain preload and the four decision-2 versions; the mean TTFT over the task's completed "
            "sessions, the whole-run column of each model's own slide; the fastest arm of each row green")
    qline(s, "Q2", "and Q1 (goal 2)")
    head(s, "Every arm on every model: mean TTFT over the whole run",
         "Mean TTFT over the whole run, s, averaged over each model's completed sessions -- the whole-run column of each model's slide.")
    X0, W = 196, 116
    col = {k: (X0 + i * W, X0 + (i + 1) * W - 8) for i, (k, _, _) in enumerate(EVERY_ARM_COLS)}
    rows = every_arm_rows()
    y0, row_h = 196, 52
    y_end = y0 + max(len(rows), 1) * row_h - 18
    label(s, 40, 118, "MODEL", MUTED, size=10, right=186); fit(s, 40, 151, "its tasks and sessions", 9, right=186, fill=MUTED)
    for txt, ks, c in EVERY_ARM_GROUPS:
        label(s, col[ks[0]][0], 118, txt, c, size=10, right=col[ks[-1]][1])
    for k, name, sub in EVERY_ARM_COLS:
        x, right = col[k]
        fit(s, x, 137, name, 11, right=right, fill=BLUE if k in "gcdf" else INK, weight="bold"); fit(s, x, 151, sub, 9, right=right, fill=MUTED)
    s.line(40, 160, 1240, 160, GRID, 1)
    starts = {ks[0] for _, ks, _ in EVERY_ARM_GROUPS}
    for k, _, _ in EVERY_ARM_COLS:
        s.line(col[k][0] - 6, 106 if k in starts else 126, col[k][0] - 6, y_end, GRID, 1.6 if k in starts else 0.8)   # inner lines start under the group labels
    for i, (name, sub, setting, vals, nr, cnt) in enumerate(rows):
        y = y0 + i * row_h
        fit(s, 40, y, name, 13, right=186, fill=INK, weight="bold"); fit(s, 40, y + 14, sub, 9, right=186, fill=MUTED)
        if setting:
            fit(s, 40, y + 26, setting, 9, right=186, fill=MUTED)
        lo = min(vals.values()) if vals else None
        for k, _, _ in EVERY_ARM_COLS:
            x, right = col[k]
            if k not in vals:
                fit(s, x, y, "not run", 10, right=right, fill=MUTED)
            elif nr and is_best(vals[k], vals.values()):
                fit(s, x, y, f"{vals[k]:.2f}", 15, right=right, fill=GREEN, weight="bold")
            else:
                fit(s, x, y, f"{vals[k]:.2f}", 15, right=right, fill=INK if nr else MUTED)
            if nr and k in vals and cnt.get(k, nr) < nr:
                fit(s, x, y + 14, f"{cnt[k]} of {nr} sessions", 8, right=right, fill=MUTED)
        if not nr:
            fit(s, col["z"][0], y + 14, "the running session's banked arms; no mean yet", 9, right=1240, fill=MUTED)
        s.line(40, y + 34, 1240, y + 34, GRID, 0.8)
    if not rows:
        fit(s, 40, y0, "No task has banked an arm yet.", 13, right=1240, fill=MUTED)
    para(s, 40, y_end + 30, wrap("Each row is one model on the shared host of slide decision_2_P: up to 16 requests offered and a 4 GB CPU tier a rank unless the row "
                                 "says otherwise, another job writing to the SSD on requests 250-499 and 750-999, each session one pass over the arms (forward, "
                                 "then reverse). A model's tasks at one setting share a row (Llama-3.1-8B: L31 and E2L); a cell is the "
                                 "mean over the completed sessions that ran its arm, and says so when they are fewer than the row's; 'not run': no task "
                                 "of the row had the arm. Qwen2.5-7B and Llama-2-7B ran an earlier design (the appendix).", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    best_legend(s, "the fastest arm of each row")
    done = [r[3] for r in rows if r[4]]
    if done:
        fast = [min(v, key=v.get) for v in done]
        d1 = all(v["z"] < min(v[b] for b in "nae" if b in v) for v in done if "z" in v and any(b in v for b in "nae"))
        t1 = "Decision 1 beats the three baselines in every row" if d1 else "Decision 1 does not beat the three baselines in every row"
        if all(k in "gcdf" for k in fast):
            t2 = "the fastest arm is always a decision-2 version" + (", but not the same one" if len(set(fast)) > 1 else f" ({EVERY_ARM_SHORT[fast[0]]})")
        else:
            t2 = "the fastest arms: " + ", ".join(sorted({EVERY_ARM_SHORT[k] for k in fast}))
        txt = f"{t1}; {t2}."
    else:
        txt = "The rows fill as each model's sessions complete."
    footer(s, 694, txt, 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P.4: the drive under the writer
# 11-09 (the user): "add the writer slowdown numbers to a slide" -- what a preload gets from the drive, quiet vs the other job writing, per model
def fig_decision_2_writer(out):
    try:
        rows = [r for r in data("writer_slowdown.json")["rows"] if r.get("slowdown")]
    except FileNotFoundError:
        rows = []
    if not rows:
        return False
    s = Svg("Slide decision_2_P.4: what a preload gets from the drive, quiet and while the other job writes -- per model, the arms that preload "
            "(the plain preload and the decision-2 versions) over every banked session: the rate a GPU worker moved KV from the SSD into the CPU "
            "tier, the slowdown, the gigabytes preloaded in each phase and the drive wait the drive gate and E2 measured")
    qline(s, "Q2", "the why")
    head(s, "What a preload gets from the drive: quiet, and while the other job writes",
         "Per model: the arms that preload, every banked session; the hook's own counters, split at the other job's phases.")
    cols = ((40, 220, "MODEL", "its tasks, sessions"), (224, 380, "QUIET DRIVE", "MB/s a preload moved at"), (384, 540, "JOB WRITING", "MB/s a preload moved at"),
            (544, 680, "SLOWDOWN", "quiet / writing"), (684, 860, "PRELOADED", "GB, quiet / writing"), (864, 1080, "DRIVE WAIT", "ms the gates measured, q / w"),
            (1084, 1240, "ARMS", "that preload"))
    y0, row_h = 176, 56
    two_row_header(s, cols, y0 + (len(rows) - 1) * row_h + 26)
    f0 = lambda v, sfx="": "--" if v is None else f"{v:,.0f}{sfx}"  # noqa: E731
    for i, r in enumerate(rows):
        y = y0 + i * row_h
        fit(s, 40, y, r["model"], 13, right=220, fill=INK, weight="bold")
        fit(s, 40, y + 14, f"{r['tasks']}: {r['sessions']} session" + ("s" if r["sessions"] != 1 else ""), 9, right=220, fill=MUTED)
        fit(s, 224, y, f0(r["quiet_mbps"]), 16, right=380, fill=INK, weight="bold")
        fit(s, 384, y, f0(r["writing_mbps"]), 16, right=540, fill=RED, weight="bold")
        fit(s, 544, y, f"{r['slowdown']:.0f}x slower", 16, right=680, fill=RED, weight="bold")
        fit(s, 684, y, f"{r['quiet_gb']:,.0f} / {r['writing_gb']:,.0f}", 14, right=860, fill=INK)
        fit(s, 864, y, f"{f0(r['ws_quiet_ms'])} / {f0(r['ws_writing_ms'])}", 14, right=1080, fill=INK)
        fit(s, 1084, y, f"{r['arms']}", 14, right=1240, fill=INK)
        s.line(40, y + 26, 1240, y + 26, GRID, 0.6)
    yb = y0 + len(rows) * row_h
    para(s, 40, yb, wrap("MB/s: the bytes a GPU worker promoted from the SSD into the CPU tier over the time it spent promoting (the hook's own "
                          "counters, per process), pooled over the arms that preload -- the plain preload and the decision-2 versions -- and the "
                          "model's banked sessions; the phases are the co-tenant driver's ON / OFF marks (it writes, unpaced, on requests 250-499 and "
                          "750-999). Drive wait: the median finished-load wait the drive gate and E2 measure. The kernel's own read-time counter is "
                          "not used: on this drive it is not monotonic.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    para(s, 40, yb + 72, wrap("Why it matters: a preload started while the other job writes moves at a few percent of its quiet speed, so it costs "
                               "more than it saves -- the reason the plain preload loses the writing half on every model, and why decision 2 has to "
                               "refuse then (the drive gate, E2) while still preloading on the quiet drive.", 11, 1200), size=11, lh=14, right=1240, fill=INK)
    sl = [r["slowdown"] for r in rows]; wq = [r["writing_mbps"] for r in rows]; qq = [r["quiet_mbps"] for r in rows]
    ww = [r["ws_writing_ms"] for r in rows if r["ws_writing_ms"]]
    txt = (f"While the other job writes, a preload moves {min(sl):.0f}-{max(sl):.0f}x slower on every model ({min(wq):.0f}-{max(wq):.0f} "
           f"against {min(qq):,.0f}-{max(qq):,.0f} MB/s)" + (f"; the gates measure {min(ww) / 1e3:.1f}-{max(ww) / 1e3:.1f} s waits." if ww else "."))
    footer(s, 694, txt, 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P.8: the fixed-writer pilot (FW, T238)
PILOT_NAMES = {"n": "Always-recompute", "z": "Decision 1", "p": "+ plain preload", "g": "+ decision 2 (gate)", "d": "+ drive gate", "f": "+ E2"}


def pilot_takeaway(r):
    """The pilot slide's footer from the reader's result (tools/analysis/analyze_fixed_writer_pilot.py reading())."""
    n = sum(len(x) for x in r["sessions"])
    if "verdict" not in r:
        if r.get("bad"):
            return "An arm did not run as registered -- the pilot is not read until it is re-run."
        return f"Running: {n} of 12 arms banked. The gaps and the verdict need both sessions; the checks so far are below the table."
    g = r["gaps"]; worst = max(g, key=g.get)
    if r["verdict"] == "CONFIRMS":
        return f"With equal writes the two sessions agree: every arm within {max(g.values()):.2f} s (bar 0.30). The fixed writer becomes the protocol for new runs."
    if r["verdict"] == "REFUTES":
        return f"Equal writes did not make the sessions agree ({PILOT_NAMES[worst].lstrip('+ ')}: {g[worst]:.2f} s apart): the drive's own recovery differs by session."
    return f"Closer, not yet within the bar: the widest gap is {g[worst]:.2f} s ({PILOT_NAMES[worst].lstrip('+ ')}). One more session decides."


def fig_decision_2_pilot(out):
    import analyze_fixed_writer_pilot as TP
    r = TP.reading(["lm_r8", "lm_s8"])
    if not any(r["sessions"]):
        return False
    s = Svg("Slide decision_2_P.8: the fixed-writer pilot on Llama-3.1-8B -- six arms, two sessions, the other job writing 320 GB at 800 MB/s in "
            "each of its two phases whatever the arm's speed; per arm the mean TTFT of each session, the gap between the sessions, the gap "
            "under the old design, and the bar")
    qline(s, "Q2", "the plan, step 1")
    head(s, "The fixed-writer pilot: do two sessions agree when every arm gets the same writes?",
         "Llama-3.1-8B, E2L's six arms, forward then reverse. Only the other job changed: 800 MB/s, 320 GB a phase, never cut by the arm's progress.")
    cols = ((40, 250, "ARM", ""), (254, 420, "SESSION 1", "mean TTFT, s"), (424, 590, "SESSION 2", "mean TTFT, s"), (594, 760, "GAP NOW", "s, equal writes"),
            (764, 980, "GAP BEFORE", "s, the two old pairs"), (984, 1240, "BAR 1", "gap at most 0.30 s"))
    y0, row_h = 166, 46
    two_row_header(s, cols, y0 + 5 * row_h + 26)
    a, b = (r["sessions"] + [{}, {}])[:2]
    gaps = r.get("gaps", {})
    for i, k in enumerate(TP.KINDS):
        y = y0 + i * row_h
        fit(s, 40, y, PILOT_NAMES[k], 14, right=250, fill=INK, weight="bold")
        for x, right, ses in ((254, 420, a), (424, 590, b)):
            fit(s, x, y, f"{ses[k]['whole']:.2f}" if k in ses else "--", 16, right=right, fill=INK if k in ses else MUTED)
        g = gaps.get(k)
        ok = g is not None and g <= TP.BAR1
        fit(s, 594, y, "--" if g is None else f"{g:.2f}", 16, right=760, fill=MUTED if g is None else (GREEN if ok else RED), weight="bold")
        fit(s, 764, y, " / ".join(f"{x:.2f}" for x in TP.PAST_GAPS[k]), 14, right=980, fill=INK)
        txt = "needs both sessions" if g is None else ("met" if ok else ("no better than before" if k in TP.BAR1_REFUTE and g >= TP.BAR1_REFUTE[k] else "not met"))
        fit(s, 984, y, txt, 13, right=1240, fill=MUTED if g is None else (GREEN if ok else RED))
        s.line(40, y + 26, 1240, y + 26, GRID, 0.6)
    yb = y0 + 6 * row_h + 4
    if "margins" in r:
        m = r["margins"]
        l2 = (f"Bar 2 -- the drive gate's lead over decision 1: {m[0]:+.2f} s and {m[1]:+.2f} s, {r['margin_gap']:.2f} s apart "
              f"(at most {TP.BAR2} s; it spanned {TP.BAR2_REFUTE} s over the four old sessions): {r['bar2']}.   Bar 1: {r['bar1']}.   Verdict: {r['verdict']}.")
    else:
        l2 = (f"Bar 2 -- the drive gate's lead over decision 1 must stay within {TP.BAR2} s between the sessions (it spanned {TP.BAR2_REFUTE} s over "
              "the four old sessions). Both bars were registered before the run; the verdict needs both sessions.")
    para(s, 40, yb, wrap(l2, 12, 1200), size=12, lh=15, right=1240, fill=INK)
    arms = [x[k] for x in r["sessions"] for k in x]
    q1 = [abs(x["q1"] - TP.PAST_Q1[k]) for ses in r["sessions"] for k, x in ses.items() if x["q1"] is not None]
    gb = [g for x in arms for g in x["writer"]["gb"]]; sec = [t for x in arms for t in x["writer"]["secs"]]
    okw = sum(1 for x in arms if x["writer"]["ok"])
    chk = (f"Checks, {len(arms)} arm(s) so far. The new kernel and driver (after the 11-10 reboot): before the writer starts, each arm is within "
           f"{max(q1):.2f} s of its past mean (tolerance {TP.V1_TOL:.2f} s). The writer as registered: {okw} of {len(arms)} arms"
           + (f"; {min(gb):.0f}-{max(gb):.0f} GB a phase in {min(sec)}-{max(sec)} s (the old writer: 480-770 GB in 410-816 s, more for slower arms)." if gb and sec else "."))
    para(s, 40, yb + 44, wrap(chk, 11, 1200), size=11, lh=14, right=1240, fill=INK)
    para(s, 40, yb + 90, wrap("Mean TTFT over the arm's 1,000 requests; gap = the difference between the two sessions. Gap before: the same arm under the old "
                              "design (the writer unpaced, stopped by the arm's own progress), the pairs g6 / h6 and q7 / q8 (E2: one pair). The bar is the "
                              "0.30 s the goal bars need.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, pilot_takeaway(r), 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P.9: decision 1 at the current rate (RN, T239)
RATE_NAMES = {"n": "Always-recompute", "z": "Decision 1 (control)", "x": "Decision 1, current rate", "j": "+ drive gate", "k": "+ E2", "r": "+ throughput rule"}


def rate_now_takeaway(r):
    """The slide's footer from the reader's result (tools/analysis/analyze_decision1_current_rate.py reading())."""
    n = sum(len(x) for x in r["sessions"])
    if "verdict" not in r:
        if r.get("bad"):
            return "An arm did not run as registered -- the test is not read until it is re-run."
        return f"Running: {n} of 12 arms banked. The bars and the verdict need both sessions."
    f = lambda v: "never" if v is None else str(v)  # noqa: E731
    x, z = r["resumes"]["x"], r["resumes"]["z"]
    if r["bar_a"] == "REFUTES":
        return f"Pricing the drive at its current rate did not stop the sticking: loading resumed after {f(x[0])} / {f(x[1])} decisions (bar 10)."
    if r["bar_b"] == "REFUTES":
        return f"The fix un-sticks decision 1 but costs more than it returns: {r['costs'][0]:+.2f} / {r['costs'][1]:+.2f} s against the control."
    lead = f"The fix works: loading resumes after {f(x[0])} / {f(x[1])} decisions (control {f(z[0])} / {f(z[1])}) at no cost ({r['costs'][0]:+.2f} / {r['costs'][1]:+.2f} s)."
    if r["verdict"] == "CONFIRMS":
        return lead + " Every arm agrees between the sessions."
    return lead + " Not every arm agrees between sessions yet."


def fig_decision_2_rate_now(out):
    import analyze_decision1_current_rate as TA
    r = TA.reading(["lm_t8", "lm_u8"])
    if not any(r["sessions"]):
        return False
    s = Svg("Slide decision_2_P.9: decision 1 priced at the drive's current rate on Llama-3.1-8B -- six arms, two sessions, the fixed writer; per "
            "arm the mean TTFT of each session, the gap between the sessions, and the number of decisions on disk hits after the first writer "
            "stopped before loading resumed")
    qline(s, "Q2", "the plan, step 2")
    head(s, "Decision 1 at the drive's current rate: does it stop recomputing after the writer?",
         "Llama-3.1-8B, the pilot's setting and writer. The fix: the disk rate is bytes / seconds of every drive read in the last 20 s.")
    cols = ((40, 290, "ARM", ""), (294, 440, "SESSION 1", "mean TTFT, s"), (444, 590, "SESSION 2", "mean TTFT, s"), (594, 740, "GAP", "s, bar 0.30"),
            (744, 990, "LOADING RESUMED AFTER", "decisions, session 1"), (994, 1240, "LOADING RESUMED AFTER", "decisions, session 2"))
    y0, row_h = 166, 46
    two_row_header(s, cols, y0 + 5 * row_h + 26)
    a, b = (r["sessions"] + [{}, {}])[:2]
    gaps = r.get("gaps", {})
    for i, k in enumerate(TA.KINDS):
        y = y0 + i * row_h
        fit(s, 40, y, RATE_NAMES[k], 14, right=290, fill=INK, weight="bold")
        for x, right, ses in ((294, 440, a), (444, 590, b)):
            fit(s, x, y, f"{ses[k]['whole']:.2f}" if k in ses else "--", 16, right=right, fill=INK if k in ses else MUTED)
        g = gaps.get(k)
        fit(s, 594, y, "--" if g is None else f"{g:.2f}", 16, right=740, fill=MUTED if g is None else (GREEN if g <= TA.GAP_BAR else RED), weight="bold")
        for x, right, ses in ((744, 990, a), (994, 1240, b)):
            if k == "n" or k not in ses:
                fit(s, x, y, "--", 16, right=right, fill=MUTED); continue
            v = ses[k]["resume"]
            col = INK if k == "z" else (GREEN if v is not None and v <= TA.RESUME_BAR else RED)
            fit(s, x, y, ("never" if v is None else str(v)) + f" of {ses[k]['looked']}", 16, right=right, fill=col, weight="bold" if k != "z" else None)
        s.line(40, y + 26, 1240, y + 26, GRID, 0.6)
    yb = y0 + 6 * row_h + 4
    if "verdict" in r:
        l2 = (f"Bar A -- with the fix, loading resumes within {TA.RESUME_BAR} decisions in both sessions: {r['bar_a']}.   Bar B -- the fix against the control, "
              f"per request: {r['costs'][0]:+.2f} / {r['costs'][1]:+.2f} s (at most +{TA.COST_BAR:.2f}): {r['bar_b']}.   Bar C -- each arm's gap at most "
              f"{TA.GAP_BAR:.2f} s: {r['bar_c']}.   Verdict: {r['verdict']}.")
    else:
        l2 = (f"Bar A: with the fix, loading resumes within {TA.RESUME_BAR} decisions in both sessions. Bar B: the fix is at most {TA.COST_BAR:.2f} s behind the "
              f"control. Bar C: each arm's gap at most {TA.GAP_BAR:.2f} s. All registered before the run; the verdict needs both sessions.")
    para(s, 40, yb, wrap(l2, 12, 1200), size=12, lh=15, right=1240, fill=INK)
    pr = [(x["probes"], x["probe_chunks"]) for ses in r["sessions"] for k, x in ses.items() if k in TA.FIXED and x["probe_chunks"] is not None and x["probes"]]
    if pr:
        chk = (f"From the logs, {sum(len(x) for x in r['sessions'])} arm(s) so far. The test reads stayed at {min(c / p for p, c in pr):.1f}-{max(c / p for p, c in pr):.1f} "
               "chunks each, so the gain comes from hearing every read, not from a larger test read. Always-recompute never reads the drive: its gap is the "
               "engine's own change between the sessions.")
        para(s, 40, yb + 44, wrap(chk, 11, 1200), size=11, lh=14, right=1240, fill=INK)
    para(s, 40, yb + 90, wrap("Mean TTFT over the arm's 1,000 requests; gap = the difference between the two sessions. Loading resumed after: among the "
                              "decisions on hits still on disk, from the first writer's stop to request 749, how many pass before three consecutive loads "
                              "(of how many). The control is not barred; green meets the bar of 10.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, rate_now_takeaway(r), 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P.10: plain preload vs the rule (PR, T240)
PR_NAMES = {"x": "Decision 1, current rate", "q": "+ plain preload", "r": "+ throughput rule, 1 GB", "s": "+ throughput rule, 2 GB"}


def preload_rule_takeaway(r):
    """The slide's footer from the reader's result (tools/analysis/analyze_plain_preload_vs_rate_rule.py reading())."""
    n = sum(len(x) for x in r["sessions"])
    if "verdict" not in r:
        if r.get("bad"):
            return "An arm did not run as registered -- the test is not read until it is re-run."
        return f"Running: {n} of 8 arms banked. The bars and the verdict need both sessions."
    w, k = r["win"], r["keep"]
    if r["bar_1"] == "REFUTES":
        return f"On the fixed decision 1 the plain preload no longer wins ({w[0]:+.2f} / {w[1]:+.2f} s against decision 1 alone)."
    if r["bar_2"] == "REFUTES":
        return f"Even with the same pinned memory the rule stays behind the plain preload ({k[0]:+.2f} / {k[1]:+.2f} s)."
    lead = f"Preloading gains {-w[0]:.2f} / {-w[1]:.2f} s over decision 1 alone; with the same memory the rule matches it ({k[0]:+.2f} / {k[1]:+.2f} s)."
    return lead + (" Sessions agree." if r["verdict"] == "CONFIRMS" else " Not every bar is met yet.")


def fig_decision_2_preload_rule(out):
    import analyze_plain_preload_vs_rate_rule as TB
    r = TB.reading(["lm_z8", "lm_l8"])
    if not any(r["sessions"]):
        return False
    s = Svg("Slide decision_2_P.10: the plain preload against the throughput rule on Llama-3.1-8B, both on decision 1 at the current rate -- "
            "four arms, two sessions, the paced writer; per arm the mean TTFT of each session, the gap between the sessions, the gigabytes "
            "preloaded and the hits fully in memory at admission")
    qline(s, "Q2", "the plan, step 2")
    head(s, "On the fixed decision 1: does the plain preload win, and does the rule keep up?",
         "Llama-3.1-8B, the pilot's setting and paced writer. The rule runs with 1 GB and with the plain preload's 2 GB of pinned memory.")
    cols = ((40, 330, "ARM", ""), (334, 480, "SESSION 1", "mean TTFT, s"), (484, 630, "SESSION 2", "mean TTFT, s"), (634, 780, "GAP", "s, bar 0.30"),
            (784, 1010, "PRELOADED", "GB, session 1 / 2"), (1014, 1240, "HITS IN MEMORY", "at admission, session 1 / 2"))
    y0, row_h = 176, 56
    two_row_header(s, cols, y0 + 3 * row_h + 26)
    a, b = (r["sessions"] + [{}, {}])[:2]
    gaps = r.get("gaps", {})
    best = [min((k for k in ses), key=lambda k: ses[k]["whole"]) if ses else None for ses in (a, b)]
    for i, k in enumerate(TB.KINDS):
        y = y0 + i * row_h
        fit(s, 40, y, PR_NAMES[k], 14, right=330, fill=INK, weight="bold")
        for (x, right, ses), bk in zip(((334, 480, a), (484, 630, b)), best):
            fit(s, x, y, f"{ses[k]['whole']:.2f}" if k in ses else "--", 16, right=right, fill=INK if k in ses else MUTED, weight="bold" if k == bk else None)
        g = gaps.get(k)
        fit(s, 634, y, "--" if g is None else f"{g:.2f}", 16, right=780, fill=MUTED if g is None else (GREEN if g <= TB.GAP_BAR else RED), weight="bold")
        for x, right, key, sc in ((784, 1010, "pf_promote_bytes", 1e9), (1014, 1240, "pf_admit_cpu_only", 1)):
            v = [(ses[k]["counters"].get(key) or 0) / sc for ses in (a, b) if k in ses]
            fit(s, x, y, " / ".join(f"{z:.0f}" for z in v) if v and k != "x" else "--", 16, right=right, fill=INK if k != "x" else MUTED)
        s.line(40, y + 28, 1240, y + 28, GRID, 0.6)
    yb = y0 + 4 * row_h + 10
    if "verdict" in r:
        l2 = (f"Bar 1 -- the plain preload against decision 1 alone, per request: {r['win'][0]:+.2f} / {r['win'][1]:+.2f} s (at most {TB.WIN_BAR:+.2f}): {r['bar_1']}.   "
              f"Bar 2 -- the rule with 2 GB against the plain preload: {r['keep'][0]:+.2f} / {r['keep'][1]:+.2f} s (at most {TB.KEEP_BAR:+.2f}): {r['bar_2']}.   "
              f"Bar 3 -- each arm's gap at most {TB.GAP_BAR:.2f} s: {r['bar_3']}.   Verdict: {r['verdict']}.   The second GB alone: {r['mem'][0]:+.2f} / {r['mem'][1]:+.2f} s.")
    else:
        l2 = (f"Bar 1: the plain preload at least {-TB.WIN_BAR:.2f} s ahead of decision 1 alone in both sessions. Bar 2: the rule with 2 GB at most {TB.KEEP_BAR:.2f} s "
              f"behind the plain preload. Bar 3: each arm's gap at most {TB.GAP_BAR:.2f} s. All registered before the run.")
    para(s, 40, yb, wrap(l2, 12, 1200), size=12, lh=15, right=1240, fill=INK)
    para(s, 40, yb + 52, wrap("From the logs: TTFT here is about 90 % waiting for admission, so an arm gains by having more hits in memory when a request is admitted. "
                              "The paced writer leaves the drive usable, so refusing a preload under it costs time: the rule is behind the plain preload in the "
                              "second writer phase and ahead right after the first. This setting cannot show the rule ahead of the plain preload.", 11, 1200),
         size=11, lh=14, right=1240, fill=INK)
    para(s, 40, yb + 106, wrap("Mean TTFT over the arm's 1,000 requests; gap = the difference between the two sessions; bold = the session's leading arm. "
                               "Preloaded: bytes the preloads moved from the SSD to the CPU tier. In memory at admission: hit requests whose whole hit was in the "
                               "CPU tier when the request was admitted.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, preload_rule_takeaway(r), 15)
    write(s, out)


HW_NAMES = {"n": "Always-recompute", "a": "Always-load", "x": "Decision 1, current rate", "q": "+ plain preload", "j": "+ drive gate (the full system)"}
HW_SESSIONS = ("lm_i5", "lm_g5", "lm_h5")


def heavy_writer_takeaway(r):
    """The slide's footer from tools/analysis/analyze_heavy_writer_llama31.py replication()."""
    d = r["diffs"]; jq, jx = d["jq"]["pool"], d["jx"]["pool"]
    if jq is None or jx is None:
        return "Running: the comparison needs decision 1, the plain preload and the full system of one session."
    n = len(r["sessions_read"])
    if r["outcome"] == "RUNNING":
        return (f"{n} of 3 sessions: the full system is {'ahead of' if jx[0] < 0 else 'behind'} decision 1 alone ({jx[0]:+.2f} s) and "
                f"{'ahead of' if jq[0] < 0 else 'behind'} the plain preload ({jq[0]:+.2f} s); not yet beyond the noise.")
    if r["outcome"] == "REPLICATES":
        return f"Three sessions: the full system beats decision 1 alone ({jx[0]:+.2f} s) and the plain preload ({jq[0]:+.2f} s)."
    if r["outcome"] == "AHEAD OF DECISION 1 ONLY":
        return f"Three sessions: the full system beats decision 1 alone ({jx[0]:+.2f} s) and ties the plain preload ({jq[0]:+.2f} s)."
    if r["outcome"] == "DOES NOT REPLICATE":
        return f"The first session's lead did not replicate: over three sessions {jx[0]:+.2f} s against decision 1 alone."
    return f"Three sessions do not settle it: {jx[0]:+.2f} s against decision 1 alone, {jq[0]:+.2f} s against the plain preload."


def fig_decision_2_heavy_writer(out, qwen3=False):
    """T241's result slide (Llama-3.1-8B); with qwen3=True the same table for T244 (Qwen3-8B, its own sessions, bars and outcome)."""
    import analyze_heavy_writer_llama31 as TH
    if qwen3:
        import analyze_heavy_writer_qwen3 as TQ
        sess, read, model, sid = TQ.SESSIONS, TQ.session, "Qwen3-8B", "decision_2_P.12"
    else:
        sess, read, model, sid = HW_SESSIONS, TH.session, "Llama-3.1-8B", "decision_2_P.11"
    ss = {p: read(p) for p in sess}; ss = {p: v for p, v in ss.items() if v}
    if not ss.get(sess[0]):
        return False
    r = TH.replication(ss, new=sess[1:])
    rq = TQ.reading(ss) if qwen3 else None
    s = Svg(f"Slide {sid}: a heavy other job with a fixed amount of work on {model} ({'T244' if qwen3 else 'T241'}) -- five arms, up to three sessions; per arm the mean "
            "TTFT of each session, the spread between sessions, how long the other job kept the drive busy and what the arm preloaded; the "
            "comparisons of the full system with the plain preload and with decision 1 alone, per session and pooled")
    qline(s, "Q2", "a heavy other job")
    head(s, "The second model, Qwen3-8B: which arm is fastest beside the heavy job?" if qwen3 else "A heavy other job with fixed work: which arm is fastest?",
         f"{model}, up to 16 offered. The other job writes 430 GB, not paced, from requests 250 and 750. Mean TTFT over 1,000 requests, s.")
    cols = ((40, 330, "ARM", ""), (334, 450, "SESSION 1", "forward"), (454, 570, "SESSION 2", "reverse"), (574, 690, "SESSION 3", "forward"),
            (694, 790, "SPREAD", "s"), (794, 1010, "DRIVE BUSY", "s a start, session 1"), (1014, 1240, "PRELOADED", "GB (refused), session 1"))
    y0, row_h = 176, 44
    two_row_header(s, cols, y0 + 4 * row_h + 26)
    one = ss[sess[0]]
    best = {p: min(v, key=lambda k: v[k]["whole"]) for p, v in ss.items()}
    for i, k in enumerate(TH.KINDS):
        y = y0 + i * row_h
        fit(s, 40, y, HW_NAMES[k], 14, right=330, fill=INK, weight="bold")
        for (x, right), p in zip(((334, 450), (454, 570), (574, 690)), sess):
            v = ss.get(p, {}).get(k)
            fit(s, x, y, f"{v['whole']:.2f}" if v else "--", 16, right=right, fill=INK if v else MUTED, weight="bold" if v and best[p] == k else None)
        sp = r["spread"].get(k)
        fit(s, 694, y, "--" if sp is None else f"{sp:.2f}", 16, right=790, fill=MUTED if sp is None else INK)
        v = one.get(k)
        fit(s, 794, y, " / ".join(str(t) for t in v["writer"]["secs"]) if v else "--", 16, right=1010, fill=INK if v else MUTED)
        pre = "--" if not v or not v["promote_gb"] else f"{v['promote_gb']:.0f}" + (f" ({v['skip_drive']:.0f})" if v["skip_drive"] else "")
        fit(s, 1014, y, pre, 16, right=1240, fill=MUTED if pre == "--" else INK)
        s.line(40, y + 28, 1240, y + 28, GRID, 0.6)
    yb = y0 + 5 * row_h + 12
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    d = r["diffs"]
    for j, (key, name) in enumerate((("jq", "Full system - plain preload"), ("jx", "Full system - decision 1 alone"), ("xn", "Decision 1 - always-recompute"), ("xa", "Decision 1 - always-load"))):
        fit(s, 40, yb + 18 * j, name, 12, right=330, fill=INK, weight="bold")
        for (x, right), p in zip(((334, 450), (454, 570), (574, 690)), sess):
            fit(s, x, yb + 18 * j, pm(d[key]["per"].get(p)), 12, right=right, fill=INK if p in d[key]["per"] else MUTED)
        fit(s, 794, yb + 18 * j, "pooled  " + pm(d[key]["pool"]), 12, right=1010, fill=INK, weight="bold")
    eg = r.get("engine", {})
    for j, (key, name) in enumerate((("jq_writer", "Engine s, writing: full - plain preload"), ("qx_writer", "Engine s, writing: plain preload - decision 1"),
                                     ("jx_whole", "Engine s, whole run: full - decision 1"))):
        e = eg.get(key, {"per": {}, "pool": None}); yy = yb + 18 * 4 + 6 + 16 * j
        fit(s, 40, yy, name, 10, right=330, fill=MUTED)
        for (x, right), p in zip(((334, 450), (454, 570), (574, 690)), sess):
            fit(s, x, yy, pm(e["per"].get(p)), 11, right=right, fill=INK if p in e["per"] else MUTED)
        fit(s, 794, yy, "pooled  " + pm(e["pool"]), 11, right=1010, fill=INK)
    yc = yb + 18 * 4 + 6 + 16 * 3 + 10
    rs = "; ".join(f"{nm}: {r[key] or 'not yet'}" for nm, key in (("R1 not behind decision 1", "R1_jx"), ("R1 not behind the plain preload", "R1_jq"),
                                                                 ("R2 ahead of decision 1, pooled", "R2"), ("R3 ahead of the plain preload, pooled", "R3"), ("R4 goal 2", "R4")))
    if qwen3:
        rs = "; ".join(f"{nm}: {rq[key] or 'not yet'}" for nm, key in (("goal 2", "G2"), ("ahead of decision 1", "G1x"), ("ahead of the plain preload", "G1q"),
                                                                     ("the saving is on the quiet drive", "M1"), ("the plain preload lengthens the other job", "M2"),
                                                                     ("always-recompute repeats", "M3")))
        para(s, 40, yc, wrap(f"Registered before the run -- {rs}.   Outcome: {rq['outcome']}.", 12, 1200), size=12, lh=15, right=1240, fill=INK)
    else:
        para(s, 40, yc, wrap(f"Registered before sessions 2 and 3 -- {rs}.   Outcome: {r['outcome']}.", 12, 1200), size=12, lh=15, right=1240, fill=INK)
    P = TH.predictions(one) if not qwen3 else None
    q_, j_ = one.get("q"), one.get("j")
    mech = ""
    if q_ and j_:
        mech = (f" In session 1 the gate refused {j_['skip_drive']:.0f} preloads; the other job's 430 GB then took {' / '.join(str(t) for t in j_['writer']['secs'])} s "
                f"against {' / '.join(str(t) for t in q_['writer']['secs'])} s beside the plain preload, so the drive was busy for less time.")
    sp_ = sorted(q_["speeds"]) if q_ and q_["speeds"] else []
    med = f"the plain preload's reads in the writer phases ran at a median of {sp_[len(sp_) // 2]:.0f} MB/s; the bar was under {TH.P1_MBPS:.0f}" if sp_ else "the preload's reads were not measured"
    if qwen3:
        text = (f"{len(ss)} of 3 sessions started. The same arms and writer on Llama-3.1-8B, three sessions: the full system 15.15 s, decision 1 alone 15.68 s, "
                "the plain preload 16.14 s, always-recompute 18.59 s, always-load 21.70 s." + mech)
    else:
        text = (f"Session 1 as a pilot of the setting: {'; '.join(TH.outcome(P))} ({med})."
                + mech + " While the other job writes, the full system is not faster per request than the plain preload; it gains by reading less.")
    if all(all(k in ss.get(p, {}) and not ss[p][k]["bad"] for k in "xqj") for p in sess):                         # 11-12: the three-session dive replaces the pilot's paragraph
        def state(k, busy):
            v = [(lambda x: sum(x) / len(x))([tt for i, tt in ss[p][k]["by"].items() if ss[p][k]["under"](i) == busy]) for p in sess]
            return f"{min(v):.1f}-{max(v):.1f} s"
        secs = lambda k: (lambda v: f"{min(v)}-{max(v)} s")([sum(ss[p][k]["writer"]["secs"]) for p in sess])  # noqa: E731
        text = (f"Why: while the other job is not writing, the full system reads {state('j', False)} against decision 1's {state('x', False)}; while it writes "
                f"they read {state('j', True)} against {state('x', True)}. The plain preload is as fast on the quiet drive ({state('q', False)}) but keeps "
                f"the drive busy longer: the other job's two writes took {secs('q')} beside it, {secs('j')} beside the full system and {secs('x')} beside decision 1.")
    para(s, 40, yc + 40, wrap(text, 11, 1200), size=11, lh=14, right=1240, fill=INK)
    para(s, 40, yc + 104, wrap("Differences are per request joined by id, +- the standard error from 25-request blocks; pooled = the sessions' mean, each one weight. "
                               "Bold = the session's fastest arm. Spread = the largest minus the smallest session mean. Engine time = TTFT minus the wait for admission "
                               "(hit requests); the queue turns one engine-second into 4-8 s of TTFT." + ("" if qwen3 else " Session 1's full-system arm ran three hours after the others."), 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, heavy_writer_qwen3_takeaway(rq) if qwen3 else heavy_writer_takeaway(r), 15)
    write(s, out)


def heavy_writer_qwen3_takeaway(rq):
    """T244's footer from tools/analysis/analyze_heavy_writer_qwen3.py reading()."""
    d = rq["diffs"]; jx, jq, xn = d["jx"]["pool"], d["jq"]["pool"], d["xn"]["pool"]
    n = len(rq["sessions_read"])
    if rq["outcome"] == "RUNNING":
        if jx is None or jq is None:
            return f"Running: {n} of 3 sessions have decision 1 and always-recompute; the full system's arms are not banked yet."
        return (f"Running, {len(d['jx']['per'])} of 3 sessions: the full system is {'ahead of' if jx[0] < 0 else 'behind'} decision 1 alone ({jx[0]:+.2f} s) and "
                f"{'ahead of' if jq[0] < 0 else 'behind'} the plain preload ({jq[0]:+.2f} s).")
    if rq["outcome"] == "CARRIES OVER":
        return f"The result carries to Qwen3-8B: the full system beats decision 1 alone ({jx[0]:+.2f} s) and the plain preload ({jq[0]:+.2f} s)."
    if rq["outcome"] == "AHEAD OF DECISION 1 ONLY":
        return f"On Qwen3-8B the full system beats decision 1 alone ({jx[0]:+.2f} s) and ties the plain preload ({jq[0]:+.2f} s)."
    if rq["outcome"] == "DECISION 1 DOES NOT CARRY":
        return f"On Qwen3-8B decision 1 is behind always-recompute ({xn[0]:+.2f} s): goal 2 is lost in this setting."
    if rq["outcome"] == "DOES NOT CARRY":
        return f"The full system's lead does not carry to Qwen3-8B: {jx[0]:+.2f} s against decision 1 alone over three sessions."
    return f"Qwen3-8B, three sessions, not settled: {jx[0]:+.2f} s against decision 1 alone, {jq[0]:+.2f} s against the plain preload."


def fig_decision_2_heavy_writer_qwen3(out):
    return fig_decision_2_heavy_writer(out, qwen3=True)


def preload_pays_takeaway(rows):
    g = lambda sel: [r["paid"] for r in rows if sel(r)]  # noqa: E731
    rng = lambda v: "--" if not v else (f"{min(v):.0%}" if round(min(v), 2) == round(max(v), 2) else f"{min(v) * 100:.0f}-{max(v):.0%}")  # noqa: E731
    l2 = g(lambda r: r["model"] == "Llama-2-7B"); free = g(lambda r: r["model"] != "Llama-2-7B" and r["setting"].startswith("no other job"))
    busy = g(lambda r: r["model"] != "Llama-2-7B" and not r["setting"].startswith("no other job"))
    return f"A preload pays {rng(free)} of the time on a free drive, {rng(busy)} beside a writer, {rng(l2)} on Llama-2: a gate matters only where it often does not."


def fig_preload_pays(out):
    import preload_pays as PP
    rows = PP.rows()
    if len(rows) < 4:
        return False
    s = Svg("Appendix slide: when a preload pays -- for every plain-preload arm on record, the preloads that moved bytes, their read rate, the share "
            "whose read took less time than recomputing the hit, and the share a test priced at the last three reads' rate would have started")
    qline(s, "Q2", "from the logs")
    head(s, "When does a preload pay? It depends on the model and the drive",
         "A preload pays when reading the hit from the SSD took less time than recomputing it. Each plain-preload arm, from its own logs.")
    cols = ((40, 230, "MODEL", ""), (234, 560, "SETTING", ""), (564, 700, "PRELOADS", "that moved bytes"), (704, 830, "READ RATE", "MB/s"),
            (834, 1010, "PAID", "share of preloads"), (1014, 1240, "TEST STARTS", "share, at the last 3 reads' rate"))
    y0, row_h = 176, 38
    two_row_header(s, cols, y0 + (len(rows) - 1) * row_h + 24)
    for i, r in enumerate(rows):
        y = y0 + i * row_h
        fit(s, 40, y, r["model"], 13, right=230, fill=INK, weight="bold"); fit(s, 234, y, r["setting"], 13, right=560, fill=INK)
        fit(s, 564, y, f"{r['preloads']}", 14, right=700, fill=INK); fit(s, 704, y, f"{r['mbps']:,.0f}", 14, right=830, fill=INK)
        col = GREEN if r["paid"] >= 0.9 else (AMBER if r["paid"] >= 0.5 else RED)
        fit(s, 834, y, f"{r['paid']:.0%}", 15, right=1010, fill=col, weight="bold"); fit(s, 1014, y, f"{r['would_start']:.0%}", 15, right=1240, fill=INK)
        s.line(40, y + 24, 1240, y + 24, GRID, 0.6)
    yb = y0 + len(rows) * row_h + 8
    para(s, 40, yb, wrap("On Llama-3 with a free drive nearly every preload pays, so a gate can only agree with the plain preload. Beside a writer a quarter to a third "
                         "do not pay. On Llama-2 (four times the bytes a token) most do not: its preloads saturate the drive by themselves, and a quarter of the "
                         "preloaded requests then take over 4 s. The test in the last column is the throughput rule's own; it was never run on Llama-2.", 11, 1200),
         size=11, lh=14, right=1240, fill=INK)
    para(s, 40, yb + 50, wrap("Rank 0's preload lines; recompute time = the hit's tokens x the arm's measured prefill cost. Read rate = bytes over the worker's "
                              "promotion time. Tool: tools/analysis/preload_pays.py.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, preload_pays_takeaway(rows), 15)
    write(s, out)


def stability_prefixes(root=None):
    """The test sessions of T243 on this tree, oldest first: from their chain logs' names."""
    import glob
    d = os.path.join(root or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs")
    fs = sorted(glob.glob(os.path.join(d, "t243_stability_*llama31_chain.log")), key=os.path.getmtime)
    return ["lm_" + os.path.basename(f)[len("t243_stability_"):-len("llama31_chain.log")] for f in fs]


def stability_takeaway(r):
    """The slide's footer from tools/analysis/analyze_session_stability.py reading()."""
    t = [x for x in r["tests"] if not x["bad"]]
    if not t:
        return "No test arm banked yet."
    even = sum(1 for x in t if x["starts_even"]); inside = sum(1 for x in t if x["ttft_vs_ref"] == "inside")
    return (f"{len(t)} test arm{'s' if len(t) != 1 else ''}: {inside} inside the three sessions' TTFT range; the other job's two starts within 15 % in {even}. "
            "Read each row's change against its target.")


def fig_stability(out):
    import analyze_session_stability as TS
    tests = stability_prefixes()
    if not tests:
        return False
    r = TS.reading(tests)
    if not r["tests"]:
        return False
    s = Svg("Appendix slide: the stability tests (T243) -- arm x (decision 1 at the current rate) of T241's three sessions as the reference, then one test arm a "
            "change (a GPU power cap, the SSD conditioned before the arm, the processes pinned to cores, a plain repeat); per arm the mean TTFT, the engine "
            "time, the seconds the other job's two starts took, each GPU's clock while serving and the power limit")
    qline(s, "Q2", "why sessions differ")
    head(s, "What makes two sessions of one arm differ? One change at a time",
         "Decision 1 at the current rate on the heavy-writer setting. Reference: the same arm in the three sessions; then one test arm a change.")
    cols = ((40, 330, "ARM", "the change"), (334, 440, "TTFT", "mean, s"), (444, 550, "ENGINE", "s a request"), (554, 760, "OTHER JOB", "s a start (second / first)"),
            (764, 930, "GPU 0 CLOCK", "MHz, mean (lowest)"), (934, 1100, "GPU 1 CLOCK", "MHz, mean (lowest)"), (1104, 1240, "POWER", "limit, W"))
    rows = [("ref", x) for x in r["ref"]] + [("test", x) for x in r["tests"]]
    y0 = 176; row_h = min(40, int(400 / max(1, len(rows))))
    two_row_header(s, cols, y0 + (len(rows) - 1) * row_h + 24)
    def change(x):
        sw = x["switches"]
        if sw is None:
            return "reference, session " + x["prefix"][3:]
        on = [n for n, v in (("SSD conditioned", sw[0]), ("pinned to cores", sw[1])) if v] + (["power cap"] if sw[2] and max(sw[2]) < 349 else [])
        return (" + ".join(on) if on else "plain repeat") + f" ({x['prefix'][3:]})"
    for i, (kind, x) in enumerate(rows):
        y = y0 + i * row_h; col = MUTED if kind == "ref" else INK
        fit(s, 40, y, change(x), 12, right=330, fill=col, weight=None if kind == "ref" else "bold")
        tcol = col if kind == "ref" else {"inside": INK, "faster": GREEN, "slower": RED}.get(x.get("ttft_vs_ref"), INK)
        fit(s, 334, y, f"{x['ttft']:.2f}", 14, right=440, fill=tcol); fit(s, 444, y, "--" if x["engine"] is None else f"{x['engine']:.2f}", 14, right=550, fill=col)
        rt = "" if x["ratio"] is None else f" (x{x['ratio']:.2f})"
        fit(s, 554, y, " / ".join(str(t) for t in x["secs"]) + rt, 14, right=760, fill=col if kind == "ref" or x.get("starts_even") is None else (GREEN if x["starts_even"] else INK))
        g = x["gpu"] or {}
        for (xx, right), k in zip(((764, 930), (934, 1100)), ("0", "1")):
            fit(s, xx, y, f"{g[k]['clock_mean']:,.0f} ({g[k]['clock_min']:,.0f})" if k in g else "--", 14, right=right, fill=col)
        sw = x["switches"]
        fit(s, 1104, y, "350 / 350" if sw is None else " / ".join(f"{w:.0f}" for w in sw[2]), 13, right=1240, fill=col)
        s.line(40, y + row_h - 14, 1240, y + row_h - 14, GRID, 0.6)
    yb = y0 + len(rows) * row_h + 10
    para(s, 40, yb, wrap("What each change targets: the power cap -- GPU 0's clock, which runs lower and less steadily than GPU 1's because GPU 0 is hotter; the SSD "
                         "conditioning -- the drive's carried-over state, seen in the other job's second start being slower than its first; the pinning -- "
                         "the scheduler moving processes. One arm cannot show that sessions agree; it shows whether the target moved.", 11, 1200),
         size=11, lh=14, right=1240, fill=INK)
    para(s, 40, yb + 50, wrap("TTFT green / red = faster / slower than every reference session. Engine = TTFT minus the wait for admission, hit requests. Clocks over the "
                              "samples where the GPU was working. Tool: tools/analysis/analyze_session_stability.py.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, stability_takeaway(r), 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- the Monday draft (11-16): four slides + an order
M_CHANGES = (
    ("1  Decision 1 prices the drive at its current rate", BLUE,
     "Before: its rate was a slow average fed only by its own reads, so after another job stopped writing it kept recomputing hits it should "
     "load -- for 21 to 115 decisions, by luck. Now it hears every read of the last 20 s (its loads, its probe, the preloads). "
     "Loading resumes after 2 to 14 decisions, and it no longer loses the writing phases to always-recompute."),
    ("2  The other job's writes no longer depend on the arm", AMBER,
     "Before: the other job wrote until the arm reached a request mark, so a slower arm got more writes and fell further behind. Now it "
     "writes a fixed amount, either paced (320 GB at 800 MB/s) or heavy (430 GB, not paced). The gap between two sessions of one arm fell "
     "from 0.8 s (decision 1) and 4.3 s (plain preload) to under 0.2 s in the paced setting."),
    ("3  How a result is read", GREEN,
     "Every run has its predictions and bars written before it starts, set from the measured noise. Arms are compared per request joined "
     "by id, with a standard error; engine time (TTFT minus the wait for admission) is read beside TTFT; a result is the mean over "
     "sessions with the spread shown, and it needs the same sign in every session."),
)


def fig_m_changes(out):
    s = Svg("Monday draft, slide M2: what changed since 11-09 -- decision 1 prices the drive at its current rate; the other job's writes no longer "
            "depend on the arm; every run is read against predictions written before it, per request, with engine time beside TTFT")
    head(s, "What changed since 11-09: two fixes and a stricter way to read results",
         "Both fixes came from reading the logs of the sessions that disagreed. Earlier results stand as registered; these apply to new runs.")
    y = 124
    for title, col, text in M_CHANGES:
        lines = wrap(text, 12, 1130)
        h = 44 + 16 * len(lines)
        card(s, 40, y, 1200, h, col, tint=0.05)
        fit(s, 58, y + 26, title, 15, right=1220, fill=INK, weight="bold")
        para(s, 58, y + 48, lines, size=12, lh=16, right=1220, fill=INK)
        y += h + 14
    footer(s, 694, "Fix what made sessions disagree first; then every comparison is read the same way, against bars set in advance.", 15)
    write(s, out)


def hw_estimate_cell(prefix, letter):
    """Decision 1 against the estimate beside the heavy writer, from T245's add-on session of that model: (x - e, its se, sessions in
    which x is faster, sessions) -- or None while the session has not banked both arms clean. One session a model, so the cell says 1 of 1."""
    import analyze_heavy_writer_llama31 as TH
    import analyze_offline_estimate_heavy_writer as TE
    s = TE.session(prefix, letter)
    if any(k not in s or s[k]["bad"] for k in "xe"):
        return None
    d = TH.paired(s["x"]["by"], s["e"]["by"])
    return (d[0], d[1], int(d[0] < 0), 1)


def goal2_rows(part="main"):
    """Goal 2 by setting: (setting, sessions, {baseline: (mean, se, faster_in, n) or None}) from the tools' own readings.
    11-12 (the user: "only keep heavy writer but only the current decision 1 version, others just go to appendix"): part "main" = the
    heavy writer with fixed work and the current decision 1; "appendix" = the earlier writer and the paced writer, by decision-1 version;
    "all" = both."""
    import old_writer_review as OW
    import analyze_decision1_current_rate as TA
    import analyze_heavy_writer_llama31 as TH
    rows = []
    # 11-12 (the user: "how about other model such as qwen?"): the earlier heavy writer's sessions by MODEL, not pooled into one row
    by_model = {}
    for model, pfx in OW.SESSIONS:
        z = OW.ttft(pfx, "z")
        for y in "nae":
            b = OW.ttft(pfx, y)
            v = TH.paired(z, b) if z and b else None
            if v:
                by_model.setdefault(model, {}).setdefault(y, []).append(v)
    pool = lambda v: (sum(a for a, _ in v) / len(v), sum(s ** 2 for _, s in v) ** 0.5 / len(v), sum(1 for a, _ in v if a < 0), len(v)) if v else None  # noqa: E731
    for model, c in by_model.items():
        rows.append((f"Earlier writer, earlier decision 1: {model}", max(len(v) for v in c.values()), {y: pool(c.get(y)) for y in "nae"}))
    for label, pairs in (("Paced writer, earlier decision 1: Llama-3.1-8B", (("lm_r8", "z"), ("lm_s8", "z"), ("lm_t8", "z"), ("lm_u8", "z"))),
                         ("Paced writer, current decision 1: Llama-3.1-8B", (("lm_t8", "x"), ("lm_u8", "x")))):
        per = []
        for pfx, d1 in pairs:
            a, b = TA.ttft_by_index(TA.arm_name(pfx, d1)), TA.ttft_by_index(TA.arm_name(pfx, "n"))
            v = TH.paired(a, b) if a and b else None
            if v:
                per.append(v)
        if per:
            rows.append((label, len(per), {"n": pool(per), "a": None, "e": None}))
    early = len(rows)
    ss = {p: TH.session(p) for p in HW_SESSIONS}; ss = {p: v for p, v in ss.items() if v}
    if ss:
        d = TH.replication(ss, new=HW_SESSIONS[1:])["diffs"]
        cell = lambda k: (d[k]["pool"][0], d[k]["pool"][1], sum(1 for v in d[k]["per"].values() if v[0] < 0), len(d[k]["per"])) if d[k]["pool"] else None  # noqa: E731
        n = max(len(d["xn"]["per"]), len(d["xa"]["per"]))
        if n:
            rows.append(("Llama-3.1-8B", n, {"n": cell("xn"), "a": cell("xa"), "e": hw_estimate_cell("lm_c3", "v")}))
    import analyze_heavy_writer_qwen3 as TQ
    sq = {p: TQ.session(p) for p in TQ.SESSIONS}; sq = {p: v for p, v in sq.items() if v}
    if sq:
        d = TH.replication(sq, new=TQ.SESSIONS[1:])["diffs"]
        cell = lambda k: (d[k]["pool"][0], d[k]["pool"][1], sum(1 for v in d[k]["per"].values() if v[0] < 0), len(d[k]["per"])) if d[k]["pool"] else None  # noqa: E731
        n = max(len(d["xn"]["per"]), len(d["xa"]["per"]))
        if n:
            rows.append(("Qwen3-8B", n, {"n": cell("xn"), "a": cell("xa"), "e": hw_estimate_cell("lm_d3", "w")}))
    return rows if part == "all" else rows[:early] if part == "appendix" else rows[early:]


def goal2_takeaway(rows):
    won = sum(c[2] for _, _, cells in rows for c in cells.values() if c); ran = sum(c[3] for _, _, cells in rows for c in cells.values() if c)
    if not ran:
        return "No session on this tree."
    return (f"Decision 1 is faster than the baseline in {won} of {ran} session-comparisons across {len(rows)} settings"
            + (": goal 2 holds." if won == ran else "; the exceptions are named above."))


def _goal2_table(out, rows, desc, title, sub_, text, note, model_col):
    s = Svg(desc)
    qline(s, "Q1")
    head(s, title, sub_)
    cols = ((40, 400, model_col, ""), (404, 500, "SESSIONS", ""), (504, 740, "VS ALWAYS-RECOMPUTE", "s (faster in)"), (744, 990, "VS ALWAYS-LOAD", "s (faster in)"),
            (994, 1240, "VS THE ESTIMATE", "s (faster in)"))
    y0, row_h = 184, (70 if len(rows) <= 4 else 46)
    two_row_header(s, cols, y0 + (len(rows) - 1) * row_h + 34)
    for i, (name, n, cells) in enumerate(rows):
        y = y0 + i * row_h
        para(s, 40, y, wrap(name, 14 if len(rows) <= 4 else 12, 350, bold=True), size=14 if len(rows) <= 4 else 12, lh=17, right=400, fill=INK, weight="bold")
        fit(s, 404, y, str(n), 16, right=500, fill=INK)
        for (x, right), k in zip(((504, 740), (744, 990), (994, 1240)), "nae"):
            c = cells.get(k)
            if c is None:
                fit(s, x, y, "not run", 13, right=right, fill=MUTED); continue
            fit(s, x, y, f"{c[0]:+.2f} +- {c[1]:.2f}", 16, right=right, fill=GREEN if c[0] < -2 * c[1] else INK, weight="bold")
            fit(s, x, y + 18, f"faster in {c[2]} of {c[3]}", 11, right=right, fill=MUTED)
        s.line(40, y + row_h - 8, 1240, y + row_h - 8, GRID, 0.6)
    yb = y0 + len(rows) * row_h + 6
    para(s, 40, yb, wrap(text, 12, 1200), size=12, lh=16, right=1240, fill=INK)
    para(s, 40, yb + 62, wrap(note, 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, goal2_takeaway(rows), 15)
    write(s, out)


def fig_m_goal2(out):
    rows = goal2_rows("main")
    if not rows:
        return False
    _goal2_table(out, rows,
                 "Monday draft, slide M3: goal 2 with the current decision 1 beside a heavy other job with fixed work -- per model the sessions and decision 1's "
                 "per-request difference against always-recompute, always-load and the estimate, pooled over the sessions, with the number of sessions in which it is faster",
                 "Goal 2: the current decision 1 against the baselines, beside a heavy job",
                 "The other job writes 430 GB a start, not paced. Mean TTFT difference per request, decision 1 minus the baseline, s; negative = decision 1 faster.",
                 "Always-load collapses in the writing phases (30-33 s a request); always-recompute wastes the quiet ones. Decision 1 switches between loading and "
                 "recomputing per hit, from what it measures in the run: it loads on the quiet drive and recomputes under the writer, where it is level with "
                 "always-recompute (-0.65 and -0.54 s). After a writer it resumes loading within 2-14 decisions (the earlier version: 21-115).",
                 "Pooled over the sessions, each one weight; +- the standard error from 25-request blocks. Green = more than two standard errors. The earlier writer, the paced "
                 "writer and the earlier decision 1 are in the appendix (goal 2 in the earlier settings). The estimate: one session a model (11-13); it loaded every hit, as always-load does.", "MODEL")


def fig_goal2_earlier(out):
    rows = goal2_rows("appendix")
    if not rows:
        return False
    _goal2_table(out, rows,
                 "Appendix slide decision_2_X5: goal 2 in the earlier settings -- the earlier heavy writer by model and the paced writer by decision-1 version; "
                 "decision 1's per-request difference against always-recompute, always-load and the estimate, pooled over each row's sessions",
                 "Goal 2 in the earlier settings, by model and decision-1 version",
                 "Mean TTFT difference per request, decision 1 minus the baseline, s; negative = decision 1 faster. Pooled over the row's sessions.",
                 "Earlier writer: it wrote until the arm reached a request mark, so slower arms got more writes -- its sizes are inflated (always-load's 22 s), its signs "
                 "are not. On Qwen3-8B the estimate recomputed every hit, so it equals always-recompute. Paced writer (800 MB/s): a light stress; sessions t8 and u8 ran "
                 "both versions side by side, the current one ahead by 0.45 and 0.07 s.",
                 "Earlier decision 1 = before the drive was priced at its current rate (11-10). Pooled over the sessions, each one weight; +- the standard error from "
                 "25-request blocks. Green = more than two standard errors.", "SETTING")


# filled from the readings on 11-12 morning; each entry: (claim, evidence)
M_STATUS = {
    "Solid": (GREEN, (
        ("Decision 1 beats always-recompute and always-load", "every session of every setting that ran them"),
        ("The fix un-sticks decision 1 after a writer", "loading resumes after 2-14 decisions, was 21-115; four sessions"),
        ("Preloading while a request waits beats decision 1 alone on a free or lightly busy drive", "-1.05 / -0.68 s, two sessions that agree within 0.2 s"),
        ("Sessions agree once the writer is the same for every arm", "gaps 0.01-0.19 s, bar 0.30 s"),
        ("Beside a heavy job with fixed work, the full system is the fastest arm", "three sessions: -0.53 +- 0.23 s against decision 1 alone, -0.99 +- 0.46 s against the plain preload"),
    )),
    "One model so far": (AMBER, (
        ("The full system gains on the quiet drive and ties decision 1 while the other job writes", "quiet 11.9-12.5 s against 13.2-13.7 s; writing 19.4-20.8 s against 20.1-20.2 s"),
        ("The plain preload loses by making the other job's work last longer", "the drive was busy 910-925 s beside it, 673-692 s beside the full system"),
        ("A preload pays 96 % of the time on a free drive, 65-88 % beside a writer, 18-42 % on Llama-2", "ten arms' logs; not yet a run of its own"),
        ("On Qwen3-8B the full system has the lowest mean, with one session of three a tie", "-0.48 +- 0.23 s against decision 1 alone, -1.15 +- 0.72 s against the plain preload"),
    )),
    "Open": (RED, (
        ("Does a gate beat the plain preload per second of a busy drive?", "the clock-writer run is built, not run"),
        ("One rule that is never behind either fixed policy on any model", "needs Llama-2 with the throughput rule"),
        ("A third model family", "Mistral-7B: the pilot passed (decision 1 at 15.77 s, bands met); three sessions built, held"),
        ("Why the plain preload differs between sessions", "its spread is 1.54 s; the other four arms 0.05-0.31 s"),
        ("Decision 1 against the estimate beside a heavy job", "one session a model: 6.3 / 6.1 s ahead, but 1.9 / 1.6 standard errors; needs more sessions"),
    )),
}


def fig_m_status(out):
    s = Svg("Monday draft, slide M7: what is solid, what rests on one or few sessions, and what is open -- each claim with the evidence behind it")
    head(s, "Where each claim stands", "Solid = the same sign in every session of at least two. Each line: the claim, then the evidence behind it.")
    x, w = 40, 392
    for name, (col, items) in M_STATUS.items():
        card(s, x, 116, w, 440, col, tint=0.05)
        fit(s, x + 16, 142, name, 16, right=x + w - 10, fill=INK, weight="bold")
        y = 172
        for claim, ev in items:
            cl = wrap(claim, 12, w - 36, bold=True); el = wrap(ev, 10, w - 36)
            para(s, x + 16, y, cl, size=12, lh=15, right=x + w - 10, fill=INK, weight="bold")
            para(s, x + 16, y + 15 * len(cl) + 2, el, size=10, lh=13, right=x + w - 10, fill=MUTED)
            y += 15 * len(cl) + 13 * len(el) + 16
        x += w + 12
    footer(s, 694, "Goal 2 is solid on two models. Goal 1: the full system has the lowest mean on both; on Qwen3-8B one session of three is a tie.", 15)
    write(s, out)


M_PLAN = (  # (step, the question it answers, cost, chance / what follows)
    ("1  Qwen3-8B beside the heavy job", "Does the full system's lead on Llama-3.1-8B carry to the second model, with the same five arms and writer?", "5 arms x 3 sessions, 14 h", "done 11-12: goal 2 holds; the full system 0.48 s ahead of decision 1, one session a tie"),
    ("2  Clock-writer run", "Per second of a busy drive, is the plain preload still punished once decision 1 is fixed -- does a gate remove it?", "6 arms x 2 sessions, 10.5 h", "built; about 30 % that a gate has something to remove"),
    ("3  Llama-2 with the throughput rule", "One rule that preloads on Llama-3.1 and refuses on Llama-2: never behind either fixed policy.", "1 night, no new code", "the logs say the rule would refuse 83-96 % of Llama-2's preloads"),
    ("4  Qwen3-14B beside a heavy job", "The model where most preloads fail to pay (35 %): the largest room for a gate.", "2 nights", "only if step 2 shows room"),
    ("5  The final re-run", "Both goals on Llama-3.1-8B and Qwen3-8B, all three baselines, three sessions, bars from the measured noise.", "about 3 nights", "after steps 2-3; the estimate arm has one session a model so far"),
)


def fig_m_plan(out):
    s = Svg("Monday draft, slide M8: the plan -- five steps, each with the question it answers, its cost and its chance or condition")
    head(s, "The plan: five steps, each answers one question", "Every run is registered before it starts: the case from the logs, the predictions, the bars from measured noise.")
    cols = ((40, 330, "STEP", ""), (334, 800, "THE QUESTION IT ANSWERS", ""), (804, 990, "COST", ""), (994, 1240, "STATE / CHANCE", ""))
    y0, row_h = 176, 84
    two_row_header(s, cols, y0 + (len(M_PLAN) - 1) * row_h + 50)
    for i, (step, q, cost, chance) in enumerate(M_PLAN):
        y = y0 + i * row_h
        para(s, 40, y, wrap(step, 14, 280, bold=True), size=14, lh=17, right=330, fill=INK, weight="bold")
        para(s, 334, y, wrap(q, 12, 456), size=12, lh=15, right=800, fill=INK)
        para(s, 804, y, wrap(cost, 12, 180), size=12, lh=15, right=990, fill=INK)
        para(s, 994, y, wrap(chance, 12, 240), size=12, lh=15, right=1240, fill=INK)
        s.line(40, y + row_h - 28, 1240, y + row_h - 28, GRID, 0.6)
    footer(s, 694, "Order: the second model, the busy drive tested per second, the model where preloads do not pay, then the final re-run.", 15)
    write(s, out)


# the Monday draft's main order (the user cuts it; every other slide of the deck follows as the appendix)
# ---------------------------------------------------------------- 11-12: the current version by drive condition (the user: "the main
# slides should always contain only the latest implemented version"; quiet, paced and heavy on the main slides)
COND_ROWS = (  # (condition, what it is, model, {arm: (sessions, arm letter)}, the requests read: "q1" = the first 250, "all")
    ("Quiet drive", "first 250 requests, before the other job starts", "Llama-3.1-8B", {**{k: (("lm_i5", "lm_g5", "lm_h5"), "v") for k in "naxqj"}, "e": (("lm_c3",), "v")}, "q1"),
    ("Quiet drive", "first 250 requests, before the other job starts", "Qwen3-8B", {**{k: (("lm_a3", "lm_b3", "lm_e3"), "w") for k in "naxqj"}, "e": (("lm_d3",), "w")}, "q1"),
    ("Paced writer", "800 MB/s, whole run", "Llama-3.1-8B",
     {"n": (("lm_t8", "lm_u8"), "v"), "x": (("lm_t8", "lm_u8", "lm_l8", "lm_z8"), "v"), "q": (("lm_l8", "lm_z8"), "v"), "j": (("lm_t8", "lm_u8"), "v")}, "all"),
    ("Paced writer", "800 MB/s, whole run", "Qwen3-8B", {}, "all"),
    ("Heavy writer", "430 GB a start, not paced, whole run", "Llama-3.1-8B", {**{k: (("lm_i5", "lm_g5", "lm_h5"), "v") for k in "naxqj"}, "e": (("lm_c3",), "v")}, "all"),
    ("Heavy writer", "430 GB a start, not paced, whole run", "Qwen3-8B", {**{k: (("lm_a3", "lm_b3", "lm_e3"), "w") for k in "naxqj"}, "e": (("lm_d3",), "w")}, "all"),
)
_COND_SEL = {"q1": lambda i: i < 250, "all": lambda i: True}


@__import__("functools").lru_cache(maxsize=None)
def _cond_by(prefix, k, letter):
    """{request index: TTFT} of one arm under its model's arm letter; None if the arm is not on the tree or not complete."""
    import analyze_decision1_current_rate as TA
    keep = TA.LETTER
    TA.LETTER = letter
    try:
        b = TA.ttft_by_index(TA.arm_name(prefix, k))
    finally:
        TA.LETTER = keep
    return b if b and len(b) >= 990 else None


def cond_means(arms, k, part):
    """(mean over the sessions, sessions, lowest, highest) of arm k's mean TTFT over the requests of `part`; None if no session has it."""
    if k not in arms:
        return None
    v = []
    for p in arms[k][0]:
        b = _cond_by(p, k, arms[k][1])
        if b:
            x = [t for i, t in b.items() if _COND_SEL[part](i)]
            v.append(sum(x) / len(x))
    return (sum(v) / len(v), len(v), min(v), max(v)) if v else None


def cond_diff(arms, a, b, part):
    """(pooled a - b, its se, sessions in which a is faster, sessions) over the sessions that ran BOTH arms; None if none did."""
    import analyze_heavy_writer_llama31 as TH
    if a not in arms or b not in arms:
        return None
    v = []
    for p in arms[a][0]:
        if p in arms[b][0]:
            x, y = _cond_by(p, a, arms[a][1]), _cond_by(p, b, arms[b][1])
            d = TH.paired(x, y, _COND_SEL[part]) if x and y else None
            if d:
                v.append(d)
    return (sum(d[0] for d in v) / len(v), sum(d[1] ** 2 for d in v) ** 0.5 / len(v), sum(1 for d in v if d[0] < 0), len(v)) if v else None


def fig_m_overview(out):
    s = Svg("Monday draft, slide M4: the current version by drive condition and model -- mean TTFT of each arm on a quiet drive, beside a paced writer and beside "
            "a heavy writer; the fastest arm of each row in green")
    head(s, "Current version: mean TTFT by drive condition and model", "Mean TTFT, s (sessions; lowest to highest session). Green = the fastest arm of the row. Recompute, load and the offline estimate are the baselines.")
    arms_ = (("n", "RECOMPUTE"), ("a", "LOAD"), ("e", "ESTIMATE"), ("x", "DECISION 1"), ("q", "+ PRELOAD"), ("j", "FULL SYSTEM"))   # 11-13: the estimate (T245)
    CW = 135
    cols = [(40, 300, "DRIVE CONDITION", ""), (304, 430, "MODEL", "")] + [(434 + CW * i, 434 + CW * i + CW - 4, nm, "s (sessions)") for i, (_, nm) in enumerate(arms_)]
    y0, rh = 184, 72
    two_row_header(s, cols, y0 + (len(COND_ROWS) - 1) * rh + 44)
    any_ = False
    for r, (cond, what, model, arms, part) in enumerate(COND_ROWS):
        y = y0 + r * rh
        fit(s, 40, y, cond, 15, right=300, fill=INK, weight="bold"); fit(s, 40, y + 18, what, 10, right=300, fill=MUTED)
        fit(s, 304, y, model, 14, right=430, fill=INK, weight="bold")
        cells = {k: cond_means(arms, k, part) for k, _ in arms_}
        have = {k: c for k, c in cells.items() if c}
        best = min(have, key=lambda k: have[k][0]) if have else None
        any_ = any_ or bool(have)
        for i, (k, _) in enumerate(arms_):
            x = 434 + CW * i; c = cells[k]
            if not c:
                fit(s, x, y, "not run", 13, right=x + CW - 4, fill=MUTED); continue
            fit(s, x, y, f"{c[0]:.2f}", 18, right=x + CW - 4, fill=GREEN if k == best else INK, weight="bold" if k == best else None)
            fit(s, x, y + 20, f"{c[1]} session{'s' if c[1] > 1 else ''}" + (f": {c[2]:.2f}-{c[3]:.2f}" if c[1] > 1 else ""), 10, right=x + CW - 4, fill=MUTED)
        s.line(40, y + rh - 14, 1240, y + rh - 14, GRID, 0.6)
    if not any_:
        return False
    yb = y0 + len(COND_ROWS) * rh + 2
    para(s, 40, yb, wrap("Quiet rows: the first 250 requests of the heavy-writer sessions, not a run of their own. Paced writer: always-recompute, decision 1 and the gated "
                         "preload from one pair of sessions, the plain preload from another pair (decision 1 is in both); always-load was not run there. The estimate: one "
                         "add-on session a model, with its own recompute and decision 1 beside it (on the goal-2 slide). A row's cells "
                         "can average different numbers of sessions while a run is in progress: compare arms on the goal-1 and goal-2 slides, which pair them by session.",
                         11, 1200), size=11, lh=14, right=1240, fill=INK)
    footer(s, 694, "Decision 1 follows the better fixed policy as the drive changes; the full system is the fastest arm or within 0.2 s of it.", 15)
    write(s, out)


def fig_m_goal1(out):
    rows = [(cond, what, model, arms, part, {k: cond_diff(arms, k[0], k[1], part) for k in ("qx", "jx", "jq")}) for cond, what, model, arms, part in COND_ROWS]
    if not any(c for r in rows for c in r[5].values()):
        return False
    s = Svg("Monday draft, slide M5: goal 1 with the current version by drive condition and model -- per request, the plain preload against decision 1, the full "
            "system against decision 1, the full system against the plain preload; pooled over the sessions that ran both arms")
    qline(s, "Q2")
    head(s, "Goal 1: preloading on top of decision 1, by drive condition",
         "Mean TTFT difference per request, s; negative = the first-named arm is faster. Pooled over the sessions that ran both arms.")
    cols = ((40, 300, "DRIVE CONDITION", ""), (304, 430, "MODEL", ""), (434, 700, "PRELOAD - DECISION 1", "s (faster in)"),
            (704, 970, "FULL SYSTEM - DECISION 1", "s (faster in)"), (974, 1240, "FULL SYSTEM - PRELOAD", "s (faster in)"))
    y0, rh = 184, 66
    two_row_header(s, cols, y0 + (len(rows) - 1) * rh + 40)
    for r, (cond, what, model, arms, part, d) in enumerate(rows):
        y = y0 + r * rh
        fit(s, 40, y, cond, 15, right=300, fill=INK, weight="bold"); fit(s, 40, y + 18, what, 10, right=300, fill=MUTED)
        fit(s, 304, y, model, 14, right=430, fill=INK, weight="bold")
        for (x, right), k in zip(((434, 700), (704, 970), (974, 1240)), ("qx", "jx", "jq")):
            c = d[k]
            if c is None:
                fit(s, x, y, "not run" if not arms else "not in the same session", 12, right=right, fill=MUTED); continue
            fit(s, x, y, f"{c[0]:+.2f} +- {c[1]:.2f}", 16, right=right, fill=GREEN if c[0] < -2 * c[1] else RED if c[0] > 2 * c[1] else INK, weight="bold")
            fit(s, x, y + 18, f"faster in {c[2]} of {c[3]}", 11, right=right, fill=MUTED)
        s.line(40, y + rh - 12, 1240, y + rh - 12, GRID, 0.6)
    yb = y0 + len(rows) * rh + 2
    para(s, 40, yb, wrap("On a quiet or lightly busy drive a preload hides a load behind the wait for admission: the plain preload and the full system gain alike. "
                         "Beside a heavy writer the plain preload's reads make the other job's work last longer and it falls behind decision 1; the full system's gates "
                         "refuse those reads and keep the quiet-drive gain.", 12, 1200), size=12, lh=16, right=1240, fill=INK)
    para(s, 40, yb + 54, wrap("Quiet rows: the first 250 requests of the heavy-writer sessions. Paced writer: the plain preload and the gated preload ran in different pairs "
                              "of sessions. +- the standard error from 25-request blocks, pooled with each session one weight. Green / red = more than two standard errors.",
                              10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    jx = [r[5]["jx"] for r in rows if r[5]["jx"]]
    behind = any(c and c[0] > 2 * c[1] for r in rows for c in (r[5]["jx"], r[5]["jq"]))
    footer(s, 694, (f"The full system is ahead of decision 1 alone in {sum(c[2] for c in jx)} of {sum(c[3] for c in jx)} session-comparisons and never beyond the noise behind."
                    if jx and not behind else "The full system against decision 1 alone and the plain preload, by drive condition."), 15)
    write(s, out)


MONDAY_ORDER = ("01_the_questions", "M2_what_changed", "M4_results_by_drive_condition", "M3_goal_2_across_settings", "M5_goal_1_by_drive_condition",
                "decision_2_P_10_plain_preload_vs_the_rule", "decision_2_P_11_heavy_writer_fixed_work", "decision_2_P_12_heavy_writer_qwen3",
                "decision_2_X1_earlier_sessions_pooled", "M7_where_each_claim_stands", "M8_the_plan")


# ---------------------------------------------------------------------------------------------- appendix: the old-writer sessions re-read (11-11)
OW_ROWS = {("z", "n", "ALL"): "Decision 1 vs always-recompute", ("z", "a", "ALL"): "Decision 1 vs always-load", ("z", "e", "ALL"): "Decision 1 vs the estimate",
           ("d", "p", "ALL"): "Drive gate vs plain preload", ("d", "p", "Llama"): "   on the Llama models", ("d", "p", "Qwen3"): "   on the Qwen3 models",
           ("d", "z", "Llama"): "Drive gate vs decision 1, Llama", ("d", "z", "Qwen3"): "Drive gate vs decision 1, Qwen3"}


def fig_old_writer_pooled(out):
    import old_writer_review as OW
    rows = OW.pooled()
    if len(rows) < len(OW.COMPARISONS):
        return False
    s = Svg("Appendix slide: the ten sessions run under the earlier, unpaced writer, re-read with the goals' own comparisons -- per comparison the "
            "number of sessions, in how many the first arm is faster, and the pooled per-request difference over the run, in the writer phases "
            "and in the quiet phases")
    qline(s, "Q2", "earlier sessions")
    head(s, "The earlier sessions, pooled: the same direction in every one",
         "Ten sessions, four models, the earlier writer (slower arms got more writes: sizes are inflated). Seconds; negative = first arm faster.")
    cols = ((40, 400, "COMPARISON", ""), (404, 560, "FASTER IN", "sessions"), (564, 790, "WHOLE RUN", "s, pooled +- SE"),
            (794, 1015, "WRITER PHASES", "s, pooled +- SE"), (1019, 1240, "QUIET PHASES", "s, pooled +- SE"))
    y0, row_h = 166, 46
    two_row_header(s, cols, y0 + (len(rows) - 1) * row_h + 26)
    for i, r in enumerate(rows):
        y = y0 + i * row_h
        sub = OW_ROWS[(r["x"], r["y"], r["group"])].startswith("   ")
        fit(s, 40 if not sub else 60, y, OW_ROWS[(r["x"], r["y"], r["group"])].strip(), 13, right=400, fill=INK, weight=None if sub else "bold")
        ok = r["faster_in"] == r["n"]
        fit(s, 404, y, f"{r['faster_in']} of {r['n']}", 15, right=560, fill=GREEN if ok else RED, weight="bold")
        for (x, right), key in zip(((564, 790), (794, 1015), (1019, 1240)), ("whole", "writer", "quiet")):
            m, se = r[key]
            fit(s, x, y, f"{m:+.2f} +- {se:.2f}", 15, right=right, fill=INK, weight="bold" if key == "whole" else None)
        s.line(40, y + 26, 1240, y + 26, GRID, 0.6)
    yb = y0 + len(rows) * row_h + 6
    para(s, 40, yb, wrap("Read the signs, not the sizes: that writer ran until the arm reached a request mark, so a slower arm received more writes and fell further "
                         "behind. The fair test of the same setting -- an unpaced writer with the same bytes for every arm -- is the pilot T241.", 12, 1200),
         size=12, lh=15, right=1240, fill=INK)
    para(s, 40, yb + 40, wrap("Per request joined by id; a session's standard error from its 25-request block means; a pool weighs every session equally. Writer phases: "
                              "requests 250-499 and 750-999; quiet phases: 0-249 and 500-749. Always-load and the estimate ran in 8 of the 10 sessions. "
                              "Tool: tools/analysis/old_writer_review.py.", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    d = {(r["x"], r["y"], r["group"]): r for r in rows}
    footer(s, 694, (f"Decision 1 beats every baseline and the drive gate beats the plain preload in every session; the gate leads decision 1 "
                    f"only on the Llamas ({d[('d', 'z', 'Llama')]['whole'][0]:+.2f} s)."), 15)
    write(s, out)


def fig_qwen3_tie(out):
    import old_writer_review as OW
    rows = OW.by_phase()
    if len(rows) < 8:
        return False
    s = Svg("Appendix slide: why decision 1 + the drive gate only ties decision 1 alone on Qwen3 in the earlier sessions -- per session the "
            "difference by phase, and the share of hits each arm recomputed right after the writer stopped")
    qline(s, "Q2", "earlier sessions")
    head(s, "Why the drive gate only ties decision 1 on Qwen3: the phase after the writer",
         "Drive gate minus decision 1 alone, by phase, seconds (negative = the gate arm is faster); earlier writer; decision 1 before its fix.")
    cols = ((40, 250, "MODEL", "session"), (254, 400, "BEFORE", "the writer"), (404, 550, "WRITER 1", ""), (554, 720, "AFTER", "the writer"),
            (724, 870, "WRITER 2", ""), (874, 1050, "RECOMPUTED AFTER", "decision 1 alone"), (1054, 1240, "RECOMPUTED AFTER", "the gate arm"))
    y0, row_h = 166, 44
    two_row_header(s, cols, y0 + (len(rows) - 1) * row_h + 26)
    for i, r in enumerate(rows):
        y = y0 + i * row_h
        fit(s, 40, y, f"{r['model']}, {r['session']}", 13, right=250, fill=INK, weight="bold")
        for (x, right), key in zip(((254, 400), (404, 550), (554, 720), (724, 870)), ("Q1", "W1", "Q2", "W2")):
            v = r[key]
            fit(s, x, y, f"{v:+.2f}", 15, right=right, fill=(GREEN if v < 0 else RED) if key == "Q2" else INK, weight="bold" if key == "Q2" else None)
        for (x, right), key, other in (((874, 1050), "rec_z", "rec_d"), ((1054, 1240), "rec_d", "rec_z")):
            v, o = r[key], r[other]
            fit(s, x, y, "--" if v is None else f"{v:.0%}", 15, right=right, fill=MUTED if v is None else (RED if o is not None and v > o + 0.05 else INK))
        s.line(40, y + 26, 1240, y + 26, GRID, 0.6)
    yb = y0 + len(rows) * row_h + 6
    para(s, 40, yb, wrap("After the other job stops writing, the old decision 1 could stay in recompute for many decisions (its drive-rate estimate was fed only by its own "
                         "reads). Whichever arm stuck longer lost that phase by seconds: the control in two Llama-3.1 sessions, the gate arm in both Qwen3-8B sessions. "
                         "That, not the gate, sets the whole-run sign. T239's fix (the drive priced at its current rate) removes the sticking: loading resumes "
                         "after 2-14 decisions instead of 21-115.", 12, 1200), size=12, lh=15, right=1240, fill=INK)
    para(s, 40, yb + 70, wrap("Recomputed after: the share of hit requests 500-749 that the rule recomputed; red = the arm that recomputed more. Outside that phase the gate arm "
                              "is ahead in 12 of 12 Llama-3.1 phase-sessions and 9 of 12 Qwen3 ones. Tool: tools/analysis/old_writer_review.py.", 10, 1200),
         size=10, lh=13, right=1240, fill=MUTED)
    footer(s, 694, "The Qwen3 tie is decision 1 sticking in recompute after the writer, in whichever arm -- the fault T239 fixed -- not the gate.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_P.5: why sessions differ
# 11-09 (the user): "dive deep why the session results are different (even flip)? maybe create a slide explaining this"
SESS_NAMES = {"n": "Always-recompute", "a": "Always-load", "e": "The estimate", "z": "Decision 1", "p": "+ plain preload", "g": "+ decision 2 (gate)",
              "c": "+ room check", "d": "+ drive gate", "f": "+ drive gate v2 (E2)"}


def fig_decision_2_sessions(out):
    try:
        d = data("session_dive.json")
    except FileNotFoundError:
        return False
    s = Svg("Slide decision_2_P.5: why the same arm differs from session to session -- per arm, how far its two sessions are apart over the "
            "run and per phase (before the other job writes, while it writes, right after it stops); the drive's three states; and the two "
            "amplifiers: the other job's write volume follows the arm's own speed, and the gates read the drive's wait, not its speed")
    qline(s, "Q2", "the why")
    head(s, "Why the same arm differs from session to session",
         "Four tasks with two sessions each (P2, L31, E2L, Q3): where the sessions part, what the drive did, and what amplifies it.")
    cols = ((40, 200, "ARM", "median of the pairs"), (204, 305, "WHOLE", "run, s apart"), (309, 410, "BEFORE", "the writer"),
            (414, 515, "DURING", "its writes"), (519, 620, "AFTER", "it stops"))
    for x, right, name, unit in cols:
        label(s, x, 150, name, MUTED, size=10, right=right); fit(s, x, 165, unit, 9, right=right, fill=MUTED)
    s.line(40, 172, 620, 172, GRID, 1)
    order = {k: i for i, k in enumerate("naezpgcdf")}
    arms = sorted(d["arms"], key=lambda a: order[a["kind"]])
    y0, row_h = 196, 30
    for i, a in enumerate(arms):
        y = y0 + i * row_h
        fit(s, 40, y, SESS_NAMES[a["kind"]], 11, right=200, fill=BLUE if a["kind"] in "gcdf" else INK, weight="bold" if a["kind"] in "gcdf" else None)
        for (x0, x1), ph in zip(((204, 305), (309, 410), (414, 515), (519, 620)), ("whole", "Q1", "W", "Q2")):
            v = a[ph]
            fit(s, x0, y, f"{v:.2f}", 13, right=x1, fill=RED if v >= 1.0 else INK, weight="bold" if v >= 1.0 else None)
        s.line(40, y + 10, 620, y + 10, GRID, 0.5)
    for x in (200, 305, 410, 515):
        s.line(x + 2, 140, x + 2, y0 + (len(arms) - 1) * row_h + 10, GRID, 0.8)
    yb = y0 + len(arms) * row_h
    fit(s, 40, yb, "red: 1 s or more apart. Phases by request: before 0-249, during 250-499 and 750-999, after 500-749.", 9, right=620, fill=MUTED)
    dr = d["drive"]; cp = d["coupling"]; e2 = d["e2_q3"]
    cards = (("The drive has three states, in every arm",
              f"Before the other job writes, a load reads at {dr['q1_GBps'][0]:.2f}-{dr['q1_GBps'][1]:.2f} GB/s. While it writes, our preloads move at "
              f"about 1/{1 / dr['pre_writing_over_q1']:.0f} of their speed before. Right after it stops, the drive stays slow for minutes: "
              f"{dr['q2_GBps'][0]:.2f}-{dr['q2_GBps'][1]:.2f} GB/s (x{dr['q2_over_q1']:.2f}) -- in {dr['pre_q2_slower']} of {dr['n_pre']} "
              f"preloading arms and {dr['n_z']} of {dr['n_z']} decision-1 arms.", AMBER),
             ("The sessions part where the drive is written to or recovering",
              f"Before the writer every arm reproduces (within 0.26 s). After it, wherever an arm's two sessions differ by 0.3 s or more, the "
              f"session whose drive was slower is the slower one: {d['follows'][0]} of {d['follows'][1]}. The recovery is deeper after more "
              f"writing and later in a session.", BLUE),
             ("Two amplifiers",
              f"(1) The other job writes for as long as its phase lasts, and the phase is counted in requests, so a slower arm gets more writes: "
              f"{cp['rows'][0][0]} {cp['rows'][0][2]:.1f} TB in {cp['rows'][0][1]:.0f} min, {cp['rows'][3][0]} {cp['rows'][3][2]:.1f} TB in "
              f"{cp['rows'][3][1]:.0f} min (r = {cp['r_gb_wttft']:.2f}). (2) The gates read the drive's wait, not its speed: after the writer "
              f"in Q3's j5, E2 refused {e2['j5']['refused']} preloads and moved {e2['j5']['gb']:.1f} GB into the recovering drive "
              f"({e2['j5']['q2']:.1f} s); in f5 it refused {e2['f5']['refused']} ({e2['f5']['q2']:.1f} s).", RED))
    y = 136
    for title, body, col in cards:
        lines = wrap(body, 10, 570); h = 30 + 13 * len(lines) + 10
        card(s, 650, y, 590, h, col, tint=0.06)
        fit(s, 666, y + 20, title, 12, right=1230, fill=INK, weight="bold")
        para(s, 666, y + 38, lines, size=10, lh=13, right=1232, fill=INK)
        y += h + 10
    footer(s, 694, "Sessions agree before the writer; they part while the drive is written to or recovering -- most where an arm preloads into it.", 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slides decision_2_P.6 / P.7: the plan (proposals)
# 11-09 night (the user): "put it on some slide so I can check tomorrow and think about it" -- for the 11-10 discussion; nothing here is built
PLAN_TOP3 = (
    ("1. Make the other job's writes the same for every arm", AMBER,
     (("Problem", "it writes for as long as its phase lasts, and the phase is counted in requests -- a slow arm gets far more writes (up to 3.2 TB "
                  "against 1.2 TB) and then a deeper recovery: the main amplifier."),
      ("Fix", "a fixed write rate, with the writing phases fixed in time or in bytes, so every arm faces identical stress."),
      ("Cost", "the co-tenant driver and the runners, not the serving code; a new setting, so new tasks only."),
      ("Check", "every arm writes the same GB a phase, and the after-writer slowdown no longer depends on the arm."))),
    ("2. Make decision 2 judge the drive's speed, not just its wait", BLUE,
     (("Problem", "after the writer, decision 1's drive-rate estimate stays low (fed only by one-chunk probes): it keeps recomputing hits it "
                  "should load, for a number of decisions that is luck (E2 in Q3's j5: never resumed, +4.3 s)."),
      ("Fix", "one throughput-aware rule with decision 1's economics (next slide); decision 1's drive model gains a 'recovering' state."),
      ("Cost", "serving-path code: a new registered version, a side branch and the full suite."),
      ("Check", "no preloads into a recovering drive; the after-writer spread between sessions drops."))),
    ("3. Shuffle the arm order, run 3 sessions, record the drive's state per arm", SLATE,
     (("Problem", "two fixed-order sessions cannot separate order effects from noise or give a real spread."),
      ("Fix", "random arm order each session, 3 sessions a task, each arm's drive state (after-writer speed, GB written) as a covariate."),
      ("Cost", "one more session a task, and the analysis."),
      ("Check", "an honest spread with a confidence interval; the order no longer predicts the result."))))


def _plan_cards(s, items, y, w=1200, x=40, label_w=74):
    for title, col, rows in items:
        blocks = [(lab, wrap(txt, 10, w - label_w - 40)) for lab, txt in rows]
        h = 34 + sum(13 * len(b) + 3 for _, b in blocks) + 6
        card(s, x, y, w, h, col, tint=0.06)
        fit(s, x + 16, y + 20, title, 13, right=x + w - 10, fill=INK, weight="bold")
        yy = y + 38
        for lab, lines in blocks:
            fit(s, x + 16, yy, lab, 10, right=x + 16 + label_w, fill=INK, weight="bold")
            para(s, x + 16 + label_w, yy, lines, size=10, lh=13, right=x + w - 8, fill=INK)
            yy += 13 * len(lines) + 3
        y += h + 10
    return y


def fig_decision_2_plan(out):
    s = Svg("Slide decision_2_P.6: the plan -- three changes for new runs that make sessions agree: the other job's writes the same for every "
            "arm, a decision 2 that judges the drive's speed, and shuffled order with three sessions and the drive's state recorded; each "
            "with its problem, fix, cost and check; then a pilot against a bar set in advance")
    qline(s, "Q2", "the plan, for discussion")
    head(s, "Making sessions agree: three changes for new runs", "From slide P.5's findings. Past results stand as registered; these change new runs only.")
    y = _plan_cards(s, PLAN_TOP3, 116)
    para(s, 40, y + 8, wrap("Change 1 is being tested first (the pilot FW, registered 11-10): Llama-3.1-8B, six arms, two sessions, the other job at 800 MB/s "
                            "for 320 GB a phase. Bars set in advance: every arm's gap between the sessions at most 0.3 s (today up to 4.3 s), and the "
                            "drive gate's lead over decision 1 within 0.56 s between the sessions (it spanned 1.1 s).", 11, 1200), size=11, lh=14, right=1240, fill=INK)
    footer(s, 694, "Remove the amplifier first (1), then the gate's blind spot (2), then measure what is left honestly (3).", 15)
    write(s, out)


def fig_decision_2_changes(out):
    s = Svg("Slide decision_2_P.7: how decision 1 and decision 2 would change -- decision 1 keeps its rule and its drive model gains a recovering "
            "state; decision 2 becomes one rule with decision 1's economics (it pays, it fits, it leaves room), and how that rule would behave "
            "in each drive state; a proposal, not built")
    qline(s, "Q2", "the proposal, for discussion")
    head(s, "How decision 1 and decision 2 would change", "Proposed, not built: new registered versions, one change at a time, under the fixed-writer protocol.")
    cols = (("Decision 1 -- the rule stays; its view of the drive improves", BLUE,
             (("Today", "per hit, at admission: load if  wait + bytes / rate  <  prefill cost x tokens, else recompute. The rate is a slow "
                        "running average of the rule's own reads."),
              ("Change", "the rate knows the drive's state -- quiet, writing (another job writes now), recovering (heavy writes stopped "
                         "minutes ago) -- from the drive's own write counter; a rate per state, switched at once on a change."),
              ("Effect", "right after the writer it uses the recovery rate (about x0.36): no needless recomputes from the writer's very slow "
                         "reads, no late loads from assuming a fast drive."))),
            ("Decision 2 -- one rule with decision 1's economics", AMBER,
             (("Today", "preload every hit while the request waits unless a gate refuses: late outcomes (gate), CPU room (room check), the "
                        "drive's wait (drive gate, E2). None reads the drive's speed."),
              ("Change", "preload a hit only if, at the drive's current rate: (1) it pays -- decision 1 would load it; (2) it fits -- it lands "
                         "before the request is admitted; (3) it leaves room -- no earlier preload is made late. Preloads in flight that no "
                         "longer fit are dropped when the other job starts writing (kept from E2)."),
              ("Effect", "no fixed 0.5 s threshold, no per-model tuning: the prefill cost and the drive's rate are measured."))))
    ymax = 0
    for i, item in enumerate(cols):
        ymax = max(ymax, _plan_cards(s, (item,), 116, w=590, x=40 + i * 610, label_w=58))
    y = ymax + 6
    tc = ((40, 300, "DRIVE STATE", ""), (304, 700, "THE NEW DECISION 2", "what it does"), (704, 1240, "WHAT IT FIXES", "today's failure"))
    for x, right, name, unit in tc:
        label(s, x, y + 14, name, MUTED, size=10, right=right)
        if unit:
            fit(s, x, y + 28, unit, 9, right=right, fill=MUTED)
    s.line(40, y + 34, 1240, y + 34, GRID, 1)
    rows = (("The other job writing", "refuses -- nothing fits at that speed", "behaves as the drive gate does now"),
            ("Recovering after it", "preloads only the hits that still fit", "E2's flip in Q3's j5 was decision 1 stuck in recompute"),
            ("Quiet drive", "preloads freely", "the drive gate's over-refusal on the Qwens"))
    for j, (a, b, c) in enumerate(rows):
        yy = y + 54 + j * 22
        fit(s, 40, yy, a, 11, right=300, fill=INK, weight="bold"); fit(s, 304, yy, b, 11, right=700, fill=INK); fit(s, 704, yy, c, 11, right=1240, fill=INK)
        s.line(40, yy + 8, 1240, yy + 8, GRID, 0.5)
    footer(s, 694, "Decision 1 keeps its rule; decision 2 stops guessing from the wait and asks decision 1's question at the drive's current speed.", 15)
    write(s, out)


def _fig_shared_host_16(out, key):
    json_name, model, short, task, sessions, third, aria = D2_SLIDES[key]
    load, tier = D2_SETTING.get(key, (16, 4))
    letters = D2_ARMS.get(key, "naezpgcd"); arms = [a for a in ARMS_H + (ARM_F,) if a[0] in letters]; vs = "".join(k for k in "gcdf" if k in letters)
    try:
        d = data(json_name)
    except FileNotFoundError:                                              # the task has not started: the slide exists with empty cells
        d = {"runs": [None, None], "n_runs": 0, "verdicts": {k: "PENDING" for k in ("preload_hurts_writing", "gated_best", "room_best", "drive_best", "e2_best", "d1_beats_baselines")}, "partial": {}}
    runs = [r for r in d["runs"] if r]; nr = len(runs)
    part = d.get("partial", {})
    if not nr and not any(part.get(f"lm_{sx}") for sx in sessions):    # 11-07 (the user): a slide exists only once its task runs, not when it is queued
        return False
    s = Svg(f"Slide {key}: {aria}; mean TTFT over the run and per phase, store-path waits, bytes promoted, and each decision-2 version paired per request "
            "against decision 1 and the plain preload")
    qline(s, "Q2")
    head(s, f"Decision 1 + decision 2 on a shared host at up to {load}: {short}, a {tier} GB tier",
         f"{model}, up to {load} requests offered, CPU tier {tier} GB a rank, the other job writing on half the requests; {_WORDS[len(arms)]} arms, two sessions; mean TTFT, s.")
    cols = ((40, 290, "ARM", ""), (294, 394, "WHOLE RUN", "mean TTFT; s"), (398, 518, "JOB WRITING", "250-499, 750-999; s"), (522, 622, "SSD QUIET", "the other half; s"),
            (626, 750, "STORE WAITS", "no room in the tier"), (754, 846, "PROMOTED", "GB"), (850, 1240, "MINUS DECISION 1 / MINUS PRELOAD", "per request, whole run; ms"))
    y_end = 164 + (len(arms) - 1) * 36 + 16
    two_row_header(s, cols, y_end)
    m = {k: {ph: _h_mean(runs, lambda r: r["ttft_s"][k][ph]) for ph in ("whole", "writing", "quiet")} for k, *_ in arms}
    if not nr:                                                             # the first session still banking: its whole-run means so far
        for k, *_ in arms:
            v = [x[k] for x in part.values() if k in x and x[k] is not None]
            m[k]["whole"] = sum(v) / len(v) if v else None
    best = {ph: min((k for k, *_ in arms if m[k][ph] is not None), key=lambda k: m[k][ph], default=None) for ph in ("whole", "writing", "quiet")}
    for i, (k, name, sub) in enumerate(arms):
        y = 164 + i * 36
        fit(s, 40, y, name, 12, right=290, fill=BLUE if k in vs else INK, weight="bold"); fit(s, 40, y + 12, sub, 8, right=290, fill=MUTED)
        for (x0, x1), ph in zip(((294, 394), (398, 518), (522, 622)), ("whole", "writing", "quiet")):
            v = m[k][ph]
            started = nr or any(part.get(f"lm_{sx}") for sx in sessions)
            fit(s, x0, y, f"{v:.2f}" if v is not None else (("running" if started else "queued") if ph == "whole" else "--"), 14, right=x1, fill=(GREEN if best.get(ph) == k else INK) if v is not None else MUTED,
                weight="bold" if v is not None and best.get(ph) == k else None)
        if nr:
            w = _h_mean(runs, lambda r: r["store_waits"][k]); pb = _h_mean(runs, lambda r: (r["ctr"][k]["pf_promote_bytes"] or 0) / 1e9)
            fit(s, 626, y, f"{w:,.0f}", 12, right=750, fill=RED if w > 1000 else INK); fit(s, 754, y, f"{pb:.0f}" if k in "p" + vs else "n/a", 12, right=846, fill=INK)
            if k in vs:
                dz = _h_mean(runs, lambda r: r["d"]["whole"][k + "z"][0]); dp = _h_mean(runs, lambda r: r["d"]["whole"][k + "p"][0])
                fit(s, 850, y, f"{dz:+,.0f} / {dp:+,.0f}", 13, right=1040, fill=GREEN if dz < -300 and dp < -300 else RED, weight="bold")
                fit(s, 1044, y, f"writing {_h_mean(runs, lambda r: r['d']['writing'][k + 'z'][0]):+,.0f}, quiet {_h_mean(runs, lambda r: r['d']['quiet'][k + 'z'][0]):+,.0f} vs d1", 9, right=1240, fill=MUTED)
            elif k == "p":
                dz = _h_mean(runs, lambda r: r["d"]["whole"]["pz"][0])
                fit(s, 850, y, f"{dz:+,.0f} / --", 13, right=1040, fill=GREEN if dz < -300 else INK, weight="bold")
                fit(s, 1044, y, f"writing {_h_mean(runs, lambda r: r['d']['writing']['pz'][0]):+,.0f}, quiet {_h_mean(runs, lambda r: r['d']['quiet']['pz'][0]):+,.0f} vs d1", 9, right=1240, fill=MUTED)
        s.line(40, y + 18, 1240, y + 18, GRID, 0.8)
    yb = y_end + 18
    cards = (("The setting", f"A shared host: another job writes to the SSD, unpaced, on requests 250-499 and 750-999, and the CPU tier holds {tier} GB a rank, so a preload "
              f"that cannot finish holds room the stores need. {model} on two GPUs, up to {load} requests offered, B = 4, 1,000 requests, the page cache evicted; "
              f"{_WORDS[len(arms)]} arms a session, sessions {sessions[0]} (forward) and {sessions[1]} (reverse), every request paired by id."),
             ("What goal 1 needs here", "A decision-2 version (the gate, the room check, the drive gate E or E2) must beat every other arm by more than 0.3 s over the run in both "
              "sessions. P' had the room check fastest here (16.93 against decision 1's 17.19 s, inside the band); E's 0.5 s limit fits this load's quiet-drive "
              "wait (at up to 32 it over-refused)."),
             third)
    if key in D2_CARD2:
        cards = (cards[0], D2_CARD2[key], cards[2])
    for j, (title, body) in enumerate(cards):
        x0 = 40 + j * 400; w = 380
        card(s, x0, yb, w, 150, (SLATE, AMBER, BLUE)[j], tint=0.05)
        fit(s, x0 + 18, yb + 22, title, 11, right=x0 + w - 10, fill=INK, weight="bold")
        para(s, x0 + 18, yb + 38, wrap(body, 9, w - 36), size=9, lh=12, right=x0 + w - 10, fill=INK)
    v = d["verdicts"]; vb = ", ".join(f"{D2_SHORT[k]} {v.get(D2_BAR[k], 'PENDING')}" for k in vs)
    fit(s, 40, yb + 166, f"{task}, {sessions[0]} / {sessions[1]} (300 ms, both). Goal 2, d1 vs baselines: {v['d1_beats_baselines']}. Goal 1, d1 + d2 best of all: {vb}. "
        f"Preload alone hurts writing: {v['preload_hurts_writing']}." + (" P, P': one session each, superseded." if key == "decision_2_P" else ""), 9, right=1240, fill=MUTED)
    best_legend(s, "the lowest TTFT of each column")
    txt = f"Fills as {task.split()[0]}'s sessions bank ({sessions[0]} forward, then {sessions[1]} reverse)." if nr or part.get(f"lm_{sessions[0]}") else f"Queued: {task.split()[0]} has not started; the cells fill from its first banked arm."
    if nr:
        dd = {k: _h_mean(runs, lambda r, k=k: r["d"]["whole"][k + "z"][0]) / 1e3 for k in vs}
        bk = min(dd, key=dd.get)
        txt = (f"Up to {load}: the best decision-2 version ({D2_SHORT[bk]}) {dd[bk]:+.2f} s vs decision 1 over the run; "
               + ", ".join(f"{D2_SHORT[k]} {dd[k]:+.2f}" for k in vs) + " s.")
    elif part.get(f"lm_{sessions[0]}", {}).get("z") is not None:
        pa = part[f"lm_{sessions[0]}"]
        txt = f"First session so far: decision 1 {pa['z']:.2f} s" + "".join(f", {D2_NAMES[k]} {pa[k]:.2f}" for k in vs if pa.get(k) is not None) + "; the rest pending."
    footer(s, 694, txt, 15)
    write(s, out)


# ---------------------------------------------------------------------------------------------- slide decision_2_H: the shared host at up to 32 (T222 / T227)
ARMS_H = (("n", "Always-recompute", "LMCache, never loads a hit"), ("a", "Always-load", "LMCache as shipped"), ("e", "The estimate", "after Mooncake's Algorithm 1"),
          ("z", "Decision 1", "load or recompute, read at the hit"), ("p", "Decision 1 + preload", "every hit preloaded at arrival"),
          ("g", "Decision 1 + decision 2", "the outcome gate, window 8"), ("c", "+ decision 2, room check", "no preload within 30 s of a store wait"),
          ("d", "+ decision 2, drive gate", "no preload while the drive's wait > 0.5 s (E)"))


def _h_mean(runs, f):
    v = [f(r) for r in runs if r]
    return sum(v) / len(v) if v else None


def fig_decision_2_H(out):
    d = data("t222.json"); runs = [r for r in d["runs"] if r]; nr = len(runs)
    part = d.get("partial", {})
    s = Svg("Slide decision_2_H: H -- decision 1 + decision 2 against every other arm on a shared host at up to 32 (Llama-3-8B, the CPU tier the "
            "pilot chose, another job writing to the SSD half the run): eight arms, mean TTFT over the run and per phase, store-path waits, bytes "
            "promoted, and each decision-2 version paired per request against decision 1 and the plain preload")
    tier = d["pilot"]["tier"] or 8
    qline(s, "Q2", "Q3: where it fails at 32")
    head(s, "Decision 1 + decision 2 on a shared host at up to 32: Llama-3, the pilot's tier",
         f"Llama-3-8B, up to 32 requests offered, CPU tier {tier} GB a rank, the other job writing on half the requests; eight arms a session; mean TTFT, s.")
    cols = ((40, 290, "ARM", ""), (294, 394, "WHOLE RUN", "mean TTFT; s"), (398, 518, "JOB WRITING", "250-499, 750-999; s"), (522, 622, "SSD QUIET", "the other half; s"),
            (626, 750, "STORE WAITS", "no room in the tier"), (754, 846, "PROMOTED", "GB"), (850, 1240, "MINUS DECISION 1 / MINUS PRELOAD", "per request, whole run; ms"))
    y_end = 164 + (len(ARMS_H) - 1) * 36 + 16
    two_row_header(s, cols, y_end)
    m = {k: {ph: _h_mean(runs, lambda r: r["ttft_s"][k][ph]) for ph in ("whole", "writing", "quiet")} for k, *_ in ARMS_H}
    if not nr:                                                             # the first session still banking: its whole-run means so far
        for k, *_ in ARMS_H:
            v = [x[k] for x in part.values() if k in x and x[k] is not None]
            m[k]["whole"] = sum(v) / len(v) if v else None
    best = {ph: min((k for k, *_ in ARMS_H if m[k][ph] is not None), key=lambda k: m[k][ph], default=None) for ph in ("whole", "writing", "quiet")}
    for i, (k, name, sub) in enumerate(ARMS_H):
        y = 164 + i * 36
        fit(s, 40, y, name, 12, right=290, fill=BLUE if k in "gcd" else INK, weight="bold"); fit(s, 40, y + 12, sub, 8, right=290, fill=MUTED)
        for (x0, x1), ph in zip(((294, 394), (398, 518), (522, 622)), ("whole", "writing", "quiet")):
            v = m[k][ph]
            fit(s, x0, y, f"{v:.2f}" if v is not None else ("running" if ph == "whole" else "--"), 14, right=x1, fill=(GREEN if best.get(ph) == k else INK) if v is not None else MUTED,
                weight="bold" if v is not None and best.get(ph) == k else None)
        if nr:
            w = _h_mean(runs, lambda r: r["store_waits"][k]); pb = _h_mean(runs, lambda r: (r["ctr"][k]["pf_promote_bytes"] or 0) / 1e9)
            fit(s, 626, y, f"{w:,.0f}", 12, right=750, fill=RED if w > 1000 else INK); fit(s, 754, y, f"{pb:.0f}" if k in "pgcd" else "n/a", 12, right=846, fill=INK)
            if k in "gcd":
                dz = _h_mean(runs, lambda r: r["d"]["whole"][k + "z"][0]); dp = _h_mean(runs, lambda r: r["d"]["whole"][k + "p"][0])
                fit(s, 850, y, f"{dz:+,.0f} / {dp:+,.0f}", 13, right=1040, fill=GREEN if dz < -300 and dp < -300 else RED, weight="bold")
                fit(s, 1044, y, f"writing {_h_mean(runs, lambda r: r['d']['writing'][k + 'z'][0]):+,.0f}, quiet {_h_mean(runs, lambda r: r['d']['quiet'][k + 'z'][0]):+,.0f} vs d1", 9, right=1240, fill=MUTED)
            elif k == "p":
                dz = _h_mean(runs, lambda r: r["d"]["whole"]["pz"][0])
                fit(s, 850, y, f"{dz:+,.0f} / --", 13, right=1040, fill=GREEN if dz < -300 else INK, weight="bold")
                fit(s, 1044, y, f"writing {_h_mean(runs, lambda r: r['d']['writing']['pz'][0]):+,.0f}, quiet {_h_mean(runs, lambda r: r['d']['quiet']['pz'][0]):+,.0f} vs d1", 9, right=1240, fill=MUTED)
        s.line(40, y + 18, 1240, y + 18, GRID, 0.8)
    yb = y_end + 18
    pl = d["pilot"]["lines"]
    import re as _re
    pil = []
    for l in pl:
        mm = _re.search(r"\((\d) GB\).*?writing ([+-][\d,]+).*?quiet ([+-][\d,]+).*?-> (PASSES|fails)", l)
        if mm:
            pil.append(f"{mm.group(1)} GB: the preload {float(mm.group(2).replace(',', '')) / 1e3:+.1f} s while the job writes, {float(mm.group(3).replace(',', '')) / 1e3:+.1f} s quiet ({mm.group(4).lower()})")
    cards = (("The pilot picked the tier", "Decision 1 and the plain preload at 4 GB and at 8 GB; a tier passes when the preload costs over 0.3 s while the job writes and gains over "
              "0.6 s on the quiet drive; the larger quiet gain wins. " + ("; ".join(pil) + f". Chosen: {tier} GB." if pil else "Pending.")),
             ("What goal 1 needs here", "Decision 2 must keep the preload's quiet-drive gain and avoid its loss under the writer, by more than 0.3 s against every arm, in both sessions. "
              "The plain preload's writing loss varies between runs (12.3 s in both pilot sessions, 2.6 s in x3), so one session is a weak basis for that phase."),
             ("Where it stands", "Fills as the sessions bank: x3 (forward) first, then y3 (reverse) if the futility check after x3 finds one decision-2 version ahead of every arm."))
    for j, (title, body) in enumerate(cards):
        x0 = 40 + j * 400; w = 380
        card(s, x0, yb, w, 150, (SLATE, AMBER, BLUE)[j], tint=0.05)
        fit(s, x0 + 18, yb + 22, title, 11, right=x0 + w - 10, fill=INK, weight="bold")
        para(s, x0 + 18, yb + 38, wrap(body, 9, w - 36), size=9, lh=12, right=x0 + w - 10, fill=INK)
    v = d["verdicts"]
    fit(s, 40, yb + 166, f"T222 (H) with T227's re-runs: sessions x3 / y3 at the pilot's tier; bars (both sessions, 300 ms): preload hurts {v['preload_hurts_writing']}; "
        f"best of all: decision 2 {v['gated_best']}, room check {v['room_best']}, drive gate {v['drive_best']}; decision 1 vs baselines {v['d1_beats_baselines']}.", 9, right=1240, fill=MUTED)
    best_legend(s, "the lowest TTFT of each column")
    txt = "Fills as H's sessions bank."
    if nr:
        gz = _h_mean(runs, lambda r: r["d"]["whole"]["gz"][0]) / 1e3; dz = _h_mean(runs, lambda r: r["d"]["whole"]["dz"][0]) / 1e3
        txt = f"At up to 32 decision 2 trails decision 1 by {gz:.1f} s over the run; with the drive gate (E) by {dz:+.1f} s." if dz is not None else txt
    elif part.get("lm_x3", {}).get("g") is not None:
        txt = f"First session so far: decision 2 {part['lm_x3']['g']:.2f} s against decision 1 {part['lm_x3']['z']:.2f} s and the plain preload {part['lm_x3']['p']:.2f} s; E's arm pending."
    footer(s, 694, txt, 15)
    write(s, out)


FIGURES = (("00_feedback_1102", fig_00), ("01_the_questions", fig_01), ("02_the_models", fig_02), ("14_ttft_vs_lmcache", fig_14), ("14_1_what_the_rule_did", fig_14_1), ("17_the_preload_on_llama3", fig_17),
           ("20_decision_1_and_2_vs_lmcache", fig_20), ("20_1_where_the_time_goes", fig_20_1), ("30_directions_and_plan", fig_30), ("30_1_done", fig_30_1), ("30_2_planned", fig_30_2), ("decision_1_G", fig_decision_1_G), ("decision_2_P", fig_decision_2_P), ("decision_2_H", fig_decision_2_H),
           ("decision_2_L31", fig_decision_2_L31), ("decision_2_Q14", fig_decision_2_Q14), ("decision_2_Q3", fig_decision_2_Q3), ("decision_2_P_2_models", fig_decision_2_models), ("decision_2_P_3_every_arm", fig_decision_2_every_arm), ("decision_2_P_4_the_drive_under_the_writer", fig_decision_2_writer), ("decision_2_P_5_why_sessions_differ", fig_decision_2_sessions), ("decision_2_P_6_the_plan", fig_decision_2_plan), ("decision_2_P_7_how_d1_d2_change", fig_decision_2_changes), ("decision_2_P_8_the_fixed_writer_pilot", fig_decision_2_pilot), ("decision_2_P_9_decision_1_at_the_current_rate", fig_decision_2_rate_now), ("decision_2_P_10_plain_preload_vs_the_rule", fig_decision_2_preload_rule), ("decision_2_P_11_heavy_writer_fixed_work", fig_decision_2_heavy_writer), ("decision_2_P_12_heavy_writer_qwen3", fig_decision_2_heavy_writer_qwen3), ("decision_2_X3_when_a_preload_pays", fig_preload_pays), ("decision_2_X4_what_makes_sessions_differ", fig_stability), ("M2_what_changed", fig_m_changes), ("M3_goal_2_across_settings", fig_m_goal2), ("M4_results_by_drive_condition", fig_m_overview), ("M5_goal_1_by_drive_condition", fig_m_goal1), ("decision_2_X5_goal_2_earlier_settings", fig_goal2_earlier), ("M7_where_each_claim_stands", fig_m_status), ("M8_the_plan", fig_m_plan), ("decision_2_X1_earlier_sessions_pooled", fig_old_writer_pooled), ("decision_2_X2_why_qwen3_ties", fig_qwen3_tie), ("decision_2_E2_L31", fig_decision_2_E2_L31), ("decision_2_H31", fig_decision_2_H31),
           ("16_1_what_the_rule_did_on_the_shared_drive", fig_16_1), ("16_all_three_baselines_on_the_shared_drive", fig_16_2), ("16_4_gemma_on_the_shared_drive", fig_16_2_G3),   # 11-07: 16_2 is slide 16 (the user); the 11-02 table (fig_16) retired from the deck
           ("17_1_where_the_time_goes_as_the_wait_grows", fig_17_1))


from fig_1109_papers import PAPER_FIGURES  # noqa: E402  (11-05: the papers Prof. Du shared, slides 40-44)
from fig_1109_attainment import ATTAINMENT_FIGURES  # noqa: E402  (11-05: SLO attainment and tail beside 16_2 and decision_2_P)
FIGURES = FIGURES + ((("decision_2_E2", fig_decision_2_E2),) if "decision_2_E2" not in dict(FIGURES) else ()) + PAPER_FIGURES + ATTAINMENT_FIGURES   # 11-08: the E2 (Llama-3) slide was never registered


# ---------------------------------------------------------------------------------------------- the deck's order (11-08, the user): main, a divider, the appendix
MAIN_ORDER = ("00_feedback_1102", "01_the_questions", "02_the_models",
              "decision_2_L31", "decision_2_L31_1_attainment", "decision_2_E2_L31", "decision_2_E2_L31_1_attainment", "decision_2_H31", "decision_2_H31_1_attainment", "decision_2_Q14", "decision_2_Q14_1_attainment", "decision_2_Q3", "decision_2_Q3_1_attainment", "16_4_gemma_on_the_shared_drive", "decision_2_P_2_models", "decision_2_P_3_every_arm", "decision_2_P_4_the_drive_under_the_writer", "decision_2_P_5_why_sessions_differ", "decision_2_P_6_the_plan", "decision_2_P_7_how_d1_d2_change", "decision_2_P_8_the_fixed_writer_pilot", "decision_2_P_9_decision_1_at_the_current_rate", "decision_2_P_10_plain_preload_vs_the_rule", "decision_2_P_11_heavy_writer_fixed_work", "decision_2_P_12_heavy_writer_qwen3",
              "30_directions_and_plan", "30_1_done", "30_2_planned")
APPENDIX_ORDER = ("14_ttft_vs_lmcache", "14_1_what_the_rule_did", "16_all_three_baselines_on_the_shared_drive", "16_1_what_the_rule_did_on_the_shared_drive",
                  "16_3_attainment_on_the_shared_drive", "17_the_preload_on_llama3", "17_1_where_the_time_goes_as_the_wait_grows", "17_2_attainment_by_load",
                  "20_decision_1_and_2_vs_lmcache", "20_1_where_the_time_goes", "decision_1_G", "decision_1_G_1_attainment", "decision_2_P", "decision_2_P_1_attainment", "decision_2_H", "decision_2_H_1_attainment", "decision_2_E2", "decision_2_X1_earlier_sessions_pooled", "decision_2_X2_why_qwen3_ties", "decision_2_X3_when_a_preload_pays", "M4_results_by_drive_condition", "M5_goal_1_by_drive_condition", "decision_2_X5_goal_2_earlier_settings", "decision_2_X4_what_makes_sessions_differ", "M2_what_changed", "M3_goal_2_across_settings", "M7_where_each_claim_stands", "M8_the_plan")
# the papers (40-44) follow the main part; anything registered later and not placed goes to the appendix


def fig_appendix(out):
    """The divider: what the appendix holds and why (the user, 11-08: the earlier models' result slides move behind the goal-1 models)."""
    s = Svg("Appendix divider: the result slides on Llama-3-8B, Qwen2.5-7B and Llama-2-7B -- the models where decision 1 wins goal 2 but decision 2 "
            "did not reach the goal-1 bar -- follow; the main part keeps Llama-3.1-8B, Qwen3-14B and the models still running")
    head(s, "Appendix: the earlier models", "Llama-3-8B, Qwen2.5-7B and Llama-2-7B: decision 1 against the baselines (goal 2) and the first decision-2 runs, kept for the record.")
    y = 190
    for t in ("Goal 2 held on all three (decision 1 beats or ties the best baseline on a shared drive), so these slides carry the method's first evidence.",
              "Goal 1 did not reach the bar here: on Llama-3 a decision-2 version was best in each P2 session but a different one each time; Qwen2.5's loads are "
              "too cheap to hide and Llama-2's too dear to take.",
              "The main part therefore leads with Llama-3.1-8B (the drive gate E best of all arms, both sessions) and Qwen3-14B (decision 1 ahead by 3 s; "
              "decision 1 + decision 2 best of all by 0.2-0.3 s)."):
        para(s, 60, y, wrap(t, 14, 1160), size=14, lh=20, right=1240, fill=INK); y += 20 * len(wrap(t, 14, 1160)) + 18
    footer(s, 694, "Slide numbers are kept from the earlier decks (14, 16, 17, 20, decision_1_G, decision_2_P / H / E2); the same data and tests build them.", 15)
    write(s, out)


FIGURES = FIGURES + (("A0_appendix", fig_appendix),)


def deck_order(deck):
    """The svg paths to build deck.pptx from, in the deck's order: the main part, the papers, the divider, the appendix; a slide not yet written
    (its task has not started) is skipped; a figure registered but placed nowhere goes to the appendix."""
    names = [n for n, _ in FIGURES]
    papers = [n for n in names if n[:2].isdigit() and 40 <= int(n[:2]) < 50]
    placed = set(MAIN_ORDER) | set(papers) | set(APPENDIX_ORDER) | {"A0_appendix"}
    rest = [n for n in names if n not in placed]
    order = list(MAIN_ORDER) + papers + ["A0_appendix"] + list(APPENDIX_ORDER) + rest
    # 11-12 (the user: "can you change their order?"): the Monday talk's slides lead; every other slide follows the divider
    order = list(MONDAY_ORDER) + ["A0_appendix"] + [n for n in order if n not in MONDAY_ORDER and n != "A0_appendix"]
    paths = [os.path.join(deck, "svg", n + ".svg") for n in order]
    return [p for p in paths if os.path.exists(p)]


SKIPPED_NOT_STARTED = []        # the slides main() did not write because their task has not started (the user's rule of 11-07)


def main(argv):
    if len(argv) > 1 and argv[1] == "--order":                             # 11-08: tools/figures/deck_pptx.sh asks for the deck's slide order
        print("\n".join(deck_order(argv[2] if len(argv) > 2 else DECK))); return 0
    deck = argv[1] if len(argv) > 1 else DECK
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    del SKIPPED_NOT_STARTED[:]
    for name, fn in FIGURES:
        if fn(os.path.join(deck, "svg", name + ".svg")) is False:
            SKIPPED_NOT_STARTED.append(name); print("skipped (its task has not started):", name); continue
        print("wrote", os.path.join(deck, "svg", name + ".svg"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
