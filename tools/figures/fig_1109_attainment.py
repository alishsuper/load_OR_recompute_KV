#!/usr/bin/env python3
"""The 11-16 folder's attainment slides (11-05; the user: "yes, start the attainment analysis now"): beside the mean-TTFT tables, the
tail (p95, p99) and SLO attainment at M x R(P), the way Prof. Du's group reports results (SlackServe). Data: slides/11162026/data/
attainment.json from tools/analysis/attainment.py. One slide beside 16 (B) and one beside decision_2_P (P2's two sessions); 11-09: H, E2L and G
have their own.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
from fig_1on1 import INK, MUTED, GRID, GREEN, Svg  # noqa: E402
from fig_0831 import head, write, AMBER  # noqa: E402
from fig_0903 import fit, footer, para, card, qline  # noqa: E402
from fig_1019 import two_row_header, wrap  # noqa: E402

RED, BLUE = "#c0392b", "#2a78d6"
DECK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "slides", "11162026")
MS = (2, 4, 6)
COLS = ((40, 300, "ARM", ""), (304, 384, "MEAN", "TTFT, s"), (388, 468, "P50", "s"), (472, 552, "P95", "s"), (556, 636, "P99", "s"),
        (640, 830, "WITHIN 2 x R(P)", "attainment"), (834, 1024, "WITHIN 4 x R(P)", "attainment"), (1028, 1240, "WITHIN 6 x R(P)", "attainment"))
NOTE = ("R(P): the model's prefill cost per token on the quiet drive at the busy load (the offline estimate's constant) times the request's "
        "prompt tokens -- the first-token time with no wait, about 1.7-1.9 s here. A request attains an SLO when its TTFT is within M x R(P), "
        "M = 2, 4, 6 (SlackServe's SLO classes use the same three multipliers). Green: the best of each column within a group.")


def data(name):
    return json.load(open(os.path.join(DECK, "data", name)))


def _y_end(groups, y0, row_h, gap):
    """Where the column lines end: the last row's rule."""
    return y0 + sum(22 + len(g["arms"]) * row_h for g in groups) + (len(groups) - 1) * (gap - row_h) - row_h + 12


def _table(s, groups, y0, row_h=30, gap=38, size=12):
    y = y0
    for g in groups:
        fit(s, 40, y, g["title"] + f" (R(P) = {g['r_ref_s']:.2f} s: deadlines " + " / ".join(f"{m * g['r_ref_s']:.1f}" for m in MS) + " s)", size, right=1240, fill=INK, weight="bold")
        y += 22
        banked = {k: a for k, a in g["arms"].items() if "mean" in a}
        best = {}
        if banked:
            for col in ("mean", "p50", "p95", "p99"):
                best[col] = min(a[col] for a in banked.values())
            for m in MS:
                best[str(m)] = max(a["att"][str(m)] for a in banked.values())
        for k, a in g["arms"].items():
            fit(s, 40, y, a["name"], size, right=300, fill=BLUE if k in "gcdf" else INK, weight="bold" if k in "gcdf" else None)   # 11-09 (the user): E2 (f) is a decision-2 version too
            if "mean" not in a:
                fit(s, 304, y, "not banked yet" if a["missing"] else "--", size - 1, right=636, fill=MUTED)
            else:
                for (x0, x1), col in zip(((304, 384), (388, 468), (472, 552), (556, 636)), ("mean", "p50", "p95", "p99")):
                    b = abs(a[col] - best[col]) < 1e-9
                    fit(s, x0, y, f"{a[col]:.2f}", size + 1, right=x1, fill=GREEN if b else INK, weight="bold" if b else None)
                for (x0, x1), m in zip(((640, 830), (834, 1024), (1028, 1240)), MS):
                    v = a["att"][str(m)]; b = abs(v - best[str(m)]) < 1e-9
                    fit(s, x0, y, f"{100 * v:.1f} %", size + 1, right=x1, fill=GREEN if b else INK, weight="bold" if b else None)
            s.line(40, y + 10, 1240, y + 10, GRID, 0.5)
            y += row_h
        y += gap - row_h
    return y


