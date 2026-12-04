#!/usr/bin/env python3
"""Figures for the 1:1 brief, generated FROM THE RESULT FILES so they rebuild in one command
when tonight's arms land. No plotting dependency: plain SVG, 1280x720, theme-neutral.

  fig_1on1.py [out_dir]     -> writes tier_value_by_model.svg (deck, 4 rows), tier_value_by_model_full.svg (appendix, all pairs), gate_vs_load.svg (deck), gate_vs_load_full.svg (appendix), lookup_wait.svg (deck, 2 bars), lookup_wait_full.svg (appendix), gate_results.svg (slide 9)

Every figure runs a self-check before it is written: the SVG must parse as XML and no <text>
may extend past the canvas (08-26: two figures shipped with strings running off the right
edge, and one with dangling XML from a truncated grep). A figure that fails is not written.

Labels name machine boots, not internal substrate numbers (08-27 review for the 08-28 deck):
boot A = 08-20 boot ("Era 7", pairs run 08-22), boot B = 08-23 boot ("8a"), boot C = 08-24 22:52
boot ("8b", pairs run 08-26/27). Identical code on all three; the wait per lookup differs 1.7x
between B and C.
"""
import json
import math
import os
import statistics as st
import sys
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RES = os.path.join(REPO, "results", "prefetch_ceiling")
W, H = 1280, 720
INK, MUTED, GRID = "#1f2a30", "#6b7a83", "#d9dfe3"
RED, BLUE, GREEN = "#b8432f", "#2f6fb8", "#2e8b57"


# ----------------------------------------------------------------------------- data
def _arm_json(a):
    """The arm's banked json; 11-01: the arms before LMCache moved under outdated_code/, same paths below it."""
    p = os.path.join(RES, f"{a}.json")
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", "results", "prefetch_ceiling", f"{a}.json")


def _rows(a):
    p = _arm_json(a)
    if not os.path.exists(p):
        return None
    return {r["index"]: r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}


def _summary(a):
    p = _arm_json(a)
    return json.load(open(p))["summary"] if os.path.exists(p) else None


def delta_ms(a, b):
    """mean(B - A) in ms, its SE and t, over common ok indices. None if an arm is missing."""
    A, B = _rows(a), _rows(b)
    if A is None or B is None:
        return None
    c = sorted(set(A) & set(B))
    d = [B[i] - A[i] for i in c]
    m = st.mean(d); se = st.stdev(d) / math.sqrt(len(c))
    return m * 1000, se * 1000, m / se, len(c)


TIER_PAIRS = [  # label, control (tier ON), treatment (tier reads OFF); value = OFF - ON
    ("Qwen · baseline",                  "q_none",        "q_bypass"),
    ("Qwen · 2× disk dose",              "q_pad2",        "q_pad2_byp"),
    ("Qwen · 4× disk dose",              "q_pad4",        "q_pad4_byp"),
    ("Qwen · 8× disk dose",              "q_pad8",        "q_pad8_byp"),
    ("Qwen · 8× PCIe dose",              "q_pcie8",       "q_pcie8_byp"),
    ("Qwen · TP=2",                      "q_tp2",         "q_tp2_byp"),
    ("Qwen · TP=2 · 8× PCIe dose",       "q_tp2_pcie8",   "q_tp2_pcie8_byp"),
    ("Llama · boot A (08-22)",           "none_v4_aa",    "bypass_v4b"),
    ("Llama · boot C · 2× PCIe dose",    "l_pcie2",       "l_pcie2_byp"),
    ("Llama · boot C · concurrency 2",   "none_low2_v8",  "bypass_low2"),
    ("Llama · boot C · baseline",        "belady_rec_v8b", "bypass_v8b"),
    ("Llama · boot C · performance profile", "belady_rec_v9", "bypass_v9"),
]

DECK_PAIRS = [  # the four rows the 1:1 deck shows (user, 08-28): one Qwen bar, the Llama SSD-state series (ledger 08-28 12:35: the state is the drive's service latency)
    ("Qwen · baseline",                          "q_none",         "q_bypass"),
    ("Llama · slow SSD · 14.5 s/lookup (boot A)",        "none_v4_aa",     "bypass_v4b"),
    ("Llama · fast SSD · 8.6 s/lookup (boot C)",         "belady_rec_v8b", "bypass_v8b"),
    ("Llama · fast SSD · 7.9 s/lookup (boot C)",         "belady_rec_v9",  "bypass_v9"),   # the same-session row; the footnote says so
]

GROUPS = [  # prefix, header, colour
    ("Qwen",  "Qwen2.5-7B — GQA, 0.92 MB per block", BLUE),
    ("Llama", "Llama-2-7B — MHA, 8.4 MB per block",  RED),
]

GATE_POINTS = [  # offered rate, full arm, gated arm, placeholder if not yet banked
    (0.35, "ol_full",   "ol_gated",   ""),
    (0.40, "ol40_full", "ol40_gated", ""),
    (0.44, "ol44_full", "ol44_gated", "lands ~21:45"),
]

