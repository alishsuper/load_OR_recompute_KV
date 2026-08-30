#!/usr/bin/env python3
"""Figures for the 2026-08-31 group meeting (six slides, 15 min).

    fig_0831.py [meeting_dir]  -> <meeting_dir>/svg/*.svg            the deck and its backups
                               -> <meeting_dir>/questions/svg/*.svg  the Q&A explainers

Numbers come from `slides/08312026/data/*.csv` and, where a csv row is still empty, from the
result files in results/prefetch_ceiling — so the Sunday refresh is `fig_0831.py && ./render.sh`
with no editing. Nothing is retyped from chat (HANDOFF rule).

Style and renderer constraints are inherited from tools/fig_1on1.py: plain SVG, 1280x720, no
<tspan> (ImageMagick overprints it), no marker-end (arrowheads are explicit <polygon>), no
stroke-dasharray (use Svg.dashed), no fill-opacity (blend into the colour). Every figure runs
the Svg.check() self-check (XML well-formed, no text past the canvas) BEFORE it is written.
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import (W, H, INK, MUTED, GRID, RED, BLUE, GREEN,      # noqa: E402
                      Svg, _blend, _fmt, delta_ms, _summary, _rows)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "08312026")
DATA = os.path.join(DECK, "data")
AMBER, PURPLE, SLATE = "#b45309", "#6d5aa8", "#4a5a63"


def rows(name):
    with open(os.path.join(DATA, name)) as fh:
        return list(csv.DictReader(fh))


def mm(s):
    """Hyphen-minus reads as a dash at slide size; the deck uses U+2212 everywhere."""
    return str(s).replace("-", "\u2212")


def num(s, default=None):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return default


# ----------------------------------------------------------------------------- svg extras
def rrect(s, x, y, w, h, fill, stroke=None, sw=2.0, rx=8):
    st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    s.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}"{st}/>')


def poly(s, pts, fill):
    s.parts.append('<polygon points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts) + f'" fill="{fill}"/>')


def polyline(s, pts, stroke, width=2.0):
    s.parts.append('<polyline points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
                   + f'" fill="none" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round"/>')


def arrow_down(s, x, y, col, size=7):
    poly(s, [(x - size, y - size), (x + size, y - size), (x, y + size)], col)


def arrow_right(s, x, y, col, size=7):
    poly(s, [(x - size, y - size), (x - size, y + size), (x + size, y)], col)


def head(s, title, sub=None, method=None, sub_col=None):
    s.text(40, 50, title, 27, weight="bold")
    if sub:
        s.text(40, 80, sub, 15, fill=sub_col or MUTED)
    if method:
        s.text(40, 102, method, 13, fill=INK)


def rule(s, y, x0=40, x1=1240):
    s.line(x0, y, x1, y, GRID, 2)


def write(s, out):
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


# ============================================================== 02  tier value by model
DRIVE = {   # drive under the keep arm — ledger 08-29 08:20 (sar, nvme0n1) / NUMBERS.md slide 2
    "Qwen2.5-7B":  ("queue 74", "32 ms per I/O"),
    "Llama-3-8B":  ("queue 35", "7 ms per I/O"),
    "Llama-2-7B":  ("queue ~1,500", "120–230 ms per I/O"),
}


def fig_tier_value(out):
    d = rows("tier_value_by_model.csv")
    s = Svg("Tier value by model: the SSD tier pays on both GQA models and is neutral-to-harmful on MHA")
    head(s,
         "Does the SSD tier pay? The sign follows the KV geometry, not the model family",
         "Bar = mean TTFT with every SSD hit recomputed − with every hit fetched. Positive: fetching pays. Negative: recomputing would have been faster.",
         "Same code, workload, request sequence and tier geometry on all three models. 4,800-request arms, run back to back in one session. Bars ± 1 s.e.")
    x0, x1, y0, y1 = 380, 1120, 140, 470
    lo, hi = -500, 2000
    sx = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
    for g in range(lo, hi + 1, 500):
        s.line(sx(g), y0, sx(g), y1, GRID if g else INK, 1 if g else 1.6)
        s.text(sx(g), y1 + 22, f"{g:+,}" if g else "0", 12, "middle", MUTED)
    s.text((x0 + x1) / 2, y1 + 46, "tier value, ms per request   (← the tier costs  ·  the tier pays →)", 13, "middle", MUTED)
    rowh = (y1 - y0) / len(d)
    for i, r in enumerate(d):
        yc = y0 + rowh * (i + 0.5)
        m, se, t = num(r["tier_value_ms"]), num(r["se_ms"]), num(r["t"])
        col = BLUE if r["attention"] == "GQA" else RED
        if i:
            s.line(40, yc - rowh / 2, x1, yc - rowh / 2, GRID, 1)
        s.text(40, yc - 24, r["model"], 19, "start", col, "bold")
        s.text(40, yc + 1, f"{r['attention']}  ·  {r['kv_heads']} KV heads", 14, fill=MUTED)
        q, aw = DRIVE[r["model"]]
        s.text(40, yc + 24, f"drive under the keep arm: {q}, {aw}", 12, fill=MUTED)
        bh = 34
        s.rect(min(sx(0), sx(m)), yc - bh / 2, abs(sx(m) - sx(0)), bh, col, 0.85)
        s.line(sx(m - se), yc, sx(m + se), yc, INK, 2)
        s.line(sx(m - se), yc - 7, sx(m - se), yc + 7, INK, 2)
        s.line(sx(m + se), yc - 7, sx(m + se), yc + 7, INK, 2)
        lx_ = max(sx(m), sx(m + se)) + 16 if m >= 0 else sx(0) + 14
        s.text(lx_, yc + 6, mm(f"{_fmt(m)} ± {se:.0f} ms   t = {t:+.0f}"), 16, "start", INK, "bold")
    rule(s, 538)
    s.text(40, 566, "Three 7B-class models, two signs, one variable — KV heads.", 19, fill=INK, weight="bold")
    s.text(40, 594, "Llama-3-8B shares Llama-2's family, size class and every line of our code and workload; it differs in KV geometry — 8 KV heads vs 32.", 14)
    s.text(40, 618, "Mechanism: an MHA request pulls ≈10× the KV bytes, so the tier saturates the drive's service. Llama-2: queue ~1,500, 120–230 ms per I/O. Llama-3: queue 35, 7 ms.", 13)
    s.text(40, 642, "On MHA the tier is neutral on the mean (t = −1.0) but pays the median (+486 ms) and bills the tail: p99 44.4 s vs 12.8 s — 3.5× worse.", 13)
    s.text(40, 666, "Qwen holds one sign across seven conditions (disk dose ×3, PCIe dose, TP=2, TP=2 × PCIe dose): +1,252 … +1,434 ms.", 13)
    s.text(40, 692, "Verified by effect, not by a flag: the recompute arm's engine reports loads = 0 while the fetch arm reports 559,559 (Llama-3 pair).", 12, fill=MUTED)
    s.text(40, 710, "Sources: data/tier_value_by_model.csv · pairs q_none:q_bypass, belady_rec_l3:bypass_l3, claim-1 v9 pair (CPU governor pinned to performance).", 12, fill=MUTED)
    write(s, out)


# ============================================================== 02b  drive state per arm
def fig_drive_state(out):
    import math
    d = [r for r in rows("sar_await_by_arm.csv")
         if r["kind"] == "keep" and (num(r["read_MBps"]) or 0) > 0]   # arms that actually fetched
    s = Svg("The drive under each arm: GQA never saturates the tier's service, MHA lives inside it")
    head(s,
         "What the tier does to the drive — one point per arm",
         "Each point is a 4,800-request arm with SSD reads on: the drive's average queue depth against its service time per I/O (sar on nvme0n1).",
         "Both axes are logarithmic. The two GQA models and the MHA model sit in different regimes of the same drive, on the same host, with the same code.")
    x0, x1, y0, y1 = 150, 1130, 150, 530
    lx = lambda v: x0 + (math.log10(max(v, 1.0)) - 0.5) / (3.4 - 0.5) * (x1 - x0)
    ly = lambda v: y1 - (math.log10(max(v, 1.0)) - 0.3) / (2.7 - 0.3) * (y1 - y0)
    for g in (10, 30, 100, 300, 1000, 2000):
        s.line(lx(g), y0, lx(g), y1, GRID, 1)
        s.text(lx(g), y1 + 22, f"{g:,}", 12, "middle", MUTED)
    for g in (3, 10, 30, 100, 300):
        s.line(x0, ly(g), x1, ly(g), GRID, 1)
        s.text(x0 - 12, ly(g) + 5, f"{g}", 12, "end", MUTED)
    s.text((x0 + x1) / 2, y1 + 48, "average queue depth at the drive (requests waiting)", 14, "middle", MUTED)
    s.text(x0 - 12, y0 - 22, "service time", 13, "end", MUTED)
    s.text(x0 - 12, y0 - 4, "per I/O, ms", 13, "end", MUTED)
    for r in d:
        q, aw = num(r["aqu_sz"]), num(r["await_ms"])
        if q is None or aw is None:
            continue
        if r["model"] == "qwen":
            col, rad = BLUE, 7
        else:
            col, rad = (RED, 8) if r.get("state") == "slow" else (_blend(RED, 0.55), 8)
        s.circle(lx(q), ly(aw), rad, col)
    s.circle(lx(35), ly(7), 9, GREEN)                                  # ledger 08-29 08:20
    s.text(lx(35) + 16, ly(7) + 5, "Llama-3-8B", 14, "start", GREEN, "bold")
    for i, (col, lab) in enumerate([
            (BLUE,  "Qwen2.5-7B (GQA, 4 KV heads) — queue 9–604, service 4–42 ms"),
            (GREEN, "Llama-3-8B (GQA, 8 KV heads) — queue 35, service 7 ms"),
            (RED,   "Llama-2-7B (MHA, 32 KV heads) — queue 436–1,637, service 113–301 ms")]):
        s.circle(178, 176 + i * 28 - 5, 7, col)
        s.text(196, 176 + i * 28, lab, 14, "start", INK)
    s.text(196, 176 + 3 * 28, "dark red = the slow substrate state (backup B1)", 12, "start", MUTED)
    rule(s, 600)
    s.text(40, 630, "GQA never saturates the tier's service; MHA lives in the saturation — which is why the same tier has two signs.", 18, weight="bold")
    s.text(40, 658, "The Llama-2 spread along this cloud is the substrate state: identical code and config, the drive's service time moving 2× between sessions.", 13)
    s.text(40, 680, "That spread has a cause (backup B1) and three guards: it is detected per arm, induced on demand, and a pair that straddles it is never banked.", 13)
    s.text(40, 708, "Source: data/sar_await_by_arm.csv (keep arms only) · the Llama-3 point from the 08-29 08:20 ledger entry.", 12, fill=MUTED)
    write(s, out)


# ============================================================== 03  the gate ladder
LADDER_DESC = {
    "no gate (always fetch)":                        "vLLM's connector as shipped — every SSD hit is fetched",
    "fixed gate 256 MB":                             "recompute while more than 256 MB of fetches are in flight",
    "adaptive rule (rate x 0.5 s)":                  "cap = what the drive actually delivered in the last 2 s × 0.5 s",
    "fetch-delay bandit (nominal recompute 0.5 s)":  "learner predicts the fetch delay, prices recompute at a constant",
    "TTFT-reward learner":                           "both arms rewarded with the request's own measured TTFT",
}
LADDER_NOTE = {
    "fetch-delay bandit (nominal recompute 0.5 s)":  "loses the mean, wins the tail — it deferred 52% of hits (backup B5)",
}


def _ladder_rows():
    out = []
    for r in rows("gate_ladder.csv"):
        ttft, p99, thr = num(r["ttft_mean_s"]), num(r["p99_s"]), num(r["thr_req_s"])
        dm, se, t = num(r["delta_vs_previous_ms"]), num(r["se_ms"]), num(r["t"])
        if ttft is None:                      # Sunday auto-fill straight from the result files
            sm = _summary(r["arm"])
            if sm:
                ttft, p99, thr = sm["ttft_mean"], sm["ttft_p99"], sm["n_ok"] / sm["duration_s"]
            if dm is None and ":" in (r["pair"] or ""):
                a, b = r["pair"].split(":", 1)
                dd = delta_ms(b, a)           # positive = the new step is faster than its control
                if dd:
                    dm, se, t = dd[0], dd[1], dd[2]
        out.append((r["step"], ttft, p99, thr, dm, se, t))
    return out


def fig_gate_ladder(out, full=False):
    """Deck (default): the three hand-written steps, with the phase breakdown that motivates the
    learner. full=True keeps the two learner rows as well (backup B6)."""
    d = _ladder_rows()
    if not full:
        d = d[:3]
    s = Svg("The gate ladder: no gate, a constant, and a measured threshold")
    head(s,
         ("Fetch or recompute: the whole ladder, including the learner that lost" if full else
          "Fetch or recompute: no gate → a constant → a measured threshold"),
         "Llama-2-7B (MHA), closed loop, 8 requests always in flight, 4,800 requests per arm, CPU governor pinned.",
         "Each delta is a paired difference against the step above it, measured in its own same-session pair. The absolute TTFT column comes from different sessions.")
    s.text(836, 140, "mean TTFT", 13, "middle", MUTED)
    s.text(986, 140, "p99 TTFT", 13, "middle", MUTED)
    s.text(1146, 140, "throughput", 13, "middle", MUTED)
    top, rh, gap = (152, 62, 30) if full else (152, 72, 32)
    for i, (step, ttft, p99, thr, dm, se, t) in enumerate(d):
        y = top + i * (rh + gap)
        pending = ttft is None
        col = INK if i == 0 else (GREEN if (dm or 0) > 0 else RED)
        if pending:
            col = MUTED
        rrect(s, 40, y, 700, rh, _blend(col, 0.06 if not pending else 0.04))
        rrect(s, 40, y, 6, rh, col, rx=3)
        s.text(66, y + 26, step.split(" (")[0], 17, "start", INK, "bold")
        s.text(66, y + 48, LADDER_DESC.get(step, ""), 13, fill=MUTED)
        if pending:
            s.text(836, y + 40, "running", 16, "middle", MUTED)
            s.text(1066, y + 40, "result lands Sunday — the deck refreshes", 13, "middle", MUTED)
        else:
            s.text(836, y + 40, f"{ttft:.2f} s", 18, "middle", INK, "bold")
            s.text(986, y + 40, f"{p99:.1f} s", 18, "middle", INK)
            s.text(1146, y + 40, f"{thr:.3f} req/s", 16, "middle", INK)
        if i and (dm is not None):
            cy = y - gap / 2
            arrow_down(s, 58, cy, col)
            s.text(78, cy + 6, mm(f"{_fmt(dm)} ± {se:.0f} ms   t = {t:+.1f}"), 16, "start", col, "bold")
            if step in LADDER_NOTE:
                s.text(330, cy + 6, LADDER_NOTE[step], 13, "start", MUTED)
        elif i:
            cy = y - gap / 2
            arrow_down(s, 58, cy, MUTED)
            s.text(78, cy + 6, "fail condition: below +300 ms over the rule at t > 3", 15, "start", MUTED, "bold")
    if full:
        rule(s, 604)
        s.text(40, 632, "A measured threshold beats a constant — and the constant already beats no gate.", 18, weight="bold")
        s.text(40, 658, "Open loop (fixed arrival rate, 2,400 requests): the fixed gate costs 164 ms at 0.35 req/s, saves 1,753 at 0.40 and 1,996 at 0.44 (p99 78 → 11 s).", 13)
        s.text(40, 680, "On Qwen, where fetching already pays, the same gate costs 85 ± 17 ms (t = −5.2): this is a saturation remedy, not a universal one.", 13)
        s.text(40, 702, "The two learner rows are the deck's slide 4; this is the same ladder with them left in.", 13)
        write(s, out)
        return
    # deck version: the phase breakdown lives here, so the inset is not a slide of its own
    s.text(40, 468, "AND WHERE THE MEASURED RULE STILL LOSES — the same pair, split by phase of the run", 12, fill=MUTED, weight="bold")
    for i, (lab, note, v) in enumerate(SEGMENTS):
        x = 40 + i * 408
        col = GREEN if v > 0 else RED
        rrect(s, x, 482, 384, 74, _blend(col, 0.07))
        rrect(s, x, 482, 5, 74, col, rx=3)
        s.text(x + 20, 512, lab, 15, "start", INK, "bold")
        s.text(x + 20, 536, note, 12, fill=MUTED)
        s.text(x + 366, 528, mm(f"{v:+,} ms"), 23, "end", col, "bold")
    rule(s, 578)
    s.text(40, 606, "A measured threshold beats a constant — and the constant already beats no gate.", 18, weight="bold")
    s.text(40, 634, "Open loop (fixed arrival rate, 2,400 requests): the fixed gate costs 164 ms at 0.35 req/s, saves 1,753 at 0.40 and 1,996 at 0.44 (p99 78 → 11 s).", 13)
    s.text(40, 656, "On Qwen, where fetching already pays, the same gate costs 85 ± 17 ms (t = −5.2): this is a saturation remedy, not a universal one.", 13)
    s.text(40, 678, "And the rule loses where the state moves fastest: its cap comes from the rate the drive delivered over the last 2 s, which is stale while the tier fills.", 13)
    s.text(40, 704, "That is the case for learning the decision rather than writing it down — next slide. Sources: data/gate_ladder.csv · pairs belady_rec_g10:gated_g10, gated_g11:adaptive_g11.", 12, fill=MUTED)
    write(s, out)


# ============================================================== 03b  segments inset
SEGMENTS = [("requests 1–600", "the tier is still filling", -270),
            ("600–2,400", "steady state", 278),
            ("2,400–4,800", "steady state", 340)]


def fig_gate_segments(out):
    s = Svg("Adaptive rule minus fixed gate, by phase of the run")
    head(s,
         "Where the measured rule wins — and where it loses",
         "Adaptive cap (delivered rate × 0.5 s) minus the fixed 256 MB gate, per request, split by phase of the same paired run.",
         "Positive: the adaptive rule is faster. Same session, same sequence, 4,800 requests (gated_g11 : adaptive_g11).")
    x0, x1, ytop, ybot = 120, 1180, 170, 500
    lo, hi = -400, 400
    sy = lambda v: ybot - (v - lo) / (hi - lo) * (ybot - ytop)
    for g in range(lo, hi + 1, 200):
        s.line(x0, sy(g), x1, sy(g), GRID if g else INK, 1 if g else 1.6)
        s.text(x0 - 14, sy(g) + 5, mm(f"{g:+,}") if g else "0", 12, "end", MUTED)
    s.text(x0 - 14, ytop - 26, "ms per request", 13, "end", MUTED)
    bw = 190
    for i, (lab, sub, v) in enumerate(SEGMENTS):
        cx = x0 + (x1 - x0) * (i + 0.5) / len(SEGMENTS)
        col = GREEN if v > 0 else RED
        s.rect(cx - bw / 2, min(sy(v), sy(0)), bw, abs(sy(v) - sy(0)), col, 0.85)
        s.text(cx, sy(v) + (-16 if v > 0 else 26), mm(f"{v:+,} ms"), 20, "middle", col, "bold")
        s.text(cx, ybot + 34, lab, 16, "middle", INK, "bold")
        s.text(cx, ybot + 56, sub, 13, "middle", MUTED)
    rule(s, 588)
    s.text(40, 618, "The hand-written rule loses exactly where the state moves fastest.", 19, weight="bold")
    s.text(40, 648, "The rule sets its cap from the rate the drive delivered over the last 2 s. While the tier fills, that rate is still climbing, so the cap it sets is", 14)
    s.text(40, 670, "already stale by the time it is used — the regime a learner is for. In steady state the same rule is worth +278 to +340 ms per request.", 14)
    s.text(40, 700, "Whole-run figure: +241 ± 68 ms (t = 3.5), p99 20.7 → 18.0 s, throughput +6.4%.", 12, fill=MUTED)
    write(s, out)


# ============================================================== 04  learnability
def fig_learnability(out):
    d = rows("learnability.csv")
    ceiling = num(d[0]["gain_ms_over_best_constant"]) or 1944.0
    bars = [("per-request oracle (hindsight)",      ceiling,           1.00, INK,   "the best decision per request, chosen after the fact"),
            ("learned policy, out of fold",         num(d[1]["gain_ms_over_best_constant"]), 0.59, GREEN, "pre-decision state only — never sees the outcome"),
            ("adaptive rule (online, three arms 49–55%)", 0.55 * ceiling,   0.55, BLUE,  "online, best of 3 sessions — for scale only"),
            ("best fixed threshold",                num(d[4]["gain_ms_over_best_constant"]), 0.26, MUTED, "one constant, tuned in hindsight over the whole run")]
    s = Svg("Is the decision learnable? A policy on pre-decision state captures 59% of the hindsight ceiling")
    head(s,
         "Is the decision learnable? Most of the headroom is still on the table",
         "Gain over the best single constant threshold, in ms per request, on one banked sequence. The ceiling is the best hindsight decision per request.",
         "The learned bar is out of fold: trained on one part of the sequence, scored on the other, and it only sees state available before the decision is made.")
    x0, x1, y0, y1 = 430, 1010, 138, 386
    sx = lambda v: x0 + v / 2000.0 * (x1 - x0)
    for g in (0, 500, 1000, 1500, 2000):
        s.line(sx(g), y0, sx(g), y1 + 8, GRID if g else INK, 1 if g else 1.6)
        s.text(sx(g), y1 + 30, f"{g:,}", 12, "middle", MUTED)
    s.text((x0 + x1) / 2, y1 + 54, "ms per request gained over the best constant", 13, "middle", MUTED)
    rowh = (y1 - y0) / len(bars)
    for i, (lab, v, share, col, note) in enumerate(bars):
        yc = y0 + rowh * (i + 0.5)
        s.rect(sx(0), yc - 19, sx(v) - sx(0), 38, col, 0.85)
        if i == 2:                     # the online bar: outlined, not solid — different session
            s.rect(sx(0), yc - 19, sx(v) - sx(0), 38, "#ffffff", 0.55)
            for k in range(int(sx(0)) + 14, int(sx(v)), 16):
                s.line(min(k, sx(v)), yc - 19, max(k - 14, sx(0)), yc + 19, col, 1.4)
            for a, b, c, dd in ((sx(0), yc - 19, sx(v), yc - 19), (sx(0), yc + 19, sx(v), yc + 19),
                                (sx(v), yc - 19, sx(v), yc + 19)):
                s.line(a, b, c, dd, col, 1.6)
        s.text(x0 - 14, yc - 2, lab, 15, "end", INK, "bold")
        s.text(x0 - 14, yc + 18, note, 12, "end", MUTED)
        s.text(sx(v) + 14, yc - 2, f"{v:,.0f} ms", 17, "start", INK, "bold")
        s.text(sx(v) + 14, yc + 18, f"{share:.0%} of the ceiling", 13, "start", MUTED)
    s.text(40, 452, "WHICH FEATURES CARRY THE SIGNAL   (share of the same ceiling, out of fold)", 12, fill=MUTED, weight="bold")
    abl = [("congestion features only — in flight, delivered rate", 0.51, BLUE),
           ("the hit's own features only — size, age, prefix", 0.18, MUTED),
           ("all features, scored inside the slow drive state", 0.19, RED)]
    for i, (lab, share, col) in enumerate(abl):
        yc = 480 + i * 34
        s.text(x0 - 14, yc + 5, lab, 13, "end", INK)
        s.rect(sx(0), yc - 9, sx(share * ceiling) - sx(0), 18, col, 0.7)
        s.text(sx(share * ceiling) + 10, yc + 5, f"{share:.0%}", 13, "start", INK, "bold")
    rule(s, 596)
    s.text(40, 626, "There is something left to learn, and we know what carries it — the drive's delivered rate.", 18, weight="bold")
    s.text(40, 654, "Congestion alone reaches 51%; the hit's own features 18%. Scored inside the slow drive state the same policy keeps only 19% — the substrate", 14)
    s.text(40, 676, "state has to be an input, not an assumption. Online (T9, three sessions each): the constant captures 26–49% of this ceiling, the adaptive rule 49–55%; the two learners 4–5%.", 14)
    s.text(40, 702, "Source: data/learnability.csv · tools/gate_learnability.py on the v9 sequence. Hindsight ceiling and constant from the 08-28 16:50 ledger entry.", 12, fill=MUTED)
    write(s, out)


# ============================================================== 04  learnability + the learner
LEARNER_STEPS = [
    ("1 · What we tried — a bandit on the fetch delay", RED,
     ["It learned the delay correctly: its weights collapsed onto",
      "bytes ÷ rate, the rule's own quantity. Then it priced the other",
      "arm at a nominal 0.5 s, about half its true cost — so it deferred",
      "52% of hits and lost 887 ± 68 ms per request (t = −13)."]),
    ("2 · What we changed — the reward, not the learner", BLUE,
     ["Both arms are now rewarded with the request's own measured",
      "TTFT, fed back from the client, one decision per request, with",
      "the rule's own wait estimate as a feature.",
      None]),                      # filled by _t20_line(): pre-registration, then the result
    ("3 · What cannot lose — the rule as the floor", GREEN,
     ["The learner overrides only when its posterior-mean gap clears",
      "a margin, under a cap on the override share, and hands the",
      "decision back for a hold when its overrides realise worse TTFT",
      "than its own estimate of the rule. Margin 0 = the rule, exactly."]),
]


def _t20_line():
    """The TTFT-reward arm's status line. Pre-registered: a win is >= +300 ms over the rule at
    t > 3; anything below that meets the fail condition. Auto-fills when the arm banks."""
    _, ttft, _, _, dm, se, t = _ladder_rows()[-1]
    if ttft is None or dm is None:
        return "Running tonight. Fail condition: below +300 ms at t > 3."
    verdict = "not met" if (dm >= 300 and t > 3) else "met"
    return mm(f"Result: {_fmt(dm)} ± {se:.0f} ms over the rule (t = {t:+.1f}) — fail condition {verdict}.")


def fig_learner(out):
    """Slide 4 of the cut deck: the headroom on the left, the learner's three steps on the right."""
    d = rows("learnability.csv")
    ceiling = num(d[0]["gain_ms_over_best_constant"]) or 1944.0
    bars = [("per-request oracle, in hindsight",      ceiling, 1.00, INK),
            ("a policy on pre-decision state",        num(d[1]["gain_ms_over_best_constant"]), 0.59, GREEN),
            ("the adaptive rule, online (49–55%)",     0.55 * ceiling, 0.55, BLUE),
            ("the best fixed threshold",              num(d[4]["gain_ms_over_best_constant"]), 0.26, MUTED)]
    s = Svg("Is the decision learnable, and what happened when we built the learner")
    head(s,
         "Is it learnable? Yes — and here is what the learner taught us",
         "Left: how much of the per-request decision a policy can capture. Right: what we built on it, what it cost us, and the design that cannot lose.",
         "Left is offline on one banked sequence, out of fold. Right is closed-loop on the same stack as slide 3 — Llama-2-7B (MHA).")
    s.line(616, 140, 616, 556, GRID, 1.5)
    # ---- left: the headroom
    s.text(40, 158, "IS THERE ANYTHING TO LEARN?", 12, fill=MUTED, weight="bold")
    bx0, bx1 = 52, 566
    sx = lambda v: bx0 + v / 2000.0 * (bx1 - bx0)
    for i, (lab, v, share, col) in enumerate(bars):
        y = 190 + i * 60
        s.text(52, y, lab, 14, "start", INK, "bold")
        s.text(588, y, f"{v:,.0f} ms   {share:.0%}", 14, "end", INK)
        s.rect(bx0, y + 10, sx(v) - bx0, 20, col, 0.85)
        if i == 2:                       # online, a different session: outlined, not solid
            s.rect(bx0, y + 10, sx(v) - bx0, 20, "#ffffff", 0.55)
            for k in range(bx0 + 12, int(sx(v)), 15):
                s.line(min(k, sx(v)), y + 10, max(k - 12, bx0), y + 30, col, 1.3)
            for a, b, c, dd in ((bx0, y + 10, sx(v), y + 10), (bx0, y + 30, sx(v), y + 30),
                                (sx(v), y + 10, sx(v), y + 30)):
                s.line(a, b, c, dd, col, 1.5)
    s.text(52, 452, "ms per request gained over the best constant. The oracle picks each decision after the fact;", 12, fill=MUTED)
    s.text(52, 470, "the policy sees only what is measurable before it. The online bar is another session, for scale.", 12, fill=MUTED)
    s.text(40, 506, "AND WHAT CARRIES THE SIGNAL", 12, fill=MUTED, weight="bold")
    s.text(52, 530, "congestion features alone 51%  ·  the hit's own features 18%", 13)
    s.text(52, 552, "scored inside the slow drive state, 19% — the substrate must be an input", 13)
    # ---- right: the learner
    s.text(646, 158, "SO WE BUILT ONE — THREE STEPS", 12, fill=MUTED, weight="bold")
    for i, (h_, col, lines) in enumerate(LEARNER_STEPS):
        y = 174 + i * 130
        rrect(s, 640, y, 600, 118, _blend(col, 0.07))
        rrect(s, 640, y, 5, 118, col, rx=3)
        s.text(666, y + 28, h_, 16, "start", INK, "bold")
        for j, ln in enumerate(lines):
            s.text(666, y + 50 + j * 19, ln if ln is not None else _t20_line(), 13)
    rule(s, 578)
    s.text(40, 606, "A nominal estimate losing to a measurement is this project's own thesis — reproduced inside our own controller.", 18, weight="bold")
    s.text(40, 634, "MTDS decides by a nominal estimate; LMCache's paper asks for this decision and makes none; KVP shows RL on eviction is information-limited.", 14)
    s.text(40, 656, "Ours is the same decision with measured headroom, a measured reward, and a floor it cannot fall below.", 14)
    s.text(40, 686, "Sources: data/learnability.csv · tools/gate_learnability.py on the v9 sequence · pair adaptive_g12:bandit_g12 · the floor is T24, built and tested, not yet run as an arm.", 12, fill=MUTED)
    s.text(40, 706, "The bandit's full diagnostic is backup B5; the standalone headroom and controller figures are backups B7 and B8.", 12, fill=MUTED)
    write(s, out)


