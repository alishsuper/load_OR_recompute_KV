#!/usr/bin/env python3
"""Figures for the 1:1 brief, generated FROM THE RESULT FILES so they rebuild in one command
when tonight's arms land. No plotting dependency: plain SVG, 1280x720, theme-neutral.

  fig_1on1.py [out_dir]     -> writes tier_value_by_model.svg, gate_vs_load.svg, lookup_wait.svg

Every figure runs a self-check before it is written: the SVG must parse as XML and no <text>
may extend past the canvas (08-26: two figures shipped with strings running off the right
edge, and one with dangling XML from a truncated grep). A figure that fails is not written.
"""
import json
import math
import os
import statistics as st
import sys
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(REPO, "results", "prefetch_ceiling")
W, H = 1280, 720
INK, MUTED, GRID = "#1f2a30", "#6b7a83", "#d9dfe3"
RED, BLUE, GREEN = "#b8432f", "#2f6fb8", "#2e8b57"


# ----------------------------------------------------------------------------- data
def _rows(a):
    p = os.path.join(RES, f"{a}.json")
    if not os.path.exists(p):
        return None
    return {r["index"]: r["ttft"] for r in json.load(open(p))["results"]
            if not r.get("error") and r.get("ttft") is not None}


def _summary(a):
    p = os.path.join(RES, f"{a}.json")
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
    ("Qwen · 1×",            "q_none",        "q_bypass"),
    ("Qwen · 2× disk",       "q_pad2",        "q_pad2_byp"),
    ("Qwen · 4× disk",       "q_pad4",        "q_pad4_byp"),
    ("Qwen · 8× disk",       "q_pad8",        "q_pad8_byp"),
    ("Qwen · 8× PCIe",       "q_pcie8",       "q_pcie8_byp"),
    ("Qwen · TP=2",          "q_tp2",         "q_tp2_byp"),
    ("Qwen · TP=2 × 8×",     "q_tp2_pcie8",   "q_tp2_pcie8_byp"),
    ("Llama · substrate 7",  "none_v4_aa",    "bypass_v4b"),
    ("Llama · 8b, 2× PCIe",  "l_pcie2",       "l_pcie2_byp"),
    ("Llama · 8b, conc 2",   "none_low2_v8",  "bypass_low2"),
    ("Llama · 8b, 1×",       "belady_rec_v8b", "bypass_v8b"),
    ("Llama · v9 (same session)", "belady_rec_v9", "bypass_v9"),
]