def fig_16_3(out):
    d = data("attainment.json")["16_2"]
    s = Svg("Slide 16.3: the shared-drive runs of slide 16.2 read as Prof. Du's group reads results -- tail TTFT (p95, p99) and SLO "
            "attainment at 2, 4 and 6 times the low-load first-token time, per arm and model, requests pooled over both runs")
    qline(s, "SLO")
    head(s, "The shared drive, read as SLO attainment and tail", "Slide 16.2's arms (B): both runs pooled, 1,000 requests each; mean, tail and the share within M x R(P).")
    two_row_header(s, COLS, _y_end(d, 164, 30, 38))
    y = _table(s, d, 164)
    card(s, 40, y + 4, 1200, 70, AMBER, tint=0.06)
    para(s, 58, y + 26, wrap(NOTE, 11, 1160), size=11, lh=14, right=1230, fill=INK)
    g3, gq = d[0]["arms"], d[1]["arms"]
    txt = "The cells fill as the runs bank."
    if "mean" in g3.get("z", {}) and "mean" in gq.get("z", {}):
        txt = (f"At 4 x R(P), decision 1 attains {100 * g3['z']['att']['4']:.0f} % on Llama-3 and {100 * gq['z']['att']['4']:.0f} % on Qwen2.5, against "
               f"{100 * g3['n']['att']['4']:.0f} / {100 * gq['n']['att']['4']:.0f} % for always-recompute and {100 * g3['a']['att']['4']:.0f} / {100 * gq['a']['att']['4']:.0f} % for always-load.")
    footer(s, 694, txt, 15)
    write(s, out)


def fig_decision_2_P_1(out):
    d = data("attainment.json")["decision_2_P"]
    s = Svg("Slide decision_2_P.1: the shared-host runs read as SLO attainment and tail -- P2 (both sessions; H's session is on decision_2_H.1), per arm: mean, p50, p95, p99 TTFT "
            "and the share of requests within 2, 4 and 6 times the low-load first-token time")
    qline(s, "SLO")
    head(s, "The shared host, read as SLO attainment and tail", "P2, both sessions (Llama-3-8B, up to 16, a 4 GB tier, another job writing half the run): per arm, mean, tail and the share within M x R(P).")
    two_row_header(s, COLS, _y_end(d, 164, 18, 24))                        # 11-06: tighter rows, the note is on slide 16.3; 11-09: P2 a4 / b4 only (H moved)
    y = _table(s, d, 164, row_h=18, gap=24, size=10)
    fit(s, 40, y + 4, "R(P), M and the attainment rule as on slide 16.3. Green: the best of each column within a group.", 9, right=1240, fill=MUTED)
    # 11-09: from the data -- the fixed sentence ("the preload 2-4x") held with H's block on this slide; P2 alone has the preload at 1.5-2.0x
    g = [x for x in d if all("p99" in x["arms"].get(k, {}) for k in "azpn")]
    rng = lambda v: f"{min(v):.1f}x" if f"{min(v):.1f}" == f"{max(v):.1f}" else f"{min(v):.1f}-{max(v):.1f}x"  # noqa: E731
    if g:
        ra = [x["arms"]["a"]["p99"] / x["arms"]["z"]["p99"] for x in g]; rp = [x["arms"]["p"]["p99"] / x["arms"]["z"]["p99"] for x in g]
        flat = all(min((k for k in x["arms"] if "p99" in x["arms"][k]), key=lambda k: x["arms"][k]["p99"]) == "n" for x in g)
        txt = (f"Under the writer, always-load's p99 is {rng(ra)} decision 1's and the plain preload's {rng(rp)}"
               + ("; always-recompute keeps the flattest tail." if flat else "."))
    else:
        txt = "The cells fill as the runs bank."
    footer(s, 694, txt, 15)
    write(s, out)