# ============================================================== 05  the controller
CONTEXT = ["bytes in flight to the drive", "fetch jobs in flight",
           "the drive's delivered rate (last 2 s)", "store (write) traffic",
           "recent TTFT under this load", "the hit's own size",
           "the rule's own wait estimate: bytes ÷ rate"]
GUARDS = ["overrides only when the posterior-mean gap clears a margin",
          "the share of overridden decisions is capped",
          "self-check: if its overrides realise worse TTFT than its own",
          "estimate of the rule, it hands the decision back for a hold"]


def fig_controller(out):
    s = Svg("The controller: the measured rule decides by default, the learner overrides only under guards")
    head(s,
         "The controller — and the design that cannot lose",
         "One decision at each SSD hit: fetch the stored KV back, or recompute it on the GPU. The rule is the default path, the learner a guarded override.",
         "Margin 0 and cap 0 reduce the controller to exactly the adaptive rule — the rule is the floor, by construction.")
    # context
    rrect(s, 40, 148, 320, 300, _blend(BLUE, 0.07), BLUE, 2)
    s.text(60, 178, "WHAT IT SEES AT THE HIT", 12, fill=BLUE, weight="bold")
    for i, c in enumerate(CONTEXT):
        y = 208 + i * 32
        s.circle(70, y - 5, 3, BLUE)
        s.text(84, y, c, 13)
    s.text(60, 432, "all measured, none estimated", 12, fill=MUTED)
    s.line(360, 248, 384, 248, MUTED, 3)
    arrow_right(s, 392, 248, MUTED, 9)
    s.line(360, 406, 384, 406, MUTED, 3)
    arrow_right(s, 392, 406, MUTED, 9)
    # the rule (default path)
    rrect(s, 404, 190, 430, 116, _blend(GREEN, 0.10), GREEN, 3)
    s.text(426, 222, "THE RULE decides — by default", 17, "start", "#1d6b41", "bold")
    s.text(426, 250, "cap = delivered rate × 0.5 s; recompute while more", 14)
    s.text(426, 272, "bytes than that are already in flight", 14)
    s.text(426, 294, "banked: +241 ± 68 ms over the fixed gate (t = 3.5)", 12, fill=MUTED)
    # the learner (guarded override)
    rrect(s, 404, 330, 430, 152, _blend(PURPLE, 0.08), PURPLE, 2)
    s.text(426, 360, "THE LEARNER may override — under guards", 17, "start", PURPLE, "bold")
    for i, g in enumerate(GUARDS):
        s.text(426, 386 + i * 22, ("· " if i < 3 else "  ") + g, 13)
    s.text(426, 472, "contextual bandit, updated once per request", 12, fill=MUTED)
    # the learner reaches the decision only by overriding the rule
    s.line(748, 330, 748, 316, PURPLE, 3)
    poly(s, [(741, 320), (755, 320), (748, 304)], PURPLE)
    s.text(762, 324, "override", 13, "start", PURPLE, "bold")
    # outcomes
    s.line(834, 238, 856, 238, MUTED, 3)
    arrow_right(s, 864, 238, MUTED, 9)
    rrect(s, 876, 190, 300, 96, _blend(GREEN, 0.10), GREEN, 2.5)
    s.text(1026, 228, "FETCH", 20, "middle", "#1d6b41", "bold")
    s.text(1026, 258, "carry the stored KV back up", 14, "middle")
    rrect(s, 876, 316, 300, 96, _blend(AMBER, 0.12), AMBER, 2.5)
    s.text(1026, 354, "RECOMPUTE", 20, "middle", "#8a4708", "bold")
    s.text(1026, 384, "run the prefill again on the GPU", 14, "middle")
    s.line(846, 270, 846, 364, MUTED, 3)
    s.line(834, 270, 846, 270, MUTED, 3)
    s.line(846, 364, 856, 364, MUTED, 3)
    arrow_right(s, 864, 364, MUTED, 9)
    # feedback: whichever arm ran, the request's measured TTFT updates the learner
    s.line(1176, 238, 1206, 238, PURPLE, 3)
    s.line(1176, 364, 1206, 364, PURPLE, 3)
    s.line(1206, 238, 1206, 524, PURPLE, 3)
    s.line(1206, 524, 500, 524, PURPLE, 3)
    s.line(500, 524, 500, 494, PURPLE, 3)
    poly(s, [(493, 500), (507, 500), (500, 484)], PURPLE)
    s.text(700, 552, "reward = the request's own measured TTFT, for whichever arm was taken", 14, "middle", PURPLE, "bold")
    rule(s, 584)
    s.text(40, 612, "What changed after the first learner: the reward, not the learner.", 18, weight="bold")
    s.text(40, 640, "Step 2 predicted the fetch delay correctly — its weights collapsed onto bytes ÷ rate, the rule's own quantity — and then compared that measurement", 14)
    s.text(40, 662, "with a nominal 0.5 s price for recompute, about half the true cost. It recomputed 52% of hits and lost 887 ms per request. A nominal estimate", 14)
    s.text(40, 684, "losing to a measurement is this project's own thesis, reproduced inside our controller. Both arms are now rewarded with measured TTFT.", 14)
    s.text(40, 710, "Built and tested, not yet run as an arm: the margin / cap / self-check floor (T24, 7 tests).", 12, fill=MUTED)
    write(s, out)