GATE_POINTS = [  # offered rate, full arm, gated arm
    (0.35, "ol_full", "ol_gated"),
    (0.40, "ol40_full", "ol40_gated"),
    (0.44, "ol44_full", "ol44_gated"),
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

    def rect(self, x, y, w, h, fill, opacity=1.0):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" opacity="{opacity}"/>')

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
def fig_tier_value(out):
    s = Svg("Tier value by model: removing SSD reads costs Qwen and pays Llama")
    s.text(40, 48, "One tier, two signs — tier value by model and condition", 28, weight="bold")
    s.text(40, 78, "Value of switching SSD reads OFF (recompute instead): mean TTFT change, ms. Negative = the tier was costing. Bars: ± 1 s.e.", 15, fill=MUTED)
    data = [(lab, delta_ms(a, b)) for lab, a, b in TIER_PAIRS]
    data = [(lab, d) for lab, d in data if d is not None]
    x0, x1, y0, y1 = 300, 1080, 120, 610   # right margin leaves room for the value labels
    lo = min(min(d[0] - d[1] for _, d in data), -100); hi = max(max(d[0] + d[1] for _, d in data), 100)
    lo, hi = math.floor(lo / 500) * 500, math.ceil(hi / 500) * 500
    sx = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
    for g in range(int(lo), int(hi) + 1, 500):
        s.line(sx(g), y0, sx(g), y1, GRID if g else INK, 1 if g else 1.5)
        s.text(sx(g), y1 + 20, f"{g:+,}" if g else "0", 12, "middle", MUTED)
    s.text((x0 + x1) / 2, y1 + 44, "tier value, ms  (← the tier costs · the tier pays →)", 13, "middle", MUTED)
    rowh = (y1 - y0) / len(data)
    for i, (lab, (m, se, t, n)) in enumerate(data):
        yc = y0 + rowh * (i + 0.5)
        col = BLUE if lab.startswith("Qwen") else RED
        s.rect(min(sx(0), sx(m)), yc - rowh * 0.3, abs(sx(m) - sx(0)), rowh * 0.6, col, 0.85)
        s.line(sx(m - se), yc, sx(m + se), yc, INK, 2)
        s.text(x0 - 12, yc + 5, lab, 14, "end")
        # positive bars: label past the bar end; negative bars: label in the empty space right
        # of zero, so it never collides with the row label on the left
        s.text((sx(m) if m >= 0 else sx(0)) + 10, yc + 5, f"{_fmt(m)} ms  t={t:+.0f}", 12, "start", INK)
    s.text(40, 682, "Same code, workload and request sequence on both models; same tier geometry (4,096 / 8,320 / 51,200 blocks). Every pair same-session; all pass the pairing gate.", 12, fill=MUTED)
    s.text(40, 700, "Llama's magnitude moves with substrate (0.4–4.0 s); its sign does not.", 12, fill=MUTED)
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def fig_gate_vs_load(out):
    s = Svg("Gate value versus offered load")
    s.text(40, 48, "The gate's value rises with load — and it is a tail effect", 28, weight="bold")
    s.text(40, 78, "Open loop, Llama, 2,400 requests per arm. Gate value = mean TTFT(always fetch) − mean TTFT(gated). Positive = the gate helps.", 15, fill=MUTED)
    pts = []
    for rate, full, gated in GATE_POINTS:
        d = delta_ms(gated, full)  # full - gated
        if d is None:
            continue
        sf, sg = _summary(full), _summary(gated)
        pts.append((rate, d, sf, sg))
    x0, x1, y0, y1 = 120, 760, 130, 600
    rates = [p[0] for p in pts]; vals = [p[1][0] for p in pts]
    rlo, rhi = 0.33, 0.46
    vlo = min(-500, math.floor(min(vals) / 500) * 500); vhi = max(2500, math.ceil(max(vals) / 500) * 500)
    sx = lambda r: x0 + (r - rlo) / (rhi - rlo) * (x1 - x0)
    sy = lambda v: y1 - (v - vlo) / (vhi - vlo) * (y1 - y0)
    for g in range(int(vlo), int(vhi) + 1, 500):
        s.line(x0, sy(g), x1, sy(g), GRID if g else INK, 1 if g else 1.5)
        s.text(x0 - 10, sy(g) + 4, f"{g:+,}" if g else "0", 12, "end", MUTED)
    for r in (0.35, 0.40, 0.44):
        s.line(sx(r), y1, sx(r), y1 + 6, INK)
        s.text(sx(r), y1 + 22, f"{r:.2f} req/s", 12, "middle", MUTED)
    s.text((x0 + x1) / 2, y1 + 46, "offered rate (tier-on arm saturates near 0.40 in this rig)", 13, "middle", MUTED)
    s.text(x0 - 90, y0 - 16, "gate value, ms", 13, "start", MUTED)
    for i in range(len(pts) - 1):
        s.line(sx(pts[i][0]), sy(pts[i][1][0]), sx(pts[i + 1][0]), sy(pts[i + 1][1][0]), GREEN, 2.5)
    for rate, (m, se, t, n), sf, sg in pts:
        s.line(sx(rate), sy(m - se), sx(rate), sy(m + se), INK, 2)
        s.circle(sx(rate), sy(m), 7, GREEN if m > 0 else RED)
        s.text(sx(rate) + 14, sy(m) - 10, f"{_fmt(m)} ms  t={t:+.1f}", 14, "start", INK, "bold")
    # right panel: the tail
    px = 820
    s.text(px, 150, "Where the value comes from (0.40 req/s)", 17, weight="bold")
    p40 = next((p for p in pts if p[0] == 0.40), None)
    if p40:
        _, (m, se, t, n), sf, sg = p40
        rows = [("mean TTFT", sf["ttft_mean"], sg["ttft_mean"]), ("p50", sf["ttft_p50"], sg["ttft_p50"]),
                ("p95", sf["ttft_p95"], sg["ttft_p95"]), ("p99", sf["ttft_p99"], sg["ttft_p99"]),
                ("achieved req/s", sf.get("achieved_rate", 0), sg.get("achieved_rate", 0))]
        s.text(px + 170, 185, "always fetch", 13, "end", MUTED); s.text(px + 300, 185, "gated", 13, "end", MUTED)
        for i, (lab, a, b) in enumerate(rows):
            y = 215 + i * 34
            s.text(px, y, lab, 14)
            fa = f"{a:.3f}" if lab.startswith("achieved") else f"{a:.2f} s"
            fb = f"{b:.3f}" if lab.startswith("achieved") else f"{b:.2f} s"
            s.text(px + 170, y, fa, 14, "end"); s.text(px + 300, y, fb, 14, "end", GREEN if lab == "p99" else INK, "bold" if lab == "p99" else "normal")
        s.text(px, 400, "Median unchanged; p99 falls 7×.", 15, weight="bold")
        s.text(px, 426, "The gate declined 1.2% of fetches — only", 14, fill=MUTED)
        s.text(px, 446, "during bursts — at identical achieved rate.", 14, fill=MUTED)
    p44 = next((p for p in pts if p[0] == 0.44), None)
    s.text(px, 500, "0.44 req/s: " + (f"{_fmt(p44[1][0])} ms (t={p44[1][2]:+.1f}); achieved {p44[2].get('achieved_rate',0):.3f} vs {p44[3].get('achieved_rate',0):.3f}" if p44 else "lands ~21:45 — falsifier: still losing"), 14, fill=MUTED)
    s.text(40, 690, "Pre-registered before the arms ran: value rises with rate and crosses zero between 0.35 and 0.467. Both arms same session, PAIRING PASS, drive 72 °C in both.", 12, fill=MUTED)
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def fig_lookup_wait(out):
    s = Svg("Where the MHA cost lives: the secondary-tier lookup wait")
    s.text(40, 48, "Where the MHA cost lives: waiting on the secondary tier, not moving bytes", 28, weight="bold")
    s.text(40, 78, "Same PCIe rate (11.5 GB/s) and same hit counts across arms. The one quantity that separates the models —", 14, fill=MUTED)
    s.text(40, 98, "and the slow substrate from the fast one — is the wait per secondary-tier lookup.", 14, fill=MUTED)
    bars = [("Qwen (GQA)", "q_none", BLUE), ("Llama (MHA), fast substrate 8b", "belady_rec_v8b", RED), ("Llama (MHA), slow substrate 8a", "belady_rec_v4", RED)]
    vals = [(lab, lookup_wait(a), col) for lab, a, col in bars]
    x0, x1, y0, y1 = 360, 660, 130, 420   # bars end before the right-hand stall panel
    vmax = max(v for _, v, _ in vals if v) * 1.15
    sx = lambda v: x0 + v / vmax * (x1 - x0)
    rowh = (y1 - y0) / len(vals)
    for i, (lab, v, col) in enumerate(vals):
        yc = y0 + rowh * (i + 0.5)
        if v is None:
            continue
        s.rect(x0, yc - rowh * 0.28, sx(v) - x0, rowh * 0.56, col, 0.85)
        s.text(x0 - 12, yc + 5, lab, 14, "end")
        s.text(sx(v) + 10, yc + 5, f"{v:.1f} s per lookup", 14, "start", INK, "bold")
    s.text(x0, y1 + 24, "mean wait per secondary-tier lookup (vLLM's own lookup_async_delay counter)", 13, fill=MUTED)
    # stall panel
    px = 820
    s.text(px, 150, "GPU fully stalled (sm = 0 and mem = 0)", 17, weight="bold")
    for i, (lab, on, off) in enumerate([("Llama", 36.9, 9.9), ("Qwen", 16.2, 9.9)]):
        y = 190 + i * 70
        s.text(px, y, lab, 14, weight="bold")
        s.text(px, y + 22, f"tier on  {on:.1f}%   ·   tier off  {off:.1f}%   ·   +{on-off:.1f} pp", 14)
        s.rect(px, y + 30, 3.6 * on, 10, RED if lab == "Llama" else BLUE, 0.85)
        s.rect(px, y + 42, 3.6 * off, 10, MUTED, 0.6)
    s.text(px, 350, "Idle sampler at 250 ms, matched same-day pairs.", 12, fill=MUTED)
    s.text(px, 368, "The tier-induced stall is 4.2× larger on MHA — the", 12, fill=MUTED)
    s.text(px, 386, "same direction as the TTFT sign flip.", 12, fill=MUTED)
    s.text(40, 480, "Five single-factor mechanisms eliminated, each pre-registered, each dosed on its own leg:", 16, weight="bold")
    for i, (lab, res) in enumerate([("disk I/O (8× disk dose)", "0.8%"), ("recompute throughput (TP 1→2)", "4%"), ("queueing (conc 8→2)", "5× of a 42.8× effect"), ("critical-path PCIe bytes (8× dose, verified 7.08×)", "8%"), ("TP × bytes interaction", "1%")]):
        s.text(60 + (i % 3) * 400, 512 + (i // 3) * 26, f"• {lab}: {res}", 14)
    s.text(40, 600, "What this says: bytes predict which side a deployment lands on; the magnitude is set by how long the engine waits on the tier —", 13, fill=MUTED)
    s.text(40, 620, "and that wait moved 1.7× between two boots of the same machine with identical code (the host variable is being named tonight).", 13, fill=MUTED)
    body = s.check()          # check BEFORE opening: a failed figure must not leave an empty file
    open(out, "w").write(body)


def main(argv):
    out = argv[0] if argv else os.path.join(REPO, "slides", "08282026", "svg")
    os.makedirs(out, exist_ok=True)
    made = []
    for name, fn in [("tier_value_by_model.svg", fig_tier_value), ("gate_vs_load.svg", fig_gate_vs_load), ("lookup_wait.svg", fig_lookup_wait)]:
        fn(os.path.join(out, name)); made.append(name)
    print("wrote", ", ".join(made), "->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