# 11-07 (task S, part 3): the per-model goal-1 slides read the same way; one figure per model, the key names the slide and the CELLS group
D2_ATT = {"decision_2_L31": ("L31", "Llama-3.1-8B", "Llama-3.1", "g6 / h6", 16, 4), "decision_2_Q14": ("Q14", "Qwen3-14B", "Qwen3-14B", "p6 / q6", 16, 4),
          "decision_2_H31": ("H31", "Llama-3.1-8B", "Llama-3.1 at up to 32", "m8 / p8", 32, 8),   # 11-08: (task, model, short, sessions, load, tier)
          "decision_2_Q3": ("Q3", "Qwen3-8B", "Qwen3-8B", "f5 / j5", 16, 4),                         # 11-09
          "decision_2_E2_L31": ("E2L", "Llama-3.1-8B", "Llama-3.1 with E2", "q7 / q8", 16, 4),       # 11-09 (the user): the slides that had none
          "decision_2_H": ("H", "Llama-3-8B", "Llama-3-8B at up to 32", "x3 only", 32, 8)}


def _fig_d2_attainment(out, key):
    task, model, short, sessions, load, tier = D2_ATT[key]
    d = data("attainment.json")[key]
    if not any("mean" in a for g in d for a in g["arms"].values()):      # 11-07 (the user): a slide exists only once its task runs
        return False
    s = Svg(f"Slide {key}.1: {task}'s shared-host runs on {model} read as SLO attainment and tail -- both sessions, per arm: mean, p50, p95, p99 TTFT "
            "and the share of requests within 2, 4 and 6 times the low-load first-token time")
    qline(s, "SLO")
    head(s, f"The shared host on {short}, read as SLO attainment and tail", f"{task} (sessions {sessions}; {model}, up to {load}, a {tier} GB tier, another job writing half the run): per arm, mean, tail and the share within M x R(P).")
    two_row_header(s, COLS, _y_end(d, 164, 18, 24))
    y = _table(s, d, 164, row_h=18, gap=24, size=10)
    fit(s, 40, y + 4, "R(P), M and the attainment rule as on slide 16.3. Green: the best of each column within a group. Cells fill as the arms bank.", 9, right=1240, fill=MUTED)
    banked = [g for g in d if any("mean" in a for a in g["arms"].values())]
    if banked:
        best = {g["title"].split(":")[0]: min((a for a in g["arms"].values() if "mean" in a), key=lambda a: a["p99"])["name"] for g in banked}
        txt = "Flattest tail (p99) so far: " + "; ".join(f"{k}: {v}" for k, v in best.items()) + "."
    else:
        txt = f"{task} has not banked an arm yet; the cells fill as its sessions run."
    footer(s, 694, txt, 15)
    write(s, out)


def fig_decision_2_Q14_1(out):
    return _fig_d2_attainment(out, "decision_2_Q14")


def fig_decision_2_Q3_1(out):
    return _fig_d2_attainment(out, "decision_2_Q3")


def fig_decision_2_E2_L31_1(out):
    return _fig_d2_attainment(out, "decision_2_E2_L31")


def fig_decision_2_H_1(out):
    return _fig_d2_attainment(out, "decision_2_H")


def fig_decision_1_G_1(out):
    """11-09 (the user): decision_1_G's six cells -- decision 1 against the estimate after Mooncake (T215), three models at up to 8 and 32
    requests offered -- read as SLO attainment and tail, the two runs of a cell pooled."""
    d = data("attainment.json").get("decision_1_G")
    if not d or not any("mean" in a for g in d for a in g["arms"].values()):
        return False
    s = Svg("Slide decision_1_G.1: decision 1 against the estimate after Mooncake (slide decision_1_G) read as SLO attainment and tail -- three "
            "models at up to 8 and up to 32 requests offered, the two runs of each cell pooled: mean, p50, p95, p99 TTFT and the share of requests "
            "within 2, 4 and 6 times the low-load first-token time")
    qline(s, "SLO")
    head(s, "Decision 1 against the estimate, read as SLO attainment and tail",
         "G's six cells (slide decision_1_G): the two runs of each pooled; per arm, mean, tail and the share within M x R(P).")
    two_row_header(s, COLS, _y_end(d, 164, 18, 24))
    y = _table(s, d, 164, row_h=18, gap=24, size=10)
    fit(s, 40, y + 4, "R(P), M and the attainment rule as on slide 16.3. Green: the best of each column within a group.", 9, right=1240, fill=MUTED)
    both = [g for g in d if all("mean" in g["arms"].get(k, {}) for k in "ez")]
    if both:
        att = sum(1 for g in both if g["arms"]["z"]["att"]["4"] >= g["arms"]["e"]["att"]["4"] - 1e-9)
        tail = sum(1 for g in both if g["arms"]["z"]["p99"] <= g["arms"]["e"]["p99"] + 1e-9)
        txt = (f"Decision 1 attains at least the estimate's share within 4 x R(P) in {att} of {len(both)} cells, "
               f"and its p99 is no worse in {tail} of {len(both)}.")
    else:
        txt = "The cells fill as the runs bank."
    footer(s, 694, txt, 15)
    write(s, out)