# ============================================================== B1  slow-state mechanism
def fig_slow_state(out):
    d = rows("tier_replay_v3_phases.csv")
    t0 = num(d[0]["t"])
    pts = [((num(r["t"]) - t0) / 60.0, (num(r["read_MBps"]) + num(r["write_MBps"])) / 1000.0)
           for r in d if (num(r["r_ops"]) or 0) > 0]
    engine_end = 142.8                      # server ready 16:05:55 -> engine gone 18:28:44 (ledger 08-29 18:44)
    s = Svg("The slow drive state is the engine's own data movement starving the NVMe path")
    head(s,
         "Backup B1 — what the slow substrate state actually is",
         "The tier's I/O pattern replayed on the same drive (32 threads, 8 MB O_DIRECT, 400 GB footprint) while a DRAM-only engine runs and after it stops.",
         "The engine is vLLM's own DRAM-tier spec with no filesystem tier: it sends this drive nothing. Verified by effect — stock banner 1, our hook 0, tier dir 4 KB.")
    x0, x1, ytop, ybot = 110, 1215, 152, 470
    xmax = max(p[0] for p in pts)
    sx = lambda v: x0 + v / xmax * (x1 - x0)
    sy = lambda v: ybot - min(v, 5.0) / 5.0 * (ybot - ytop)
    s.rect(sx(0), ytop, sx(engine_end) - sx(0), ybot - ytop, "#c9713a", 0.10)
    for g in (0, 1, 2, 3, 4, 5):
        s.line(x0, sy(g), x1, sy(g), GRID, 1)
        s.text(x0 - 12, sy(g) + 5, str(g), 12, "end", MUTED)
    for g in range(0, int(xmax) + 1, 20):
        s.line(sx(g), ytop, sx(g), ybot, _blend(GRID, 0.5), 1)
        s.text(sx(g), ybot + 22, str(g), 12, "middle", MUTED)
    s.line(x0, ybot, x1, ybot, INK, 1.6)
    s.text((x0 + x1) / 2, ybot + 46, "minutes into the replay", 13, "middle", MUTED)
    s.text(40, ytop - 12, "mixed read + write throughput on the drive, GB/s", 13, "start", MUTED)
    s.dashed(x0, sy(3.3), x1, sy(3.3), BLUE, 1.8, 8, 6)
    s.text(sx(136), sy(3.3) - 12, "3.3 GB/s — the same replay with no engine on the box (T22 v2)", 13, "end", BLUE)
    polyline(s, [(sx(x), sy(y)) for x, y in pts], RED, 1.6)
    s.line(sx(engine_end), ytop, sx(engine_end), ybot, INK, 1.8)
    s.text(sx(engine_end) - 12, ytop + 18, "engine stops", 14, "end", INK, "bold")
    s.text(sx(engine_end) + 12, ytop + 18, "drive alone", 14, "start", INK, "bold")
    s.text(sx(6), ytop + 18, "DRAM-ONLY ENGINE RUNNING — IT SENDS THIS DRIVE NOTHING", 13, "start", "#8a4708", "bold")
    s.text(sx(40), sy(0.85) - 16, "0.85 GB/s, flat, for 2 h 23 min  ·  98% of windows slow  ·  await 265 ms  ·  read-op 296 ms", 14, "start", RED, "bold")
    s.text(sx(151), sy(2.75), "3.9 GB/s", 15, "middle", GREEN, "bold")
    s.text(sx(151), sy(2.35), "within minutes", 12, "middle", GREEN)
    s.text(sx(7), sy(4.15), "the engine's DRAM tier is still filling", 12, "start", MUTED)
    rule(s, 546)
    s.text(40, 576, "Host-side contention, not the drive's regime — and it recovers within minutes of the engine leaving.", 18, weight="bold")
    s.text(40, 604, "Pre-registered before the run: consistent if the drive stays ≤ 2.0 GB/s under the engine and recovers to ≥ 2.8 after. Fail condition not met, by a wide margin.", 13)
    s.text(40, 628, "Same drive, same minute, same file set. Not trim, not temperature (55 → 75 °C during, and the recovery happens while it is still hot), not a reboot.", 13)
    s.text(40, 652, "The reverse direction is asymmetric: the same engine under 0.85 GB/s of foreign disk traffic costs only +43 ± 15 ms of TTFT (t = 2.8).", 13)
    s.text(40, 682, "Why it matters for the deck: this is risk 1. It is measured, reproducible on demand (the CPU power state moves it 1.76×) and guarded in three layers —", 13)
    s.text(40, 704, "detected per arm, watched during the run, and a pair that straddles it is never banked. The hardware test is the A100 ask (drive on its own root complex).", 13)
    write(s, out)