LOOKUP_BARS = [  # label, arm, colour — the first two are the SAME boot (q_none banked 08-24 00:36, boot B)
    ("Qwen (GQA) · boot B",  "q_none",         BLUE),
    ("Llama (MHA) · boot B", "belady_rec_v4",  RED),
    ("Llama (MHA) · boot C", "belady_rec_v8b", RED),
]

ELIMINATED = [  # candidate, what was dosed, share of the Llama effect it explains
    ("disk I/O",                 "8× disk dose",                      "0.8%"),
    ("recompute throughput",     "TP 1 → 2",                          "4%"),
    ("queueing",                 "concurrency 8 → 2",                 "5× of a 42.8× effect"),
    ("critical-path PCIe bytes", "8× PCIe dose (verified 7.08×)",     "8%"),
    ("TP × bytes interaction",   "TP=2 at 8× PCIe (the 2×2)",         "1%"),
]


def lookup_wait(a):
    s = _summary(a)
    if not s:
        return None
    k = s.get("kv_offload") or {}
    v = lambda sub: next((val for key, val in k.items() if sub in key and "bucket" not in key), 0.0)
    n = v("lookup_async_delay_seconds_count")
    return (v("lookup_async_delay_seconds_sum") / n) if n else None


# ----------------------------------------------------------------------------- svg helpers
def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _blend(hex_colour, alpha):
    """hex colour blended over white at alpha — ImageMagick, the PNG renderer, ignores
    opacity/fill-opacity, so translucency is baked into the colour instead."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda c: round(255 + (c - 255) * alpha)
    return f"#{mix(r):02x}{mix(g):02x}{mix(b):02x}"


def _fmt(v):
    s = f"{abs(v):,.0f}"
    return ("−" if v < 0 else "+") + s


class Svg:
    def __init__(self, title):
        self.parts = []
        self.texts = []  # (x, anchor, text, size) for the overflow check
        self.parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
                          f'font-family="Inter, Helvetica, Arial, sans-serif" role="img" aria-label="{_esc(title)}">')
        self.parts.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')

    def text(self, x, y, s, size=16, anchor="start", fill=INK, weight="normal"):
        self.texts.append((x, anchor, s, size))
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
                          f'fill="{fill}" font-weight="{weight}">{_esc(s)}</text>')

    def line(self, x1, y1, x2, y2, stroke=GRID, width=1, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="{width}"{d}/>')

    def dashed(self, x1, y1, x2, y2, stroke=GRID, width=1, dash=7, gap=5):
        """A dashed line as explicit segments — ImageMagick mis-renders stroke-dasharray."""
        L = math.hypot(x2 - x1, y2 - y1)
        if not L:
            return
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        t = 0.0
        while t < L:
            e = min(t + dash, L)
            self.line(x1 + ux * t, y1 + uy * t, x1 + ux * e, y1 + uy * e, stroke, width)
            t = e + gap

    def rect(self, x, y, w, h, fill, opacity=1.0):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{_blend(fill, opacity)}"/>')

    def circle(self, x, y, r, fill):
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}"/>')

    def check(self):
        """XML well-formed and no text past the canvas (0.55 em per character estimate)."""
        body = "\n".join(self.parts + ["</svg>"])
        ET.fromstring(body)
        for x, anchor, s, size in self.texts:
            w = 0.55 * size * len(s)
            left = x if anchor == "start" else x - w if anchor == "end" else x - w / 2
            if left < 0 or left + w > W:
                raise ValueError(f"text overflows canvas: {s!r} at x={x} anchor={anchor} width~{w:.0f}")
        return body


# ----------------------------------------------------------------------------- figures
def fig_tier_value(out, pairs=None, full=False):
    """Deck version (default): DECK_PAIRS, four rows. full=True: every banked pair (appendix A3)."""
    pairs = pairs if pairs is not None else (TIER_PAIRS if full else DECK_PAIRS)
    s = Svg("Tier value by model: the SSD tier pays on Qwen (GQA) and costs on Llama (MHA), on identical hardware")
    s.text(40, 48, "Does fetching from the SSD tier help? Always fetch vs always recompute, on two models", 26, weight="bold")
    s.text(40, 78, "Bar = mean TTFT with every SSD hit recomputed − with every hit fetched. Positive: fetching helps (the tier pays). Negative: it hurts. Bars ± 1 s.e.", 15, fill=MUTED)
    s.text(40, 100, "run 1: every SSD hit fetched  ·  run 2: SSD reads off, every SSD hit recomputed (DRAM and GPU hits used in both)  ·  bar = TTFT(run 2) − TTFT(run 1)", 13, fill=INK)
    data = [(lab, delta_ms(a, b)) for lab, a, b in pairs]
    data = [(lab, d) for lab, d in data if d is not None]
    # slots: one header per group, then its rows
    slots = []
    for prefix, header, col in GROUPS:
        rows = [(lab, d) for lab, d in data if lab.startswith(prefix)]
        if rows:
            if prefix == "Llama" and not full:
                header += " · rows differ only in the SSD's state, shown as the wait per SSD lookup"
            slots.append(("header", header, col, None))
            slots += [("row", lab, col, d) for lab, d in rows]
    x0, x1, y0, y1 = 300, 1080, 124, (612 if full else 548)   # right margin leaves room for the value labels; the deck has few rows
    lo = min(min(d[0] - d[1] for _, d in data), -100); hi = max(max(d[0] + d[1] for _, d in data), 100)
    lo, hi = math.floor(lo / 500) * 500, math.ceil(hi / 500) * 500
    sx = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
    for g in range(int(lo), int(hi) + 1, 500):
        s.line(sx(g), y0, sx(g), y1, GRID if g else INK, 1 if g else 1.5)
        s.text(sx(g), y1 + 20, f"{g:+,}" if g else "0", 12, "middle", MUTED)
    s.text((x0 + x1) / 2, y1 + 44, "tier value, ms  (← the tier costs · the tier pays →)", 13, "middle", MUTED)
    rowh = (y1 - y0) / len(slots)
    for i, (kind, lab, col, d) in enumerate(slots):
        yc = y0 + rowh * (i + 0.5)
        if kind == "header":
            if i:
                s.line(40, yc - rowh * 0.5, x1, yc - rowh * 0.5, GRID, 1)
            s.text(40, yc + 5, lab, 14, "start", col, "bold")
            continue
        m, se, t, n = d
        bh = min(rowh * 0.6, 40)          # few rows must not become slabs
        s.rect(min(sx(0), sx(m)), yc - bh / 2, abs(sx(m) - sx(0)), bh, col, 0.85)
        s.line(sx(m - se), yc, sx(m + se), yc, INK, 2)
        s.text(x0 - 12, yc + 5, lab.split(" · ", 1)[1], 14, "end")
        # positive bars: label past the bar end; negative bars: label in the empty space right
        # of zero, so it never collides with the row label on the left
        s.text((sx(m) if m >= 0 else sx(0)) + 10, yc + 5, f"{_fmt(m)} ms  t={t:+.0f}", 14, "start", INK)
    if full:
        s.text(40, 672, "Same code, workload and request sequence on both models; same tier geometry (4,096 / 8,320 / 51,200 blocks). The −100 row is same-session and gate-clean; the others are catalogue pairs.", 12, fill=MUTED)
    else:
        s.text(40, 654, "Same code, workload, request sequence and tier geometry on both models. The −100 row is same-session and gate-clean; the other Llama rows are catalogue pairs shown for the trend.", 12, fill=MUTED)
        s.text(40, 672, "Six more Qwen conditions (disk dose ×3, PCIe dose, TP=2) all land at +1,252…+1,434 ms; two more Llama dose arms at −845 / −1,426 ms. Full set: appendix A3.", 12, fill=MUTED)
    s.text(40, 690, "Llama's mean cost tracks the SSD's service latency, same config: −4,008 (slow state) → −375 → −100 ms (fast state, t=−1, not significant).", 12, fill=MUTED)
    s.text(40, 708, "In the fast state the tier still pays the median (5.5 vs 8.1 s) and costs p99 3.5× (44 vs 13 s): on MHA the architecture effect is a tail effect. Qwen's tail is unchanged.", 12, fill=MUTED)
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def fig_gate_vs_load(out, full=False):
    """Deck version (default): the three-point plot with ms values only, one card per arrival rate,
    an outcome band. full=True is the appendix: t-values, achieved rates, the crossing band, the table."""
    if full:
        return _fig_gate_vs_load_full(out)
    s = Svg("Does the gate help? Yes, once the server is busy, mostly by cutting the worst waits")
    s.text(40, 48, "Does the gate help?", 28, weight="bold")
    s.text(40, 82, "Yes \u2014 once the server is busy, and mostly by cutting the worst waits", 22, fill=GREEN, weight="bold")
    s.text(40, 110, "Our stack (vLLM\u2019s built-in tiering + our gate), not LMCache. Llama. Requests arrive at a fixed rate \u2014 0.35, 0.40 or 0.44 per second \u2014 2,400 per run.", 14, fill=MUTED)
    s.text(40, 128, "At each rate, two runs: always fetch vs with the gate. Gate value = mean TTFT(always fetch) \u2212 mean TTFT(gated). Positive = the gate helps.", 14, fill=MUTED)
    pts = []
    for rate, full_arm, gated, _ in GATE_POINTS:
        d = delta_ms(gated, full_arm)  # full - gated
        if d is None:
            continue
        pts.append((rate, d, _summary(full_arm), _summary(gated)))
    x0, x1, y0, y1 = 120, 690, 176, 506
    vals = [q[1][0] for q in pts]
    rlo, rhi = 0.33, 0.46
    vlo = min(-500, math.floor(min(vals) / 500) * 500); vhi = max(2500, math.ceil(max(vals) / 500) * 500)
    sx = lambda r: x0 + (r - rlo) / (rhi - rlo) * (x1 - x0)
    sy = lambda v: y1 - (v - vlo) / (vhi - vlo) * (y1 - y0)
    for g in range(int(vlo), int(vhi) + 1, 500):
        s.line(x0, sy(g), x1, sy(g), GRID if g else INK, 1 if g else 1.5)
        s.text(x0 - 10, sy(g) + 4, f"{g:+,}" if g else "0", 12, "end", MUTED)
    s.text(x0 - 90, y0 - 14, "gate value, ms per request", 13, "start", MUTED)
    names = {0.35: "quiet", 0.40: "busy", 0.44: "busier"}
    for rate, _, _, _ in GATE_POINTS:
        s.line(sx(rate), y1, sx(rate), y1 + 6, INK)
        s.text(sx(rate), y1 + 22, f"{names.get(rate, '')} \u00b7 {rate:.2f} req/s", 13, "middle", INK)
    for i in range(len(pts) - 1):
        s.dashed(sx(pts[i][0]), sy(pts[i][1][0]), sx(pts[i + 1][0]), sy(pts[i + 1][1][0]), GREEN, 2.5)
    for rate, (m, se, t, n), sf, sg in pts:
        s.line(sx(rate), sy(m - se), sx(rate), sy(m + se), INK, 2)
        s.circle(sx(rate), sy(m), 8, GREEN if m > 0 else RED)
        s.text(sx(rate) + 14, sy(m) + (26 if m < 0 else -12), f"{_fmt(m)} ms", 16, "start", INK, "bold")
    # right: one card per rate
    px = 760
    s.text(px, 172, "At each rate: always fetch \u2192 with the gate", 18, weight="bold")
    for i, (rate, full_arm, gated, placeholder) in enumerate(GATE_POINTS):
        y = 192 + i * 92
        q = next((q for q in pts if q[0] == rate), None)
        tint = MUTED if q is None else (GREEN if q[1][0] > 0 else RED)
        s.rect(px, y, 480, 78, _blend(tint, 0.08)); s.rect(px, y, 5, 78, tint)
        s.text(px + 18, y + 28, f"{rate:.2f} req/s \u00b7 {names.get(rate, '')}", 16, "start", INK, "bold")
        if q is None:
            s.text(px + 18, y + 56, placeholder or "not run", 14, fill=MUTED)
            continue
        _, (m, se, t, n), sf, sg = q
        verb = "saves" if m > 0 else "costs"
        s.text(px + 18, y + 56, f"gate {verb} {abs(m):,.0f} ms per request \u00b7 p99 {sf['ttft_p99']:.0f} \u2192 {sg['ttft_p99']:.0f} s", 15, fill=INK)
    s.text(px, 488, "Median TTFT unchanged at every rate \u2014 the gate acts only during bursts", 13, fill=MUTED)
    s.text(px, 506, "(1.2% of fetches declined at 0.40).", 13, fill=MUTED)
    # outcome band
    s.rect(40, 560, 1200, 108, _blend(GREEN, 0.08)); s.rect(40, 560, 6, 108, GREEN)
    s.text(64, 602, "Quiet: the gate costs a little (\u2212164 ms). Busy: it saves about 2 s per request \u2014", 20, "start", INK, "bold")
    s.text(64, 636, "and the slowest 1% of requests go from over a minute to 11 s.", 20, "start", INK, "bold")
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def _fig_gate_vs_load_full(out):
    s = Svg("Gate value versus offered load")
    s.text(40, 48, "The gate's value rises with load — and it is a tail effect", 28, weight="bold")
    s.text(40, 78, "Open loop, Llama, 2,400 requests per arm. Gate value = mean TTFT(always fetch) − mean TTFT(gated). Positive = the gate helps.", 15, fill=MUTED)
    pts = []
    for rate, full, gated, _ in GATE_POINTS:
        d = delta_ms(gated, full)  # full - gated
        if d is None:
            continue
        pts.append((rate, d, _summary(full), _summary(gated)))
    x0, x1, y0, y1 = 120, 760, 130, 580
    vals = [p[1][0] for p in pts]
    rlo, rhi = 0.33, 0.46
    vlo = min(-500, math.floor(min(vals) / 500) * 500); vhi = max(2500, math.ceil(max(vals) / 500) * 500)
    sx = lambda r: x0 + (r - rlo) / (rhi - rlo) * (x1 - x0)
    sy = lambda v: y1 - (v - vlo) / (vhi - vlo) * (y1 - y0)
    # the band where the sign changes: between the last losing point and the first paying one
    for i in range(len(pts) - 1):
        if pts[i][1][0] < 0 < pts[i + 1][1][0]:
            s.rect(sx(pts[i][0]), y0, sx(pts[i + 1][0]) - sx(pts[i][0]), y1 - y0, GREEN, 0.10)
            s.text((sx(pts[i][0]) + sx(pts[i + 1][0])) / 2, y0 + 16, "zero crossing lies in this band", 12, "middle", GREEN)
    for g in range(int(vlo), int(vhi) + 1, 500):
        s.line(x0, sy(g), x1, sy(g), GRID if g else INK, 1 if g else 1.5)
        s.text(x0 - 10, sy(g) + 4, f"{g:+,}" if g else "0", 12, "end", MUTED)
    for rate, full, gated, placeholder in GATE_POINTS:
        s.line(sx(rate), y1, sx(rate), y1 + 6, INK)
        s.text(sx(rate), y1 + 22, f"{rate:.2f} req/s offered", 12, "middle", MUTED)
        sf, sg = _summary(full), _summary(gated)
        ach = (f"achieved {sf.get('achieved_rate', 0):.3f} / {sg.get('achieved_rate', 0):.3f}" if sf and sg
               else placeholder or "not run")
        s.text(sx(rate), y1 + 38, ach, 11, "middle", MUTED)
    s.text((x0 + x1) / 2, y1 + 62, "achieved rate under each tick: always-fetch arm / gated arm — equal in every pair.", 12, "middle", MUTED)
    s.text(x0 - 90, y0 - 16, "gate value, ms", 13, "start", MUTED)
    for i in range(len(pts) - 1):
        s.dashed(sx(pts[i][0]), sy(pts[i][1][0]), sx(pts[i + 1][0]), sy(pts[i + 1][1][0]), GREEN, 2.5)
    for rate, (m, se, t, n), sf, sg in pts:
        s.line(sx(rate), sy(m - se), sx(rate), sy(m + se), INK, 2)
        s.circle(sx(rate), sy(m), 7, GREEN if m > 0 else RED)
        s.text(sx(rate) + 14, sy(m) + (24 if m < 0 else -10), f"{_fmt(m)} ms  t={t:+.1f}", 14, "start", INK, "bold")
    # right panel: the tail, one column per rate
    px = 800
    s.text(px, 150, "Where the value comes from — always fetch → gated", 17, weight="bold")
    cols = [900, 1025, 1150]
    for (rate, full, gated, placeholder), cx in zip(GATE_POINTS, cols):
        s.text(cx, 182, f"{rate:.2f} req/s", 13, "start", INK, "bold")
    rows = [("mean TTFT, s", "ttft_mean"), ("p50, s", "ttft_p50"), ("p95, s", "ttft_p95"), ("p99, s", "ttft_p99"),
            ("achieved req/s", "achieved_rate"), ("gate value, ms", None)]
    for i, (lab, key) in enumerate(rows):
        y = 212 + i * 30
        s.text(px, y, lab, 13, weight="bold" if key == "ttft_p99" else "normal")
        for (rate, full, gated, placeholder), cx in zip(GATE_POINTS, cols):
            p = next((q for q in pts if q[0] == rate), None)
            if p is None:
                s.text(cx, y, placeholder if (i == 0 and placeholder) else "—", 13, "start", MUTED)
                continue
            _, (m, se, t, n), sf, sg = p
            if key is None:
                s.text(cx, y, f"{_fmt(m)} (t={t:+.1f})", 13, "start", GREEN if m > 0 else RED, "bold")
            elif key == "achieved_rate":
                s.text(cx, y, f"{sf.get(key, 0):.3f} → {sg.get(key, 0):.3f}", 13)
            else:
                s.text(cx, y, f"{sf[key]:.2f} → {sg[key]:.2f}", 13, "start", GREEN if key == "ttft_p99" else INK,
                       "bold" if key == "ttft_p99" else "normal")
    p40 = next((p for p in pts if p[0] == 0.40), None)
    if p40:
        _, _, sf, sg = p40
        s.text(px, 416, f"At 0.40: median unchanged; p99 falls {sf['ttft_p99'] / sg['ttft_p99']:.0f}×.", 15, weight="bold")
        s.text(px, 440, "The gate declined 1.2% of fetches — only during", 13, fill=MUTED)
        s.text(px, 458, "bursts — at identical achieved rate.", 13, fill=MUTED)
    s.text(px, 500, "Achieved rates matched in every pair", 13, fill=MUTED)
    s.text(px, 518, "(0.344 / 0.393 / 0.431 in both arms): each point is", 13, fill=MUTED)
    s.text(px, 536, "an equal-load comparison — tail removal, not capacity.", 13, fill=MUTED)
    s.text(40, 690, "Pre-registered before the arms ran: value rises with rate and crosses zero between 0.35 and 0.467. Both arms same session, PAIRING PASS, drive temperature matched (72 °C both arms).", 12, fill=MUTED)
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def fig_lookup_wait(out, full=False):
    """Deck version (default): two same-boot bars and four one-line facts — for a reader new to the
    project. full=True is the appendix: three bars, the GPU-stall panel and the five-candidate table."""
    if full:
        return _fig_lookup_wait_full(out)
    s = Svg("Why fetching hurts on Llama: the wait per SSD lookup, not the bytes")
    s.text(40, 48, "Why does fetching hurt on Llama?", 28, weight="bold")
    s.text(40, 82, "The time goes into waiting for the SSD lookup — not into moving the bytes", 22, fill=RED, weight="bold")
    s.text(40, 110, "Same requests, same tier, same boot \u2014 the slow SSD state of slide 6\u2019s first Llama row (14.3 vs 14.5 s/lookup). \u201cWait per lookup\u201d =", 14, fill=MUTED)
    s.text(40, 128, "how long a request waits for the SSD tier to answer \u201cis my KV here?\u201d and hand it over \u2014 vLLM\u2019s own counter, averaged over the always-fetch runs.", 14, fill=MUTED)
    # the two SAME-boot arms only; the boot letter is dropped from the label (the user, 08-28: slide 6 shows boots A and C,
    # a third letter for the same slow state only confuses) -- the subtitle names the state instead
    vals = [(lab.split(" \u00b7 ")[0], lookup_wait(a), col) for lab, a, col in LOOKUP_BARS[:2]]
    x0, x1, y0, y1 = 250, 550, 172, 420
    vmax = max(v for _, v, _ in vals if v) * 1.15
    sx = lambda v: x0 + v / vmax * (x1 - x0)
    rowh = (y1 - y0) / len(vals)
    for i, (lab, v, col) in enumerate(vals):
        yc = y0 + rowh * (i + 0.5)
        if v is None:
            continue
        s.rect(x0, yc - 26, sx(v) - x0, 52, col, 0.85)
        s.text(x0 - 12, yc + 6, lab, 17, "end")
        s.text(sx(v) + 10, yc + 7, f"{v:.1f} s per lookup", 18, "start", INK, "bold")
    if vals[0][1] and vals[1][1]:
        s.text(40, 466, f"Llama waits {vals[1][1] / vals[0][1]:.1f}\u00d7 longer per lookup than Qwen \u2014", 17, "start", INK, "bold")
        s.text(40, 490, "same boot, same tier, same request sequence.", 17, "start", INK, "bold")
    s.text(40, 516, "mean wait per SSD lookup (vLLM\u2019s lookup_async_delay counter)", 12, fill=MUTED)
    # right: what was ruled out, and what moves the wait
    px = 700
    s.text(px, 172, "What we ruled out \u2014 and what moves it", 19, weight="bold")
    facts = [
        ("Not the transfer.",              "8\u00d7 more bytes over PCIe accounts for 8% of Llama\u2019s cost."),
        ("Not more disk traffic, not the GPU.", "8\u00d7 more disk traffic: under 1%.  Twice the GPU (TP 1 \u2192 2): 4%."),
        ("The GPU sits idle while it waits.", "fully stalled 37% of the time with the tier, 10% without (Llama)."),
        ("What moves it: the SSD\u2019s service time.", ("121\u2013163 ms per I/O in the fast arms, 187\u2013227 ms in the slow ones.",
                                                       "CPU power-saver acts through it: 230 ms per I/O, 1.58\u00d7 on the wait.")),
    ]
    for i, (head, body) in enumerate(facts):
        y = 216 + i * 82
        col = RED if head.startswith("What") else INK
        s.text(px, y, head, 17, "start", col, "bold")
        for j, line in enumerate((body,) if isinstance(body, str) else body):
            s.text(px, y + 24 + j * 20, line, 15, fill=MUTED)
    # closing band
    s.rect(40, 560, 1200, 108, _blend(BLUE, 0.08))
    s.rect(40, 560, 6, 108, BLUE)
    s.text(64, 594, "So the wait is the SSD\u2019s service time under a ~1,600-deep queue \u2014 not bytes in flight.", 19, "start", INK, "bold")
    s.text(64, 624, "It is exactly the cost the gate (slide 4b) avoids: when the fetch path is busy,", 19, "start", INK, "bold")
    s.text(64, 654, "recompute the documents instead of joining that queue.", 19, "start", INK, "bold")
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def _fig_lookup_wait_full(out):
    s = Svg("Where the MHA cost lives: the secondary-tier lookup wait")
    s.text(40, 48, "Where the MHA cost lives: waiting on the secondary tier, not moving bytes", 28, weight="bold")
    s.text(40, 78, "Within a model, bytes, PCIe rate (11.5 GB/s) and hit counts are identical across arms and boots.", 14, fill=MUTED)
    s.text(40, 98, "What moves is the wait per secondary-tier lookup — between the models, and between two boots of the same machine.", 14, fill=MUTED)
    vals = [(lab, lookup_wait(a), col) for lab, a, col in LOOKUP_BARS]
    x0, x1, y0, y1 = 300, 640, 128, 368   # bars end before the right-hand stall panel
    vmax = max(v for _, v, _ in vals if v) * 1.15
    sx = lambda v: x0 + v / vmax * (x1 - x0)
    rowh = (y1 - y0) / len(vals)
    for i, (lab, v, col) in enumerate(vals):
        yc = y0 + rowh * (i + 0.5)
        if v is None:
            continue
        s.rect(x0, yc - rowh * 0.3, sx(v) - x0, rowh * 0.6, col, 0.85)
        s.text(x0 - 12, yc + 5, lab, 14, "end")
        s.text(sx(v) + 10, yc + 5, f"{v:.1f} s per lookup", 14, "start", INK, "bold")
    if vals[0][1] and vals[1][1]:   # the two same-boot bars: bracket them and state the ratio
        bx = x0 - 190
        s.line(bx, y0 + rowh * 0.2, bx, y0 + rowh * 1.8, MUTED, 1.5)
        s.text(bx - 6, y0 + rowh * 1.0 + 4, "same boot", 11, "end", MUTED)
        s.text(40, 414, f"Same boot, same tier, same request sequence: Llama waits {vals[1][1] / vals[0][1]:.1f}× longer per lookup than Qwen.", 14, "start", INK, "bold")
    s.text(x0, y1 + 20, "mean wait per secondary-tier lookup (vLLM's own lookup_async_delay counter)", 12, fill=MUTED)
    # stall panel
    px = 820
    s.text(px, 150, "GPU fully stalled (sm = 0 and mem = 0)", 17, weight="bold")
    for i, (lab, on, off) in enumerate([("Llama", 36.9, 9.9), ("Qwen", 16.2, 9.9)]):
        y = 178 + i * 82
        col = RED if lab == "Llama" else BLUE
        s.text(px, y, f"{lab}   +{on - off:.1f} pp with the tier", 14, weight="bold")
        s.rect(px, y + 8, 6 * on, 14, col, 0.85); s.text(px + 6 * on + 8, y + 19, f"{on:.1f}%  tier on", 12)
        s.rect(px, y + 26, 6 * off, 14, MUTED, 0.6); s.text(px + 6 * off + 8, y + 37, f"{off:.1f}%  tier off", 12)
    s.text(px, 350, "Idle sampler at 250 ms, matched same-day pairs.", 12, fill=MUTED)
    s.text(px, 368, "The tier-induced stall is 4.2× larger on MHA — the", 12, fill=MUTED)
    s.text(px, 386, "same direction as the TTFT sign flip.", 12, fill=MUTED)
    # eliminated candidates, as a table
    ty = 452
    s.text(40, ty, "Five single-factor mechanisms eliminated, each pre-registered, each dosed on its own leg", 16, weight="bold")
    cx = (40, 400, 760)
    s.text(cx[0], ty + 26, "candidate", 12, "start", MUTED); s.text(cx[1], ty + 26, "what was dosed", 12, "start", MUTED)
    s.text(cx[2], ty + 26, "share of the Llama effect it explains", 12, "start", MUTED)
    s.line(40, ty + 32, 1240, ty + 32, GRID)
    for i, (cand, dose, share) in enumerate(ELIMINATED):
        y = ty + 50 + i * 23
        s.text(cx[0], y, cand, 14); s.text(cx[1], y, dose, 14); s.text(cx[2], y, share, 14, weight="bold")
    s.text(40, 648, "What this says: bytes predict which side a deployment lands on; the magnitude is set by how long the engine waits on the tier —", 13, fill=MUTED)
    s.text(40, 668, "and that wait is the drive's service latency at its saturated queue (fast 121–163 ms per I/O, slow 187–227); CPU power-saver reproduces it (230 ms); TRIM is under test.", 13, fill=MUTED)
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


GATE_RESULT_ARMS = {  # slide 9 (user, 08-28: option b -- the same-state series under the pinned CPU profile, boot C); swap to belady_rec_g10/gated_g10 when gate_pair_llama_v2 banks
    "always fetch":  "belady_rec_v9",
    "never fetch":   "bypass_v9",
    "with the gate": "gated_g9",
}
LMCACHE_ARMS = ("lm2_cpuonly", "lm2_disk", "lm2_disk_gated")   # 08-28 06:08 set: no disk / disk / disk + our gate
QWEN_GATE_PAIR = ("q_none", "q_gated")


def fig_gate_results(out):
    """Slide 9: the gate against the two simple choices on our stack, and inside LMCache's disk tier."""
    s = Svg("Does the gate beat the simple choices? Yes, on our stack and inside LMCache")
    s.text(40, 48, "Does the gate beat the simple choices?", 28, weight="bold")
    s.text(40, 82, "Yes \u2014 on our stack, and inside LMCache", 22, fill=GREEN, weight="bold")
    # left: our stack
    s.text(40, 128, "Our stack \u2014 Llama", 18, weight="bold")
    s.text(40, 148, "8 requests always in flight \u00b7 4,800 requests per run \u00b7 same SSD state for all three (7.9 vs 8.1 s per lookup)", 13, fill=MUTED)
    arms = [(lab, _summary(a)) for lab, a in GATE_RESULT_ARMS.items()]
    x0, x1 = 230, 540
    vmax = max((sm["ttft_mean"] for _, sm in arms if sm), default=1) * 1.2
    cols = {"always fetch": RED, "never fetch": MUTED, "with the gate": BLUE}
    for i, (lab, sm) in enumerate(arms):
        yc = 200 + i * 78
        s.text(x0 - 14, yc + 6, lab, 16, "end", INK, "bold" if lab == "with the gate" else "normal")
        if not sm:
            s.text(x0, yc + 6, "not run", 14, fill=MUTED); continue
        w = sm["ttft_mean"] / vmax * (x1 - x0)
        s.rect(x0, yc - 22, w, 44, cols[lab], 0.85)
        s.text(x0 + w + 10, yc + 6, f"{sm['ttft_mean']:.2f} s", 17, "start", INK, "bold")
    s.text(x0, 440, "mean time to first token", 12, fill=MUTED)
    d_never = delta_ms(GATE_RESULT_ARMS["never fetch"], GATE_RESULT_ARMS["with the gate"])
    d_always = delta_ms(GATE_RESULT_ARMS["always fetch"], GATE_RESULT_ARMS["with the gate"])
    sa, sg = _summary(GATE_RESULT_ARMS["always fetch"]), _summary(GATE_RESULT_ARMS["with the gate"])
    if d_never and d_always and sa and sg:
        s.text(40, 472, f"The gate beats the better simple choice by {-d_never[0] / 1000:.1f} s per request", 15, "start", INK, "bold")
        s.text(40, 494, f"(and always-fetch by {-d_always[0] / 1000:.1f} s); the slowest 1%: {sa['ttft_p99']:.0f} s \u2192 {sg['ttft_p99']:.0f} s.", 15, "start", INK, "bold")
    # right: LMCache
    px = 640
    s.text(px, 128, "LMCache \u2014 Llama, our gate dropped into their disk tier", 18, weight="bold")
    s.text(px, 148, "1,000 requests per run, same session \u00b7 LMCache 0.5.3 on its own vLLM 0.27.1", 13, fill=MUTED)
    cpu, disk, gated = LMCACHE_ARMS
    d1, d2, d3 = delta_ms(cpu, disk), delta_ms(disk, gated), delta_ms(cpu, gated)
    sc, sd, sgd = _summary(cpu), _summary(disk), _summary(gated)
    cards = []
    if d1 and sc and sd:
        cards.append(("Their disk tier alone", f"mean {-d1[0]:.0f} ms better \u2014 but the slowest 1% {sd['ttft_p99'] - sc['ttft_p99']:.1f} s worse ({sc['ttft_p99']:.1f} \u2192 {sd['ttft_p99']:.1f} s)", RED))
    if d2 and sd and sgd:
        cards.append(("With our gate inside it", f"a further {-d2[0]:.0f} ms better, and the tail back down ({sd['ttft_p99']:.1f} \u2192 {sgd['ttft_p99']:.1f} s)", BLUE))
    if d3:
        cards.append(("Gated disk vs no disk", f"{-d3[0]:.0f} ms better per request (t = {-d3[2]:.1f})", GREEN))
    for i, (head, body, tint) in enumerate(cards):
        y = 168 + i * 90
        s.rect(px, y, 600, 76, _blend(tint, 0.08)); s.rect(px, y, 5, 76, tint)
        s.text(px + 18, y + 28, head, 16, "start", INK, "bold")
        s.text(px + 18, y + 56, body, 14, fill=INK)
    # outcome band
    dq = delta_ms(*QWEN_GATE_PAIR)
    q_cost = f"{dq[0]:.0f} ms" if dq else "a little"
    s.rect(40, 536, 1200, 132, _blend(GREEN, 0.08)); s.rect(40, 536, 6, 132, GREEN)
    s.text(64, 574, "Keep the tier, gate the fetch. On Llama the gate beats both always-fetch and never-fetch,", 19, "start", INK, "bold")
    s.text(64, 605, "and removes the tail LMCache\u2019s disk tier adds. On Qwen, where fetching already pays, the gate", 19, "start", INK, "bold")
    s.text(64, 636, f"stays idle (0.03\u00d7 per request) and costs {q_cost} \u2014 use it only where fetching hurts (slide 6).", 19, "start", INK, "bold")
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def main(argv):
    out = argv[0] if argv else os.path.join(REPO, "slides", "08282026", "svg")
    os.makedirs(out, exist_ok=True)
    made = []
    for name, fn in [("tier_value_by_model.svg", fig_tier_value),
                     ("tier_value_by_model_full.svg", lambda o: fig_tier_value(o, full=True)),
                     ("gate_vs_load.svg", fig_gate_vs_load),
                     ("gate_vs_load_full.svg", lambda o: fig_gate_vs_load(o, full=True)), ("lookup_wait.svg", fig_lookup_wait),
                     ("gate_results.svg", fig_gate_results),
                     ("lookup_wait_full.svg", lambda o: fig_lookup_wait(o, full=True))]:
        fn(os.path.join(out, name)); made.append(name)
    print("wrote", ", ".join(made), "->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
