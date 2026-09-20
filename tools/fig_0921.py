#!/usr/bin/env python3
"""Figures for the Mon 2026-09-21 meeting: seven slides answering the professors' three points of 09-14.

    fig_0921.py [meeting_dir]  -> <meeting_dir>/svg/*.svg          (default: slides/09212026)

What they said on 09-14 (docs/meetings/meeting_2026-09-14_feedback.md) and where each answer is:
  1. "there is already a paper on this" (FairCache, TPDS 2026)      -> slide 2: a different decision at a different layer
  2. "decide by token size" (LMCache sec 8.7's own sentence)          -> slide 3: tokens cancel; run here it never fires;
                                                                        shipped by LMCache as a setting, calibrated by
                                                                        py-kvcache (the 09-20 sweep), fitted by T104
  3. "give us a methodology proposal from the literature"            -> slide 4 (the ladder) + docs/proposal/
  and what is new since Monday: slide 5 (T102, one configuration for both models), slide 6 (T96, Qwen beyond the page
  cache); slide 7 is what the next step needs.

Same discipline as the 09-14 deck: every measured number is registered in FACTS with the register field (or note) it
comes from and the test greps that source; every quotation is in QUOTES and the test greps it in the PDF's text; a
result that is not banked yet is drawn as PENDING with its registered passes-if / fails-if, never as a number.
Same SVG dialect: 1280x720, no <tspan>, no marker-end, no stroke-dasharray, no opacity; every string through fit().
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import INK, MUTED, RED, BLUE, GREEN, Svg, _blend                          # noqa: E402
from fig_0831 import rrect, head, write, AMBER, PURPLE, SLATE                             # noqa: E402
from fig_0903 import fit, flow, label, box, arrow_v, arrow_h, badge, footer, centered     # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "09212026")
GPU_C, IO_C, OURS_C = BLUE, RED, AMBER
Q = "data/task_queue.json"; R = "data/risk_register.json"
BINDING = "results/notes/mtds_eq9_binding_2026-09-10.md"
PYKV = "docs/analysis/reference_notes/py-kvcache-2609.11744.md"

SLIDES = {1: ("01_what_you_asked", "your three points"), 2: ("02_faircache_vs_ours", "point 1"),
          3: ("03_token_size_rule", "point 2"), 4: ("04_the_ladder", "point 3: the method"),
          5: ("05_one_config_both_models", "new since Monday"), 6: ("06_qwen_beyond_page_cache", "new since Monday"),
          7: ("07_what_the_next_step_needs", "the ask")}

# printed string -> (the exact substring that must be in the source, source file, locator)
FACTS = {
    "0 of 575": ("declined 0 of 575", Q, "tasks[T82].result"), "+11 ± 103": ("+11 +/- 103", Q, "tasks[T82].result"),
    "84%": ("declined 84%", Q, "tasks[T82].result"), "+54 ± 30": ("+54 +/- 30", Q, "tasks[T82].result"),
    "+3,373 ± 105": ("+3,373 +/- 105", Q, "tasks[T76].result"), "−2,859": ("-2,859", Q, "tasks[T76].result"),
    "+20 ± 63": ("+20 +/- 63", Q, "tasks[T76].result"), "2,232 → 621 GB": ("2,232 -> 621 GB", Q, "tasks[T76].result"),
    "−23 ± 13": ("-23 +/- 13", Q, "tasks[T53].result"), "+1,033 ± 36": ("+1,033 +/- 36", Q, "tasks[T53].result"),
    "−2,388 ± 60": ("-2,388 +/- 60", Q, "tasks[T53].result"),
    "+925 ± 56": ("+925 +/- 56", Q, "tasks[T58].result"),
    "−511": ("-511", Q, "tasks[T80].result"), "−695": ("-695", Q, "tasks[T90].result"), "−274": ("-274", Q, "tasks[T91].result"),
    "767": ("767.1", BINDING, "text"), "274": ("| 274 |", BINDING, "text"),
    "562 TB": ("562 TB written", R, "risks[16].state"), "55%": ("55% used", R, "risks[16].state"),
    # T104 (the short-hit regime, fitted) and T100 (the prior-art sweep), both 09-20
    "+0.80 ms": ("+0.80 ms", Q, "tasks[T104].result"), "+0.19 ms": ("+0.19 ms", Q, "tasks[T104].result"),
    "11 tokens": ("at most 11 tokens", Q, "tasks[T104].result"), "9,485": ("9,485 completed Llama-2 loads", Q, "tasks[T104].result"),
    "5,476": ("5,476 Qwen loads", Q, "tasks[T104].result"), "56.3%": ("56.3% vs 50.1%", Q, "tasks[T104].result"),
    "50.1%": ("56.3% vs 50.1%", Q, "tasks[T104].result"), "+1,078 ms": ("+1,078 ms in store-all arms", Q, "tasks[T104].result"),
    "+270 ms": ("+270 ms under admission", Q, "tasks[T104].result"),
    "min_retrieve_tokens": ("min_retrieve_tokens, a static token count, default off, since v0.3.14", Q, "tasks[T100].result"),
    "6,203": ("6,203 token SSD break-even", PYKV, "text"), "2025-10": ("by default since 2025-10-10", Q, "tasks[T100].result"),
    # T96 (Qwen beyond the page cache), banked 09-20
    "6,051": ("cpu-only 6,051", Q, "tasks[T96].result"), "3,706": ("+disk 3,706", Q, "tasks[T96].result"),
    "3,728": ("+disk+rule 3,728", Q, "tasks[T96].result"), "−2,340 ± 56": ("-2,340 +/- 56", Q, "tasks[T96].result"),
    "+19 ± 11": ("+19 +/- 11", Q, "tasks[T96].result"), "0 of 627": ("declined 0 of 627", Q, "tasks[T96].result"),
    "120.2 GB": ("120.2 GB = 82%", Q, "tasks[T96].result"), "82%": ("120.2 GB = 82%", Q, "tasks[T96].result"),
    "19.7 GB": ("T53's disk arm: 19.7 GB", Q, "tasks[T96].result"), "24.6 GB": ("true page cache ~24.6 GB", Q, "tasks[T96].result"),
}
# quotations, grepped in the PDF text by the test (whitespace-normalised, hyphenation joined)
QUOTES = {
    "reference_papers/FairCache_Demystifying_Cache-Induced_Unfairness_in_Multi-Tenant_Large_Language_Model_Serving.pdf": [
        "the serving system retrieves the hit KV cache from the off-GPU caching layer to the GPU HBM rather than recomputing it",
        "We obtain these coefficients via one-time offline profiling",
        "1:10.71:0.07",
    ],
    "reference_papers/02_LMCache.pdf": [
        "loading should be enabled only when the context length surpasses the crossover point where loading becomes faster than prefilling",
    ],
    "reference_papers/py-kvcache-2609.11744.pdf": [
        "Nothing is measured or fitted while serving.",
        "A static threshold based only on prefix length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing.",
    ],
}


def fact(printed):
    if printed not in FACTS:
        raise KeyError(f"unregistered fact: {printed!r}")
    return printed


def quote(q):
    if not any(q == x for qs in QUOTES.values() for x in qs):
        raise KeyError(f"unregistered quotation: {q!r}")
    return "“" + q + "”"


def task(tid):
    for t in json.load(open(os.path.join(REPO, Q)))["tasks"]:
        if t["id"] == tid:
            return t
    raise KeyError(tid)


def banked(tid):
    return str(task(tid).get("status", "")).lower().startswith("done")


def shead(s, n, title, sub):
    head(s, title, sub)
    fit(s, 40, 28, f"Monday 09-21 meeting  ·  slide {n} of {len(SLIDES)}", 12, right=860, fill=MUTED)
    fit(s, 1240, 28, SLIDES[n][1].upper(), 12, left=870, anchor="end", fill=MUTED, weight="bold")


def takeaway(s, txt, col=INK):
    footer(s, 694, txt, 15, fill=col)


def note(s, x, y, w, h, txt, col=SLATE, title=None, size=12, lh=16):
    box(s, x, y, w, h, col, tint=0.05, sw=1.5)
    yy = y + 26
    if title:
        label(s, x + 16, yy, title, col, size=11, right=x + w - 12)
        yy += 22
    flow(s, x + 16, yy, txt, size, lh, x + w - 14, INK)
    return y + h


# ====================================================================== 1
def fig_01(out):
    s = Svg("Slide 1: the three points raised at the 09-14 meeting and the short answer to each, with the slide that carries it")
    shead(s, 1, "What you asked last Monday, and the short answers",
          "Three points from the 09-14 meeting. Each answer is checked against the paper's own text or against a run that is already banked.")
    rows = [
        ("1", "“There is already a paper on this.”",
         "FairCache (IEEE TPDS 2026), read in full. It decides WHICH TENANT's request runs next and WHICH BLOCK is evicted, for "
         "fairness. On a cache hit it always loads. Ours decides, for one hit, LOAD IT OR RECOMPUTE IT. A different decision, at a "
         "different layer of the same stack, and the two compose.", PURPLE, "slide 2"),
        ("2", "“The novelty could be a fetch-or-recompute condition on token size.”",
         f"That condition exists already: LMCache ships it as a setting ({fact('min_retrieve_tokens')}, off by default), MTDS (2026) implements "
         "it, and py-kvcache (Sep 2026) calibrates it per drive. At our prompt lengths the token count nearly cancels, so it acts as a "
         f"constant: run inside LMCache it declined {fact('0 of 575')} hits. We keep it as the FIRST RUNG of the method and show where it is silent.",
         IO_C, "slide 3"),
        ("3", "“Give us a methodology proposal, your thinking from the literature.”",
         "Written (docs/proposal/): the method as a ladder in which every published rule is a special case with one more quantity "
         "held constant. New since Monday: a prior-art sweep and a fit of the token-size regime (slide 3), and two runs on the admission "
         "rule and the second model (slides 5 and 6).", OURS_C, "slides 4 to 6"),
    ]
    y = 112
    for n, asked, answer, col, where in rows:
        box(s, 40, y, 1200, 156, col, tint=0.05, sw=1.6)
        badge(s, 66, y + 30, n, col, r=14)
        fit(s, 92, y + 36, asked, 17, right=1060, fill=INK, weight="bold")
        fit(s, 1224, y + 36, where, 12, left=1070, anchor="end", fill=col, weight="bold")
        flow(s, 92, y + 66, answer, 13, 18, 1216, INK)
        y += 172
    takeaway(s, "You agreed with the direction: a smarter way to know when to fetch and when to recompute. These slides are about what “smarter” has to measure.")
    write(s, out)


# ====================================================================== 2
def fig_02(out):
    s = Svg("Slide 2: FairCache and our two rules drawn on the same vLLM plus LMCache stack: FairCache is a scheduler above the load "
            "path, ours are decisions inside it")
    shead(s, 2, "FairCache and our rules sit at different layers of the same stack",
          "Both are built on vLLM + LMCache. FairCache chooses the NEXT REQUEST; we choose, for one cache hit, whether to load it at all.")
    # the stack, left
    layers = [("Requests from many tenants", "", SLATE, None),
              ("vLLM scheduler: which request runs next?", "FAIRCACHE decides here (fair queuing over a price index), and which block to evict", PURPLE, "FairCache"),
              ("LMCache lookup: this prefix is on the SSD tier", "OUR FETCH RULE decides here: load the hit, or recompute it", OURS_C, "ours"),
              ("LMCache store: prefill finished, KV is ready", "OUR ADMISSION RULE decides here: write it to the tier, or not", OURS_C, "ours"),
              ("SSD tier (the device that is saturated)", "", IO_C, None)]
    y = 110
    for i, (title, body, col, who) in enumerate(layers):
        h = 74 if body else 50
        box(s, 40, y, 520, h, col, tint=0.07 if who else 0.04, sw=2.2 if who else 1.4)
        fit(s, 58, y + 28, title, 14, right=548, fill=INK, weight="bold")
        if body:
            flow(s, 58, y + 50, body, 11.5, 15, 548, col if who else MUTED)
        y += h
        if i < len(layers) - 1:
            arrow_v(s, 300, y + 2, y + 20, SLATE); y += 24
    # the comparison, right
    x0, x1, x2 = 590, 730, 985
    fit(s, x1, 122, "FAIRCACHE (TPDS 2026)", 12, right=x2 - 8, fill=PURPLE, weight="bold")
    fit(s, x2, 122, "OURS", 12, right=1240, fill=OURS_C, weight="bold")
    rows = [("decides", "which tenant's request runs next; which block is evicted", "for one hit: load or recompute; for one new KV: store or not"),
            ("on a hit", "always loads it", "may DECLINE it (the engine then recomputes, losslessly)"),
            ("price of I/O", "a constant, profiled once offline: 7% of a prefill token", "measured in the run: delivered rate and bytes queued ahead"),
            ("tier", "host memory", "a saturated local SSD"),
            ("objective", "fairness across tenants", "time to first token")]
    y = 136
    for k, a, b in rows:
        rrect(s, x0, y, 650, 64, _blend(SLATE, 0.05), rx=4)
        fit(s, x0 + 10, y + 26, k.upper(), 10.5, right=x1 - 6, fill=MUTED, weight="bold")
        flow(s, x1, y + 24, a, 11.5, 15, x2 - 12, INK)
        flow(s, x2, y + 24, b, 11.5, 15, 1232, INK)
        y += 70
    note(s, 590, 492, 650, 96,
         quote("the serving system retrieves the hit KV cache from the off-GPU caching layer to the GPU HBM rather than recomputing it")
         + "  (sec. II).   " + quote("We obtain these coefficients via one-time offline profiling") + ": prefill : decode : transfer = "
         + quote("1:10.71:0.07") + ".", PURPLE, "IN THEIR WORDS", size=11.5, lh=15)
    note(s, 40, 604, 1200, 62,
         f"Their constant is the one our measurement contradicts: they charge a loaded token 0.07 of a prefill token; on Llama-2 on our saturated "
         f"tier a loaded token costs {fact('767')} µs against {fact('274')} µs to recompute, a ratio of 2.8. A measured price would serve their fairness index too.",
         OURS_C, size=12)
    takeaway(s, "They price I/O to CHARGE a tenant; we price it to CHOOSE. Same stack, different layer: complementary, not prior art for the decision.")
    write(s, out)


# ====================================================================== 3
def fig_03(out):
    s = Svg("Slide 3: the token-size condition written out with every term: at our prompt lengths the token count cancels and the "
            "rule becomes a per-model, per-device constant; run inside LMCache it declined zero of 575 hits")
    shead(s, 3, "Decide by token size? At our lengths, the tokens cancel",
          "LMCache recommends it and ships it as a setting; MTDS and py-kvcache implement it. With every term written, it shows where length decides.")
    rrect(s, 40, 108, 1200, 86, _blend(OURS_C, 0.10), stroke=OURS_C, sw=2.2, rx=10)
    centered(s, 640, 140, "load the hit if      t_setup  +  ( bytes queued ahead  +  L · b ) / B      <      p · L   +   a · L²", 21, 60, 1224, INK, "bold")
    centered(s, 640, 172, "L = tokens in the hit   ·   b = KV bytes per token   ·   B = the rate the tier delivers   ·   p = prefill cost per token   ·   a = the attention (quadratic) term",
             12, 60, 1224, MUTED)
    regimes = [("SHORT HITS: FITTED, AND EMPTY", "A fixed cost per load could make a tiny hit not worth loading (LMCache's “short context” remark, sec 8.4). We fitted it on "
                f"{fact('9,485')} Llama-2 and {fact('5,476')} Qwen loads: {fact('+0.80 ms')} and {fact('+0.19 ms')}. The threshold is at most {fact('11 tokens')}, "
                "below the 256-token chunk that is the smallest hit LMCache can serve.", SLATE),
               ("OUR LENGTHS: 1K to 8K TOKENS", "Both sides grow almost in proportion to L, so L nearly CANCELS:  load if  b / B  <  p.  Length moves the outcome a little, the way "
                f"you expected: a two-document hit wins {fact('56.3%')} of the time, a one-document hit {fact('50.1%')}. The wait moves it far more: "
                f"{fact('+1,078 ms')} per load where every block is written, {fact('+270 ms')} under admission.", OURS_C),
               ("VERY LONG CONTEXTS", "The attention term a·L² makes recompute grow faster than the load, so loading wins past a crossover, and there the rule IS a length: "
                f"256K tokens on LMCache's fixed 32 Gbps link; {fact('6,203')} tokens for py-kvcache's 4B model on an idle enterprise NVMe. Prompts of 1K to 80K. "
                "Not our regime.", GPU_C)]
    for i, (t, body, col) in enumerate(regimes):
        note(s, 40 + i * 406, 208, 388, 168, body, col, t, size=12)
    note(s, 40, 392, 590, 176,
         f"The rule with the drive's nominal bandwidth (3.5 GB/s), at our decision point inside LMCache, one session: it declined "
         f"{fact('0 of 575')} hits. It is always-fetch under another name ({fact('+11 ± 103')} ms against plain disk). Given the MEASURED rate instead, "
         f"it declined {fact('84%')} and tied our rule ({fact('+54 ± 30')} ms). On Qwen it cannot decline at any bandwidth.", IO_C,
         "WE RAN IT (T82, LLAMA-2 ON LMCACHE)")
    note(s, 650, 392, 590, 176,
         "The closest work we know, found this week: py-kvcache (arXiv, 10 Sep 2026; vLLM, a real NVMe, public code) declines an SSD hit below a "
         "break-even length calibrated offline per drive and model. " + quote("Nothing is measured or fitted while serving.") + " Its own limit, in its words: "
         + quote("A static threshold based only on prefix length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing.")
         + " It names the measured version as future work.", PURPLE, "WHO ELSE DECIDES BY LENGTH (SWEEP, 09-20)", size=11.5, lh=15)
    note(s, 40, 582, 1200, 62,
         quote("loading should be enabled only when the context length surpasses the crossover point where loading becomes faster than prefilling")
         + "  (LMCache, sec 8.7). Their bandwidth was a fixed network link. On a local tier B is whatever the queue leaves, and it moves within a run.",
         MUTED, size=12)
    takeaway(s, "The crossover is real, but at our lengths it is not a length: it is the rate the device delivers, and that moves with every request.")
    write(s, out)


# ====================================================================== 4
def fig_04(out):
    s = Svg("Slide 4: the method as a ladder of four rungs; each published rule is the rung below with one more quantity held constant")
    shead(s, 4, "The method as a ladder: each rung measures one more thing",
          "Every published rule is a special case of the next rung with one more quantity held constant. The first rung is the one you proposed.")
    rungs = [("0", "THE TOKEN-SIZE RULE", "LMCache setting, MTDS, py-kvcache", "Price the load with a constant: a token count, a nominal bandwidth, or an offline calibration.",
              f"Here: a constant. Declined {fact('0 of 575')} hits on Llama-2; cannot decline on Qwen.", SLATE),
             ("1", "THE MEASURED FETCH RULE", "ours", "Measure the delivered rate and the bytes queued ahead, per hit. No constant.",
              f"Llama-2: gives back {fact('−2,859')} of the {fact('+3,373 ± 105')} ms the tier costs. Qwen: silent, {fact('−23 ± 13')} ms.", OURS_C),
             ("2", "STORE ADMISSION, GATED", "gate ours; mechanism classical", "Write a KV block on its second sighting (NVIDIA Dynamo and SGLang HiCache ship this, for drive "
              "endurance), and only where a measured read loses to recompute (the gate, ours).",
              f"Llama-2: parity with no-disk ({fact('+20 ± 63')} ms), writes {fact('2,232 → 621 GB')}. Ungated on Qwen it cost {fact('+1,033 ± 36')}: hence the gate (slide 5).", GREEN),
             ("3", "A LEARNER AS A RESIDUAL", "proposal", "May override the rule near its margin, and must pay for the queue its choices create.",
              f"Three live learners: {fact('−511')} / {fact('−695')} / {fact('−274')} ms. The room is real; the footprint takes it back. Parked for now.", PURPLE)]
    x = 40
    for i, (n, title, who, what, result, col) in enumerate(rungs):
        y = 470 - i * 84          # a staircase: each rung starts higher
        h = 650 - y
        box(s, x, y, 288, h, col, tint=0.06, sw=2.0)
        badge(s, x + 24, y + 28, n, col, r=13)
        fit(s, x + 46, y + 33, title, 12.5, right=x + 280, fill=INK, weight="bold")
        fit(s, x + 46, y + 50, who, 10.5, right=x + 280, fill=col, weight="bold")
        yy = flow(s, x + 16, y + 76, what, 12, 16, x + 276, INK)
        flow(s, x + 16, (yy or y + 110) + 12, result, 11.5, 15, x + 276, MUTED)
        if i < len(rungs) - 1:
            arrow_h(s, x + 290, x + 302, y - 30, SLATE)
        x += 304
    note(s, 40, 108, 590, 96,
         "What each rung adds to the one below: rung 1 replaces the bandwidth constant with a measurement; rung 2 applies the same price to the "
         "write; rung 3 lets a learner act only where the rule is unsure.", SLATE, "HOW TO READ IT", size=12)
    note(s, 650, 108, 590, 96,
         "Rung 0 is shipped (LMCache's setting) and published (py-kvcache calibrates it per drive). Rung 2's mechanism is shipped too. What nobody "
         "has is a price measured while serving: LMCache, Cake, Mooncake and py-kvcache each name it as future work.", PURPLE,
         "WHAT THE PRIOR-ART SWEEP CHANGED (09-20)", size=12)
    takeaway(s, "Your token-size rule is rung 0: the right inequality with the bandwidth held constant. On a local SSD the bandwidth is what moves.")
    write(s, out)


# ====================================================================== 5, 6: results that may still be pending
def _pending(s, tid, y0):
    t = task(tid)
    note(s, 40, y0, 1200, 120, str(t.get("passes_if", ""))[:620], GREEN, f"{tid} PASSES IF (registered before the run)", size=12)
    note(s, 40, y0 + 134, 1200, 100, str(t.get("fails_if", ""))[:520], IO_C, f"{tid} FAILS IF", size=12)
    note(s, 40, y0 + 248, 1200, 70, f"Status: {t.get('status', '?')}. Drawn as PENDING because the arms are not banked; no number is shown until they are.", SLATE, size=12)


def fig_05(out):
    s = Svg("Slide 5: task T102, gated store admission: one configuration for both models, a one-way latch on the fetch rule's own measurements")
    shead(s, 5, "New since Monday: one configuration for both models",
          "Admission helped on Llama-2 and hurt on Qwen. The gate stores everything until measured reads lose, then latches admission on.")
    note(s, 40, 108, 1200, 96,
         "Why a one-way latch and not a live switch: admission itself removes the write stream, the device recovers and reads start winning again "
         "(on Llama-2 the fetch rule declined 84% of hits alone and 1% beside admission). A gate that followed the current sign would switch itself "
         "off and oscillate. So it starts as LMCache ships, watches the last 60 priced hits, and latches once at least 30 are seen and half of them lose.",
         OURS_C, "THE MECHANISM (lmcache_hook, RLKV_LMCACHE_ADMIT_GATED=1)", size=12)
    if banked("T102"):
        note(s, 40, 220, 1200, 330, str(task("T102").get("result", ""))[:1500], GREEN, "T102 RESULT (registered in data/task_queue.json)", size=12, lh=17)
    else:
        _pending(s, "T102", 220)
    takeaway(s, "The aim: one system that is right on both models, instead of two mechanisms and a table of when to use each.")
    write(s, out)


def _t96(s):
    """The banked result, drawn: three rungs of one session as bars, then what made the run valid and what the rule did."""
    box(s, 40, 220, 590, 346, SLATE, tint=0.04, sw=1.5)
    label(s, 56, 246, "MEAN TTFT, 1,000 REQUESTS PER RUNG, ONE SESSION", SLATE, size=11, right=618)
    bars = [("no disk tier (CPU cache only)", fact("6,051"), 6051, SLATE), ("+ disk tier", fact("3,706"), 3706, GREEN),
            ("+ disk tier + our fetch rule", fact("3,728"), 3728, OURS_C)]
    y = 270
    for name, shown, ms, col in bars:
        fit(s, 56, y + 12, name, 12.5, right=618, fill=INK, weight="bold")
        w = 440 * ms / 6051.0
        rrect(s, 56, y + 22, w, 30, _blend(col, 0.55), stroke=col, sw=1.5, rx=3)
        fit(s, 56 + w + 10, y + 43, shown + " ms", 14, right=622, fill=INK, weight="bold")
        y += 76
    fit(s, 56, 520, f"no disk → disk:  {fact('−2,340 ± 56')} ms    (page cache unbounded, 09-11: {fact('−2,388 ± 60')})", 13, right=618, fill=GREEN, weight="bold")
    fit(s, 56, 546, f"disk → disk + rule:  {fact('+19 ± 11')} ms, not significant", 13, right=618, fill=OURS_C, weight="bold")
    note(s, 650, 220, 590, 106,
         f"The device served {fact('120.2 GB')} of reads, {fact('82%')} of the load attributable to the disk tier. In the unbounded run of 09-11 it "
         f"served {fact('19.7 GB')}: the rest came from host RAM. This time the hits came off the SSD.", GREEN, "VALID: THE READS HIT THE DEVICE", size=12)
    note(s, 650, 340, 590, 106,
         f"Our fetch rule priced 627 hits and declined {fact('0 of 627')}: on this model every read beats recompute, the rule says so, and it costs "
         f"nothing to keep on. On Llama-2 the same rule declines most hits and gives back {fact('−2,859')} of the {fact('+3,373 ± 105')} ms the tier costs.", OURS_C, "THE RULE IS SILENT WHERE IT SHOULD BE", size=12)
    note(s, 650, 460, 590, 106,
         "One session, three arm verdicts PASS, every gate PASS. One bookkeeping warning: the pairing check saw untracked result files in the git "
         "tree between rungs (no code differed). We now commit each arm's file before the next arm starts.", SLATE, "WHAT TO KNOW ABOUT THE RUN", size=12)
    note(s, 40, 580, 1200, 66,
         "Every Qwen number so far carried one caveat: the device saw almost no reads. With the reads on the device the answer is the same to within "
         "its error. Llama-2 (0.5 MB of KV per token) pays for the tier; Qwen (56 KB per token) gains from it. One method has to be right on both.",
         GPU_C, size=12)


def fig_06(out):
    s = Svg("Slide 6: task T96, the Qwen ladder with the page cache bounded so that reads hit the device")
    shead(s, 6, "New since Monday: the tier still helps on Qwen once reads hit the device",
          "Every Qwen result carried one caveat: the device saw ~0 GB of reads (the hot set sat in host RAM). This run bounds that cache.")
    note(s, 40, 108, 1200, 96,
         f"On Qwen the tier helped as shipped ({fact('−2,388 ± 60')} ms) while it cost {fact('+3,373 ± 105')} on Llama-2. We read that as a KV-size effect "
         "(56 KB vs 0.5 MB per token). But the engine's memory cap was 120 GB and the host page cache grew from 46 to 166 GB inside each disk arm, so "
         f"the “SSD tier” was RAM. Here the engine is held to 44 GB, which left {fact('24.6 GB')} of page cache: a hit on anything but the last minutes is a device read.",
         GPU_C, "THE QUESTION", size=12)
    if banked("T96"):
        _t96(s)
        takeaway(s, "The tier's sign on Qwen is the model's KV size, not the host's RAM. The two-model contrast stands, and the rule stays silent and free.")
    else:
        _pending(s, "T96", 220)
        takeaway(s, "Either answer is a result: the tier's sign on Qwen is its KV size, or it was the page cache, and the paper says which.")
    write(s, out)


# ====================================================================== 7
def fig_07(out):
    s = Svg("Slide 7: what the next step needs and what each resource buys: a 2 TB NVMe as the second substrate and a week on an A100 server")
    shead(s, 7, "What the next step needs, and what it buys",
          "Everything so far ran on one machine with one consumer SSD as the tier. Two resources turn the preliminary evidence into the study.")
    cards = [("A 2 TB NVMe FOR THE TIER", "one consumer drive",
              f"The current drive has written {fact('562 TB')} of a 600 TBW rating ({fact('55%')} of its own life counter) and the full evaluation writes 50-100 TB more. "
              "A new drive carries the final runs. The old one becomes the SECOND SUBSTRATE: the cross-drive replicate a reviewer will ask for. "
              "A stop-early guard now watches the drive at launch and inside every arm.", IO_C),
             ("ONE WEEK ON AN A100 SERVER", "on loan, with notice",
              "Separates the two terms of the rule: p, how fast the GPU recomputes, and B, how fast the device delivers. On consumer GPUs prefill is slow, "
              "which favours the cache; we still find regimes where the hit loses. Whether the tier's sign is a property of the model's KV size or of "
              "consumer hardware is a one-week question on the second GPU class.", GPU_C)]
    for i, (title, cost, body, col) in enumerate(cards):
        x = 40 + i * 610
        box(s, x, 112, 590, 330, col, tint=0.05, sw=2.0)
        fit(s, x + 20, 146, title, 17, right=x + 574, fill=INK, weight="bold")
        fit(s, x + 20, 170, cost, 12, right=x + 574, fill=col, weight="bold")
        flow(s, x + 20, 204, body, 13.5, 20, x + 570, INK)
    note(s, 40, 460, 1200, 110,
         "Without them the study is a single-machine, single-drive result. With them it has two substrates and two GPU classes, which is the minimum a "
         "systems venue expects for a claim about a decision rule. The experiments so far were run without a budget; this is the first request.",
         SLATE, "WHY THESE TWO", size=13, lh=19)
    takeaway(s, "A replicate, not a replacement: a second drive and a second GPU class make this a finding about the decision, not this machine.")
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