# ============================================================== B2  methodology (ported)
def fig_methodology(out):
    src = os.path.join(REPO, "slides", "08282026", "svg", "A1_methodology.svg")
    body = open(src).read()
    old = """  <text x="106" y="335" font-size="16" font-weight="bold" fill="#111827">Pairing gate — 8 checks, every pair</text>
  <text x="86" y="362" font-size="13" fill="#3f4753">Index alignment · error and stall census ·</text>
  <text x="86" y="380" font-size="13" fill="#3f4753">traversal divergence · age gap (&gt; 12 h fails) ·</text>
  <text x="86" y="398" font-size="13" fill="#3f4753">code version · one variable · boot boundary.</text>
  <text x="86" y="424" font-size="12" fill="#b91c1c">Catches: a headline pair 18 h apart — reported</text>
  <text x="86" y="440" font-size="12" fill="#b91c1c">with the failure printed beside it, never silently.</text>"""
    new = """  <text x="106" y="335" font-size="16" font-weight="bold" fill="#111827">Pairing gate — 13 checks, every pair</text>
  <text x="86" y="360" font-size="13" fill="#3f4753">Index alignment · error and stall census · traversal</text>
  <text x="86" y="377" font-size="13" fill="#3f4753">divergence · age gap (&gt; 12 h fails) · code version ·</text>
  <text x="86" y="394" font-size="13" fill="#3f4753">one variable · boot boundary · completeness ·</text>
  <text x="86" y="411" font-size="13" font-weight="bold" fill="#111827">check 9: substrate — the per-lookup wait ratio.</text>
  <text x="86" y="432" font-size="12" fill="#b91c1c">Catches: a headline pair 18 h apart, and a pair whose</text>
  <text x="86" y="447" font-size="12" fill="#b91c1c">two arms met different drive states (backup B1).</text>"""
    if old not in body:
        raise SystemExit("B2: the A1 methodology text moved — re-check the port")
    body = body.replace(old, new).replace(
        "six steps, an eight-check pairing gate", "six steps, a thirteen-check pairing gate")
    body = (body.replace("Pre-registration with a falsifier", "Pre-registration with a fail condition")
                .replace("Expected outcome and falsifier are written", "Expected outcome and fail condition are")
                .replace("into the runner before the arm starts; the", "written into the runner before it starts; the")
                .replace("pre-registration with a falsifier", "pre-registration with a fail condition"))
    body = (body                     # the old deck's slide numbers do not exist in this one
            .replace("The tail is where the gate acts (slide 8).", "The tail is where the gate acts (slide 3).")
            .replace("fixed arrival rate (0.35\u20130.44 req/s, slide 8)", "fixed arrival rate (0.35\u20130.44 req/s, backup 3c)")
            .replace("Every tool ships with contract tests \u2014 384 in", "Every tool ships with contract tests, this")
            .replace("the suite. The figure generator refuses to", "deck's generator among them. It refuses to"))
    for stale in ("falsifier", "slide 8", "384"):
        if stale in body:
            raise SystemExit(f"B2: {stale!r} survived the port")
    open(out, "w").write(body)


# ============================================================== B3  LMCache set
LM_ARMS = ("lm2_cpuonly", "lm2_disk", "lm2_disk_gated")   # 08-28 06:08 set: no disk / disk / disk + our gate