def fig_decision_2_H31_1(out):
    return _fig_d2_attainment(out, "decision_2_H31")


def fig_decision_2_L31_1(out):
    return _fig_d2_attainment(out, "decision_2_L31")


def fig_17_2(out):
    """11-06 (the user: results closer to Prof. Du's lab's style): slide 17's arms by load, in SlackServe's Table-5 shape -- per policy, the
    attainment at 4 x R(P) and the p99 TTFT at each load, and the average across loads; the best of each column green."""
    d = data("attainment.json")["17_2"]
    s = Svg("Slide 17.2: Llama-3 at up to 8, 16 and 32 on the quiet drive (slide 17's arms) read as SLO attainment and tail -- per policy, the share "
            "of requests within 4 x R(P) and the p99 TTFT at each load, and the average across loads, the way SlackServe's Table 5 reads results")
    qline(s, "SLO")
    head(s, "Llama-3 by load, read as SLO attainment and tail", "Slide 17's arms (the quiet drive, two sessions a cell): per policy, attainment at 4 x R(P) and p99 TTFT at each load; the average across loads.")
    loads = [g["title"].split(", ")[1] for g in d]
    kinds = [k for k in ("n", "a", "z", "p", "w") if any(k in g["arms"] for g in d)]
    cols = [(40, 330, "POLICY", "")]
    x = 334
    for ld in loads:
        cols.append((x, x + 120, ld.upper(), "within 4 x R(P)")); cols.append((x + 124, x + 214, "P99", "TTFT, s")); x += 218
    cols.append((x, x + 120, "AVERAGE", "attainment")); cols.append((x + 124, 1240, "AVG P99", "s"))
    cols = tuple(cols)
    y0 = 170; row_h = 40
    two_row_header(s, cols, y0 + (len(kinds) - 1) * row_h + 20)
    att = {k: [g["arms"][k]["att"]["4"] if k in g["arms"] and "att" in g["arms"][k] else None for g in d] for k in kinds}
    p99 = {k: [g["arms"][k]["p99"] if k in g["arms"] and "p99" in g["arms"][k] else None for g in d] for k in kinds}
    avg = lambda v: (sum(x for x in v if x is not None) / sum(1 for x in v if x is not None)) if any(x is not None for x in v) else None  # noqa: E731
    best_att = [max((att[k][i] for k in kinds if att[k][i] is not None), default=None) for i in range(len(d))]
    best_p99 = [min((p99[k][i] for k in kinds if p99[k][i] is not None), default=None) for i in range(len(d))]
    full = [k for k in kinds if all(v is not None for v in att[k])]                     # the average compares policies run at every load
    best_avg_att = max((avg(att[k]) for k in full), default=None); best_avg_p99 = min((avg(p99[k]) for k in full), default=None)
    for i, k in enumerate(kinds):
        y = y0 + i * row_h
        fit(s, 40, y, NAME_17_2.get(k, k), 12, right=330, fill=BLUE if k == "w" else INK, weight="bold" if k in "zw" else None)
        x = 334
        for j in range(len(d)):
            a, p = att[k][j], p99[k][j]
            if a is None:
                fit(s, x, y, "--", 12, right=x + 120, fill=MUTED); fit(s, x + 124, y, "--", 12, right=x + 214, fill=MUTED)
            else:
                ba = abs(a - best_att[j]) < 1e-9; bp = abs(p - best_p99[j]) < 1e-9
                fit(s, x, y, f"{100 * a:.1f} %", 14, right=x + 120, fill=GREEN if ba else INK, weight="bold" if ba else None)
                fit(s, x + 124, y, f"{p:.2f}", 14, right=x + 214, fill=GREEN if bp else INK, weight="bold" if bp else None)
            x += 218
        if k in full:
            aa, pp = avg(att[k]), avg(p99[k]); ba = abs(aa - best_avg_att) < 1e-9; bp = abs(pp - best_avg_p99) < 1e-9
            fit(s, x, y, f"{100 * aa:.1f} %", 14, right=x + 120, fill=GREEN if ba else INK, weight="bold" if ba else None)
            fit(s, x + 124, y, f"{pp:.2f}", 14, right=1240, fill=GREEN if bp else INK, weight="bold" if bp else None)
        else:
            fit(s, x, y, "not at every load", 10, right=1240, fill=MUTED)
        s.line(40, y + 14, 1240, y + 14, GRID, 0.5)
    y = y0 + len(kinds) * row_h + 10
    r = d[0]["r_ref_s"]
    para(s, 40, y + 8, wrap(f"R(P) = {d[0]['p_ref_us']} us/token x the prompt's tokens (mean {d[0]['tokens_mean']:,.0f}: {r:.2f} s); a request attains the SLO when its TTFT is within 4 x R(P). "
                            "Each cell pools the two sessions of a cell (2,000 requests); always-recompute at 16 and 32 is one session each (T230). "
                            "The decision-2 arm is the gated timing choice of slides 20-21 (T208 / T209 at 8 and 16, T213's sessions at 32).", 10, 1200), size=10, lh=13, right=1240, fill=MUTED)
    para(s, 40, y + 56, wrap("Read with care: up to 16 and up to 32 are closed-loop loads beyond the engine's capacity (mean TTFT 10-45 s against a 6.8 s deadline), so every "
                             "policy misses most deadlines there and the policies separate only in the tail. SlackServe's view is attainment against the OFFERED RATE "
                             "with open-loop arrivals; that sweep is planned after P2 (the user, 11-06).", 10, 1200), size=10, lh=13, right=1240, fill=INK)
    txt = "The cells fill as the arms bank."
    if "z" in full and "w" in full:
        txt = (f"Averaged across loads, decision 1 attains {100 * avg(att['z']):.0f} % within 4 x R(P) and decision 1 + 2 {100 * avg(att['w']):.0f} %, "
               f"against {100 * avg(att['a']):.0f} % for always-load; p99 {avg(p99['z']):.1f} / {avg(p99['w']):.1f} / {avg(p99['a']):.1f} s.")
    footer(s, 694, txt, 15)
    write(s, out)