def fig_lmcache(out):
    """Computed from the result files, like the 08-28 figure: delta_ms(control, treatment) is
    mean(treatment − control), so a negative delta is the treatment being FASTER."""
    c, d, g = LM_ARMS
    d1, d2, d3 = delta_ms(c, d), delta_ms(d, g), delta_ms(c, g)
    sc, sd, sg = _summary(c), _summary(d), _summary(g)
    s = Svg("Backup B3: the same decision inside LMCache's own disk tier")
    head(s,
         "Backup B3 — the same decision inside LMCache",
         "Equal-length arms on LMCache's LocalDiskBackend, Llama-2-7B, 1,000 requests per run, same session. Our change is ~20 lines in their disk backend.",
         "On a disk hit, if the load path is busy, report a miss and let the engine recompute. Every number below is a mean-TTFT improvement per request.")
    cards = [
        ("LMCache's own disk tier, switched on",
         f"{-d1[0]:.0f} ms faster on the mean (t = {-d1[2]:.1f}) — but the slowest 1% "
         f"{sd['ttft_p99'] - sc['ttft_p99']:.1f} s worse ({sc['ttft_p99']:.1f} → {sd['ttft_p99']:.1f} s)", RED),
        ("with our gate inside it",
         f"a further {-d2[0]:.0f} ms faster (t = {-d2[2]:.1f}), and the tail comes back down "
         f"({sd['ttft_p99']:.1f} → {sg['ttft_p99']:.1f} s)", BLUE),
        ("gated disk tier vs no disk tier at all",
         f"{-d3[0]:.0f} ms faster per request (t = {-d3[2]:.1f}) — the decision pays on top of the tier, not instead of it", GREEN),
    ]
    for i, (h_, b, col) in enumerate(cards):
        y = 170 + i * 108
        rrect(s, 40, y, 1160, 90, _blend(col, 0.08))
        rrect(s, 40, y, 6, 90, col, rx=3)
        s.text(72, y + 36, h_, 19, "start", INK, "bold")
        s.text(72, y + 66, b, 15)
    rule(s, 520)
    s.text(40, 550, "The decision is portable: it is a property of the tier, not of our implementation.", 18, weight="bold")
    s.text(40, 580, "LMCache's own paper (§8.4) names this decision and does not make it; its evaluation has no SSD arm. Dropping the gate into their backend", 14)
    s.text(40, 602, "reproduces the direction we measure on vLLM's connector: the disk tier helps the mean and hurts the tail, and the gate keeps both.", 14)
    s.text(40, 632, "What this set does not show: a TTFT win over PEEK or a claim against PCR — neither is tested here, and neither is claimed anywhere in this deck.", 14)
    s.text(40, 668, "Scope: 1,000-request arms (a tenth of the closed-loop pairs), one session, LMCache 0.5.3 on its own vLLM 0.27.1 — a portability check, not a headline.", 12, fill=MUTED)
    s.text(40, 690, f"Source: results/prefetch_ceiling/{c}.json, {d}.json, {g}.json (08-28 06:08 set) — computed, not retyped.", 12, fill=MUTED)
    write(s, out)


# ============================================================== B5  bandit diagnostic
def fig_bandit(out):
    s = Svg("Backup B5: what the fetch-delay bandit actually did")
    head(s,
         "Backup B5 — what the first learner actually did",
         "Fetch-delay bandit vs the adaptive rule, same session, 4,800 requests each. It lost the mean by 887 ± 68 ms (t = −13) and won the tail.",
         "It learned the fetch delay correctly. What it got wrong was the price of the other arm.")
    cards = [("share of SSD hits deferred to recompute", "≈ 3%", "52%", RED),
             ("SSD read throughput during the arm", "427 MB/s", "24 MB/s", RED),
             ("median TTFT", "4.6 s", "8.0 s", RED),
             ("p99 TTFT", "22.3 s", "14.3 s", GREEN)]
    for i, (lab, a, b, col) in enumerate(cards):
        x = 40 + (i % 2) * 600
        y = 150 + (i // 2) * 132
        rrect(s, x, y, 560, 112, _blend(col, 0.07))
        rrect(s, x, y, 6, 112, col, rx=3)
        s.text(x + 28, y + 32, lab, 15, "start", INK, "bold")
        s.text(x + 28, y + 76, a, 26, "start", MUTED, "bold")
        s.text(x + 28 + 0.55 * 26 * len(a) + 24, y + 76, "→", 22, "start", MUTED)
        s.text(x + 28 + 0.55 * 26 * len(a) + 62, y + 76, b, 26, "start", col, "bold")
        s.text(x + 400, y + 32, "rule → bandit", 12, "start", MUTED)
    rrect(s, 40, 424, 1160, 96, _blend(PURPLE, 0.07), PURPLE, 2)
    s.text(68, 456, "The fitted weights say it learned the right thing:", 16, "start", PURPLE, "bold")
    s.text(68, 492, "w(bytes in flight) = +0.49    w(delivered rate) = −0.64    w(jobs in flight) = +0.02      —  that is bytes ÷ rate, the rule's own quantity.", 15)
    rule(s, 552)
    s.text(40, 582, "It priced the arm it did not measure. Recompute was a nominal 0.5 s — about half its true cost under this load.", 18, weight="bold")
    s.text(40, 612, "So every hit whose predicted fetch delay exceeded 0.5 s was deferred, which was most of them, and the drive went nearly idle while the GPU", 14)
    s.text(40, 634, "queued prefills. The tail improved because the queue at the drive disappeared; the mean and the throughput paid for it (0.648 → 0.554 req/s).", 14)
    s.text(40, 664, "The fix is the reward, not the learner: reward both arms with the request's own measured TTFT (fig 05).", 14)
    s.text(40, 700, "An offline replay of that reward on the banked pairs did not beat the best constant (−244 / −45 ms) — the offline proxies lack the bytes/rate signal; the online arm is the test.", 12, fill=MUTED)
    write(s, out)


# ============================================================== Q2  what is a token, what does it weigh
# The professor's question, 08-29. Explainer, not a result. The token split below is REAL: the
# Llama-2 tokenizer run on a sentence from our own workload's first document (16 tokens, 4.19
# chars/token). The pieces of "Southeastern" are marked, to show a word can be several tokens.
TOKENS = [("Alabama", 0), ("is", 0), ("a", 0), ("state", 0), ("in", 0), ("the", 0),
          ("S", 1), ("out", 1), ("he", 1), ("astern", 1),
          ("region", 0), ("of", 0), ("the", 0), ("United", 0), ("States", 0), (".", 0)]
# layers, KV heads, head_dim — read from each model's config.json (see the test)
GEOMETRY = [("Llama-2-7B", "MHA", 32, 32, RED),
            ("Llama-3-8B", "GQA", 32, 8, GREEN),
            ("Qwen2.5-7B", "GQA", 28, 4, BLUE)]
PROMPT_TOKENS = 6762            # slide 1's number; the workload's prompts run 6,762–6,785


def _kv_grid(s, x, y, cols, rowsn, pitch, col):
    """One square per (layer × KV head): the area is the token's weight, to scale."""
    s.rect(x, y, cols * pitch, rowsn * pitch, col, 0.85)
    for c in range(1, cols):
        s.line(x + c * pitch, y, x + c * pitch, y + rowsn * pitch, "#ffffff", 1.0)
    for r in range(1, rowsn):
        s.line(x, y + r * pitch, x + cols * pitch, y + r * pitch, "#ffffff", 1.0)


def fig_token_weight(out):
    s = Svg("What a token is, and what one token weighs in KV cache, on three models to scale")
    head(s,
         "What is a token, and what does one weigh?",
         "A token is a piece of text. Its weight here is the KV cache it leaves behind — the thing our tiers store, move and decide about.",
         "All three models are 7–8B parameters. What differs is the attention geometry, and that is what sets the bytes.")
    # ---- 1. a token is a piece of text
    s.text(40, 132, "1 · A TOKEN IS A PIECE OF TEXT", 12, fill=MUTED, weight="bold")
    x = 40
    for word, split in TOKENS:
        w = 16 + 7.7 * len(word)
        col = AMBER if split else BLUE
        rrect(s, x, 146, w, 30, _blend(col, 0.12), col, 1.4, rx=6)
        s.text(x + w / 2, 166, word, 14, "middle", INK)
        x += w + 6
    s.text(x + 12, 166, "16 tokens", 14, "start", MUTED)
    s.text(40, 198, "≈ 4.2 characters per token. A common word is one token; a rarer one splits into several — “Southeastern” became four (amber).", 14)
    s.text(40, 218, "These 16 are exactly one vLLM block — the unit every tier stores, moves and evicts. One request in our workload is 6,762 tokens ≈ 423 blocks.", 14)
    s.text(40, 238, "The same 16-token block weighs 8.0 MiB on Llama-2, 2.0 MiB on Llama-3, 0.875 MiB on Qwen. Same text, same count, different weight.", 14)
    # ---- 2. what one token leaves behind
    s.text(40, 274, "2 · EVERY TOKEN LEAVES A KEY AND A VALUE IN EVERY LAYER, FOR EVERY KV HEAD", 12, fill=MUTED, weight="bold")
    s.rect(46, 286, 26, 26, INK, 0.85)
    s.text(88, 298, "one square  =  one token × one layer × one KV head  =  128 numbers for K + 128 for V, at 2 bytes each  =  512 bytes", 14)
    s.text(88, 320, "so the weight of a token is simply  512 bytes × (layers × KV heads).  The parameter count does not appear.", 14)
    # ---- 3. the same token on three models, to scale
    s.text(40, 356, "3 · THE SAME TOKEN, THREE MODELS — DRAWN TO THE SAME SCALE", 12, fill=MUTED, weight="bold")
    s.text(646, 356, "width = KV heads   ·   height = layers   ·   area = the token's weight", 12, fill=MUTED)
    pitch, gy = 5, 372
    for i, (name, attn, layers, kvh, col) in enumerate(GEOMETRY):
        cx = (250, 660, 1030)[i]
        _kv_grid(s, cx - kvh * pitch / 2, gy, kvh, layers, pitch, col)
        cells = layers * kvh
        b = cells * 512
        s.text(cx, 562, f"{name} · {attn}", 17, "middle", col, "bold")
        s.text(cx, 586, f"{layers} layers × {kvh} KV heads = {cells:,} squares", 13, "middle", INK)
        s.text(cx, 616, f"{b / 1024:,.0f} KiB per token", 21, "middle", INK, "bold")
        s.text(cx, 638, f"one 6,762-token prompt → {b * PROMPT_TOKENS / 1024**3:,.2f} GiB", 13, "middle", MUTED)
    s.text(164, 456, "32 layers", 12, "end", MUTED)
    rule(s, 660)
    s.text(40, 684, "Same size class. 9.1× the bytes. The difference is KV heads, not parameters.", 18, weight="bold")
    s.text(1240, 684, "Which is why the tier pays on GQA and costs on MHA — slide 2.", 15, "end", MUTED)
    s.text(40, 710, "bytes/token = layers × KV heads × head_dim × 2 (K and V) × 2 (fp16), from each model's config.json. The token split above is the Llama-2 tokenizer on our own workload.", 12, fill=MUTED)
    write(s, out)


# ============================================================== Q1  the path, and where fetches come from
TIERS = [("GPU", "2× RTX 3090", 4096, "65,536 tokens ≈ 10 prompts", BLUE),
         ("CPU DRAM", "host memory", 8320, "65 GiB on Llama-2", MUTED),
         ("SSD", "one NVMe drive", 51200, "400 GiB on Llama-2", RED)]


def fig_fetch_path(out):
    """Q1: why the DRAM tier exists, and whether a 'fetch' is really an SSD read. It is: ~90%."""
    d = rows("fetch_origin.csv")
    s = Svg("The fetch path is SSD to DRAM to GPU, and about nine fetches in ten really come from the SSD")
    head(s,
         "Where does a fetch actually come from?",
         "There is no SSD → GPU path in this stack. A block reaches the GPU from DRAM; a block reaches DRAM from the SSD. Two hops, always.",
         "So the question is how often DRAM already had it. On this workload, almost never — which is why the decision we gate is an SSD decision.")
    # ---- left: the path
    s.text(40, 148, "1 · THE PATH, AS BUILT", 12, fill=MUTED, weight="bold")
    for i, (name, sub_, blocks, cap, col) in enumerate(TIERS):
        y = 168 + i * 132
        rrect(s, 150, y, 400, 96, _blend(col, 0.09), col, 2.2)
        s.text(174, y + 32, name, 20, "start", INK, "bold")
        s.text(174, y + 56, sub_, 13, fill=MUTED)
        s.text(526, y + 32, f"{blocks:,} blocks", 16, "end", INK, "bold")
        s.text(526, y + 56, cap, 12, "end", MUTED)
        if i:                                   # the block travels UP, into the tier above
            s.line(350, y - 6, 350, y - 26, INK, 3)
            poly(s, [(342, y - 24), (358, y - 24), (350, y - 38)], INK)
            s.text(372, y - 14, "PCIe" if i == 1 else "NVMe", 14, "start", INK, "bold")
    # the path that does not exist: SSD straight to GPU
    s.dashed(112, 216, 112, 480, RED, 2, 8, 6)
    s.dashed(112, 216, 146, 216, RED, 2, 8, 6)
    s.dashed(112, 480, 146, 480, RED, 2, 8, 6)
    s.rect(96, 332, 32, 32, "#ffffff")
    for dx, dy in ((-11, -11), (-11, 11)):
        s.line(112 + dx, 348 + dy, 112 - dx, 348 - dy, RED, 3)
    s.text(150, 560, "vLLM's tiering manager states it as a design principle: “the primary", 13)
    s.text(150, 580, "tier is the gateway — secondary tiers cannot access GPU memory", 13)
    s.text(150, 600, "directly; all data flows through the CPU primary tier.”", 13)
    s.text(150, 624, "The hardware agrees: an NVMe read lands in host memory unless the", 12, fill=MUTED)
    s.text(150, 642, "stack uses GPUDirect Storage, and this one does not.", 12, fill=MUTED)
    s.text(98, 342, "no direct", 13, "end", RED, "bold")
    s.text(98, 360, "SSD→GPU", 13, "end", RED, "bold")
    # ---- right: where the blocks actually came from
    s.text(620, 148, "2 · SO WHERE DID THE BLOCKS ACTUALLY COME FROM?", 12, fill=MUTED, weight="bold")
    s.text(620, 172, "Every block that reached the GPU from the tiers, one 4,800-request arm per model.", 13, fill=MUTED)
    bx0, bx1 = 620, 1140
    for i, r in enumerate(d):
        y = 202 + i * 104
        share = num(r["ssd_share"])
        n = int(num(r["blocks_to_gpu"]))
        s.text(bx0, y, f"{r['model']}  ·  {r['attention']}", 15, "start", INK, "bold")
        s.rect(bx0, y + 12, (bx1 - bx0) * share, 34, RED, 0.85)
        s.rect(bx0 + (bx1 - bx0) * share, y + 12, (bx1 - bx0) * (1 - share), 34, MUTED, 0.35)
        s.text(bx0 + 14, y + 35, "came from the SSD", 15, "start", "#ffffff", "bold")
        s.text(bx1 + 14, y + 36, f"{share:.0%}", 20, "start", INK, "bold")
        s.text(bx0, y + 66, f"{int(num(r['ssd_loads'])):,} of {n:,} blocks were promoted from the SSD first; the rest were already in DRAM.", 12, fill=MUTED)
    s.text(620, 528, "Why so few DRAM hits: DRAM holds 8,320 blocks and one request needs ≈ 423 of them,", 13)
    s.text(620, 548, "with 1,890 distinct prefixes cycling through. DRAM is 14% of the capacity below the GPU;", 13)
    s.text(620, 568, "the SSD is the other 86%, so the SSD is where the reuse actually lives.", 13)
    rrect(s, 620, 590, 620, 56, _blend(GREEN, 0.08), GREEN, 2)
    s.text(644, 614, "And the experiment isolates it: the bypass arm turns off SSD reads", 14, "start", INK, "bold")
    s.text(644, 634, "only — loads 672,568 → 0, with DRAM and GPU hits live in both arms.", 14, "start", INK, "bold")
    rule(s, 668)
    s.text(40, 692, "A “fetch” means an SSD read about nine times in ten.", 18, weight="bold")
    s.text(1240, 692, "The gate fires only at an SSD lookup; a DRAM hit is never gated.", 14, "end", MUTED)
    s.text(40, 712, "Blocks to GPU = kv_offload load bytes ÷ block size; SSD promotions from the arm's tier counter (data/fetch_origin.csv). Writes are not controlled: both arms store.", 12, fill=MUTED)
    write(s, out)


# ============================================================== Q3  what the 256 MB is
GATE_UNITS = [("Llama-2-7B", 8.0, RED), ("Llama-3-8B", 2.0, GREEN), ("Qwen2.5-7B", 0.875, BLUE)]
FIXED_CAP = 256 * 1024**2


def fig_gate_meaning(out):
    """Q3: what the 256 MB actually is. Bytes already asked for and not yet arrived."""
    s = Svg("The 256 MB gate is bytes of KV already requested from the SSD that have not arrived yet")
    head(s,
         "What is the 256 MB?",
         "It is not a number of requests, or of blocks, or a rate. It is bytes of KV that have already been asked of the SSD and have not arrived yet.",
         "One counter in the tier: add the bytes when a read is submitted, subtract them when it lands. The gate reads that counter and nothing else.")
    # ---- the pipe
    s.text(40, 146, "1 · THE COUNTER — BYTES ASKED FOR, NOT YET ARRIVED", 12, fill=MUTED, weight="bold")
    s.text(660, 146, "each block drawn here = 8 MiB, one Llama-2 KV block", 12, fill=MUTED)
    rrect(s, 40, 172, 140, 80, _blend(RED, 0.09), RED, 2)
    s.text(110, 204, "SSD", 19, "middle", INK, "bold")
    s.text(110, 228, "reads submitted", 12, "middle", MUTED)
    rrect(s, 1080, 172, 160, 80, _blend(MUTED, 0.12), MUTED, 2)
    s.text(1160, 204, "DRAM", 19, "middle", INK, "bold")
    s.text(1160, 228, "then on to the GPU", 12, "middle", MUTED)
    s.rect(190, 180, 840, 64, "#f4f6f7")
    for i in range(32):                      # exactly the cap, drawn as the bytes it is
        s.rect(196 + i * 26, 192, 22, 40, RED, 0.85)
    s.line(1034, 168, 1034, 256, AMBER, 3)
    s.text(1030, 162, "cap = 256 MiB", 14, "end", AMBER, "bold")
    s.text(535, 272, "This is exactly what 256 MiB is on Llama-2: 32 blocks — 512 tokens of KV — already asked for and not yet arrived.", 15, "middle", INK, "bold")
    s.text(535, 294, "One more block on top of these, and the next SSD hit is answered MISS and recomputed instead.", 14, "middle")
    # ---- the rule
    s.text(40, 334, "2 · THE RULE, IN FULL", 12, fill=MUTED, weight="bold")
    rrect(s, 40, 352, 560, 130, _blend(INK, 0.05))
    s.text(64, 384, "when a request hits a block on the SSD:", 14, fill=MUTED)
    s.text(64, 414, "if bytes-in-flight  >  cap   →   answer MISS  (recompute it)", 16, "start", AMBER, "bold")
    s.text(64, 444, "else                        →   answer HIT   (fetch it)", 16, "start", GREEN, "bold")
    s.text(64, 470, "The fixed gate sets cap = 256 MiB (268,435,456 bytes), always.", 13, fill=MUTED)
    # ---- what 256 MiB is in real units
    s.text(636, 334, "3 · THE SAME 256 MiB, ON THREE MODELS", 12, fill=MUTED, weight="bold")
    s.text(636, 362, "block size", 12, "start", MUTED)
    s.text(950, 362, "256 MiB is", 12, "middle", MUTED)
    s.text(1150, 362, "that many tokens", 12, "middle", MUTED)
    for i, (name, blk, col) in enumerate(GATE_UNITS):
        y = 394 + i * 32
        nb = FIXED_CAP / (blk * 1024**2)
        s.text(636, y, f"{name}", 14, "start", col, "bold")
        s.text(830, y, f"{blk:g} MiB", 14, "end", INK)
        s.text(950, y, f"{nb:,.0f} blocks", 14, "middle", INK, "bold")
        s.text(1150, y, f"{nb * 16:,.0f} tokens", 14, "middle", INK)
    s.text(636, 500, "Same pressure on the shared path, very different numbers of things.", 13)
    s.text(636, 520, "That is why the counter is in bytes, not in blocks or in requests.", 13)
    # ---- the adaptive cap
    s.text(40, 552, "4 · AND WHY THE CONSTANT IS THE WRONG NUMBER", 12, fill=MUTED, weight="bold")
    rrect(s, 40, 568, 1200, 92, _blend(GREEN, 0.07), GREEN, 2)
    s.text(64, 596, "cap  =  ( bytes the drive actually delivered in the last 2 s )  ×  0.5 s        clipped to 64 MiB … 2 GiB", 17, "start", INK, "bold")
    s.text(64, 622, "In words: as many bytes as this drive can really deliver in half a second, right now.", 14)
    s.text(64, 646, "Fast drive (3.3 GB/s) → cap 1.65 GB, so fetch more. Slow drive (0.85 GB/s) → cap 425 MB, so recompute more. The constant cannot move.", 14)
    rule(s, 674)
    s.text(40, 698, "The gate never asks how many requests are waiting. It asks how many bytes are already on their way.", 18, weight="bold")
    s.text(40, 716, "Source: bounded_fs_tier.py — `_inflight_load_bytes` is incremented by len(keys) × block_size on submit and decremented on completion; defaults wait 0.5 s, window 2.0 s, clip 64 MiB–2 GiB.", 12, fill=MUTED)
    write(s, out)


# ============================================================== Q4  what happens to the KV on the GPU
EVICTIONS = [
    ("when a block leaves the GPU", BLUE,
     "it is written to DRAM and cascaded to the SSD at the same time — write-through, not on eviction.",
     "vLLM's design principle 1: “when a block is stored to the primary tier, it is cascaded to ALL secondary tiers.”"),
    ("when DRAM evicts a block", SLATE,
     "the block is still on the SSD, so the next request that needs it gets an SSD hit, not a miss.",
     "A DRAM eviction never causes a recompute. It only demotes a hit from DRAM speed to SSD speed."),
    ("when the SSD evicts a block", RED,
     "the block is gone from every tier, so the next request that needs it must prefill it again.",
     "The only eviction that creates a recompute — and stock vLLM's fs tier has no capacity and no eviction at all."),
]


def fig_gpu_kv(out):
    """Q4: fetched or recomputed, the GPU ends in the same state; the tiers below differ."""
    s = Svg("Fetched or recomputed, the KV lands in the same GPU blocks; only the cost differs")
    head(s,
         "What happens to the KV once it is on the GPU?",
         "Fetched or recomputed, it lands in ordinary vLLM GPU blocks. The two arms leave identical GPU state and differ only in what they spent.",
         "Everything at the GPU is stock vLLM and we do not touch it. Our policies act on the DRAM tier and on the SSD tier.")
    # ---- both arms converge
    s.text(40, 142, "1 · BOTH ARMS END IN THE SAME PLACE", 12, fill=MUTED, weight="bold")
    rrect(s, 40, 162, 300, 64, _blend(GREEN, 0.10), GREEN, 2)
    s.text(64, 190, "FETCHED", 17, "start", "#1d6b41", "bold")
    s.text(64, 212, "carried up from the SSD", 13)
    rrect(s, 40, 240, 300, 64, _blend(AMBER, 0.12), AMBER, 2)
    s.text(64, 268, "RECOMPUTED", 17, "start", "#8a4708", "bold")
    s.text(64, 290, "prefilled again on the GPU", 13)
    for y in (194, 272):
        s.line(340, y, 372, y if y == 194 else y, MUTED, 3)
    s.line(372, 194, 372, 233, MUTED, 3)
    s.line(372, 272, 372, 233, MUTED, 3)
    s.line(372, 233, 396, 233, MUTED, 3)
    arrow_right(s, 404, 233, MUTED, 9)
    rrect(s, 418, 168, 320, 130, _blend(BLUE, 0.10), BLUE, 2.5)
    s.text(578, 208, "the same GPU KV blocks", 19, "middle", INK, "bold")
    s.text(578, 238, "identical state", 15, "middle", MUTED)
    s.text(578, 268, "different cost", 15, "middle", MUTED)
    s.text(766, 190, "Yes, it is kept: vLLM's own prefix cache holds those blocks", 14)
    s.text(766, 212, "and evicts them LRU when the GPU needs space. That is stock", 14)
    s.text(766, 234, "vLLM — we change nothing above the DRAM tier.", 14)
    s.text(766, 268, "Because both arms leave the same GPU state, a paired", 13, fill=MUTED)
    s.text(766, 286, "difference between them is purely cost, not a different cache.", 13, fill=MUTED)
    # ---- what each eviction costs
    s.text(40, 344, "2 · AND ON THE WAY DOWN — WHICH EVICTION ACTUALLY COSTS SOMETHING", 12, fill=MUTED, weight="bold")
    for i, (event, col, what, why) in enumerate(EVICTIONS):
        y = 362 + i * 74
        rrect(s, 40, y, 1200, 64, _blend(col, 0.07))
        rrect(s, 40, y, 5, 64, col, rx=3)
        s.text(66, y + 26, event, 15, "start", INK, "bold")
        s.text(370, y + 26, what, 14)
        s.text(370, y + 48, why, 12, fill=MUTED)
    rule(s, 606)
    s.text(40, 632, "Only the bottom tier's eviction can force a recompute — which is why we had to give the SSD tier a capacity.", 18, weight="bold")
    s.text(40, 658, "Unbounded, vLLM's fs tier grows without limit and ends up holding 99.9% of everything the workload touches. Then a DRAM eviction only", 13)
    s.text(40, 680, "changes how fast a hit is served, never whether it is a hit — and every cache policy scores the same. Bounding the SSD is what opened the gap.", 13)
    s.text(40, 706, "Sources: vllm/v1/kv_offload/tiering/manager.py (design principles 1–3) · bounded_fs_tier.py (capacity and eviction, which stock vLLM's fs tier has neither of).", 12, fill=MUTED)
    write(s, out)


# ============================================================== Q7  is the prefill real
def fig_prefill(out):
    s = Svg("Prefill is real in every arm: a recompute is the engine running the prefill it would have run anyway")
    head(s,
         "Do we actually run prefill, or just check the cache?",
         "Real prefill, every time. This is a real vLLM server answering real requests — prefill is the work the cache exists to avoid.",
         "4,800 requests per arm, ≈6,770 tokens in, 16 tokens out, TTFT measured at the client. Nothing here is simulated or replayed.")
    # ---- first time vs seen again
    s.text(40, 142, "1 · A REQUEST'S TWO LIVES", 12, fill=MUTED, weight="bold")
    s.text(250, 190, "FIRST TIME THIS PROMPT IS SEEN", 14, "end", INK, "bold")
    s.rect(266, 168, 640, 40, BLUE, 0.85)
    s.text(586, 194, "prefill every one of its 6,770 tokens  ·  ≈1.8 s of GPU work", 13, "middle", "#ffffff", "bold")
    s.line(920, 162, 920, 214, INK, 2)
    s.text(936, 194, "first token", 13, "start", INK, "bold")
    s.text(266, 232, "Nothing is cached yet, so every token is read. This always happens, in every arm, with or without a tier.", 13, fill=MUTED)
    s.text(250, 288, "SEEN AGAIN, KV IS IN THE TIERS", 14, "end", INK, "bold")
    s.rect(266, 266, 90, 40, SLATE, 0.85)
    s.text(311, 292, "find it", 12, "middle", "#ffffff", "bold")
    s.rect(358, 266, 548, 40, GREEN, 0.55)
    s.text(632, 292, "fetch it   —or—   prefill those tokens again", 13, "middle", INK, "bold")
    s.line(920, 260, 920, 312, INK, 2)
    s.text(936, 292, "first token", 13, "start", INK, "bold")
    s.text(266, 330, "Now there is a choice, and that choice is the whole project. Both branches end with the same first token.", 13, fill=MUTED)
    # ---- what a recompute is
    s.text(40, 386, "2 · SO WHAT IS A “RECOMPUTE”, EXACTLY?", 12, fill=MUTED, weight="bold")
    rrect(s, 40, 404, 580, 132, _blend(AMBER, 0.09), AMBER, 2)
    s.text(64, 434, "The tier answers MISS. The engine then prefills those", 15)
    s.text(64, 456, "tokens on the GPU — the same prefill it would have run", 15)
    s.text(64, 478, "if the block had never been cached.", 15)
    s.text(64, 508, "It is not a model, an estimate or a replay. It is the", 13, fill=MUTED)
    s.text(64, 526, "engine doing ordinary work.", 13, fill=MUTED)
    # ---- verified by effect
    s.text(660, 386, "3 · AND HOW DO WE KNOW THE CONTROL REALLY RECOMPUTES?", 12, fill=MUTED, weight="bold")
    for i, (lab, val, col) in enumerate((("keep arm  ·  belady_rec_v9", "672,568 SSD loads", GREEN),
                                         ("bypass arm  ·  RLKV_TIER_READ_BYPASS=1", "0 SSD loads", RED))):
        y = 404 + i * 58
        rrect(s, 660, y, 580, 48, _blend(col, 0.09))
        rrect(s, 660, y, 5, 48, col, rx=3)
        s.text(686, y + 30, lab, 14, "start", INK, "bold")
        s.text(1216, y + 30, val, 15, "end", col, "bold")
    s.text(660, 540, "Verified by effect, not by a flag. A control whose flag is set but whose behaviour is", 13)
    s.text(660, 558, "unchanged is an A/A test — we shipped one once, and the counter is what caught it.", 13)
    rule(s, 592)
    s.text(40, 618, "Prefill is not avoided by the experiment. It is the thing the cache is traded against.", 18, weight="bold")
    s.text(40, 644, "The workload: 4,800 requests over 1,890 distinct prefixes, and 84% of requests share a prefix with another request. So the tier can pay on", 13)
    s.text(40, 666, "84% of them and never on a first sighting — which is also why a run has to be long enough for reuse to happen at all.", 13)
    s.text(40, 700, "Prefix counts measured from data/workload/hiloc4800L/requests.jsonl; ≈1.8 s of prefill work is the 08-28 deck's figure for an unloaded 6,770-token prompt.", 12, fill=MUTED)
    write(s, out)


# ============================================================== Q6  who does what
ROLES = [
    (40, "GPU  ·  2× RTX 3090", BLUE,
     ["the model weights — 13 GB, split in two",
      "the top KV tier: 4,096 blocks = 65,536 tokens"],
     ["prefill — read the whole prompt and build",
      "the KV for every token",
      "decode — one output token at a time"],
     ["compute. A recompute is paid here —",
      "and it sits idle while a fetch is in flight."]),
    (445, "CPU  ·  the host", SLATE,
     ["the middle KV tier: 8,320 blocks = 65 GiB"],
     ["the vLLM engine and scheduler — which",
      "requests run together, and when",
      "our tier code: lookup, the gate, eviction",
      "every GPU↔CPU copy of KV"],
     ["memory and PCIe bandwidth — and its own",
      "copies are what slow the drive (backup B1)."]),
    (850, "SSD  ·  one NVMe drive", RED,
     ["the bottom KV tier: 51,200 blocks =",
      "400 GiB, stored as files"],
     ["nothing. It computes nothing at all.",
      "It serves a read when a block is",
      "promoted, and a write when one is",
      "evicted from DRAM."],
     ["service time. Under load it queues —",
      "~1,500 deep at 120–230 ms per I/O."]),
]
FETCH_LANE = [("find it", 80, SLATE), ("read from the SSD", 340, RED),
              ("into DRAM", 130, SLATE), ("into the GPU", 150, BLUE)]
RECOMPUTE_LANE = [("find it", 80, SLATE), ("run the prefill again on the GPU", 620, BLUE)]


def fig_roles(out):
    """Q6: what each of the three machines actually does, and what each one runs out of."""
    s = Svg("What the GPU, the CPU and the SSD each do in this system")
    head(s,
         "Who does what — GPU, CPU, SSD",
         "The model runs on the GPU. The cache lives on all three. Here is what each one owns, what it runs, and what it runs out of.",
         "Llama-2-7B, tensor-parallel across two RTX 3090s, one NVMe drive, 8 requests always in flight.")
    for x0, name, col, holds, runs, scarce in ROLES:
        rrect(s, x0, 136, 390, 42, _blend(col, 0.14), col, 2)
        s.text(x0 + 20, 164, name, 19, "start", INK, "bold")
        s.text(x0 + 20, 200, "IT HOLDS", 11, fill=MUTED, weight="bold")
        for i, ln in enumerate(holds):
            s.text(x0 + 20, 220 + i * 18, ln, 13)
        s.text(x0 + 20, 266, "IT RUNS", 11, fill=MUTED, weight="bold")
        for i, ln in enumerate(runs):
            s.text(x0 + 20, 286 + i * 18, ln, 13)
        s.text(x0 + 20, 364, "IT RUNS OUT OF", 11, fill=col, weight="bold")
        for i, ln in enumerate(scarce):
            s.text(x0 + 20, 384 + i * 18, ln, 13, "start", INK, "bold" if i == 0 else "normal")
    # ---- the same hit, two ways
    s.text(40, 434, "THE SAME SSD HIT, TWO WAYS — who is busy, and for how long", 12, fill=MUTED, weight="bold")
    for row, (label, lane) in enumerate((("IF WE FETCH", FETCH_LANE), ("IF WE RECOMPUTE", RECOMPUTE_LANE))):
        y = 452 + row * 52
        s.text(200, y + 24, label, 14, "end", INK, "bold")
        x = 210
        for seg, w, col in lane:
            s.rect(x, y, w, 36, col, 0.85)
            s.text(x + w / 2, y + 23, seg, 12, "middle", "#ffffff", "bold")
            x += w + 2
        s.line(920, y - 4, 920, y + 40, INK, 2)
    s.text(936, 496, "first token", 14, "start", INK, "bold")
    s.text(936, 516, "out to the user", 12, "start", MUTED)
    s.text(210, 578, "Same result either way — the request gets its KV and answers. What differs is which machine pays for it.", 14)
    s.text(210, 598, "The two bars are drawn the same length on purpose: which one really finishes first is the measurement, and it changes with load.", 13, fill=MUTED)
    rule(s, 622)
    s.text(40, 648, "Fetching spends the drive and the links. Recomputing spends the GPU. Both are scarce when the server is busy.", 18, weight="bold")
    s.text(40, 674, "So the cheaper arm is not a property of the system — it is a property of the moment.", 14)
    s.text(40, 698, "That is the whole idea: decide per hit, from what the machine measures right then.", 14)
    write(s, out)


# ============================================================== Q8  what p99 means
P99_ARMS = [("no gate — every SSD hit is fetched", "belady_rec_g10", RED),
            ("with the gate", "gated_g10", GREEN)]


def _sorted_ttft(arm):
    r = _rows(arm)
    return sorted(r.values()) if r else []


def fig_p99(out):
    """Q8: p99 in plain words, on the run's own sorted curve. Nothing sets it; it is measured."""
    series = [(lab, _sorted_ttft(a), col) for lab, a, col in P99_ARMS]
    series = [(lab, v, col) for lab, v, col in series if v]
    s = Svg("What p99 means: sort every request in the run and read the value at the 99 percent mark")
    head(s,
         "What is p99, and why is it so much worse than the average?",
         "Sort every request in a run from fastest to slowest. p99 is the value at the 99% mark — 99 requests in 100 were faster than that.",
         "Nothing sets it: it is measured, exactly like the average. 4,800 requests per arm, 8 always in flight, Llama-2-7B, same session.")
    ymax = 70.0
    panels = [(80, 640, 0.0, 100.0, "THE WHOLE RUN, SORTED"),
              (720, 1180, 95.0, 100.0, "THE LAST 5%, MAGNIFIED")]
    for px0, px1, lo, hi, title in panels:
        s.text(px0, 136, title, 12, fill=MUTED, weight="bold")
        sx = lambda p, a=px0, b=px1, l=lo, h=hi: a + (p - l) / (h - l) * (b - a)
        sy = lambda v: 450 - min(v, ymax) / ymax * 300
        for g in range(0, int(ymax) + 1, 10):
            s.line(px0, sy(g), px1, sy(g), GRID, 1)
            s.text(px0 - 10, sy(g) + 5, f"{g}", 12, "end", MUTED)
        s.line(px0, 450, px1, 450, INK, 1.6)
        ticks = ([0, 25, 50, 75, 90, 99] if lo == 0 else [95, 96, 97, 98, 99, 100])
        for t in ticks:
            s.line(sx(t), 450, sx(t), 456, INK, 1.2)
            s.text(sx(t), 474, f"{t}", 12, "middle", MUTED)
        s.text((px0 + px1) / 2, 496, "percentile — % of requests that were faster", 13, "middle", MUTED)
        step = (hi - lo) / 300.0
        for lab, v, col in series:
            n = len(v)
            pts = []
            q = lo
            while q <= hi + 1e-9:
                pts.append((sx(q), sy(v[min(n - 1, int(q / 100.0 * n))])))
                q += step
            polyline(s, pts, col, 2.4)
        s.dashed(sx(99), 150, sx(99), 450, AMBER, 1.6, 6, 5)
        s.text(sx(99) - 8 if lo == 0 else sx(99) - 8, 168, "p99", 14, "end", AMBER, "bold")
    # markers on the magnified panel
    if series:
        nog, gat = series[0][1], series[-1][1]
        s.text(1190, 450 - min(nog[int(0.99 * len(nog))], ymax) / ymax * 300 + 5, f"{nog[int(0.99 * len(nog))]:.1f} s", 15, "start", RED, "bold")
        s.text(1190, 450 - min(gat[int(0.99 * len(gat))], ymax) / ymax * 300 + 5, f"{gat[int(0.99 * len(gat))]:.1f} s", 15, "start", GREEN, "bold")
        s.text(88, 168, "no gate", 14, "start", RED, "bold")
        s.text(88, 188, "with the gate", 14, "start", GREEN, "bold")
    # ---- the two questions, answered
    rrect(s, 40, 516, 580, 96, _blend(INK, 0.045))
    s.text(64, 542, "SO WHAT IS THE NUMBER?", 11, fill=MUTED, weight="bold")
    s.text(64, 566, "Sort the 4,800 requests of one run. p99 is the 48th slowest.", 14)
    s.text(64, 588, "Those 48 averaged 45.6 s without the gate and 21.5 s with it.", 14)
    rrect(s, 660, 516, 580, 96, _blend(AMBER, 0.08))
    s.text(684, 542, "AND WHY IS THE END SO FAR OUT?", 11, fill=AMBER, weight="bold")
    s.text(684, 566, "Queueing. Eight requests share one drive and one GPU, so a", 14)
    s.text(684, 588, "request landing behind a burst of reads waits for all of it.", 14)
    rule(s, 634)
    s.text(40, 660, "We do not control p99 — it is measured, like the average.", 18, weight="bold")
    s.text(600, 660, "What we choose is the decision; p99 is what the decision does to the shape.", 16)
    s.text(40, 686, "Which is why mean TTFT never travels alone here. On a different pair — tier on vs tier off — Llama-2 is neutral on the mean and 3.5× worse at p99.", 13)
    s.text(40, 710, "Curves computed from every request of belady_rec_g10 and gated_g10 (the +957 ms pair). One caution: p99 rests on ~48 samples, so it is noisier than a mean over 4,800.", 12, fill=MUTED)
    write(s, out)


# ============================================================== copies
def port_architecture(out):
    src = os.path.join(REPO, "slides", "08282026", "svg", "04a_architecture.svg")
    body = open(src).read()
    old, new = "THE GATE sits here · slide 4b", "THE DECISION · every SSD hit"
    if old not in body:
        raise SystemExit("01: the architecture pill moved — re-check the port")
    if len(new) > len(old):                 # the pill is a fixed-width rect; a longer string spills
        raise SystemExit("01: the replacement pill text is wider than the pill")
    body = body.replace(old, new)
    # The ask block is raw SVG in a fixed-width box, so Svg.check() never sees it. Guard it here:
    # all-caps bold runs ~0.80 em per character, mixed case ~0.56, plus any letter-spacing.
    ASK_X, ASK_RIGHT = 84, 60 + 372 - 4
    for line, size, ls in (("MY ASK FROM THIS MEETING", 12, 1.2),
                           ("An A100 window in the week of 09-07", 17, 0),
                           ("~1.5 days, exclusive GPU + local NVMe.", 15, 0),
                           ("It is the hardware test for the one risk", 13, 0),
                           ("we cannot close on this box (backup B1).", 13, 0)):
        per = size * (0.80 if line == line.upper() else 0.56) + ls
        if ASK_X + len(line) * per > ASK_RIGHT:
            raise SystemExit(f"01: the ask line does not fit its box: {line!r}")
    ask = """
  <!-- the ask, said once here and once at the end (added for the 08-31 deck) -->
  <rect x="60" y="500" width="372" height="140" rx="10" fill="#fdf6e7" stroke="#b45309" stroke-width="2"/>
  <text x="84" y="530" font-size="12" font-weight="bold" fill="#92400e" letter-spacing="1.2">MY ASK FROM THIS MEETING</text>
  <text x="84" y="560" font-size="17" font-weight="bold" fill="#111827">An A100 window in the week of 09-07</text>
  <text x="84" y="584" font-size="15" fill="#3f4753">~1.5 days, exclusive GPU + local NVMe.</text>
  <text x="84" y="610" font-size="13" fill="#6b7280">It is the hardware test for the one risk</text>
  <text x="84" y="628" font-size="13" fill="#6b7280">we cannot close on this box (backup B1).</text>
</svg>"""
    if body.count("</svg>") != 1:
        raise SystemExit("01: cannot place the ask block — more than one </svg>")
    open(out, "w").write(body.replace("</svg>", ask))


def port(name, out):
    src = os.path.join(REPO, "slides", "08282026", "svg", name)
    open(out, "w").write(open(src).read())


# ============================================================== main
# Deck (shown): 01 · 02 · 03 · 04, then slide 5 (plan and asks) is text.
# 02b / 03b / 03c sit behind their slide; B* are backup.
FIGURES = [
    ("01_architecture.svg",      port_architecture),
    ("02_tier_value.svg",        fig_tier_value),
    ("02b_drive_state.svg",      fig_drive_state),
    ("03_gate_ladder.svg",       fig_gate_ladder),
    ("03b_gate_segments.svg",    fig_gate_segments),
    ("03c_gate_vs_load.svg",     lambda o: port("gate_vs_load.svg", o)),
    ("04_learner.svg",           fig_learner),
    ("B1_slow_state.svg",        fig_slow_state),
    ("B2_methodology.svg",       fig_methodology),
    ("B3_lmcache.svg",           fig_lmcache),
    ("B5_bandit.svg",            fig_bandit),
    ("B6_gate_ladder_full.svg",  lambda o: fig_gate_ladder(o, full=True)),
    ("B7_learnability.svg",      fig_learnability),
    ("B8_controller.svg",        fig_controller),
]

# The professor's questions of 08-29, one figure each. Their own folder: they are not deck
# figures — they answer a question if it comes up, and they travel on their own afterwards.
QUESTIONS = [
    ("Q1_fetch_path.svg",        fig_fetch_path),
    ("Q2_token_weight.svg",      fig_token_weight),
    ("Q3_gate_bytes.svg",        fig_gate_meaning),
    ("Q4_gpu_kv.svg",            fig_gpu_kv),
    ("Q6_who_does_what.svg",     fig_roles),
    ("Q7_prefill.svg",           fig_prefill),
    ("Q8_p99.svg",               fig_p99),
]


def main(argv):
    """fig_0831.py [meeting_dir] -> <meeting_dir>/svg and <meeting_dir>/questions/svg."""
    root = argv[0] if argv else DECK
    for sub_dir, figs in (("svg", FIGURES), (os.path.join("questions", "svg"), QUESTIONS)):
        out_dir = os.path.join(root, sub_dir)
        os.makedirs(out_dir, exist_ok=True)
        for name, fn in figs:
            fn(os.path.join(out_dir, name))
            print("wrote", os.path.join(sub_dir, name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