NAME_17_2 = {"n": "Always-recompute", "a": "Always-load (LMCache as shipped)", "z": "Decision 1", "p": "Decision 1 + plain preload", "w": "Decision 1 + decision 2"}
ATTAINMENT_FIGURES = (("16_3_attainment_on_the_shared_drive", fig_16_3), ("17_2_attainment_by_load", fig_17_2), ("decision_2_P_1_attainment", fig_decision_2_P_1), ("decision_2_L31_1_attainment", fig_decision_2_L31_1), ("decision_2_Q14_1_attainment", fig_decision_2_Q14_1), ("decision_2_H31_1_attainment", fig_decision_2_H31_1), ("decision_2_Q3_1_attainment", fig_decision_2_Q3_1),
                      ("decision_2_E2_L31_1_attainment", fig_decision_2_E2_L31_1), ("decision_2_H_1_attainment", fig_decision_2_H_1), ("decision_1_G_1_attainment", fig_decision_1_G_1))


def main(argv):
    deck = argv[1] if len(argv) > 1 else DECK
    os.makedirs(os.path.join(deck, "svg"), exist_ok=True)
    for name, fn in ATTAINMENT_FIGURES:
        if fn(os.path.join(deck, "svg", name + ".svg")) is False:
            print("skipped (its task has not started):", name); continue
        print("wrote", name)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
